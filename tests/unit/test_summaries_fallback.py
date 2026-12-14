"""Summaries files: title and body each fall back on their own."""

from __future__ import annotations

from gitweave.providers.github.plugins.shared import get_repo_summary

SUMMARIES = {
    "default": {"title": "feat: shared title", "body": "Default body."},
    "repos": {
        "lib": {"body": "Lib body."},
        "app": {"title": "feat: app title"},
        "web": {"title": "feat: web", "body": "Web body."},
    },
}


def test_a_repo_with_only_a_body_keeps_it() -> None:
    assert get_repo_summary("lib", SUMMARIES, None, None) == ("feat: shared title", "Lib body.")


def test_a_repo_with_only_a_title_gets_the_default_body() -> None:
    assert get_repo_summary("app", SUMMARIES, None, None) == ("feat: app title", "Default body.")


def test_a_full_entry_wins() -> None:
    assert get_repo_summary("web", SUMMARIES, "cli", "cli") == ("feat: web", "Web body.")


def test_command_line_title_with_per_repo_bodies() -> None:
    summaries = {"repos": {"lib": {"body": "Lib body."}}}
    assert get_repo_summary("lib", summaries, "feat: x", None) == ("feat: x", "Lib body.")
    assert get_repo_summary("other", summaries, "feat: x", "b") == ("feat: x", "b")
