"""End to end: `gitweave wiki build` runs quire's real pipeline, and `sync` reuses it.

Only the model is faked (quire's own FakeClient); git, quire's pipeline and the
wiki on disk are real.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner

pytest.importorskip("quire")

from gitweave.cli import cli
from gitweave.integrations.wiki import load_wiki
from quire.model import FakeClient

pytestmark = pytest.mark.integration


def _git(cwd: Path, *args: str, name: str = "Ada Lovelace", email: str = "ada@example.com") -> None:
    subprocess.run(
        ["git", "-c", f"user.name={name}", "-c", f"user.email={email}", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "-q", str(origin), str(seed))
    _git(seed, "checkout", "-q", "-b", "main")
    (seed / "alpha.py").write_text('"""Alpha module."""\n')
    _git(seed, "add", "-A")
    _git(seed, "commit", "-qm", "feat: add alpha")
    (seed / "beta.py").write_text('"""Beta module."""\n')
    _git(seed, "add", "-A")
    _git(seed, "commit", "-qm", "chore: bump deps", name="dependabot[bot]", email="bot@x")
    _git(seed, "push", "-q", "origin", "main")

    root = tmp_path / "ws"
    (root / ".workspace").mkdir(parents=True)
    (root / ".workspace" / "registry.yaml").write_text(
        f'version: "1.0"\nrepos:\n  tiny:\n    url: "{origin}"\n'
    )
    (root / "repos").mkdir()
    _git(root / "repos", "clone", "-q", str(origin), "tiny")
    monkeypatch.chdir(root)
    from types import SimpleNamespace

    ollama_client = MagicMock()
    ollama_client.return_value.list.return_value = SimpleNamespace(
        models=[SimpleNamespace(model="qwen3:8b")]
    )
    monkeypatch.setattr("ollama.Client", ollama_client)
    return root


def _use_model(monkeypatch: pytest.MonkeyPatch, responses: list[str]) -> FakeClient:
    client = FakeClient(responses)
    monkeypatch.setattr("quire.model.make_client", lambda provider, **kw: client)
    return client


def test_build_then_sync_without_new_commits_calls_no_model(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build_model = _use_model(
        monkeypatch,
        [
            '{"groups": [{"canonical": "Ada Lovelace", "variants": []}]}',
            '{"pages": [{"title": "Alpha", "slug": "alpha",'
            ' "summary": "The alpha module.", "sources": ["alpha.py"]}]}',
            '{"pages": []}',
            "Alpha does things.",
        ],
    )
    result = CliRunner().invoke(cli, ["wiki", "build"])
    assert result.exit_code == 0, result.output
    assert build_model.prompts

    wiki_path = workspace / ".workspace" / "wiki"
    wiki = load_wiki(wiki_path)
    assert wiki is not None
    assert wiki.pages["alpha"].sources == ("alpha.py",)
    assert wiki.pages["alpha"].authors == ("Ada Lovelace",)
    assert (wiki_path / ".gitignore").read_text() == "*\n"

    sync_model = _use_model(monkeypatch, [])
    result = CliRunner().invoke(cli, ["sync", "--yes"])
    assert result.exit_code == 0, result.output
    assert "wiki not updated" not in result.output
    assert "Wiki updated" in result.output
    assert sync_model.prompts == []


def test_sync_without_new_commits_skips_a_repo_the_model_found_no_pages_in(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build_model = _use_model(
        monkeypatch,
        ['{"groups": [{"canonical": "Ada Lovelace", "variants": []}]}', '{"pages": []}'],
    )
    result = CliRunner().invoke(cli, ["wiki", "build"])
    assert result.exit_code == 0, result.output
    assert build_model.prompts

    sync_model = _use_model(monkeypatch, [])
    result = CliRunner().invoke(cli, ["sync", "--yes"])
    assert result.exit_code == 0, result.output
    assert "wiki not updated" not in result.output
    assert sync_model.prompts == []


def test_sync_still_rebuilds_a_repo_whose_pages_are_broken(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_model(
        monkeypatch,
        [
            '{"groups": [{"canonical": "Ada Lovelace", "variants": []}]}',
            '{"pages": [{"title": "Alpha", "slug": "alpha",'
            ' "summary": "The alpha module.", "sources": ["alpha.py"]}]}',
            '{"pages": []}',
            "Alpha does things.",
        ],
    )
    assert CliRunner().invoke(cli, ["wiki", "build"]).exit_code == 0
    page = workspace / ".workspace" / "wiki" / "concepts" / "tiny" / "alpha.md"
    page.write_text(page.read_text().replace("title: Alpha", "title:"))

    sync_model = _use_model(monkeypatch, [])
    CliRunner().invoke(cli, ["sync", "--yes"])
    assert sync_model.prompts
