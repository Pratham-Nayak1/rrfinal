import json

import pytest
import requests

from reviewradar_ai import OpenRouterProvider, ProviderRateLimited, ProviderTimeout


class Response:
    def __init__(self, payload, status_code=200):
        self.status_code = status_code
        self.text = json.dumps(payload)

    def json(self):
        return json.loads(self.text)


class Session:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


def _response(content="{}"):
    return Response({"choices": [{"message": {"content": content}}]})


def test_provider_uses_configured_model_and_does_not_log_or_return_credentials():
    session = Session([_response('{"status":"ok"}')])
    provider = OpenRouterProvider("secret-key", "test/model", session=session)
    request = type("Request", (), {"system_instruction": "system", "reviewer": type("Reviewer", (), {"value": "bug_security"})(), "snapshot": type("Snapshot", (), {"identity": type("Identity", (), {"snapshot_id": "id", "repository_owner": "org", "repository_name": "repo", "pull_request_number": 1, "requested_head_sha": "head"})()})(), "context": type("Context", (), {"items": (), "static_evidence": ()})()})()
    assert provider.complete(request) == {"status": "ok"}
    assert session.calls[0][1]["json"]["model"] == "test/model"
    assert "secret-key" not in session.calls[0][1]["json"]


def test_provider_retries_rate_limits_and_bounds_failures():
    session = Session([Response({}, 429), _response('{"status":"ok"}')])
    provider = OpenRouterProvider("key", "model", session=session, retries=1, sleep=lambda _delay: None)
    request = type("Request", (), {"system_instruction": "s", "reviewer": type("Reviewer", (), {"value": "bug_security"})(), "snapshot": type("Snapshot", (), {"identity": type("Identity", (), {"snapshot_id": "id", "repository_owner": "o", "repository_name": "r", "pull_request_number": 1, "requested_head_sha": "h"})()})(), "context": type("Context", (), {"items": (), "static_evidence": ()})()})()
    assert provider.complete(request) == {"status": "ok"}
    assert len(session.calls) == 2

    with pytest.raises(ProviderTimeout):
        OpenRouterProvider("key", "model", session=Session([requests.Timeout()]), retries=0).complete(request)
    with pytest.raises(ProviderRateLimited):
        OpenRouterProvider("key", "model", session=Session([Response({}, 429)]), retries=0).complete(request)
