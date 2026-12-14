"""CLI tests for `gitweave pr describe` against real local repositories."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner
from gitweave.cli import cli


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


@pytest.fixture
def ws(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Workspace with repos/lib cloned from a bare origin. Returns (workspace, seed, lib)."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "-q", str(origin), str(seed))
    _git(seed, "checkout", "-q", "-b", "main")
    (seed / "lib.py").write_text("".join(f"line_{i} = {i}\n" for i in range(20)))
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "init")
    _git(seed, "push", "-q", "origin", "main")

    workspace = tmp_path / "ws"
    (workspace / ".workspace").mkdir(parents=True)
    (workspace / ".workspace" / "registry.yaml").write_text(
        f'version: "1.0"\nrepos:\n  lib:\n    url: "{origin}"\n'
    )
    (workspace / "repos").mkdir()
    _git(workspace / "repos", "clone", "-q", str(origin), "lib")
    lib = workspace / "repos" / "lib"
    _git(lib, "checkout", "-q", "-b", "feature/x")
    return workspace, seed, lib


def _describe(workspace: Path) -> str:
    cwd = Path.cwd()
    os.chdir(workspace)
    try:
        result = CliRunner().invoke(cli, ["pr", "describe", "lib"], catch_exceptions=False)
    finally:
        os.chdir(cwd)
    assert result.exit_code == 0, result.output
    return result.output


def test_diff_text_with_markup_brackets_is_printed_verbatim(ws: tuple[Path, Path, Path]) -> None:
    workspace, _, lib = ws
    long_line = "x = '" + "a" * 150 + "'"
    (lib / "lib.py").write_text(
        (lib / "lib.py").read_text()
        + 'print("[bold]Done[/bold] [/dim]")\nitems = arr[i]\n'
        + long_line
        + "\n"
    )
    _git(lib, "commit", "-qam", "feat: brackets")

    out = _describe(workspace)

    assert '+print("[bold]Done[/bold] [/dim]")' in out
    assert "+items = arr[i]" in out
    assert "+" + long_line in out


def test_base_edits_after_fork_are_not_shown_as_reverted(ws: tuple[Path, Path, Path]) -> None:
    workspace, seed, lib = ws
    lib_py = lib / "lib.py"
    lib_py.write_text(lib_py.read_text().replace("line_1 = 1", "line_1 = 100"))
    _git(lib, "commit", "-qam", "feat: change line 1")
    # Teammate changes another line of the same file on main
    (seed / "lib.py").write_text((seed / "lib.py").read_text().replace("line_15 = 15", "line_15 = 1500"))
    _git(seed, "commit", "-qam", "teammate")
    _git(seed, "push", "-q", "origin", "main")

    out = _describe(workspace)

    assert "+line_1 = 100" in out
    assert "line_15" not in out
