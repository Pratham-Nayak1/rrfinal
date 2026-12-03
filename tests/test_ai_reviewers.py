import json

import pytest

from reviewradar_ai.context import build_context, build_snapshot
from reviewradar_ai.provider import FakeProvider, ProviderError, ProviderTimeout
from reviewradar_ai.reviewers import ArchitectureReviewer, BugSecurityReviewer
from tests.test_ai_context import _detail, _source


def _response(reviewer="bug_security", findings=None, status="completed"):
    return {"schema_version": "1", "reviewer": reviewer, "status": status, "findings": findings or []}


def _request_context():
    detail = _detail()
    snapshot = build_snapshot(detail, (_source(),))
    return snapshot, build_context(snapshot, detail)


def test_reviewers_have_distinct_roles_and_parse_valid_structured_output():
    snapshot, context = _request_context()
    bug_provider = FakeProvider(json.dumps(_response()))
    architecture_provider = FakeProvider(_response("architecture_maintainability"))
    bug = BugSecurityReviewer(bug_provider).review(snapshot, context)
    architecture = ArchitectureReviewer(architecture_provider).review(snapshot, context)
    assert bug.status == "completed"
    assert architecture.status == "completed"
    assert bug_provider.calls[0].reviewer.value == "bug_security"
    assert architecture_provider.calls[0].reviewer.value == "architecture_maintainability"
    assert "untrusted" in bug_provider.calls[0].system_instruction.lower()
    assert bug_provider.calls[0].system_instruction != architecture_provider.calls[0].system_instruction


@pytest.mark.parametrize("response", ["not-json", {"schema_version": "1", "reviewer": "bug_security", "status": "completed"}, {"schema_version": "1", "reviewer": "bug_security", "status": "completed", "findings": [], "extra": 1}])
def test_malformed_provider_output_is_controlled(response):
    snapshot, context = _request_context()
    result = BugSecurityReviewer(FakeProvider(response)).review(snapshot, context)
    assert result.status == "invalid_provider_output"


@pytest.mark.parametrize("error", [ProviderTimeout("timeout"), ProviderError("provider unavailable")])
def test_provider_failures_never_look_clean(error):
    snapshot, context = _request_context()
    result = BugSecurityReviewer(FakeProvider(error)).review(snapshot, context)
    assert result.status == "provider_failed"


def test_unexpected_provider_exception_is_normalized():
    snapshot, context = _request_context()
    result = BugSecurityReviewer(FakeProvider(RuntimeError("secret provider detail"))).review(snapshot, context)
    assert result.status == "provider_failed"
    assert result.error == "provider request failed"


def test_stale_context_prevents_provider_call():
    snapshot, context = _request_context()
    stale = context.__class__("stale", context.items)
    provider = FakeProvider(_response())
    result = BugSecurityReviewer(provider).review(snapshot, stale)
    assert result.status == "stale_context"
    assert provider.calls == []


def test_incomplete_snapshot_prevents_provider_call():
    detail = _detail()
    snapshot = build_snapshot(detail, ())
    context = build_context(snapshot, detail)
    provider = FakeProvider(_response())
    result = BugSecurityReviewer(provider).review(snapshot, context)
    assert result.status == "incomplete_context"
    assert provider.calls == []
