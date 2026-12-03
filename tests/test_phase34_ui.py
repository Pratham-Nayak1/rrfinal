from types import SimpleNamespace

from reviewradar_analysis.bandit import BanditFileResult, BanditFinding, BanditReview
from reviewradar_analysis.ruff import RuffFileResult, RuffFinding, RuffReview
from reviewradar_ui import live_reviews


class _Expander:
    def __init__(self, calls, label):
        self.calls = calls
        self.label = label

    def __enter__(self):
        self.calls.append(("expander", self.label))
        return self

    def __exit__(self, *_):
        return False


class _Column:
    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def metric(self, label, value):
        self.calls.append(("metric", label, value))


class _StreamlitCapture:
    def __init__(self):
        self.calls = []
        self.session_state = {}

    def button(self, *args, **kwargs):
        return False

    def expander(self, label, **kwargs):
        return _Expander(self.calls, label)

    def columns(self, count):
        return [_Column(self.calls) for _ in range(count)]

    def multiselect(self, label, options, default=None, **kwargs):
        return list(default or [])

    def __getattr__(self, name):
        def capture(*args, **kwargs):
            self.calls.append((name, *args))
        return capture


def test_live_review_rendering_uses_sanitized_values_at_actual_call_sites(monkeypatch):
    capture = _StreamlitCapture()
    monkeypatch.setattr(live_reviews, "st", capture)
    raw_secret = "API_SECRET=supersecretvalue"
    ruff_finding = RuffFinding("ruff", "F821", "undefined", "high", "src/app.py", 2, 1, 2, 4, raw_secret, raw_secret, "changed")
    bandit_finding = BanditFinding("bandit", "1.9.2", "B105", "hardcoded_password_string", raw_secret, "MEDIUM", "HIGH", "src/app.py", 2, 2, 1, 4, raw_secret, "changed")
    ruff_review = RuffReview("completed", (ruff_finding,), (RuffFileResult("src/app.py", "completed", (ruff_finding,)),))
    bandit_review = BanditReview("completed", (bandit_finding,), (BanditFileResult("src/app.py", "completed", (bandit_finding,)),), 1, 1, 1, 0, 0, (), False)
    unified_finding = SimpleNamespace(analyzer="ruff", rule_id="F821", file_path="src/app.py", start_line=2, end_line=2, message=raw_secret, severity="high", confidence=None, changed_line_status="changed", evidence=raw_secret)
    monkeypatch.setattr(live_reviews, "analyze_pull_request", lambda service, detail: ruff_review)
    monkeypatch.setattr(live_reviews, "analyze_pull_request_bandit", lambda service, detail: bandit_review)
    monkeypatch.setattr(live_reviews, "build_unified_review", lambda detail, ruff, bandit: SimpleNamespace(status="completed", findings=(unified_finding,)))
    long_patch = "@@ -1 +1 @@\n+API_SECRET=supersecretvalue\n" + ("+safe\n" * 10_000)
    detail = SimpleNamespace(
        pull_request=SimpleNamespace(owner="org", repository="repo", number=34, title="T" * 1_000, body="<script>bad</script> [link](https://evil.example)", author=None, state="open", draft=False, source_branch="source", target_branch="target", head_sha="head", html_url="https://github.com/github/repo/pull/34", additions=1, deletions=1),
        files=(SimpleNamespace(filename=None, previous_filename=object(), status=None, additions=1, deletions=1, patch=long_patch, blob_url="https://github.com/org/repo/blob/head/file.py", raw_url="https://evil.example/raw"),),
        diff=SimpleNamespace(truncated=False, retrieved=True),
    )

    live_reviews.render_live_review_page(detail, object())

    rendered = [call for call in capture.calls if call[0] in {"write", "caption", "code", "text", "header"}]
    rendered_text = "\n".join(str(item) for call in rendered for item in call[1:])
    assert raw_secret not in rendered_text
    assert "<REDACTED_SECRET>" in rendered_text
    assert any(call[0] == "text" and "<script>bad</script>" in str(call[1]) for call in capture.calls)
    assert not any(call[0] == "markdown" and "<script>bad</script>" in str(call[1]) for call in capture.calls)
    assert any(call[0] == "warning" and "truncated" in str(call[1]).lower() for call in capture.calls)
    assert not any(call[0] == "caption" and "evil.example" in str(call[1]) for call in capture.calls)

