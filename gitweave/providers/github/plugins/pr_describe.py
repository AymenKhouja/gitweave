"""PR describe command for GitHub provider.

This module provides the `gitweave pr describe` command, which gathers the
commits and diff a PR description is written from, or with --local writes it.
"""

from __future__ import annotations

import os
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import click
from rich.markup import escape

from git.exc import GitCommandError
from gitweave.cli.commands.wiki import prepare_quire, quire_model_options, workspace_wiki_dir
from gitweave.cli.context import err_console, pass_context
from gitweave.cli.helpers import console, gitweave_error_handler
from gitweave.core.exceptions import (
    BranchNotFoundError,
    DiffTooLargeError,
    GitWeaveError,
)
from gitweave.integrations.quire import QUIRE_CREDIT

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from gitweave.cli import WorkspaceContext


# Where GitHub looks for a repo's PR template; the file name is matched in any case
_PR_TEMPLATE_DIRS = (".github", "", "docs")
_PR_TEMPLATE_NAME = "pull_request_template.md"


def find_pr_template(repo_path: Path) -> str | None:
    """The repo's own PR template, or None if it has none.

    Looked for where GitHub reads it from: ``.github/``, the repo root and
    ``docs/``, with the file name in any case.
    """
    for folder in _PR_TEMPLATE_DIRS:
        directory = repo_path / folder
        if not directory.is_dir():
            continue
        for entry in sorted(directory.iterdir()):
            if entry.name.lower() == _PR_TEMPLATE_NAME and entry.is_file():
                try:
                    return entry.read_text()
                except (OSError, UnicodeDecodeError):
                    return None
    return None


def render_handoff_prompt(
    repo: str,
    branch: str,
    base: str,
    commits: str,
    diff: str,
    template: str | None = None,
) -> str:
    """The context for writing a PR description: branch, commits, diff.

    Plain facts for whoever writes the description, a person or a model of
    their choice. The repo's PR template, if it has one, sets the format.
    """
    text = f"""# Pull request context: {repo}

- Repository: {repo}
- Branch: {branch}
- Base branch: {base}

## Commits
```
{commits.strip()}
```

## Changes (git diff)
```diff
{diff}
```
"""
    if template and template.strip():
        text += f"""
## The repository's pull request template
```markdown
{template.strip()}
```
"""
    return text


NEXT_STEPS = (
    "Next: write the description, then open the PR with "
    '`gitweave pr create --body "..."`. For several repos, put a title and body '
    "for each in a summaries file (format: "
    "https://github.com/AymenKhouja/gitweave/blob/main/examples/summaries.yaml) "
    "and run `gitweave pr create --summaries-file FILE`."
)


def _describe_with_quire(
    ctx: WorkspaceContext,
    *,
    repo: str,
    branch: str,
    commits: str,
    diff: str,
    changed: Sequence[str],
    apply: bool,
    provider: str | None,
    model: str | None,
    host: str | None,
    num_ctx: int | None,
) -> str:
    """Write the description with the model and return it.

    With ``apply``, the open PR's body is set as well. A model that cannot run
    is an error, never a fallback to the raw prompt: ``--local > file`` must
    not save a prompt where a description was asked for.

    Raises:
        QuireModelUnavailableError: If Ollama does not answer or lacks the model.
        GitWeaveError: If ``apply`` and the branch has no open PR.
    """
    from gitweave.integrations import quire as quire_adapter
    from gitweave.integrations.describe import (
        build_describe_prompt,
        describe_locally,
        unwrap_reply,
    )
    from gitweave.integrations.wiki import load_wiki

    settings = prepare_quire(
        ctx, probe=False, provider=provider, model=model, host=host, num_ctx=num_ctx
    )
    pr = None
    if apply:
        pr = ctx.github_ops.get_pr_for_branch(repo, branch)
        if pr is None:
            raise GitWeaveError(
                f"No open PR for branch '{branch}' in {repo}.",
                suggestion="Create it first with `gitweave pr create`.",
            )
    quire_adapter.check_model_reachable(settings)

    wiki = load_wiki(workspace_wiki_dir(ctx))
    pages = wiki.pages_for_files(repo, changed) if wiki else []
    similar = {p.slug: wiki.similar_to(p.slug) for p in pages} if wiki else {}
    client = quire_adapter.make_client(settings)
    prompt = build_describe_prompt(
        repo=repo,
        branch=branch,
        commits=commits,
        diff=diff,
        pages=pages,
        similar=similar,
        budget_tokens=quire_adapter.prompt_budget(client),
        num_ctx=settings.num_ctx,
        provider=settings.provider,
    )
    text = unwrap_reply(describe_locally(prompt, client))
    if pr is not None:
        ctx.github_ops.update_pr_body(repo, pr.number, text)
        console.print(f"[green]Description set on PR #{pr.number} in {repo}.[/green]")
    return text


