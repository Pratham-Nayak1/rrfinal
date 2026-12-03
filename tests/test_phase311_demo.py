from reviewradar_ui.mock_data import get_pull_requests, get_repositories, get_reviews


def test_demo_product_data_is_deterministic_and_explicitly_local():
    assert get_repositories() == get_repositories()
    assert get_pull_requests() == get_pull_requests()
    reviews = get_reviews()
    assert reviews == get_reviews()
    assert all(item.source == "demo" for item in get_repositories())
    assert all(item.source == "demo" for item in get_pull_requests())
    featured = next(item for item in reviews if item.pr_number == 184)
    assert featured.source_files
    assert featured.diff
    assert {finding.category for finding in featured.findings} == {"Bug and Security", "Static Analysis", "Architecture and Maintainability"}
    assert any(item.status == "Completed" and not item.findings for item in reviews)


def test_demo_reviews_do_not_claim_real_provider_or_github_provenance():
    for review in get_reviews():
        assert all("OpenRouter" not in finding.source for finding in review.findings)
        assert all("GitHub" not in limitation for limitation in review.limitations)
