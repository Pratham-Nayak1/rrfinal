import pytest

from reviewradar_ai.contracts import Confidence, Finding, ReviewerIdentity, ReviewResponse, Severity


def _finding(**overrides):
    value = {
        "finding_id": "f-1",
        "title": "Unsafe input",
        "description": "Input reaches a sensitive operation.",
        "category": "security",
        "severity": "high",
        "confidence": "high",
        "file_path": "src/app.py",
        "start_line": 2,
        "end_line": 2,
        "rationale": "The source passes untrusted data.",
        "evidence": "sink(user_input)",
    }
    value.update(overrides)
    return value


def test_strict_finding_contract_accepts_valid_data():
    finding = Finding.from_mapping(_finding())
    assert finding.severity is Severity.HIGH
    assert finding.confidence is Confidence.HIGH


@pytest.mark.parametrize("payload", [{"extra": True}, {"severity": "extreme"}, {"file_path": "../secret.py"}, {"start_line": 3, "end_line": 2}])
def test_finding_contract_rejects_malformed_model_output(payload):
    with pytest.raises(ValueError):
        Finding.from_mapping({**_finding(), **payload})


def test_response_requires_abstention_reason_and_rejects_unexpected_fields():
    with pytest.raises(ValueError):
        ReviewResponse.from_mapping({"schema_version": "1", "reviewer": "bug_security", "status": "abstained", "findings": []})
    with pytest.raises(ValueError):
        ReviewResponse.from_mapping({"schema_version": "1", "reviewer": "bug_security", "status": "completed", "findings": [], "unexpected": 1})
    with pytest.raises(ValueError):
        ReviewResponse.from_mapping({"schema_version": "1", "reviewer": "bug_security", "status": "completed", "findings": [_finding(), _finding()]})


def test_two_reviewer_identities_are_distinct():
    assert ReviewerIdentity.BUG_SECURITY != ReviewerIdentity.ARCHITECTURE_MAINTAINABILITY