@dataclass(frozen=True, slots=True)
class _BranchChange:
    """What a repo's current branch changes compared to its base."""

    branch: str
    files: list[str]
    diff: str
    commits: list[str] | None  # None: the log could not be read

    @property
    def commit_log(self) -> str:
        """The commits, one per line, as the prompts show them."""
        if self.commits is None:
            return "(Could not retrieve commit log)"
        return "\n".join(self.commits)

    @property
    def first_commit_subject(self) -> str:
        """The branch's oldest commit's subject, or the branch name without commits."""
        if not self.commits:
            return self.branch
        return self.commits[-1].partition(" ")[2] or self.branch


class _NotComparable(Exception):
    """A repo's branch cannot be compared with the base.

    Attributes:
        reason: Why, as a short phrase ("no 'main' branch").
        detail: The full error for a repo that was named.
    """

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


def _branch_change(
    ctx: WorkspaceContext, repo: str, base: str, *, quiet_if_none: bool = False
) -> _BranchChange | None:
    """Diff and commits of ``repo``'s branch against ``base``; None if it has nothing new.

    A branch with nothing new is reported on stderr, unless ``quiet_if_none``,
    which also makes a repo on ``base`` itself count as nothing new.

    Raises:
        _NotComparable: No such repo, no base branch, or git failing.
    """
    # Check if repo exists
    repo_path = ctx.git_ops.repos_dir / repo
    # .git is a file in submodules, worktrees and --separate-git-dir clones
    if not repo_path.is_dir() or not (repo_path / ".git").exists():
        raise _NotComparable(
            "not cloned", f"Repository '{repo}' not found. Expected path: {repo_path}"
        )

    # Get current branch
    try:
        branch = ctx.github_ops.get_current_branch(repo)
    except Exception as e:
        raise _NotComparable("no current branch", f"Failed to get current branch: {e}") from e
    if not branch:
        raise _NotComparable("no current branch", f"Could not determine current branch for {repo}")

    if quiet_if_none and branch == base:
        return None

    # Compare against the up-to-date remote base so work that already landed
    # (for example through a squash merge) is left out.
    try:
        base_ref = ctx.git_ops.resolve_base_ref(repo, base)
        pending_files = ctx.git_ops.changed_files_not_in_base(repo, base_ref)
        diff_start = ctx.git_ops.pending_diff_start(repo, base_ref) if pending_files else ""
    except BranchNotFoundError as e:
        raise _NotComparable(
            f"no '{base}' branch", f"'{repo}' has no '{base}' branch. Check --base."
        ) from e
    except Exception as e:
        raise _NotComparable(
            f"cannot compare with '{base}'", f"Failed to compare with '{base}': {e}"
        ) from e

    if not pending_files:
        if not quiet_if_none:
            err_console.print(
                f"No changes in '{branch}' that aren't already on '{base_ref}'",
                style="yellow",
                markup=False,
                highlight=False,
            )
        return None

    # Get git diff: this branch's changes since its work last fully landed
    # (or since the fork point), for the files that aren't on the base yet
    try:
        result = subprocess.run(
            ["git", "diff", diff_start, "HEAD", "--", *pending_files],
            cwd=repo_path,
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "GIT_LITERAL_PATHSPECS": "1"},
        )
        diff_output = result.stdout
    except subprocess.CalledProcessError as e:
        raise _NotComparable("git diff failed", f"Failed to get git diff: {e.stderr}") from e

    # Get commit log: only commits whose work isn't on the base yet
    try:
        commits: list[str] | None = list(ctx.git_ops.commits_not_in_base(repo, base_ref))
    except (GitCommandError, subprocess.CalledProcessError):
        commits = None
    return _BranchChange(
        branch=branch, files=list(pending_files), diff=diff_output, commits=commits
    )


