"""Tests for the "Same idea elsewhere" section in PR bodies."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from gitweave.integrations.wiki import Wiki, load_wiki, same_idea_section
from gitweave.providers.github.plugins.pr_create import wiki_notes

pytest.importorskip("quire")


def _wiki(path: Path) -> Wiki:
    wiki = load_wiki(path)
    assert wiki is not None
    return wiki


def test_section_lists_cross_repo_pages(fixture_wiki: Path) -> None:
    wiki = _wiki(fixture_wiki)
    section = same_idea_section(wiki.pages_for_files("api", ["src/upload.py"]), wiki)
    assert section == (
        "### Same idea elsewhere\n- Upload handling also exists in web: Image upload form"
    )


def test_section_empty_without_similar(fixture_wiki: Path) -> None:
    wiki = _wiki(fixture_wiki)
    assert same_idea_section(wiki.pages_for_files("api", ["src/sessions.py"]), wiki) == ""
    assert same_idea_section([], wiki) == ""


def _ctx(root: Path, changed: dict[str, list[str]]) -> MagicMock:
    ctx = MagicMock()
    ctx.config_manager.workspace_root = root
    ctx.git_ops.repos_dir = root / "repos"  # no clones: no git log, so no knowledge risk
    ctx.git_ops.resolve_base_ref.return_value = "origin/main"
    ctx.git_ops.changed_files_not_in_base.side_effect = lambda repo, ref: changed[repo]
    return ctx


def test_wiki_notes_per_repo(fixture_wiki: Path, tmp_path: Path) -> None:
    root = tmp_path / "ws"
    (root / ".workspace").mkdir(parents=True)
    fixture_wiki.rename(root / ".workspace" / "wiki")
    ctx = _ctx(root, {"api": ["src/upload.py"], "web": ["README.md"]})
    notes = wiki_notes(ctx, ["api", "web"], "main")
    assert notes == {
        "api": "### Same idea elsewhere\n- Upload handling also exists in web: Image upload form"
    }


def test_wiki_notes_without_wiki_is_none(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, {"api": ["src/upload.py"]})
    assert wiki_notes(ctx, ["api"], "main") is None


def test_wiki_notes_survive_git_errors(fixture_wiki: Path, tmp_path: Path) -> None:
    root = tmp_path / "ws"
    (root / ".workspace").mkdir(parents=True)
    fixture_wiki.rename(root / ".workspace" / "wiki")
    ctx = _ctx(root, {})
    ctx.git_ops.resolve_base_ref.side_effect = RuntimeError("no remote")
    assert wiki_notes(ctx, ["api"], "main") == {}
