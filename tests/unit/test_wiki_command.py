"""Tests for `gitweave wiki build | view | ask`."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner, Result
from gitweave.cli import cli
from gitweave.integrations.quire import QUIRE_CREDIT

if TYPE_CHECKING:
    from pathlib import Path

pytest.importorskip("quire")


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "ws"
    (root / ".workspace").mkdir(parents=True)
    (root / ".workspace" / "registry.yaml").write_text(
        'version: "1.0"\nrepos:\n  api:\n    url: "git@github.com:example/api.git"\n'
    )
    (root / "repos" / "api").mkdir(parents=True)
    monkeypatch.chdir(root)
    return root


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
def ollama_down(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    client = MagicMock()
    client.return_value.list.side_effect = ConnectionError("refused")
    monkeypatch.setattr("ollama.Client", client)
    return client


@pytest.fixture
def build_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake_build(folder: Path, out: Path, client: object, **kwargs: Any) -> None:
        calls.append({"folder": folder, "out": out, "client": client, **kwargs})
        (out / "concepts").mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr("quire.pipeline.build", fake_build)
    return calls


def _run(*args: str) -> Result:
    return CliRunner().invoke(cli, ["wiki", *args])


def test_wiki_build_calls_quire_with_repos_and_wiki_dir(
    workspace: Path, ollama_up: MagicMock, build_calls: list[dict[str, Any]]
) -> None:
    result = _run("build")
    assert result.exit_code == 0, result.output
    assert len(build_calls) == 1
    assert build_calls[0]["folder"] == workspace / "repos"
    assert build_calls[0]["out"] == workspace / ".workspace" / "wiki"
    assert build_calls[0]["full"] is False


def test_wiki_build_full_flag(
    workspace: Path, ollama_up: MagicMock, build_calls: list[dict[str, Any]]
) -> None:
    assert _run("build", "--full").exit_code == 0
    assert build_calls[0]["full"] is True


def test_wiki_build_writes_self_ignoring_gitignore(
    workspace: Path, ollama_up: MagicMock, build_calls: list[dict[str, Any]]
) -> None:
    assert _run("build").exit_code == 0
    assert (workspace / ".workspace" / "wiki" / ".gitignore").read_text() == "*\n"


def test_wiki_build_uses_registry_and_option_settings(
    workspace: Path, ollama_up: MagicMock, build_calls: list[dict[str, Any]]
) -> None:
    registry = workspace / ".workspace" / "registry.yaml"
    registry.write_text(registry.read_text() + "quire:\n  host: http://gpu:11434\n")
    assert _run("build", "--num-ctx", "16384").exit_code == 0
    ollama_up.assert_called_with(host="http://gpu:11434")
    assert build_calls[0]["client"].context_tokens <= 16384


def test_wiki_build_fails_when_ollama_down(
    workspace: Path, ollama_down: MagicMock, build_calls: list[dict[str, Any]]
) -> None:
    result = _run("build")
    assert result.exit_code != 0
    assert "ollama serve" in result.output
    assert build_calls == []


def test_wiki_ask_fails_when_ollama_down(workspace: Path, ollama_down: MagicMock) -> None:
    (workspace / ".workspace" / "wiki" / "concepts").mkdir(parents=True)
    result = _run("ask", "where are uploads checked?")
    assert result.exit_code != 0
    assert "ollama serve" in result.output


def test_wiki_ask_prints_answer_and_unverified_warning(
    workspace: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from quire.ask import Answer

    (workspace / ".workspace" / "wiki" / "concepts").mkdir(parents=True)
    answer = Answer(
        text="Uploads are checked in validate().",
        pages_used=["upload-handling"],
        code_used=["src/upload.py:10-20"],
        unverified=["src/other.py:5"],
        trace=["read upload-handling"],
    )
    monkeypatch.setattr("quire.ask.ask", lambda wiki, question, client: answer)
    result = _run("ask", "where are uploads checked?", "--trace")
    assert result.exit_code == 0, result.output
    assert "Uploads are checked in validate()." in result.output
    assert "src/upload.py:10-20" in result.output
    assert "src/other.py:5" in result.output
    assert "read upload-handling" in result.output


def test_wiki_ask_without_wiki_says_build_first(workspace: Path, ollama_up: MagicMock) -> None:
    result = _run("ask", "anything")
    assert result.exit_code != 0
    assert "gitweave wiki build" in result.output


def test_wiki_view_no_open(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wiki = workspace / ".workspace" / "wiki"
    (wiki / "concepts").mkdir(parents=True)
    monkeypatch.setattr("quire.viewer.write_viewer", lambda w: w / "graph.html")
    launch = MagicMock()
    monkeypatch.setattr("click.launch", launch)
    result = _run("view", "--no-open")
    assert result.exit_code == 0, result.output
    assert "graph.html" in result.output
    launch.assert_not_called()


def test_wiki_view_opens_by_default(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wiki = workspace / ".workspace" / "wiki"
    (wiki / "concepts").mkdir(parents=True)
    monkeypatch.setattr("quire.viewer.write_viewer", lambda w: w / "graph.html")
    launch = MagicMock()
    monkeypatch.setattr("click.launch", launch)
    assert _run("view").exit_code == 0
    launch.assert_called_once_with(str(wiki / "graph.html"))


@pytest.mark.parametrize("args", [["build"], ["view"], ["ask", "q"]])
def test_wiki_commands_without_quire_say_install(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    monkeypatch.setitem(sys.modules, "quire", None)
    result = _run(*args)
    assert result.exit_code != 0
    assert "gitweave[quire]" in result.output


def test_hosted_provider_notice_printed(
    workspace: Path, build_calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("gitweave.integrations.quire._module_installed", lambda name: True)
    monkeypatch.setattr("quire.model.make_client", lambda provider, **kw: MagicMock())
    result = _run("build", "--provider", "anthropic")
    assert result.exit_code == 0, result.output
    # on stderr: stdout may be a description redirected to a file
    assert "Note: provider 'anthropic' sends your code to that provider." in result.stderr


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--provider", "anthropic"], "pip install anthropic"),
        (["--provider", "gemini"], "pip install google-genai"),
        (["--provider", "openai", "--model", "gpt-x"], "pip install openai"),
        (["--provider", "openai"], "Pass --model"),
        (["--provider", "claude-code"], "Install Claude Code"),
    ],
)
def test_hosted_provider_that_cannot_run_names_the_fix(
    workspace: Path,
    build_calls: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
    expected: str,
) -> None:
    monkeypatch.setattr("gitweave.integrations.quire._module_installed", lambda name: False)
    monkeypatch.setattr("shutil.which", lambda name: None)
    result = _run("build", *args)
    assert result.exit_code == 1
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert expected in " ".join(result.output.split())
    # checked before the "sends your code" note: nothing was about to be sent
    assert "sends your code" not in result.output
    assert build_calls == []


def test_wiki_build_says_where_the_wiki_is_once(
    workspace: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_build(folder: Path, out: Path, client: object, **kwargs: Any) -> None:
        (out / "concepts").mkdir(parents=True, exist_ok=True)
        kwargs["report"](f"wiki written to {out}")

    monkeypatch.setattr("quire.pipeline.build", fake_build)
    result = _run("build")
    assert result.exit_code == 0, result.output
    assert result.output.lower().count("wiki written to") == 1


def test_model_help_says_openai_needs_a_model() -> None:
    result = CliRunner().invoke(cli, ["wiki", "build", "--help"])
    assert "openai has none, so it needs --model" in " ".join(result.output.split())


def test_wiki_build_records_provider_and_model_for_sync(
    workspace: Path, build_calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from gitweave.integrations.quire import load_build_settings

    client = MagicMock()
    client.return_value.list.return_value = SimpleNamespace(
        models=[SimpleNamespace(model="llama3.1:latest")]
    )
    monkeypatch.setattr("ollama.Client", client)
    result = _run("build", "--model", "llama3.1")
    assert result.exit_code == 0, result.output
    assert load_build_settings(workspace / ".workspace" / "wiki") == ("ollama", "llama3.1")


def _only_pulled(monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    from types import SimpleNamespace

    client = MagicMock()
    client.return_value.list.return_value = SimpleNamespace(
        models=[SimpleNamespace(model=name if ":" in name else f"{name}:latest") for name in names]
    )
    monkeypatch.setattr("ollama.Client", client)


def test_wiki_build_without_flags_reuses_the_recorded_model(
    workspace: Path, build_calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    # sync's "run `gitweave wiki build`" note must rebuild with the same model
    from gitweave.core.config import QuireSettings
    from gitweave.integrations.quire import load_build_settings, save_build_settings

    wiki = workspace / ".workspace" / "wiki"
    wiki.mkdir(parents=True, exist_ok=True)
    save_build_settings(wiki, QuireSettings(model="llama3.1"))
    _only_pulled(monkeypatch, "llama3.1")  # the registry default, qwen3:8b, is not pulled

    result = _run("build")

    assert result.exit_code == 0, result.output
    assert load_build_settings(wiki) == ("ollama", "llama3.1")


def test_wiki_build_with_provider_uses_the_registry_not_the_record(
    workspace: Path, build_calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from gitweave.core.config import QuireSettings
    from gitweave.integrations.quire import load_build_settings, save_build_settings

    wiki = workspace / ".workspace" / "wiki"
    wiki.mkdir(parents=True, exist_ok=True)
    save_build_settings(wiki, QuireSettings(provider="claude-code"))
    _only_pulled(monkeypatch, "qwen3:8b")

    result = _run("build", "--provider", "ollama")

    assert result.exit_code == 0, result.output
    assert load_build_settings(wiki) == ("ollama", None)


def test_wiki_build_follows_a_registry_edited_after_the_build(
    workspace: Path, build_calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    # built once with --provider claude-code while the registry said ollama/llama3.1;
    # then the registry is edited to ollama/qwen3:8b: the edit is newer, so it wins
    from gitweave.core.config import QuireSettings
    from gitweave.integrations.quire import load_build_settings, save_build_settings

    wiki = workspace / ".workspace" / "wiki"
    wiki.mkdir(parents=True, exist_ok=True)
    save_build_settings(
        wiki, QuireSettings(provider="claude-code"), registry=QuireSettings(model="llama3.1")
    )
    _only_pulled(monkeypatch, "qwen3:8b")  # the registry's model now

    result = _run("build")

    assert result.exit_code == 0, result.output
    assert load_build_settings(wiki) == ("ollama", None)
    assert "built with claude-code, this build uses ollama" in " ".join(result.output.split())


def test_wiki_build_keeps_a_one_off_provider_while_the_registry_is_unchanged(
    workspace: Path, build_calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from gitweave.core.config import QuireSettings
    from gitweave.integrations.quire import load_build_settings, save_build_settings

    wiki = workspace / ".workspace" / "wiki"
    wiki.mkdir(parents=True, exist_ok=True)
    save_build_settings(wiki, QuireSettings(model="llama3.1"), registry=QuireSettings())
    _only_pulled(monkeypatch, "llama3.1")

    result = _run("build")

    assert result.exit_code == 0, result.output
    assert load_build_settings(wiki) == ("ollama", "llama3.1")
    assert "this build uses" not in result.output


def test_wiki_build_full_does_not_warn_about_a_model_change(
    workspace: Path, build_calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from gitweave.core.config import QuireSettings
    from gitweave.integrations.quire import save_build_settings

    wiki = workspace / ".workspace" / "wiki"
    wiki.mkdir(parents=True, exist_ok=True)
    save_build_settings(wiki, QuireSettings(provider="claude-code"))
    _only_pulled(monkeypatch, "qwen3:8b")

    result = _run("build", "--provider", "ollama", "--full")

    assert result.exit_code == 0, result.output
    assert "this build uses" not in result.output


@pytest.mark.parametrize("sub", ["build", "view", "ask"])
def test_help_mentions_quire_credit(sub: str) -> None:
    result = CliRunner().invoke(cli, ["wiki", sub, "--help"])
    assert QUIRE_CREDIT in " ".join(result.output.split())


def test_wiki_build_refuses_wiki_of_another_folder(
    workspace: Path, ollama_up: MagicMock, build_calls: list[dict[str, Any]]
) -> None:
    wiki = workspace / ".workspace" / "wiki"
    wiki.mkdir(parents=True)
    (wiki / "quire.json").write_text('{"source": "/old/place/repos"}')
    result = _run("build")
    assert result.exit_code != 0
    assert "/old/place/repos" in " ".join(result.output.split())
    assert build_calls == []
