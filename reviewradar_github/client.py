"""Small read-only GitHub REST client with pagination and bounded retries."""

from __future__ import annotations

import time
import binascii
import base64
import json
from email.utils import parsedate_to_datetime
import re
from typing import Any, Callable
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

import requests

from .app_jwt import create_app_jwt
from .config import MAX_API_PATH_LENGTH, GitHubConfig
from .errors import GitHubAPIError
from .models import ChangedFile, DiffResult, GitHubPullRequest, GitHubRepository, Installation, PullRequestDetail, SourceFile
from .token_manager import InstallationTokenManager


DEFAULT_MAX_DIFF_CHARS = 200_000
DEFAULT_MAX_DIFF_BYTES = DEFAULT_MAX_DIFF_CHARS * 4
DIFF_READ_CHUNK_BYTES = 8_192
DEFAULT_MAX_PAGES = 100
DEFAULT_MAX_RATE_LIMIT_WAIT = 60
MAX_SOURCE_FILE_BYTES = 1_000_000
MAX_SOURCE_RESPONSE_BYTES = 2_000_000


class GitHubClient:
    def __init__(self, config: GitHubConfig, session: requests.Session | None = None, timeout: float = 10, max_retries: int = 2, sleep: Callable[[float], None] | None = None, clock: Callable[[], float] | None = None, max_pages: int = DEFAULT_MAX_PAGES, max_rate_limit_wait: float = DEFAULT_MAX_RATE_LIMIT_WAIT) -> None:
        self.config = config
        self.session = session or requests.Session()
        self.timeout = timeout
        self.max_retries = max_retries
        self.sleep = sleep or time.sleep
        self.clock = clock or time.time
        self.max_pages = max_pages
        self.max_rate_limit_wait = max_rate_limit_wait
        self.tokens = InstallationTokenManager(config, self.session)

    def get_installation(self, installation_id: int) -> Installation:
        payload = self._request("GET", f"/app/installations/{installation_id}", app_auth=True)
        try:
            return Installation.from_payload(payload)
        except (KeyError, TypeError, ValueError) as exc:
            raise GitHubAPIError("malformed", "GitHub returned a malformed installation response") from exc

    def validate_installation(self, installation_id: int) -> Installation:
        installation = self.get_installation(installation_id)
        if not isinstance(installation.app_id, int) or isinstance(installation.app_id, bool) or installation.app_id != self.config.app_id:
            raise GitHubAPIError("authentication", "The installation does not belong to the configured GitHub App")
        if not isinstance(installation.app_slug, str) or not installation.app_slug.strip() or not self.config.app_slug or installation.app_slug.strip().casefold() != self.config.app_slug.strip().casefold():
            raise GitHubAPIError("authentication", "The installation does not belong to the configured GitHub App")
        return installation

    def list_repositories(self, installation_id: int) -> tuple[GitHubRepository, ...]:
        rows = self._paginate("/installation/repositories", installation_id, list_key="repositories")
        return tuple(self._parse(GitHubRepository.from_payload, row, "repository") for row in rows)

    def list_open_pull_requests(self, installation_id: int, owner: str, repo: str) -> tuple[GitHubPullRequest, ...]:
        owner_path = self._quote_repository_component(owner, "owner")
        repo_path = self._quote_repository_component(repo, "repository")
        rows = self._paginate(f"/repos/{owner_path}/{repo_path}/pulls", installation_id, params={"state": "open", "sort": "updated", "direction": "desc"})
        return tuple(self._parse(GitHubPullRequest.from_payload, row, "pull-request") for row in rows)

    def get_pull_request_detail(self, installation_id: int, owner: str, repo: str, number: int, max_diff_chars: int = 200_000) -> PullRequestDetail:
        owner_path = self._quote_repository_component(owner, "owner")
        repo_path = self._quote_repository_component(repo, "repository")
        path = f"/repos/{owner_path}/{repo_path}/pulls/{number}"
        pr = self._parse(GitHubPullRequest.from_payload, self._request("GET", path, installation_id=installation_id), "pull-request")
        files = tuple(self._parse(ChangedFile.from_payload, row, "changed-file") for row in self._paginate(path + "/files", installation_id))
        diff = self.get_diff(installation_id, path, max_diff_chars)
        return PullRequestDetail(pr, files, diff)

    def get_diff(self, installation_id: int, pull_path: str, max_diff_chars: int = DEFAULT_MAX_DIFF_CHARS, max_diff_bytes: int | None = None) -> DiffResult:
        if max_diff_chars <= 0:
            raise ValueError("max_diff_chars must be positive")
        byte_limit = max_diff_bytes if max_diff_bytes is not None else max_diff_chars * 4
        if byte_limit <= 0:
            raise ValueError("max_diff_bytes must be positive")
        try:
            text, stream_truncated = self._request_text("GET", pull_path, installation_id=installation_id, accept="application/vnd.github.diff", max_bytes=byte_limit)
        except GitHubAPIError as exc:
            if exc.kind in {"not_found", "permission"}:
                return DiffResult("", False, False, "unavailable")
            raise
        truncated = stream_truncated or len(text) > max_diff_chars
        status = "empty" if not text else "truncated" if truncated else "complete"
        return DiffResult(text[:max_diff_chars], bool(text), truncated, status)

    def get_file_content(self, installation_id: int, owner: str, repo: str, file_path: str, ref: str) -> SourceFile:
        owner_path = self._quote_repository_component(owner, "owner")
        repo_path = self._quote_repository_component(repo, "repository")
        requested_path = file_path
        file_path = self._quote_repository_file_path(requested_path)
        if not isinstance(ref, str) or not ref.strip():
            raise GitHubAPIError("malformed", "GitHub file revision is invalid")
        endpoint = f"/repos/{owner_path}/{repo_path}/contents/{file_path}"
        response = self._send("GET", self._url(endpoint), installation_id=installation_id, params={"ref": ref}, stream=True)
        try:
            raw = self._read_bounded_response(response, MAX_SOURCE_RESPONSE_BYTES)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise GitHubAPIError("malformed", "GitHub returned malformed source metadata") from exc
            if not isinstance(payload, dict) or payload.get("type") != "file" or payload.get("path") != requested_path:
                raise GitHubAPIError("malformed", "GitHub returned an unexpected source file")
            sha = payload.get("sha")
            encoding = payload.get("encoding")
            content = payload.get("content")
            size = payload.get("size")
            if not isinstance(sha, str) or not sha or encoding != "base64" or not isinstance(content, str):
                raise GitHubAPIError("malformed", "GitHub returned incomplete source content")
            if not isinstance(size, int) or isinstance(size, bool) or size < 0:
                raise GitHubAPIError("malformed", "GitHub returned an invalid source size")
            if size > MAX_SOURCE_FILE_BYTES:
                raise GitHubAPIError("too_large", "GitHub source file exceeds the analysis size limit")
            try:
                decoded = base64.b64decode("".join(content.split()), validate=True)
            except (ValueError, binascii.Error) as exc:
                raise GitHubAPIError("malformed", "GitHub returned invalid base64 source content") from exc
            if len(decoded) != size or len(decoded) > MAX_SOURCE_FILE_BYTES:
                raise GitHubAPIError("malformed", "GitHub source size does not match its content")
            try:
                text = decoded.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise GitHubAPIError("unsupported", "GitHub source file is not UTF-8 text") from exc
            return SourceFile(
                requested_path,
                sha,
                size,
                text,
                repository_owner=owner,
                repository_name=repo,
                requested_ref=ref,
                status="complete",
                verified_commit_provenance=False,
                raw_bytes=decoded,
            )
        finally:
            self._close_response(response)

    def _paginate(self, path: str, installation_id: int, params: dict[str, Any] | None = None, list_key: str | None = None) -> list[dict[str, Any]]:
        url = self._url(path)
        query = dict(params or {})
        query.setdefault("per_page", 100)
        rows: list[dict[str, Any]] = []
        visited: set[str] = set()
        visited_keys: set[str] = set()
        while url:
            request_key = self._pagination_key(url, query)
            if url in visited or request_key in visited_keys:
                raise GitHubAPIError("api", "GitHub pagination cycle detected")
            if len(visited) >= self.max_pages:
                raise GitHubAPIError("api", "GitHub pagination exceeded the safety limit")
            visited.add(url)
            visited_keys.add(request_key)
            payload, headers = self._request_with_headers("GET", url, installation_id=installation_id, params=query)
            if list_key is not None and not isinstance(payload, dict):
                raise GitHubAPIError("malformed", "GitHub returned a malformed paginated response")
            values = payload.get(list_key) if list_key else payload
            if not isinstance(values, list) or any(not isinstance(row, dict) for row in values):
                raise GitHubAPIError("malformed", "GitHub returned a malformed paginated response")
            rows.extend(values)
            url = self._next_link(headers.get("Link"))
            if url and (url in visited or self._pagination_key(url, {}) in visited_keys):
                raise GitHubAPIError("api", "GitHub pagination cycle detected")
            query = {}
        return rows

    def _request(self, method: str, path: str, installation_id: int | None = None, app_auth: bool = False, **kwargs: Any) -> dict[str, Any]:
        payload, _ = self._request_with_headers(method, path, installation_id=installation_id, app_auth=app_auth, **kwargs)
        if not isinstance(payload, dict):
            raise GitHubAPIError("malformed", "GitHub returned an unexpected JSON response")
        return payload

    def _request_text(self, method: str, path: str, installation_id: int, accept: str, max_bytes: int) -> tuple[str, bool]:
        url = self._url(path)
        response = self._send(method, url, installation_id=installation_id, accept=accept, stream=True)
        try:
            iterator = getattr(response, "iter_content", None)
            if not callable(iterator):
                raise GitHubAPIError("malformed", "GitHub returned an unreadable diff response")
            data = bytearray()
            truncated = False
            reached_limit = False
            for chunk in iterator(chunk_size=min(DIFF_READ_CHUNK_BYTES, max_bytes)):
                if not isinstance(chunk, (bytes, bytearray)):
                    raise GitHubAPIError("malformed", "GitHub returned an invalid diff stream")
                if not chunk:
                    continue
                if reached_limit:
                    truncated = True
                    break
                remaining = max_bytes - len(data)
                if len(chunk) > remaining:
                    data.extend(chunk[:remaining])
                    truncated = True
                    break
                data.extend(chunk)
                if len(data) == max_bytes:
                    reached_limit = True
            try:
                return bytes(data).decode("utf-8"), truncated
            except UnicodeDecodeError as exc:
                raise GitHubAPIError("malformed", "GitHub returned an invalid UTF-8 diff response") from exc
        except requests.RequestException as exc:
            raise GitHubAPIError("network", "GitHub diff stream failed") from exc
        finally:
            self._close_response(response)

    def _request_with_headers(self, method: str, path: str, installation_id: int | None = None, app_auth: bool = False, **kwargs: Any) -> tuple[Any, dict[str, str]]:
        parsed = urlsplit(path)
        url = path if parsed.scheme or parsed.netloc else self._url(path)
        response = self._send(method, url, installation_id=installation_id, app_auth=app_auth, **kwargs)
        try:
            try:
                headers = dict(response.headers)
            except (TypeError, ValueError) as exc:
                raise GitHubAPIError("malformed", "GitHub returned malformed response metadata") from exc
            return response.json(), headers
        except ValueError as exc:
            raise GitHubAPIError("malformed", "GitHub returned malformed JSON") from exc
        finally:
            self._close_response(response)

    def _send(self, method: str, url: str, installation_id: int | None = None, app_auth: bool = False, accept: str | None = None, **kwargs: Any) -> requests.Response:
        if not app_auth and not installation_id:
            raise GitHubAPIError("authentication", "A GitHub installation is required")
        try:
            url = self._validate_request_url(url)
        except Exception as exc:
            raise GitHubAPIError("api", "GitHub request URL is not trusted") from exc
        headers = {"Accept": accept or "application/vnd.github+json", "X-GitHub-Api-Version": self.config.api_version, "User-Agent": "ReviewRadar/2.0"}
        if app_auth:
            self.config.require_app_credentials()
            headers["Authorization"] = f"Bearer {create_app_jwt(self.config)}"
        else:
            auth_token = self.tokens.get(installation_id)
            headers["Authorization"] = f"Bearer {auth_token}"
        request_params = kwargs.pop("params", None)
        auth_retry = False
        attempt = 0
        while True:
            try:
                response = self.session.request(method, url, headers=headers, timeout=self.timeout, params=request_params, allow_redirects=False, **kwargs)
            except requests.RequestException as exc:
                if attempt >= self.max_retries or method.upper() != "GET":
                    raise GitHubAPIError("network", "GitHub request failed") from exc
                attempt += 1
                self.sleep(min(0.25 * (attempt + 1), 1))
                continue
            if 300 <= response.status_code < 400:
                self._close_response(response)
                raise GitHubAPIError("api", "GitHub returned an unexpected redirect")
            if response.status_code == 401 and installation_id and not app_auth and method.upper() == "GET" and not auth_retry:
                self._close_response(response)
                invalidate_if_matches = getattr(self.tokens, "invalidate_if_matches", None)
                if callable(invalidate_if_matches):
                    invalidate_if_matches(installation_id, auth_token)
                else:
                    self.tokens.invalidate(installation_id)
                auth_token = self.tokens.get(installation_id)
                headers["Authorization"] = f"Bearer {auth_token}"
                auth_retry = True
                continue
            rate_limit_delay = self._rate_limit_delay(response)
            if rate_limit_delay is not None or self._is_rate_limited(response):
                if method.upper() != "GET" or rate_limit_delay is None or rate_limit_delay > self.max_rate_limit_wait or attempt >= self.max_retries:
                    self._close_response(response)
                    raise GitHubAPIError.from_response(response, f"GitHub {method.upper()} request failed")
                self._close_response(response)
                attempt += 1
                self.sleep(rate_limit_delay)
                continue
            retryable = response.status_code >= 500 and method.upper() == "GET"
            if retryable and attempt < self.max_retries:
                self._close_response(response)
                attempt += 1
                self.sleep(min(0.25 * (attempt + 1), 1))
                continue
            if response.status_code >= 400:
                self._close_response(response)
                raise GitHubAPIError.from_response(response, f"GitHub {method.upper()} request failed")
            return response
        raise GitHubAPIError("server", "GitHub request failed after bounded retries")

    @staticmethod
    def _close_response(response: Any) -> None:
        close = getattr(response, "close", None)
        if callable(close):
            close()

    @staticmethod
    def _parse(factory: Callable[[dict[str, Any]], Any], payload: dict[str, Any], label: str) -> Any:
        try:
            return factory(payload)
        except (KeyError, TypeError, ValueError) as exc:
            raise GitHubAPIError("malformed", f"GitHub returned a malformed {label} response") from exc

    def _is_rate_limited(self, response: requests.Response) -> bool:
        headers = getattr(response, "headers", {}) or {}
        return response.status_code == 429 or (response.status_code == 403 and (str(headers.get("X-RateLimit-Remaining", "")) == "0" or "Retry-After" in headers))

    def _rate_limit_delay(self, response: requests.Response) -> float | None:
        if not self._is_rate_limited(response):
            return None
        headers = getattr(response, "headers", {}) or {}
        retry_after = str(headers.get("Retry-After", "")).strip()
        if retry_after:
            try:
                delay = float(retry_after)
                return max(0.0, delay) if delay >= 0 else None
            except ValueError:
                try:
                    reset = parsedate_to_datetime(retry_after).timestamp()
                    return max(0.0, reset - self.clock())
                except (TypeError, ValueError, OverflowError):
                    pass
        reset_value = str(headers.get("X-RateLimit-Reset", "")).strip()
        if reset_value:
            try:
                return max(0.0, float(reset_value) - self.clock())
            except ValueError:
                return None
        return None

    def _url(self, path: str) -> str:
        if not isinstance(path, str) or not path or urlsplit(path).scheme or urlsplit(path).netloc:
            raise GitHubAPIError("api", "GitHub endpoint path is invalid")
        base = self.config.api_base_url.rstrip("/")
        try:
            return self._validate_request_url(f"{base}/{path.lstrip('/')}")
        except GitHubAPIError:
            raise
        except Exception as exc:
            raise GitHubAPIError("api", "GitHub endpoint path is invalid") from exc

    @staticmethod
    def _read_bounded_response(response: Any, max_bytes: int) -> bytes:
        iterator = getattr(response, "iter_content", None)
        if not callable(iterator):
            raise GitHubAPIError("malformed", "GitHub returned an unreadable source response")
        data = bytearray()
        try:
            for chunk in iterator(chunk_size=DIFF_READ_CHUNK_BYTES):
                if not isinstance(chunk, (bytes, bytearray)):
                    raise GitHubAPIError("malformed", "GitHub returned an invalid source response")
                if len(data) + len(chunk) > max_bytes:
                    raise GitHubAPIError("too_large", "GitHub source response exceeds the safety limit")
                data.extend(chunk)
        except requests.RequestException as exc:
            raise GitHubAPIError("network", "GitHub source stream failed") from exc
        return bytes(data)

    def _validate_request_url(self, url: str) -> str:
        validated = self.config.validate_api_url(url, self.config.trusted_api_hosts, allow_query=True)
        base_path = urlsplit(self.config.api_base_url).path.rstrip("/")
        candidate_path = urlsplit(validated).path.rstrip("/")
        if base_path and candidate_path != base_path and not candidate_path.startswith(base_path + "/"):
            raise GitHubAPIError("api", "GitHub request path is outside the configured API base path")
        return validated

    @staticmethod
    def _quote_repository_component(value: str, label: str) -> str:
        if not isinstance(value, str) or not value or len(value) > MAX_API_PATH_LENGTH or value in {".", ".."} or "/" in value or "\\" in value:
            raise GitHubAPIError("api", f"GitHub {label} path component is invalid")
        decoded = value
        while True:
            if re.search(r"%(?![0-9a-fA-F]{2})", decoded):
                raise GitHubAPIError("api", f"GitHub {label} path component is invalid")
            next_value = unquote(decoded)
            if next_value == decoded:
                break
            decoded = next_value
        if decoded in {".", ".."} or "/" in decoded or "\\" in decoded:
            raise GitHubAPIError("api", f"GitHub {label} path component is invalid")
        return quote(value, safe="")

    @classmethod
    def _quote_repository_file_path(cls, value: str) -> str:
        if not isinstance(value, str) or not value or len(value) > MAX_API_PATH_LENGTH or value.startswith("/") or "\\" in value:
            raise GitHubAPIError("api", "GitHub file path is invalid")
        parts = value.split("/")
        if any(not part for part in parts):
            raise GitHubAPIError("api", "GitHub file path is invalid")
        try:
            encoded = "/".join(cls._quote_repository_component(part, "file") for part in parts)
        except GitHubAPIError:
            raise
        if len(encoded) > MAX_API_PATH_LENGTH:
            raise GitHubAPIError("api", "GitHub file path is too long")
        return encoded

    def _next_link(self, link_header: str | None) -> str | None:
        if not link_header:
            return None
        if not isinstance(link_header, str):
            raise GitHubAPIError("malformed", "GitHub returned a malformed pagination header")
        for item in link_header.split(","):
            if not re.search(r"\brel\s*=\s*\"?next\"?\b", item):
                continue
            candidate = item.split(";", 1)[0].strip().strip("<>")
            try:
                candidate = self._validate_request_url(candidate)
            except Exception as exc:
                raise GitHubAPIError("api", "GitHub returned an unsafe pagination URL") from exc
            return candidate
        return None

    @staticmethod
    def _pagination_key(url: str, params: dict[str, Any]) -> str:
        parsed = urlsplit(url)
        query = parse_qsl(parsed.query, keep_blank_values=True)
        query.extend((str(key), str(value)) for key, value in params.items())
        meaningful = [(key, value) for key, value in query if key not in {"per_page", "state", "sort", "direction"}]
        meaningful = [(key, value) for key, value in meaningful if not (key == "page" and value == "1")]
        canonical_query = urlencode(sorted(meaningful))
        return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, canonical_query, ""))
