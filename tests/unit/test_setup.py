"""``gitweave setup`` and which commands run gitweave outside a workspace."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from gitweave.cli import _hands_off_to_git, cli


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


def _run(cwd: Path, *args: str) -> Result:
    old = Path.cwd()
    os.chdir(cwd)
    try:
        return CliRunner().invoke(cli, list(args))
    finally:
        os.chdir(old)


@pytest.mark.parametrize(
    ("args", "to_git"),
    [
        (["setup"], False),
        (["pr", "list"], False),
        (["--debug", "wiki", "build"], False),
        (["suggest", "x"], False),
        (["init"], True),  # git init stays git for alias git=gitweave
        (["status"], True),
        (["--help"], True),
        (["--version"], True),
        ([], True),
    ],
)
def test_outside_a_workspace_only_gitweave_only_commands_run_gitweave(
    args: list[str], to_git: bool
) -> None:
    assert _hands_off_to_git(None, args) is to_git


def test_inside_a_workspace_root_nothing_goes_to_git(tmp_path: Path) -> None:
    assert _hands_off_to_git(tmp_path, ["status"]) is False


def test_setup_without_a_registry_writes_a_template_and_clones_nothing(tmp_path: Path) -> None:
    result = _run(tmp_path, "setup")
    assert result.exit_code == 0, result.output
    assert (tmp_path / ".workspace" / "registry.yaml").exists()
    assert list((tmp_path / "repos").iterdir()) == []
    assert "run gitweave setup again" in " ".join(result.output.split())


def test_setup_clones_the_registry_s_repos_without_asking(tmp_path: Path) -> None:
    origin = tmp_path / "lib.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    ws = tmp_path / "ws"
    (ws / ".workspace").mkdir(parents=True)
    (ws / ".workspace" / "registry.yaml").write_text(
        f'version: "1.0"\nrepos:\n  lib:\n    url: "{origin}"\n'
    )
    result = _run(ws, "setup")  # no -y: an existing registry is not a reason to ask
    assert result.exit_code == 0, result.output
    assert (ws / "repos" / "lib" / ".git").exists()
    assert "Cloning 1 repository" in result.output
    assert "Workspace ready" in result.output


def test_setup_with_a_failed_clone_exits_non_zero(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / ".workspace").mkdir(parents=True)
    (ws / ".workspace" / "registry.yaml").write_text(
        f'version: "1.0"\nrepos:\n  lib:\n    url: "{tmp_path / "missing.git"}"\n'
    )
    result = _run(ws, "setup")
    assert result.exit_code == 1
    assert "with errors" in result.output
