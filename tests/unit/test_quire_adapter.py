"""Tests for gitweave.integrations.quire, the only module that imports quire."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from gitweave.core.config import QuireSettings
from gitweave.core.exceptions import (
    DiffTooLargeError,
    QuireError,
    QuireModelUnavailableError,
    QuireNotInstalledError,
    QuireProviderUnavailableError,
)
from gitweave.integrations import quire as adapter

if TYPE_CHECKING:
    from pathlib import Path

pytest.importorskip("quire")


def test_quire_available_true_when_installed() -> None:
    assert adapter.quire_available() is True
    adapter.require_quire()  # does not raise


def test_quire_available_false_when_import_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "quire", None)
    assert adapter.quire_available() is False
    with pytest.raises(QuireNotInstalledError) as raised:
        adapter.require_quire()
    # gitweave is not on PyPI: the install line must point at GitHub
    assert raised.value.suggestion == (
        "pip install 'gitweave[quire] @ git+https://github.com/AymenKhouja/gitweave.git'"
    )


def test_wiki_dir(tmp_path: Path) -> None:
    assert adapter.wiki_dir(tmp_path) == tmp_path / ".workspace" / "wiki"


def test_credit_names_quire() -> None:
    assert adapter.QUIRE_CREDIT == "Powered by quire (github.com/Heni-Loukil/quire)."


def test_make_client_ollama_uses_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, object]]] = []

    def fake_make_client(provider: str, **kwargs: object) -> object:
        calls.append((provider, kwargs))
        return object()

    monkeypatch.setattr("quire.model.make_client", fake_make_client)
    adapter.make_client(QuireSettings(host="http://gpu:11434", num_ctx=16384))
    assert calls == [
        ("ollama", {"host": "http://gpu:11434", "model": "qwen3:8b", "num_ctx": 16384})
    ]


def test_make_client_hosted_passes_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(adapter, "_module_installed", lambda name: True)
    calls: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(
        "quire.model.make_client", lambda p, **kw: calls.append((p, kw)) or object()
    )
    adapter.make_client(QuireSettings(provider="anthropic", model="claude-opus-5-5"))
    assert calls == [("anthropic", {"model": "claude-opus-5-5"})]


def test_check_model_reachable_raises_with_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = MagicMock()
    client.return_value.list.side_effect = ConnectionError("refused")
    monkeypatch.setattr("ollama.Client", client)
    with pytest.raises(QuireModelUnavailableError, match="localhost:11434") as info:
        adapter.check_model_reachable(QuireSettings())
    assert "ollama serve" in str(info.value)


def test_check_model_reachable_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _listing("qwen3:8b")
    monkeypatch.setattr("ollama.Client", client)
    adapter.check_model_reachable(QuireSettings(host="http://gpu:11434"))


def test_check_model_reachable_skips_hosted(monkeypatch: pytest.MonkeyPatch) -> None:
    client = MagicMock()
    monkeypatch.setattr("ollama.Client", client)
    adapter.check_model_reachable(QuireSettings(provider="anthropic"))
    client.assert_not_called()


def test_hosted_notice_only_for_non_ollama() -> None:
    assert adapter.hosted_provider_notice(QuireSettings()) is None
    notice = adapter.hosted_provider_notice(QuireSettings(provider="anthropic"))
    assert notice == "Note: provider 'anthropic' sends your code to that provider."


def test_diff_too_large_error_mentions_num_ctx() -> None:
    err = DiffTooLargeError(diff_tokens=9000, budget_tokens=6000, num_ctx=8192)
    assert "9000" in str(err) and "8192" in str(err) and "--num-ctx" in str(err)


def test_diff_too_large_error_with_no_room_left_has_no_negative_count() -> None:
    err = DiffTooLargeError(diff_tokens=9000, budget_tokens=-651, num_ctx=2048, provider="ollama")
    assert "-651" not in str(err)
    assert "the room kept for the model's reply takes the whole window" in str(err)
    assert "--num-ctx" in str(err)


def test_diff_too_large_error_for_hosted_provider_does_not_suggest_num_ctx() -> None:
    err = DiffTooLargeError(
        diff_tokens=9000, budget_tokens=6000, num_ctx=8192, provider="anthropic"
    )
    assert "9000" in str(err)
    assert "num_ctx" not in str(err) and "--num-ctx" not in str(err)
    assert "larger context" in str(err)


@pytest.mark.parametrize(
    ("provider", "missing_module", "fix"),
    [
        ("anthropic", "anthropic", "pip install anthropic"),
        ("gemini", "google.genai", "pip install google-genai"),
        ("openai", "openai", "pip install openai"),
    ],
)
def test_check_provider_names_the_missing_sdk(
    monkeypatch: pytest.MonkeyPatch, provider: str, missing_module: str, fix: str
) -> None:
    seen: list[str] = []

    def installed(name: str) -> bool:
        seen.append(name)
        return False

    monkeypatch.setattr(adapter, "_module_installed", installed)
    with pytest.raises(QuireProviderUnavailableError) as raised:
        adapter.check_provider(QuireSettings(provider=provider, model="m"))
    assert seen == [missing_module]
    assert raised.value.suggestion == fix
    assert raised.value.provider == provider


def test_module_installed_handles_a_missing_parent_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_google(name: str) -> object:
        raise ModuleNotFoundError("No module named 'google'")

    monkeypatch.setattr("importlib.util.find_spec", no_google)
    assert adapter._module_installed("google.genai") is False


def test_check_provider_openai_needs_a_model() -> None:
    with pytest.raises(QuireProviderUnavailableError, match="needs a model name") as raised:
        adapter.check_provider(QuireSettings(provider="openai"))
    assert "--model" in (raised.value.suggestion or "")


def test_check_provider_claude_code_needs_the_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)
    with pytest.raises(QuireProviderUnavailableError, match="Claude Code CLI"):
        adapter.check_provider(QuireSettings(provider="claude-code"))
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/claude")
    adapter.check_provider(QuireSettings(provider="claude-code"))  # does not raise


def test_check_provider_ollama_needs_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(adapter, "_module_installed", lambda name: False)
    adapter.check_provider(QuireSettings())  # does not raise


@pytest.mark.parametrize(
    "error", [ValueError("bad settings"), FileNotFoundError("no binary"), ImportError("x")]
)
def test_make_client_turns_quire_errors_into_quire_error(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def failing(provider: str, **kwargs: object) -> object:
        raise error

    monkeypatch.setattr("quire.model.make_client", failing)
    with pytest.raises(QuireError) as raised:
        adapter.make_client(QuireSettings())
    assert raised.value.__cause__ is error


def test_wiki_build_disk_error_is_not_blamed_on_the_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def failing(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "Permission denied", str(tmp_path / "wiki"))

    monkeypatch.setattr("quire.pipeline.build", failing)
    with pytest.raises(QuireError) as raised:
        adapter.build_wiki(tmp_path, tmp_path / "wiki", MagicMock(), full=False, report=print)
    assert raised.value.message.startswith("The wiki build failed: [Errno 13]")
    assert "model" not in raised.value.message


def test_build_settings_round_trip(tmp_path: Path) -> None:
    assert adapter.load_build_settings(tmp_path) is None
    adapter.save_build_settings(tmp_path, QuireSettings(model="llama3.1"))
    assert adapter.load_build_settings(tmp_path) == ("ollama", "llama3.1")
    adapter.save_build_settings(tmp_path, QuireSettings(provider="anthropic"))
    assert adapter.load_build_settings(tmp_path) == ("anthropic", None)


def test_build_settings_give_way_to_a_registry_edited_since(tmp_path: Path) -> None:
    then = QuireSettings(model="llama3.1")
    adapter.save_build_settings(tmp_path, QuireSettings(provider="anthropic"), registry=then)
    assert adapter.load_build_settings(tmp_path, registry=then) == ("anthropic", None)
    assert adapter.load_build_settings(tmp_path, registry=QuireSettings()) is None
    assert adapter.load_build_settings(tmp_path) == ("anthropic", None)


@pytest.mark.parametrize(
    "text", ["not json", "[]", '{"model": "x"}', '{"provider": "ollama", "model": 3}']
)
def test_build_settings_unreadable_means_unknown(tmp_path: Path, text: str) -> None:
    (tmp_path / adapter.BUILD_SETTINGS_FILE).write_text(text)
    assert adapter.load_build_settings(tmp_path) is None


def _listing(*names: str) -> MagicMock:
    from types import SimpleNamespace

    client = MagicMock()
    client.return_value.list.return_value = SimpleNamespace(
        models=[SimpleNamespace(model=name) for name in names]
    )
    return client


def test_check_model_reachable_model_not_pulled(monkeypatch: pytest.MonkeyPatch) -> None:
    from gitweave.core.exceptions import QuireModelNotPulledError

    monkeypatch.setattr("ollama.Client", _listing("llama3:8b"))
    with pytest.raises(QuireModelNotPulledError) as info:
        adapter.check_model_reachable(QuireSettings())
    assert "ollama pull qwen3:8b" in str(info.value)
    assert isinstance(info.value, QuireModelUnavailableError)


def test_check_model_reachable_untagged_model_means_latest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("ollama.Client", _listing("qwen3:latest"))
    adapter.check_model_reachable(QuireSettings(model="qwen3"))


def test_check_model_reachable_probe_has_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _listing("qwen3:8b")
    monkeypatch.setattr("ollama.Client", client)
    adapter.check_model_reachable(QuireSettings(host="http://gpu:11434"))
    client.assert_called_once_with(host="http://gpu:11434", timeout=adapter.PROBE_TIMEOUT_SECONDS)
    assert adapter.PROBE_TIMEOUT_SECONDS <= 10
