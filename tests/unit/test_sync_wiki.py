"""Tests for refreshing the quire wiki after `gitweave sync`."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner, Result

from gitweave.cli import cli

pytest.importorskip("quire")


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Workspace with repos/lib cloned from a bare origin, on main."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "-q", str(origin), str(seed))
    _git(seed, "checkout", "-q", "-b", "main")
    (seed / "lib.py").write_text("x = 1\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "init")
    _git(seed, "push", "-q", "origin", "main")

    root = tmp_path / "ws"
    (root / ".workspace").mkdir(parents=True)
    (root / ".workspace" / "registry.yaml").write_text(
        f'version: "1.0"\nrepos:\n  lib:\n    url: "{origin}"\n'
    )
    (root / "repos").mkdir()
    _git(root / "repos", "clone", "-q", str(origin), "lib")
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def with_wiki(workspace: Path) -> Path:
    wiki = workspace / ".workspace" / "wiki"
    (wiki / "concepts").mkdir(parents=True)
    return wiki


@pytest.fixture
def ollama_up(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    from types import SimpleNamespace

    client = MagicMock()
    client.return_value.list.return_value = SimpleNamespace(
        models=[SimpleNamespace(model="qwen3:8b")]
    )
    monkeypatch.setattr("ollama.Client", client)
    return client


@pytest.fixture
def build_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake_build(folder: Path, out: Path, client: object, **kwargs: Any) -> None:
        calls.append({"folder": folder, "out": out, **kwargs})

    monkeypatch.setattr("quire.pipeline.build", fake_build)
    return calls


def _sync(*args: str) -> Result:
    return CliRunner().invoke(cli, ["sync", "--yes", *args])


def test_sync_without_wiki_dir_never_builds(
    workspace: Path, ollama_up: MagicMock, build_calls: list[dict[str, Any]]
) -> None:
    result = _sync()
    assert result.exit_code == 0, result.output
    assert build_calls == []
    assert "wiki" not in result.output.lower()


def test_sync_with_wiki_refreshes_incrementally(
    workspace: Path, with_wiki: Path, ollama_up: MagicMock, build_calls: list[dict[str, Any]]
) -> None:
    result = _sync()
    assert result.exit_code == 0, result.output
    assert len(build_calls) == 1
    assert build_calls[0]["folder"] == workspace / "repos"
    assert build_calls[0]["out"] == with_wiki
    assert build_calls[0]["full"] is False
    assert "Wiki updated" in result.output


def test_sync_no_wiki_flag_skips(
    workspace: Path, with_wiki: Path, ollama_up: MagicMock, build_calls: list[dict[str, Any]]
) -> None:
    assert _sync("--no-wiki").exit_code == 0
    assert build_calls == []


def test_sync_without_quire_skips_silently(
    workspace: Path, with_wiki: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "quire", None)
    result = _sync()
    assert result.exit_code == 0, result.output
    assert "wiki" not in result.output.lower()


def test_sync_wiki_failure_warns_and_exits_zero(
    workspace: Path, with_wiki: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken_build(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("model returned garbage")

    monkeypatch.setattr("quire.pipeline.build", broken_build)
    result = _sync()
    assert result.exit_code == 0, result.output
    output = " ".join(result.output.split())
    assert "wiki not updated: The wiki build failed: model returned garbage" in output


def test_sync_ollama_down_warns_and_exits_zero(
    workspace: Path,
    with_wiki: Path,
    monkeypatch: pytest.MonkeyPatch,
    build_calls: list[dict[str, Any]],
) -> None:
    client = MagicMock()
    client.return_value.list.side_effect = ConnectionError("refused")
    monkeypatch.setattr("ollama.Client", client)
    result = _sync()
    assert result.exit_code == 0, result.output
    out = " ".join(result.output.split())
    assert "wiki not updated: Cannot reach Ollama at http://localhost:11434." in out
    assert build_calls == []


def test_sync_shows_progress_when_the_model_rebuilds(
    workspace: Path, with_wiki: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def rebuilding(folder: Path, out: Path, client: object, report: Any, **kw: Any) -> None:
        report("found 1 repositories")
        report("lib: changed since the last build")
        report("lib: 2 pages")
        report("  [1/2] alpha")
        report("wiki written to /x")

    monkeypatch.setattr("quire.pipeline.build", rebuilding)
    out = _sync().output
    assert "Updating the wiki" in out
    assert "lib: changed since the last build" in out
    assert "[1/2] alpha" in out
    assert "found 1 repositories" not in out
    assert "wiki written to" not in out


def test_sync_stays_quiet_when_nothing_changed(
    workspace: Path, with_wiki: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unchanged(folder: Path, out: Path, client: object, report: Any, **kw: Any) -> None:
        report("found 1 repositories")
        report("1 committer names, all known from the last build")
        report("lib: unchanged since the last build, 3 pages kept")
        report("wiki written to /x")

    monkeypatch.setattr("quire.pipeline.build", unchanged)
    out = _sync().output
    assert "Updating the wiki" not in out
    assert "unchanged" not in out
    assert "Wiki updated" in out


def test_sync_warns_when_wiki_belongs_to_another_folder(
    workspace: Path, with_wiki: Path, ollama_up: MagicMock, build_calls: list[dict[str, Any]]
) -> None:
    (with_wiki / "quire.json").write_text('{"source": "/old/place/repos"}')
    out = " ".join(_sync().output.split())
    assert "wiki not updated:" in out
    assert "/old/place/repos" in out
    assert "Wiki updated" not in out
    assert build_calls == []


def test_sync_warns_when_quire_finds_no_repositories(
    workspace: Path, with_wiki: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def empty(folder: Path, out: Path, client: object, report: Any, **kw: Any) -> None:
        report(f"no git repositories in {folder}")

    monkeypatch.setattr("quire.pipeline.build", empty)
    out = " ".join(_sync().output.split())
    assert "wiki not updated: quire found no git repositories" in out
    assert "Wiki updated" not in out


def test_sync_refreshes_with_the_model_the_wiki_was_built_with(
    workspace: Path,
    with_wiki: Path,
    monkeypatch: pytest.MonkeyPatch,
    build_calls: list[dict[str, Any]],
) -> None:
    from types import SimpleNamespace

    from gitweave.core.config import QuireSettings
    from gitweave.integrations.quire import save_build_settings

    save_build_settings(with_wiki, QuireSettings(model="llama3.1"))
    probe = MagicMock()
    probe.return_value.list.return_value = SimpleNamespace(
        models=[SimpleNamespace(model="llama3.1:latest")]  # qwen3:8b, the default, is not pulled
    )
    monkeypatch.setattr("ollama.Client", probe)
    made: list[dict[str, object]] = []
    monkeypatch.setattr(
        "quire.model.make_client", lambda provider, **kw: made.append(kw) or MagicMock()
    )
    result = _sync()
    assert result.exit_code == 0, result.output
    assert "qwen3" not in result.output
    assert made[0]["model"] == "llama3.1"
    assert len(build_calls) == 1
    assert "Wiki updated" in result.output


def test_sync_follows_a_registry_edited_after_the_build(
    workspace: Path,
    with_wiki: Path,
    monkeypatch: pytest.MonkeyPatch,
    build_calls: list[dict[str, Any]],
) -> None:
    # built with anthropic while the registry said ollama/llama3.1; the registry
    # now says ollama/qwen3:8b, so the edit wins and sync refreshes locally
    from types import SimpleNamespace

    from gitweave.core.config import QuireSettings
    from gitweave.integrations.quire import save_build_settings

    save_build_settings(
        with_wiki, QuireSettings(provider="anthropic"), registry=QuireSettings(model="llama3.1")
    )
    registry = workspace / ".workspace" / "registry.yaml"
    registry.write_text(registry.read_text() + "quire:\n  model: qwen3:8b\n")
    probe = MagicMock()
    probe.return_value.list.return_value = SimpleNamespace(
        models=[SimpleNamespace(model="qwen3:8b")]
    )
    monkeypatch.setattr("ollama.Client", probe)
    made: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(
        "quire.model.make_client",
        lambda provider, **kw: made.append((provider, kw)) or MagicMock(),
    )
    result = _sync()
    assert result.exit_code == 0, result.output
    assert "built with anthropic" not in result.output
    assert made[0][0] == "ollama"
    assert made[0][1]["model"] == "qwen3:8b"
    assert len(build_calls) == 1


@pytest.mark.parametrize("where", ["build", "registry"])
def test_sync_never_sends_code_to_a_hosted_provider(
    workspace: Path,
    with_wiki: Path,
    monkeypatch: pytest.MonkeyPatch,
    build_calls: list[dict[str, Any]],
    where: str,
) -> None:
    from gitweave.core.config import QuireSettings
    from gitweave.integrations.quire import save_build_settings

    if where == "build":
        save_build_settings(with_wiki, QuireSettings(provider="anthropic"))
    else:
        registry = workspace / ".workspace" / "registry.yaml"
        registry.write_text(registry.read_text() + "quire:\n  provider: anthropic\n")
    make_client = MagicMock()
    monkeypatch.setattr("quire.model.make_client", make_client)
    result = _sync()
    assert result.exit_code == 0, result.output
    out = " ".join(result.output.split())
    assert "The wiki may be out of date: it was built with anthropic" in out
    assert "gitweave wiki build" in out
    assert "sends your code" not in out
    assert build_calls == []
    make_client.assert_not_called()
