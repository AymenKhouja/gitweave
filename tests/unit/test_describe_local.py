"""Tests for `gitweave pr describe --local [--apply]`, which writes the description with quire."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner, Result

pytest.importorskip("quire")

from gitweave.cli import cli
from gitweave.core.exceptions import DiffTooLargeError
from gitweave.integrations.describe import (
    build_describe_prompt,
    describe_locally,
    split_title,
)
from gitweave.integrations.wiki import WikiPage
from gitweave.providers.github.plugins.pr_describe import render_handoff_prompt
from quire.model import FakeClient

UPLOAD = WikiPage(
    slug="upload-handling",
    repo="lib",
    title="Upload handling",
    summary="Receives uploaded images and stores them.",
    aliases=(),
    sources=("lib.py",),
    authors=("Ada Lovelace",),
)
FORM = WikiPage(
    slug="image-upload",
    repo="web",
    title="Image upload form",
    summary="The browser form.",
    aliases=(),
    sources=("form.py",),
    authors=(),
)
DIFF = "--- a/lib.py\n+++ b/lib.py\n+x = 2\n"


def _prompt(budget: int, pages: list[WikiPage] | None = None) -> str:
    return build_describe_prompt(
        repo="lib",
        branch="feature/x",
        commits="abc123 feat: change x",
        diff=DIFF,
        pages=[UPLOAD] if pages is None else pages,
        similar={"upload-handling": [FORM]},
        budget_tokens=budget,
        num_ctx=8192,
    )


# --- prompt building ---------------------------------------------------------


def test_prompt_contains_diff_commits_and_page_summaries() -> None:
    prompt = _prompt(10_000)
    assert DIFF in prompt
    assert "abc123 feat: change x" in prompt
    assert "Upload handling: Receives uploaded images and stores them." in prompt
    assert "also exists in web: Image upload form" in prompt


def test_prompt_without_pages_has_no_concepts_section() -> None:
    assert "Background" not in _prompt(10_000, pages=[])


def test_prompt_frames_wiki_notes_as_background_not_as_the_change() -> None:
    prompt = _prompt(10_000)
    # A real model credited an empty `def validate(): pass` with the behavior the
    # wiki page described, when the notes were called "Concepts this change touches".
    assert "Concepts this change touches" not in prompt
    assert "## Background: existing code near this change" in prompt
    assert "not part of the change" in prompt
    assert "State only what the commits and the diff show" in prompt
    assert "never as a source for what this change does" in prompt
    # the change comes last, after the background
    assert prompt.index("## Background") < prompt.index("## Commits") < prompt.index("## Diff")


def test_prompt_drops_summaries_before_diff_when_tight() -> None:
    full = _prompt(10_000)
    without_summaries = full.replace(": Receives uploaded images and stores them.", "")
    budget = len(without_summaries) // 3 + 2
    prompt = _prompt(budget)
    assert "Receives uploaded images" not in prompt
    assert "Upload handling" in prompt
    assert DIFF in prompt


def test_prompt_drops_concepts_section_before_diff() -> None:
    bare = _prompt(10_000, pages=[])
    prompt = _prompt(len(bare) // 3 + 2)
    assert "Background" not in prompt
    assert DIFF in prompt


def test_prompt_raises_when_diff_alone_too_big() -> None:
    with pytest.raises(DiffTooLargeError, match="--num-ctx"):
        _prompt(50)


def test_describe_locally_returns_model_text() -> None:
    client = FakeClient(responses=["  ## Summary\nChanges x.  \n"])
    assert describe_locally("prompt", client) == "## Summary\nChanges x."
    assert client.prompts == ["prompt"]


# --- command -----------------------------------------------------------------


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
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "-q", str(origin), str(seed))
    _git(seed, "checkout", "-q", "-b", "main")
    (seed / "lib.py").write_text("x = 1\n")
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
    (lib / "lib.py").write_text("x = 2\n")
    _git(lib, "commit", "-qam", "feat: change x")
    return workspace


@pytest.fixture
def wiki(ws: Path) -> Path:
    page = ws / ".workspace" / "wiki" / "concepts" / "lib" / "upload-handling.md"
    page.parent.mkdir(parents=True)
    page.write_text(
        "---\ntitle: Upload handling\nrepo: lib\nsummary: Receives uploaded images.\n"
        "sources:\n  - lib.py\naliases:\nauthors:\n  - Ada Lovelace\n---\n\n# Upload handling\n"
    )
    return page.parent.parent.parent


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
def model(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    fake = FakeClient(responses=["## Summary\nChanges x from 1 to 2."], context_tokens=8192)
    monkeypatch.setattr("quire.model.make_client", lambda provider, **kw: fake)
    return fake


@pytest.fixture
def gh(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    ops = MagicMock()
    ops.get_pr_for_branch.return_value = MagicMock(number=7)
    cls = "gitweave.providers.github.operations.GitHubOperations"
    monkeypatch.setattr(f"{cls}.get_pr_for_branch", ops.get_pr_for_branch)
    monkeypatch.setattr(f"{cls}.update_pr_body", ops.update_pr_body)
    return ops


def _describe(workspace: Path, *args: str) -> Result:
    cwd = Path.cwd()
    os.chdir(workspace)
    try:
        return CliRunner().invoke(cli, ["pr", "describe", "lib", *args])
    finally:
        os.chdir(cwd)


def test_describe_local_prints_model_output(
    ws: Path, wiki: Path, ollama_up: MagicMock, model: FakeClient
) -> None:
    result = _describe(ws, "--local")
    assert result.exit_code == 0, result.output
    assert "## Summary\nChanges x from 1 to 2." in result.output
    assert "+x = 2" in model.prompts[0]
    assert "Upload handling: Receives uploaded images." in model.prompts[0]


def test_describe_local_without_wiki_uses_diff_only(
    ws: Path, ollama_up: MagicMock, model: FakeClient
) -> None:
    result = _describe(ws, "--local")
    assert result.exit_code == 0, result.output
    assert "Background" not in model.prompts[0]
    assert "+x = 2" in model.prompts[0]


def test_describe_local_writes_output_file(
    ws: Path, ollama_up: MagicMock, model: FakeClient, tmp_path: Path
) -> None:
    target = tmp_path / "desc.md"
    result = _describe(ws, "--local", "-o", str(target))
    assert result.exit_code == 0, result.output
    assert target.read_text() == "## Summary\nChanges x from 1 to 2."


def test_describe_local_ollama_down_fails_with_nothing_on_stdout(
    ws: Path, ollama_down: MagicMock
) -> None:
    # `pr describe lib --local > pr.md` must not save a raw prompt as a description
    result = _describe(ws, "--local")
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "Cannot reach Ollama" in result.stderr
    assert "ollama serve" in result.stderr


def test_describe_local_ollama_down_with_output_writes_no_file(
    ws: Path, ollama_down: MagicMock, tmp_path: Path
) -> None:
    target = tmp_path / "desc.md"
    result = _describe(ws, "--local", "-o", str(target))
    assert result.exit_code == 1
    assert not target.exists()


def test_describe_local_drops_the_model_s_lead_in(
    ws: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeClient(
        responses=["Here is the pull request description:\n\n## Summary\nX is 2."],
        context_tokens=8192,
    )
    monkeypatch.setattr("quire.model.make_client", lambda provider, **kw: fake)
    result = _describe(ws, "--local")
    assert result.exit_code == 0, result.output
    assert result.stdout == "## Summary\nX is 2.\n"


class _FailingClient(FakeClient):
    def complete(self, prompt: str, **kwargs: object) -> str:
        raise RuntimeError("claude -p failed: Not logged in")


def test_describe_local_model_failing_mid_run_fails_with_nothing_on_stdout(
    ws: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A model that fails while answering must not put a traceback in `> pr.md`
    monkeypatch.setattr("quire.model.make_client", lambda provider, **kw: _FailingClient(responses=[], context_tokens=8192))
    result = _describe(ws, "--local")
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "The model failed: claude -p failed: Not logged in" in result.stderr
    assert "Traceback" not in result.output


def test_describe_repo_whose_git_dir_is_a_file(
    ws: Path, ollama_up: MagicMock, model: FakeClient, tmp_path: Path
) -> None:
    # submodules, worktrees and --separate-git-dir keep a `.git` file, not a folder
    lib = ws / "repos" / "lib"
    (lib / ".git").rename(tmp_path / "lib.git")
    (lib / ".git").write_text(f"gitdir: {tmp_path / 'lib.git'}\n")
    result = _describe(ws, "--local")
    assert result.exit_code == 0, result.output
    assert "not found" not in result.output


def test_describe_apply_with_output_is_usage_error(ws: Path) -> None:
    result = _describe(ws, "--local", "--apply", "-o", "x.md")
    assert result.exit_code == 2
    assert "--apply sets the PR body: drop --output" in result.output


def test_describe_local_apply_ollama_down_fails(
    ws: Path, ollama_down: MagicMock, gh: MagicMock
) -> None:
    result = _describe(ws, "--local", "--apply")
    assert result.exit_code != 0
    assert "ollama serve" in result.output
    gh.update_pr_body.assert_not_called()


def test_describe_apply_without_local_is_usage_error(ws: Path) -> None:
    result = _describe(ws, "--apply")
    assert result.exit_code == 2
    assert "--apply needs --local" in result.output


def test_describe_local_apply_sets_pr_body(
    ws: Path, ollama_up: MagicMock, model: FakeClient, gh: MagicMock
) -> None:
    result = _describe(ws, "--local", "--apply")
    assert result.exit_code == 0, result.output
    gh.update_pr_body.assert_called_once_with("lib", 7, "## Summary\nChanges x from 1 to 2.")


def test_describe_local_apply_no_open_pr_fails(
    ws: Path, ollama_up: MagicMock, model: FakeClient, gh: MagicMock
) -> None:
    gh.get_pr_for_branch.return_value = None
    result = _describe(ws, "--local", "--apply")
    assert result.exit_code != 0
    assert "No open PR" in result.output
    assert model.prompts == []


def test_describe_local_without_quire_says_install(
    ws: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "quire", None)
    result = _describe(ws, "--local")
    assert result.exit_code != 0
    assert "gitweave[quire]" in result.output


def test_handoff_prompt_unchanged_without_local(ws: Path) -> None:
    out = _describe(ws).output
    assert render_handoff_prompt("lib", "feature/x", "main", "", "").splitlines()[0] in out


def test_describe_local_model_not_pulled_fails(ws: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    client = MagicMock()
    client.return_value.list.return_value = SimpleNamespace(models=[])
    monkeypatch.setattr("ollama.Client", client)
    result = _describe(ws, "--local")
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "ollama pull qwen3:8b" in " ".join(result.stderr.split())


def test_describe_local_hosted_provider_without_sdk_fails_cleanly(
    ws: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("gitweave.integrations.quire._module_installed", lambda name: False)
    result = _describe(ws, "--local", "--provider", "anthropic")
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "pip install anthropic" in result.stderr


def test_describe_local_diff_too_large_for_hosted_model_does_not_suggest_num_ctx(
    ws: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("gitweave.integrations.quire._module_installed", lambda name: True)
    tiny = FakeClient(responses=["unused"], context_tokens=400)
    monkeypatch.setattr("quire.model.make_client", lambda provider, **kw: tiny)
    monkeypatch.setattr("quire.model.prompt_budget", lambda client: 10)
    result = _describe(ws, "--local", "--provider", "anthropic")
    assert result.exit_code == 1
    assert "num-ctx" not in result.stderr
    assert "larger context" in result.stderr


# --- summaries.yaml for every repo -------------------------------------------


def test_split_title_takes_the_model_s_title_line() -> None:
    from gitweave.integrations.describe import split_title

    assert split_title("Title: feat: change x\n\n## Summary\nX.") == (
        "feat: change x",
        "## Summary\nX.",
    )
    assert split_title("**Title:** `fix: y`\n## Summary\nY.") == ("fix: y", "## Summary\nY.")
    assert split_title("## Summary\nNo title.") == (None, "## Summary\nNo title.")


def test_summaries_yaml_round_trips_as_block_text() -> None:
    import yaml
    from gitweave.integrations.describe import summaries_yaml

    text = summaries_yaml({"lib": ("feat: x: y", "## Summary\nX.\n\n- a: b")})
    assert "body: |" in text
    assert text.startswith("#")
    assert yaml.safe_load(text) == {
        "repos": {"lib": {"title": "feat: x: y", "body": "## Summary\nX.\n\n- a: b"}}
    }


def test_prompt_with_title_asks_for_a_title_line() -> None:
    prompt = build_describe_prompt(
        repo="lib",
        branch="feature/x",
        commits="abc feat: x",
        diff=DIFF,
        pages=[],
        similar={},
        budget_tokens=10_000,
        num_ctx=8192,
        with_title=True,
    )
    assert "Title:" in prompt
    assert "Title:" not in _prompt(10_000)


@pytest.fixture
def ws_two(ws: Path) -> Path:
    """`ws` plus repos/web with its own change on feature/x, and repos/docs on main."""
    origin = ws.parent / "origin.git"
    repos = ws / "repos"
    for name in ("web", "docs"):
        _git(repos, "clone", "-q", str(origin), name)
    web = repos / "web"
    _git(web, "checkout", "-q", "-b", "feature/x")
    (web / "form.py").write_text("form = 1\n")
    _git(web, "add", ".")
    _git(web, "commit", "-qm", "feat: add form")
    registry = ws / ".workspace" / "registry.yaml"
    registry.write_text(
        registry.read_text() + f'  web:\n    url: "{origin}"\n  docs:\n    url: "{origin}"\n'
    )
    return ws


def _summaries(workspace: Path, *args: str) -> Result:
    cwd = Path.cwd()
    os.chdir(workspace)
    try:
        return CliRunner().invoke(cli, ["pr", "describe", *args])
    finally:
        os.chdir(cwd)


def _use(monkeypatch: pytest.MonkeyPatch, responses: list[str]) -> FakeClient:
    fake = FakeClient(responses=responses, context_tokens=8192)
    monkeypatch.setattr("quire.model.make_client", lambda provider, **kw: fake)
    return fake


def test_summaries_writes_a_title_and_body_per_changed_repo(
    ws_two: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from gitweave.providers.github.plugins.shared import get_repo_summary, load_summaries_file

    fake = _use(
        monkeypatch,
        [
            "Title: feat: bump x\n\n## Summary\nX is 2.",
            "Title: feat: add form\n\n## Summary\nForm.",
        ],
    )
    out = ws_two / "summaries.yaml"
    result = _summaries(ws_two, "--summaries", str(out))
    assert result.exit_code == 0, result.output
    loaded = load_summaries_file(str(out))
    assert set(loaded["repos"]) == {"lib", "web"}
    assert get_repo_summary("lib", loaded, None, None) == ("feat: bump x", "## Summary\nX is 2.")
    assert get_repo_summary("web", loaded, None, None) == ("feat: add form", "## Summary\nForm.")
    assert all("Title:" in prompt for prompt in fake.prompts)
    assert "pr create -s" in result.output


def test_summaries_falls_back_to_the_first_commit_for_a_missing_title(
    ws: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    import yaml

    _use(monkeypatch, ["## Summary\nNo title here."])
    out = ws / "summaries.yaml"
    result = _summaries(ws, "--summaries", str(out))
    assert result.exit_code == 0, result.output
    assert yaml.safe_load(out.read_text())["repos"]["lib"]["title"] == "feat: change x"


def test_summaries_never_overwrites_an_existing_file(
    ws: Path, ollama_up: MagicMock, model: FakeClient
) -> None:
    out = ws / "summaries.yaml"
    out.write_text("mine\n")
    result = _summaries(ws, "--summaries", str(out))
    assert result.exit_code != 0
    assert "already exists" in result.output
    assert out.read_text() == "mine\n"
    assert model.prompts == []


def test_summaries_with_model_down_fails_and_writes_nothing(
    ws: Path, ollama_down: MagicMock
) -> None:
    out = ws / "summaries.yaml"
    result = _summaries(ws, "--summaries", str(out))
    assert result.exit_code != 0
    assert "ollama serve" in result.output
    assert not out.exists()


def test_describe_without_repo_or_summaries_is_usage_error(ws: Path) -> None:
    result = _summaries(ws)
    assert result.exit_code == 2
    assert "REPO" in result.output


def test_summaries_with_apply_is_usage_error(ws: Path) -> None:
    result = _summaries(ws, "--summaries", "s.yaml", "--apply")
    assert result.exit_code == 2
    assert "--apply" in result.output
    assert "--summaries" in result.output


def test_split_title_sees_through_a_preamble_and_a_code_fence() -> None:
    reply = (
        "Here is the pull request description:\n```\nTitle: feat: raise limit\n\n"
        "## Summary:\nRaise it.\n```"
    )
    assert split_title(reply) == ("feat: raise limit", "## Summary:\nRaise it.")
    fenced = "```markdown\n## Summary\nNo title.\n```"
    assert split_title(fenced) == (None, "## Summary\nNo title.")


def test_summaries_yaml_keeps_block_style_with_tabs_and_trailing_spaces() -> None:
    import yaml
    from gitweave.integrations.describe import summaries_yaml

    body = "## Changes:\n* Area:\n\t+ detail  \nend"
    text = summaries_yaml({"api": ("feat: x", body)})
    assert "body: |" in text
    assert yaml.safe_load(text)["repos"]["api"]["body"] == "## Changes:\n* Area:\n    + detail\nend"


@pytest.mark.parametrize(
    "reply",
    [
        # the exact shape llama3.1 sent in --summaries
        "Here is the pull request description:\n\nTitle: Foo\n\nbody",
        "Here is the pull request description:\n\n\n  \nTitle: Foo\n\nbody",
        "Here is the pull request description:\n\n```\nTitle: Foo\n\nbody\n```",
        "Sure! Here's a description:\n\n**Title:** Foo\n\nbody",
    ],
)
def test_split_title_drops_a_lead_in_followed_by_blank_lines(reply: str) -> None:
    assert split_title(reply) == ("Foo", "body")


def test_split_title_drops_a_lead_in_before_a_heading() -> None:
    reply = "Here is the pull request description:\n\n## Summary\nX."
    assert split_title(reply) == (None, "## Summary\nX.")


def test_split_title_keeps_a_first_sentence_that_ends_with_a_colon() -> None:
    reply = "This change does two things:\n\n- raises the limit\n- logs it"
    assert split_title(reply) == (None, reply)


@pytest.fixture
def ws_mixed(ws_two: Path) -> Path:
    """`ws_two` plus a registered repo on `master` with no `main`, and an unregistered clone."""
    legacy_origin = ws_two.parent / "legacy.git"
    _git(ws_two.parent, "init", "-q", "--bare", "-b", "master", str(legacy_origin))
    seed = ws_two.parent / "legacy-seed"
    _git(ws_two.parent, "clone", "-q", str(legacy_origin), str(seed))
    _git(seed, "checkout", "-q", "-b", "master")
    (seed / "old.py").write_text("old = 1\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "init")
    _git(seed, "push", "-q", "origin", "master")
    repos = ws_two / "repos"
    _git(repos, "clone", "-q", str(legacy_origin), "legacy")
    registry = ws_two / ".workspace" / "registry.yaml"
    registry.write_text(registry.read_text() + f'  legacy:\n    url: "{legacy_origin}"\n')
    # a git folder in repos/ that the registry does not list, with work of its own
    stray = repos / "stray"
    _git(repos, "clone", "-q", str(ws_two.parent / "origin.git"), "stray")
    _git(stray, "checkout", "-q", "-b", "feature/x")
    (stray / "s.py").write_text("s = 1\n")
    _git(stray, "add", ".")
    _git(stray, "commit", "-qm", "feat: stray")
    return ws_two


def test_summaries_without_repo_describes_registered_repos_and_skips_the_rest(
    ws_mixed: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    import yaml

    fake = _use(monkeypatch, ["Title: feat: a\n\nA.", "Title: feat: b\n\nB."])
    out = ws_mixed / "summaries.yaml"
    result = _summaries(ws_mixed, "--summaries", str(out))
    assert result.exit_code == 0, result.output
    assert set(yaml.safe_load(out.read_text())["repos"]) == {"lib", "web"}
    assert len(fake.prompts) == 2
    assert "stray" not in result.output
    assert "Skipping repositories (no 'main' branch): legacy" in " ".join(result.stderr.split())


def test_summaries_with_a_named_repo_without_base_fails(
    ws_mixed: Path, ollama_up: MagicMock, model: FakeClient
) -> None:
    out = ws_mixed / "summaries.yaml"
    result = _summaries(ws_mixed, "legacy", "--summaries", str(out))
    assert result.exit_code == 1
    assert "'legacy' has no 'main' branch" in result.stderr
    assert not out.exists()


def test_summaries_keeps_other_repos_when_one_diff_is_too_large(
    ws_two: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    import yaml

    _use(monkeypatch, ["Title: feat: a\n\nA."])
    web_form = ws_two / "repos" / "web" / "form.py"
    web_form.write_text("form = 1\n" + "y = 'padding padding padding'\n" * 2000)
    _git(ws_two / "repos" / "web", "commit", "-qam", "feat: big form")
    out = ws_two / "summaries.yaml"
    result = _summaries(ws_two, "--summaries", str(out))
    assert result.exit_code == 1
    assert set(yaml.safe_load(out.read_text())["repos"]) == {"lib"}
    err = " ".join(result.stderr.split())
    assert "Skipping web: The diff and its instructions need about" in err
    assert "Not in the file (diff too large for the model): web" in err
