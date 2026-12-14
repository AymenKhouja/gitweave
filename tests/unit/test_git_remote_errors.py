"""Pull and fetch failures carry git's own message, and only network failures retry."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from gitweave.core.exceptions import RemoteOperationError
from gitweave.git.operations import GitOperations

from git import GitCommandError

if TYPE_CHECKING:
    from pathlib import Path

NETWORK = (
    "fatal: unable to access 'https://example.com/x.git/': Could not resolve host: example.com"
)
NOT_FF = (
    "hint: Diverging branches can't be fast-forwarded.\n"
    "fatal: Not possible to fast-forward, aborting."
)


@pytest.fixture
def ops(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[GitOperations, MagicMock]:
    monkeypatch.setattr("gitweave.utils.retry.time.sleep", lambda _s: None)
    repo = MagicMock()
    git_ops = GitOperations(tmp_path)
    monkeypatch.setattr(git_ops, "get_repo", lambda _name: repo)
    return git_ops, repo


def _fails(command: str, stderr: str) -> GitCommandError:
    return GitCommandError(["git", command], 1, stderr=stderr)


@pytest.mark.parametrize("command", ["pull", "fetch"])
def test_a_git_failure_shows_git_s_own_message_once(
    ops: tuple[GitOperations, MagicMock], command: str
) -> None:
    git_ops, repo = ops
    call = getattr(repo.git, command)
    call.side_effect = _fails(command, NOT_FF)

    with pytest.raises(RemoteOperationError) as raised:
        getattr(git_ops, command)("app")

    assert "fatal: Not possible to fast-forward, aborting." in str(raised.value)
    assert "hint:" not in str(raised.value)
    assert "exit code" not in str(raised.value)
    assert call.call_count == 1


@pytest.mark.parametrize("command", ["pull", "fetch"])
def test_a_network_failure_is_retried_then_shows_git_s_message(
    ops: tuple[GitOperations, MagicMock], command: str
) -> None:
    git_ops, repo = ops
    call = getattr(repo.git, command)
    call.side_effect = _fails(command, NETWORK)

    with pytest.raises(RemoteOperationError) as raised:
        getattr(git_ops, command)("app")

    assert "Could not resolve host: example.com" in str(raised.value)
    assert call.call_count == 3


def test_a_network_blip_that_recovers_succeeds(ops: tuple[GitOperations, MagicMock]) -> None:
    git_ops, repo = ops
    repo.git.pull.side_effect = [_fails("pull", NETWORK), ""]

    git_ops.pull("app")

    assert repo.git.pull.call_count == 2