@click.command(name="describe", epilog=QUIRE_CREDIT)
@click.argument("repos", metavar="[REPO]...", nargs=-1)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    help="Save to this file instead of stdout: the context, or with --local the description.",
)
@click.option(
    "--base",
    default="main",
    help="Base branch to compare against (default: main).",
)
@click.option(
    "--local",
    is_flag=True,
    help="Write the description with a model (quire), using the workspace wiki. "
    "Fails if the model cannot run.",
)
@click.option("--apply", is_flag=True, help="With --local: set it as the open PR's body.")
@click.option(
    "--summaries",
    "summaries_path",
    type=click.Path(dir_okay=False),
    help=(
        "Write a title and description for every repo with changes (or the REPOs "
        "given) to this YAML file, with the local model, for `pr create -s`."
    ),
)
@quire_model_options
@pass_context
@gitweave_error_handler
def describe_command(
    ctx: WorkspaceContext,
    repos: tuple[str, ...],
    output: str | None,
    base: str,
    local: bool,
    apply: bool,
    summaries_path: str | None,
    provider: str | None,
    model: str | None,
    host: str | None,
    num_ctx: int | None,
) -> None:
    """Gather what a PR description is written from: commits and diff.

    Prints the branch, the commits and the diff of the work not yet on the
    base branch, plus the repo's pull request template if it has one. Read
    it, paste it into a chat, or pipe it to a model of your choice; what to
    do next is printed on stderr. With --local, a model (quire) writes the
    description itself.

    \b
    Examples:
        gitweave pr describe ml-models

        gitweave pr describe ml-models --base develop

        gitweave pr describe ml-models -o pr_description.md

        gitweave pr describe ml-models --local --apply

        gitweave pr describe --summaries summaries.yaml
    """
    if summaries_path:
        if apply or output:
            raise click.UsageError("--summaries writes its own file: drop --apply and --output")
        with _errors_on_stderr():
            _write_summaries(
                ctx,
                Path(summaries_path),
                repos,
                base,
                provider=provider,
                model=model,
                host=host,
                num_ctx=num_ctx,
            )
        return
    if len(repos) != 1:
        raise click.UsageError("Give one REPO, or use --summaries FILE for several.")
    repo = repos[0]
    if apply and not local:
        raise click.UsageError("--apply needs --local")
    if apply and output:
        raise click.UsageError("--apply sets the PR body: drop --output")
    with _errors_on_stderr():
        change = _branch_change(ctx, repo, base)
        if change is None:
            return
        if not local:
            template = find_pr_template(ctx.git_ops.repos_dir / repo)
            prompt = render_handoff_prompt(
                repo, change.branch, base, change.commit_log, change.diff, template
            )
            _emit(prompt, output, generated=False)
            err_console.print(NEXT_STEPS, style="dim", markup=False, highlight=False)
            return
        described = _describe_with_quire(
            ctx,
            repo=repo,
            branch=change.branch,
            commits=change.commit_log,
            diff=change.diff,
            changed=change.files,
            apply=apply,
            provider=provider,
            model=model,
            host=host,
            num_ctx=num_ctx,
        )
    if not apply:
        _emit(described, output, generated=True)


@contextmanager
def _errors_on_stderr() -> Iterator[None]:
    """Report errors on stderr and exit 1, leaving stdout empty.

    stdout is where the description goes (``pr describe lib --local > pr.md``),
    so an error must not land in the file.
    """
    try:
        yield
    except _NotComparable as e:
        err_console.print(f"[red]Error:[/red] {escape(e.detail)}")
        sys.exit(1)
    except GitWeaveError as e:
        text = f"[bold red]Error:[/bold red] {escape(e.message)}"
        if e.suggestion:
            text += f"\n[yellow]Suggestion:[/yellow] {escape(e.suggestion)}"
        err_console.print(text)
        sys.exit(1)


