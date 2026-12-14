"""``gitweave pr describe`` without --local: plain context, the repo's PR template."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from gitweave.cli import cli
from gitweave.providers.github.plugins.pr_describe import find_pr_template


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    """Workspace whose repos/lib has one commit on feature/x not on main."""
    workspace = tmp_path / "ws"
    (workspace / ".workspace").mkdir(parents=True)
    (workspace / ".workspace" / "registry.yaml").write_text(
        'version: "1.0"\nrepos:\n  lib:\n    url: "https://example.com/lib.git"\n'
    )
    lib = workspace / "repos" / "lib"
    lib.mkdir(parents=True)
    _git(lib, "init", "-q", "-b", "main")
    (lib / "lib.py").write_text("x = 1\n")
    _git(lib, "add", ".")
    _git(lib, "commit", "-qm", "init")
    _git(lib, "checkout", "-q", "-b", "feature/x")
    (lib / "lib.py").write_text("x = 2\n")
    _git(lib, "commit", "-qam", "feat: change x")
    return workspace


def _describe(workspace: Path, *args: str) -> Result:
    cwd = Path.cwd()
    os.chdir(workspace)
    try:
        return CliRunner().invoke(cli, ["pr", "describe", "lib", *args])
    finally:
        os.chdir(cwd)


def test_stdout_is_the_context_and_next_steps_go_to_stderr(ws: Path) -> None:
    result = _describe(ws)
    assert result.exit_code == 0, result.output
    assert "# Pull request context: lib" in result.stdout
    assert "feat: change x" in result.stdout
    assert "+x = 2" in result.stdout
    assert "Claude" not in result.stdout
    assert "gitweave pr create" not in result.stdout
    assert "gitweave pr create --summaries-file" in " ".join(result.stderr.split())


def test_the_repo_s_pr_template_is_included(ws: Path) -> None:
    template = ws / "repos" / "lib" / ".github" / "PULL_REQUEST_TEMPLATE.md"
    template.parent.mkdir()
    template.write_text("## Why\n\n## Risk\n")
    result = _describe(ws)
    assert "## The repository's pull request template" in result.stdout
    assert "## Risk" in result.stdout


def test_no_template_section_without_a_template(ws: Path) -> None:
    assert "pull request template" not in _describe(ws).stdout


@pytest.mark.parametrize(
    "where",
    [
        ".github/pull_request_template.md",
        "pull_request_template.md",
        "docs/Pull_Request_Template.md",
    ],
)
def test_find_pr_template_where_github_looks(tmp_path: Path, where: str) -> None:
    path = tmp_path / where
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("T")
    assert find_pr_template(tmp_path) == "T"


def test_find_pr_template_none(tmp_path: Path) -> None:
    assert find_pr_template(tmp_path) is None


def test_output_file_gets_only_the_context(ws: Path, tmp_path: Path) -> None:
    out = tmp_path / "ctx.md"
    result = _describe(ws, "-o", str(out))
    assert result.exit_code == 0, result.output
    assert out.read_text().startswith("# Pull request context: lib")
    assert "gitweave pr create" not in out.read_text()
