"""Application-facing GitHub service boundary."""

from __future__ import annotations

from threading import RLock

from .client import GitHubClient
from .config import GitHubConfig
from .errors import GitHubAPIError
from .models import GitHubPullRequest, GitHubRepository, Installation, PullRequestDetail, SourceFile


class GitHubService:
    def __init__(self, config: GitHubConfig, client: GitHubClient | None = None) -> None:
        self.config = config
        self.client = client or GitHubClient(config)
        self.installation_id: int | None = None
        self.installation: Installation | None = None
        self._authorized_repositories: dict[str, int] = {}
        self._authorized_pull_requests: dict[str, frozenset[int]] = {}
        self._authorization_lock = RLock()

    def connect(self, installation_id: int | None = None) -> Installation:
        with self._authorization_lock:
            resolved = self.config.require_installation(installation_id)
            installation = self.client.validate_installation(resolved)
            self.client.tokens.get(resolved)
            self.installation_id = resolved
            self.installation = installation
            # A connection change invalidates every repository and PR snapshot.
            self._authorized_repositories.clear()
            self._authorized_pull_requests.clear()
            return installation

    def list_repositories(self) -> tuple[GitHubRepository, ...]:
        with self._authorization_lock:
            installation_id = self._require_installation()
            self._authorized_repositories.clear()
            self._authorized_pull_requests.clear()
            try:
                repositories = tuple(self.client.list_repositories(installation_id))
                authorized: dict[str, int] = {}
                for repository in repositories:
                    key = self._repository_key(repository.owner, repository.name)
                    if repository.id <= 0 or (key in authorized and authorized[key] != repository.id):
                        raise GitHubAPIError("malformed", "GitHub returned an invalid authorized repository identity")
                    authorized[key] = repository.id
            except Exception:
                self._authorized_repositories.clear()
                self._authorized_pull_requests.clear()
                raise
            self._authorized_repositories = authorized
            return repositories

    def list_open_pull_requests(self, owner: str, repo: str, repository_id: int | None = None) -> tuple[GitHubPullRequest, ...]:
        with self._authorization_lock:
            key = self._require_authorized_repository(owner, repo, repository_id)
            try:
                pull_requests = tuple(self.client.list_open_pull_requests(self._require_installation(), owner, repo))
                if any(self._repository_key(pr.owner, pr.repository) != key for pr in pull_requests):
                    raise GitHubAPIError("malformed", "GitHub returned a pull request for an unexpected repository")
            except Exception:
                self._authorized_pull_requests.pop(key, None)
                raise
            self._authorized_pull_requests[key] = frozenset(pr.number for pr in pull_requests)
            return pull_requests

    def get_pull_request_detail(self, owner: str, repo: str, number: int, repository_id: int | None = None) -> PullRequestDetail:
        with self._authorization_lock:
            key = self._require_authorized_repository(owner, repo, repository_id)
            if not isinstance(number, int) or isinstance(number, bool) or number not in self._authorized_pull_requests.get(key, frozenset()):
                raise GitHubAPIError("permission", "The pull request is not authorized or was not retrieved for this repository")
            detail = self.client.get_pull_request_detail(self._require_installation(), owner, repo, number)
            if self._repository_key(detail.pull_request.owner, detail.pull_request.repository) != key or detail.pull_request.number != number:
                raise GitHubAPIError("malformed", "GitHub returned a pull request for an unexpected repository")
            return detail

    def get_pull_request_file_content(self, owner: str, repo: str, number: int, path: str, ref: str, repository_id: int | None = None) -> SourceFile:
        with self._authorization_lock:
            key = self._require_authorized_repository(owner, repo, repository_id)
            if not isinstance(number, int) or isinstance(number, bool) or number not in self._authorized_pull_requests.get(key, frozenset()):
                raise GitHubAPIError("permission", "The pull request is not authorized or was not retrieved for this repository")
            return self.client.get_file_content(self._require_installation(), owner, repo, path, ref)

    @staticmethod
    def _repository_key(owner: str, repo: str) -> str:
        if not isinstance(owner, str) or not isinstance(repo, str) or not owner.strip() or not repo.strip():
            raise GitHubAPIError("permission", "A valid authorized repository is required")
        return f"{owner.strip()}/{repo.strip()}".casefold()

    def _require_authorized_repository(self, owner: str, repo: str, repository_id: int | None = None) -> str:
        key = self._repository_key(owner, repo)
        authorized_id = self._authorized_repositories.get(key)
        if authorized_id is None:
            raise GitHubAPIError("permission", "The repository is not authorized for this installation")
        if repository_id is not None and (not isinstance(repository_id, int) or isinstance(repository_id, bool) or repository_id != authorized_id):
            raise GitHubAPIError("permission", "The repository identity does not match the authorized installation")
        return key

    def _require_installation(self) -> int:
        if not self.installation_id:
            raise RuntimeError("GitHub installation is not connected")
        return self.installation_id