def _write_summaries(
    ctx: WorkspaceContext,
    path: Path,
    repos: Sequence[str],
    base: str,
    *,
    provider: str | None,
    model: str | None,
    host: str | None,
    num_ctx: int | None,
) -> None:
    """Have the model title and describe each repo's change, into a summaries file.

    Every registered repo whose branch has work not on ``base`` is described,
    or only ``repos`` when given. Without ``repos``, a repo that cannot be
    compared (not cloned, no base branch) is skipped with a note, the way
    ``pr create`` skips it; a named one is an error. A repo whose diff is too
    big for the model is noted and the file is still written for the others,
    then the command exits 1. An existing file is never overwritten: it may
    hold edits.
    """
    from gitweave.integrations import quire as quire_adapter
    from gitweave.integrations.describe import (
        build_describe_prompt,
        describe_locally,
        split_title,
        summaries_yaml,
    )
    from gitweave.integrations.wiki import load_wiki

    if path.exists():
        raise GitWeaveError(
            f"{path} already exists.",
            suggestion="It may hold your edits: delete it or give another file name.",
        )
    settings = prepare_quire(
        ctx, probe=True, provider=provider, model=model, host=host, num_ctx=num_ctx
    )
    changes: dict[str, _BranchChange] = {}
    if repos:
        for name in repos:
            if change := _branch_change(ctx, name, base):
                changes[name] = change
    else:
        changes = _registered_changes(ctx, base)
    if not changes:
        raise GitWeaveError(
            f"No repository has changes that aren't on '{base}'.",
            suggestion="Commit on a feature branch first, or pass --base.",
        )

    wiki = load_wiki(workspace_wiki_dir(ctx))
    client = quire_adapter.make_client(settings)
    entries: dict[str, tuple[str, str]] = {}
    too_large: dict[str, DiffTooLargeError] = {}
    for name, change in changes.items():
        console.print(f"[dim]Describing {name}...[/dim]")
        pages = wiki.pages_for_files(name, change.files) if wiki else []
        try:
            prompt = build_describe_prompt(
                repo=name,
                branch=change.branch,
                commits=change.commit_log,
                diff=change.diff,
                pages=pages,
                similar={p.slug: wiki.similar_to(p.slug) for p in pages} if wiki else {},
                budget_tokens=quire_adapter.prompt_budget(client),
                num_ctx=settings.num_ctx,
                with_title=True,
                provider=settings.provider,
            )
        except DiffTooLargeError as e:
            if len(changes) == 1:
                raise
            err_console.print(
                f"Skipping {name}: {e.message} {e.suggestion or ''}".rstrip(),
                style="yellow",
                markup=False,
                highlight=False,
            )
            too_large[name] = e
            continue
        title, body = split_title(describe_locally(prompt, client))
        entries[name] = (title or change.first_commit_subject, body)

    if not entries:
        raise next(iter(too_large.values()))
    path.write_text(summaries_yaml(entries, str(path)))
    console.print(
        f"[green]Wrote a title and description for {', '.join(entries)} to {path}.[/green]"
    )
    if too_large:
        err_console.print(
            f"Not in the file (diff too large for the model): {', '.join(too_large)}. "
            "Write theirs by hand in the file before `pr create -s`.",
            style="yellow",
            markup=False,
            highlight=False,
        )
    console.print(f"[dim]Check them, then: gitweave pr create -s {path}[/dim]")
    if too_large:
        sys.exit(1)


def _registered_changes(ctx: WorkspaceContext, base: str) -> dict[str, _BranchChange]:
    """The changes of every registered repo that has some, skipping those that can't be compared.

    Each skip is noted, dim, on stderr, grouped by reason.
    """
    changes: dict[str, _BranchChange] = {}
    skipped: dict[str, list[str]] = {}
    for name in sorted(ctx.config.repos):
        try:
            change = _branch_change(ctx, name, base, quiet_if_none=True)
        except _NotComparable as e:
            skipped.setdefault(e.reason, []).append(name)
            continue
        if change is not None:
            changes[name] = change
    for reason, names in skipped.items():
        err_console.print(
            f"Skipping repositories ({reason}): {', '.join(names)}",
            style="dim",
            markup=False,
            highlight=False,
        )
    return changes


def _emit(content: str, output: str | None, *, generated: bool) -> None:
    """Print the description or prompt, or save it to ``output``."""
    if not output:
        # Plain output: the diff may contain text Rich would read as markup
        click.echo(content)
        return
    try:
        with open(output, "w") as f:
            f.write(content)
    except OSError as e:
        err_console.print(f"[red]Error:[/red] Failed to write to {output}: {e}")
        sys.exit(1)
    if generated:
        console.print(f"[green]PR description saved to:[/green] {output}")
        return
    console.print(f"[green]PR description context saved to:[/green] {output}")


__all__ = ["plugin"]


# =============================================================================
# Plugin Registration
# =============================================================================

from gitweave.plugins.helpers import command_to_plugin

plugin = command_to_plugin(
    name="describe",
    description="Gather the commits and diff a PR description is written from",
    command_factory=lambda: describe_command,
)
