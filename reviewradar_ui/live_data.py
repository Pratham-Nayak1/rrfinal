"""Adapters from normalized GitHub models to the existing product UI models."""

from __future__ import annotations

from reviewradar_github.models import GitHubPullRequest, GitHubRepository

from .mock_data import PullRequest, Repository


def repositories_from_github(items: tuple[GitHubRepository, ...]) -> tuple[Repository, ...]:
    return tuple(
        Repository(
            name=item.name,
            owner=item.owner,
            visibility="Private" if item.private else "Public",
            language=item.language or "Unknown",
            default_branch=item.default_branch,
            last_activity=item.updated_at or "Unknown",
            open_prs=None,
            description=item.description or "No description provided.",
            url=item.html_url,
            source="github",
        )
        for item in items
    )


def pull_requests_from_github(items: tuple[GitHubPullRequest, ...]) -> tuple[PullRequest, ...]:
    return tuple(
        PullRequest(
            number=item.number,
            repository=f"{item.owner}/{item.repository}",
            title=item.title,
            author=item.author,
            source_branch=item.source_branch,
            target_branch=item.target_branch,
            changed_files=item.changed_files or 0,
            additions=item.additions or 0,
            deletions=item.deletions or 0,
            updated=item.updated_at or "Unknown",
            status="Not analyzed — GitHub data retrieved; review engine not yet connected.",
            head_sha=item.head_sha,
            url=item.html_url,
            source="github",
        )
        for item in items
    )
