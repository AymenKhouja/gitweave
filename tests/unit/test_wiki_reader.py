"""Tests for the model-free quire wiki reader."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest
from gitweave.integrations.wiki import Wiki, WikiPage, load_wiki

if TYPE_CHECKING:
    from pathlib import Path

pytest.importorskip("quire")


def _load(path: Path) -> Wiki:
    wiki = load_wiki(path)
    assert wiki is not None
    return wiki


def test_load_wiki_missing_dir_returns_none(tmp_path: Path) -> None:
    assert load_wiki(tmp_path / "nope") is None


def test_load_wiki_without_concepts_returns_none(tmp_path: Path) -> None:
    (tmp_path / "wiki").mkdir()
    assert load_wiki(tmp_path / "wiki") is None


def test_load_wiki_none_without_quire(monkeypatch: pytest.MonkeyPatch, fixture_wiki: Path) -> None:
    monkeypatch.setitem(sys.modules, "quire", None)
    assert load_wiki(fixture_wiki) is None


def test_load_wiki_reads_pages_and_skips_broken(fixture_wiki: Path) -> None:
    wiki = _load(fixture_wiki)
    assert set(wiki.pages) == {"upload-handling", "session-store", "image-upload"}


def test_page_fields(fixture_wiki: Path) -> None:
    page = _load(fixture_wiki).pages["upload-handling"]
    assert page == WikiPage(
        slug="upload-handling",
        repo="api",
        title="Upload handling",
        summary=(
            "Receives uploaded images, checks their size and type, and stores them for a session."
        ),
        aliases=("image upload", "file intake"),
        sources=("src/upload.py", "src/my file é.py"),
        authors=("Ada Lovelace", "Bob Ng"),
        body="# Upload handling\n\nThe upload endpoint validates files and stores them.",
    )


def test_pages_for_files_matches_sources_exactly(fixture_wiki: Path) -> None:
    wiki = _load(fixture_wiki)
    assert [p.slug for p in wiki.pages_for_files("api", ["src/my file é.py"])] == [
        "upload-handling"
    ]
    assert wiki.pages_for_files("web", ["src/upload.py"]) == []
    assert wiki.pages_for_files("api", ["src/deleted.py"]) == []


def test_pages_for_files_each_page_once_sorted(fixture_wiki: Path) -> None:
    wiki = _load(fixture_wiki)
    files = ["src/upload.py", "src/my file é.py", "src/sessions.py"]
    assert [p.slug for p in wiki.pages_for_files("api", files)] == [
        "session-store",
        "upload-handling",
    ]


def test_similar_to_crosses_repos(fixture_wiki: Path) -> None:
    wiki = _load(fixture_wiki)
    assert [p.slug for p in wiki.similar_to("upload-handling")] == ["image-upload"]
    assert [p.slug for p in wiki.similar_to("image-upload")] == ["upload-handling"]
    assert wiki.similar_to("session-store") == []


def test_missing_graph_json_means_no_similar(fixture_wiki: Path) -> None:
    (fixture_wiki / "graph.json").unlink()
    assert _load(fixture_wiki).similar_to("upload-handling") == []


def test_corrupt_graph_json_means_no_similar(fixture_wiki: Path) -> None:
    (fixture_wiki / "graph.json").write_text("{not json")
    assert _load(fixture_wiki).similar_to("upload-handling") == []


def test_malformed_graph_edges_means_no_similar(fixture_wiki: Path) -> None:
    (fixture_wiki / "graph.json").write_text('{"edges": null}')
    assert _load(fixture_wiki).similar_to("upload-handling") == []


def test_graph_edges_not_objects_means_no_similar(fixture_wiki: Path) -> None:
    (fixture_wiki / "graph.json").write_text('{"edges": [1, "x", null]}')
    assert _load(fixture_wiki).similar_to("upload-handling") == []
