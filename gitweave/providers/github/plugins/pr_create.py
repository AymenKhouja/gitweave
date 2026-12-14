"""PR create command for GitHub provider.

This module provides the `gitweave pr create` command for creating PRs
across multiple repositories with automatic cross-linking.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import click
from rich.progress import Progress, SpinnerColumn, TextColumn

from gitweave.cli.context import err_console, pass_context
from gitweave.cli.helpers import console, gitweave_error_handler
from gitweave.core.exceptions import BranchNotFoundError
from gitweave.plugins.helpers import command_to_plugin
from gitweave.providers.github.plugins.shared import (
    display_pr_results,
    get_repo_summary,
    load_summaries_file,
    prompt_interactive_summary,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from gitweave.cli import WorkspaceContext
    from gitweave.integrations.reviewers import GhRunner, ReviewerSuggestion
    from gitweave.providers.github.data_types import PRInfo


# =============================================================================
# Reviewer suggestions and knowledge risk, from the quire wiki
# =============================================================================


def plan_reviewers(
    ctx: WorkspaceContext,
    repos: Sequence[str],
    base: str,
    *,
    gh: GhRunner | None = None,
) -> dict[str, ReviewerSuggestion] | None:
    """Suggest reviewers for each repo's PR from the wiki; None without a wiki.

    Looks commits up on GitHub, so only call it for ``--reviewers auto``.
    Never fails PR creation: a problem is printed and means no suggestions.
    """
    from gitweave.cli.commands.wiki import workspace_wiki_dir
    from gitweave.integrations.reviewers import (
        LoginResolver,
        git_identity,
        run_gh,
        suggest_reviewers,
    )
    from gitweave.integrations.wiki import load_wiki

    wiki_path = workspace_wiki_dir(ctx)
    wiki = load_wiki(wiki_path)
    if wiki is None:
        return None
    if not repos:
        return {}
    settings = ctx.config.quire
    console.print("[dim]Looking up reviewers on GitHub...[/dim]")
    resolver = LoginResolver(ctx.git_ops.repos_dir, wiki_path / ".logins.json", gh or run_gh)
    try:
        me = resolver.current_login(repos[0])
        plans = {}
        for repo in repos:
            base_ref = ctx.git_ops.resolve_base_ref(repo, base)
            changed = ctx.git_ops.changed_files_not_in_base(repo, base_ref)
            plans[repo] = suggest_reviewers(
                repo,
                changed,
                wiki,
                resolver,
                settings.people,
                exclude=me,
                top_n=settings.reviewers,
                author=git_identity(ctx.git_ops.repos_dir / repo),
            )
    except Exception as e:
        err_console.print(f"Could not look up reviewers: {e}", style="yellow", markup=False)
        return {}
    return plans


def wiki_notes(ctx: WorkspaceContext, repos: Sequence[str], base: str) -> dict[str, str] | None:
    """Per repo, the wiki sections for its PR body (``--wiki-notes``).

    "Same idea elsewhere" names the same idea in other repos; "Knowledge risk"
    names ideas only one person has committed to, from the live git log. Uses
    local git only, no GitHub.

    Returns:
        The sections by repo (repos with none are left out), or None without a wiki.
        Any git problem means no sections.
    """
    from gitweave.cli.commands.wiki import workspace_wiki_dir
    from gitweave.integrations.reviewers import sole_owner_lines
    from gitweave.integrations.wiki import load_wiki, same_idea_section

    wiki = load_wiki(workspace_wiki_dir(ctx))
    if wiki is None:
        return None
    notes = {}
    try:
        for repo in repos:
            changed = ctx.git_ops.changed_files_not_in_base(
                repo, ctx.git_ops.resolve_base_ref(repo, base)
            )
            pages = wiki.pages_for_files(repo, changed)
            sections = [
                same_idea_section(pages, wiki),
                knowledge_risk_section(sole_owner_lines(ctx.git_ops.repos_dir / repo, pages)),
            ]
            if text := "\n\n".join(section for section in sections if section):
                notes[repo] = text
    except Exception as e:
        err_console.print(f"Could not build wiki notes: {e}", style="yellow", markup=False)
        return {}
    return notes


def knowledge_risk_section(lines: Sequence[str]) -> str:
    """The PR-body section naming ideas only one person has worked on, or ""."""
    if not lines:
        return ""
    return "### Knowledge risk\n" + "\n".join(f"- {line}" for line in lines)


def _print_wiki_notes(notes: Mapping[str, str] | None) -> None:
    """Show the wiki sections that will be added to each PR body, before the prompt."""
    if notes is None:
        console.print(f"No wiki notes: {_no_wiki_hint()}.", style="yellow", markup=False)
        return
    if not notes:
        console.print("[dim]No wiki notes for these changes.[/dim]")
        return
    for repo, text in notes.items():
        console.print(f"\n[bold]Added to the {repo} PR description:[/bold]")
        console.print(text, markup=False, highlight=False)


def _no_wiki_hint() -> str:
    """What to do when there is no wiki to read: install quire, or build the wiki."""
    from gitweave.core.exceptions import QUIRE_INSTALL_SPEC
    from gitweave.integrations.quire import quire_available

    if not quire_available():
        return f"the wiki needs quire: pip install '{QUIRE_INSTALL_SPEC}'"
    return "run `gitweave wiki build` first"


def reviewer_notice(
    plans: Mapping[str, ReviewerSuggestion] | None, *, auto: bool
) -> str | None:
    """A warning when --reviewers auto was asked for but found no one.

    ``plans`` is None without a wiki. An empty mapping means the lookup failed,
    and plan_reviewers already said why.
    """
    if not auto:
        return None
    if plans is None:
        return f"No reviewers suggested: {_no_wiki_hint()}."
    if plans and not any(plan.logins or plan.unmatched for plan in plans.values()):
        return "No reviewers found for the changed files."
    return None


def _print_reviewer_plans(plans: Mapping[str, ReviewerSuggestion]) -> None:
    for repo, plan in plans.items():
        if plan.logins:
            console.print(
                f"  {repo}: Will request reviews from {', '.join(plan.logins)}", markup=False
            )
        if plan.unmatched:
            console.print(
                f"  {repo}: also worked on this code (no GitHub login known): "
                f"{', '.join(plan.unmatched)}",
                style="dim",
                markup=False,
            )


def request_reviews(
    ctx: WorkspaceContext,
    prs: Mapping[str, PRInfo],
    plans: Mapping[str, ReviewerSuggestion],
    *,
    gh: GhRunner | None = None,
) -> list[str]:
    """Request reviews on the created PRs; return a warning per repo where gh refused."""
    from gitweave.integrations.reviewers import request_reviewers

    warnings = []
    for repo, pr in prs.items():
        plan = plans.get(repo)
        if plan is None or not plan.logins:
            continue
        repo_path = ctx.git_ops.repos_dir / repo
        if reason := request_reviewers(repo_path, pr.number, plan.logins, gh):
            warnings.append(
                f"{repo}: could not request reviews from {', '.join(plan.logins)}: {reason}"
            )
    return warnings


def _create_prs_simple(
    workspace_ctx: WorkspaceContext,
    repos: list[str],
    repo_summaries: dict[str, tuple[str, str]],
    base: str,
    draft: bool,
) -> dict[str, PRInfo]:
    """Create PRs without cross-linking.

    Args:
        workspace_ctx: The workspace context.
        repos: List of repository names in order.
        repo_summaries: Dictionary mapping repo names to (title, body) tuples.
        base: Base branch.
        draft: Whether to create draft PRs.

    Returns:
        Dictionary mapping repo names to PRInfo objects.
    """
    from gitweave.core.exceptions import PRCreationError

    prs_created: dict[str, PRInfo] = {}

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        for repo in repos:
            task = progress.add_task(f"Creating PR in {repo}...", total=None)
            title, body = repo_summaries[repo]

            try:
                pr = workspace_ctx.github_ops.create_pr(
                    repo_name=repo,
                    title=title,
                    body=body,
                    base=base,
                    draft=draft,
                )
                prs_created[repo] = pr
                progress.update(
                    task,
                    description=f"[green]OK[/green] {repo} [dim](#{pr.number})[/dim]",
                )
            except PRCreationError as e:
                progress.update(
                    task,
                    description=f"[red]FAIL[/red] {repo}: {e.reason}",
                )
            except Exception as e:
                progress.update(
                    task,
                    description=f"[red]FAIL[/red] {repo}: {e}",
                )

    return prs_created


def _create_prs_linked(
    workspace_ctx: WorkspaceContext,
    repos: list[str],
    repo_summaries: dict[str, tuple[str, str]],
    base: str,
    draft: bool,
) -> dict[str, PRInfo]:
    """Create PRs with automatic cross-linking.

    The workflow:
    1. Create first PR in repo A
    2. Create second PR in repo B with link to PR in repo A
    3. Create third PR in repo C with links to both previous PRs
    4. Go back and update earlier PRs to include links to later PRs

    Result: All PRs have a "Related Changes" section listing all other PRs,
    giving reviewers the full picture of multi-repo changes.

    Args:
        workspace_ctx: The workspace context.
        repos: List of repository names in dependency order.
        repo_summaries: Dictionary mapping repo names to (title, body) tuples.
        base: Base branch.
        draft: Whether to create draft PRs.

    Returns:
        Dictionary mapping repo names to PRInfo objects.
    """
    from gitweave.core.exceptions import GitHubError, PRCreationError

    prs_created: dict[str, PRInfo] = {}

    # Phase 1: Create PRs with forward links
    console.print("[dim]Phase 1: Creating PRs...[/dim]")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        for repo in repos:
            task = progress.add_task(f"Creating PR in {repo}...", total=None)
            title, body = repo_summaries[repo]

            try:
                # Format body with links to already-created PRs
                # _format_pr_body is a private method on the concrete GitHubOperations
                # class, but is used intentionally here for cross-linking PRs
                formatted_body = workspace_ctx.github_ops._format_pr_body(  # type: ignore[attr-defined]
                    body, prs_created, workspace_ctx.config.pr_template
                )

                pr = workspace_ctx.github_ops.create_pr(
                    repo_name=repo,
                    title=title,
                    body=formatted_body,
                    base=base,
                    draft=draft,
                )
                prs_created[repo] = pr
                progress.update(
                    task,
                    description=f"[green]OK[/green] {repo} [dim](#{pr.number})[/dim]",
                )

            except PRCreationError as e:
                progress.update(
                    task,
                    description=f"[red]FAIL[/red] {repo}: {e.reason}",
                )
            except Exception as e:
                progress.update(
                    task,
                    description=f"[red]FAIL[/red] {repo}: {e}",
                )

    # Phase 2: Update earlier PRs with links to later PRs
    if len(prs_created) > 1:
        console.print("\n[dim]Phase 2: Adding cross-links to earlier PRs...[/dim]")

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            # Update all PRs except the last one (which already has all links)
            pr_list = list(prs_created.items())
            for repo, pr_info in pr_list[:-1]:
                task = progress.add_task(f"Updating {repo}...", total=None)
                _, body = repo_summaries[repo]

                try:
                    # Create links to all OTHER PRs
                    other_prs = {
                        name: info for name, info in prs_created.items() if name != repo
                    }
                    # _format_pr_body is a private method on the concrete GitHubOperations
                    # class, but is used intentionally here for cross-linking PRs
                    new_body = workspace_ctx.github_ops._format_pr_body(  # type: ignore[attr-defined]
                        body, other_prs, workspace_ctx.config.pr_template
                    )

                    workspace_ctx.github_ops.update_pr_body(repo, pr_info.number, new_body)
                    progress.update(
                        task,
                        description=(
                            f"[green]OK[/green] {repo} "
                            f"[dim](linked to {len(other_prs)} PRs)[/dim]"
                        ),
                    )

                except GitHubError as e:
                    # Don't fail the whole operation if updating links fails
                    progress.update(
                        task,
                        description=(
                            f"[yellow]![/yellow] {repo}: Could not update links - {e}"
                        ),
                    )
                except Exception as e:
                    progress.update(
                        task,
                        description=f"[yellow]![/yellow] {repo}: {e}",
                    )

    return prs_created


def _select_pr_candidates(
    ctx: WorkspaceContext, base: str
) -> tuple[list[str], list[str], list[str], list[str]]:
    """Pick the registered repos whose current branch has work not on ``base`` yet.

    Only repos in the registry are considered, not every git folder in repos/.
    A branch is treated as already landed when GitHub has a merged PR whose
    head is the branch's current commit, or, failing that, when every change
    on the branch is already present on the fetched base branch.

    Args:
        ctx: Workspace context.
        base: Base branch name.

    Returns:
        ``(candidates, skipped, no_base, errors)``: repos to open PRs for,
        "repo (branch)" labels for branches with nothing new, repos that have
        no ``base`` branch at all, and one message per repo that could not be
        compared.
    """
    candidates: list[str] = []
    skipped: list[str] = []
    no_base: list[str] = []
    errors: list[str] = []

    for repo_name in sorted(ctx.config.repos):
        if not (ctx.git_ops.repos_dir / repo_name / ".git").exists():
            continue  # registered but not cloned
        try:
            branch = ctx.git_ops.get_current_branch(repo_name)
            if branch == base:
                continue
            if ctx.git_ops.has_uncommitted_changes(repo_name):
                # Keep it, so the uncommitted-changes check below reports it
                candidates.append(repo_name)
                continue
            if ctx.git_ops.get_head_sha(repo_name) in ctx.github_ops.get_merged_pr_heads(
                repo_name, branch
            ):
                skipped.append(f"{repo_name} ({branch})")
                continue
            if not ctx.git_ops.has_unmerged_changes(repo_name, base):
                skipped.append(f"{repo_name} ({branch})")
                continue
            candidates.append(repo_name)
        except BranchNotFoundError:
            no_base.append(repo_name)
        except Exception as e:  # report, don't silently drop a repo from the PR set
            errors.append(f"{repo_name}: could not compare with '{base}': {e}")

    return candidates, skipped, no_base, errors


@click.command(name="create")
@click.option("--title", "-t", help="PR title (will prompt if not provided).")
@click.option("--body", "-b", help="PR description (will prompt if not provided).")
@click.option("--base", default="main", help="Base branch (default: main).")
@click.option("--draft", is_flag=True, help="Create as draft PR.")
@click.option("--atomic", is_flag=True, help="All-or-nothing PR creation.")
@click.option(
    "--no-link", is_flag=True, help="Do not add cross-links to other PRs."
)
@click.option(
    "--summaries-file",
    "-s",
    type=click.Path(exists=True),
    help="YAML file with per-repo titles and bodies.",
)
@click.option(
    "--interactive",
    "-i",
    is_flag=True,
    help="Interactively prompt for title/body for each repo.",
)
@click.option(
    "--reviewers",
    type=click.Choice(["auto"]),
    default=None,
    help="auto: request reviews from the people who wrote the changed code "
    "(from the quire wiki and GitHub).",
)
@click.option(
    "--wiki-notes",
    "wiki_notes_on",
    is_flag=True,
    help="Add 'Same idea elsewhere' and 'Knowledge risk' sections from the quire wiki "
    "to each PR description (shown before you confirm).",
)
@pass_context
@gitweave_error_handler
def create_command(
    ctx: WorkspaceContext,
    title: str | None,
    body: str | None,
    base: str,
    draft: bool,
    atomic: bool,
    no_link: bool,
    summaries_file: str | None,
    interactive: bool,
    reviewers: str | None,
    wiki_notes_on: bool,
) -> None:
    """Create PRs in all modified repositories with cross-linking.

    Creates PRs across all modified repositories in dependency order and adds
    cross-links, so reviewers can see the whole multi-repo change.

    Per-repository customization options:

    \b
    --summaries-file  Load titles/bodies from YAML file:
        default:
          title: "feat: add feature"
          body: "Default description"
        repos:
          ml-models:
            title: "feat: add model endpoint"
            body: "Adds new inference endpoint"

    \b
    --interactive     Prompt for title/body for each repo individually

    \b
    Examples:
        gitweave pr create

        gitweave pr create --title "Add auth" --body "Implements PROJ-123"

        gitweave pr create --summaries-file summaries.yaml

        gitweave pr create --interactive

        gitweave pr create --atomic --draft

        gitweave pr create --reviewers auto --wiki-notes
    """
    # Load summaries file if provided
    summaries: dict[str, dict[str, str]] = {}
    if summaries_file:
        summaries = load_summaries_file(summaries_file)
        console.print(f"[green]Loaded summaries from:[/green] {summaries_file}")
        if "repos" in summaries:
            console.print(
                f"[dim]  Per-repo summaries defined for: "
                f"{', '.join(summaries['repos'].keys())}[/dim]"
            )
        console.print()

    # Validate options
    if summaries_file and interactive:
        console.print(
            "[yellow]Warning:[/yellow] Both --summaries-file and --interactive "
            "provided. Using summaries file, interactive mode will fill in "
            "missing repos."
        )
        console.print()

    # 1. Check gh CLI first: candidate selection already asks GitHub for merged PRs
    if not ctx.github_ops.check_gh_installed():
        err_console.print("[red]Error:[/red] GitHub CLI (gh) is not installed.")
        console.print("Install it from: [cyan]https://cli.github.com/[/cyan]")
        sys.exit(1)

    if not ctx.github_ops.check_gh_auth():
        err_console.print("[red]Error:[/red] gh is not signed in, or `gh auth status` failed.")
        console.print("Run: [cyan]gh auth status[/cyan] to see why, or [cyan]gh auth login[/cyan]")
        sys.exit(1)

    # 2. Get repos whose branch has work that isn't on the base branch yet
    candidate_repos, already_merged, no_base, compare_errors = _select_pr_candidates(ctx, base)

    if already_merged:
        console.print(
            "[dim]Skipping branches with nothing new compared to "
            f"{base}: {', '.join(already_merged)}[/dim]"
        )

    if no_base and not candidate_repos and not already_merged and not compare_errors:
        err_console.print(
            f"[red]Error:[/red] None of these repos has a '{base}' branch: "
            f"{', '.join(no_base)}. Check --base."
        )
        sys.exit(1)

    if no_base:
        console.print(
            f"[yellow]Skipping repositories with no '{base}' branch:[/yellow] "
            f"{', '.join(no_base)}"
        )

    if compare_errors:
        console.print("\n[red]Error:[/red] Could not check these repositories:")
        for message in compare_errors:
            console.print(f"  [red]*[/red] {message}")
        sys.exit(1)

    if not candidate_repos:
        console.print(
            "[yellow]No repositories with feature branches found.[/yellow]"
        )
        console.print(
            "[dim]Hint: Create a branch with 'gitweave branch <name>' first.[/dim]"
        )
        return

    # 3. Validate branches are ready for PR (committed and pushed)
    console.print("\n[cyan]Validating branches are ready for PR...[/cyan]")

    uncommitted_repos: list[str] = []
    unpushed_repos: list[str] = []
    ready_repos: list[str] = []

    for repo in candidate_repos:
        # Check for uncommitted changes
        if ctx.git_ops.has_uncommitted_changes(repo):
            uncommitted_repos.append(repo)
            continue

        # Check if branch is pushed to remote
        try:
            branch = ctx.git_ops.get_current_branch(repo)
            if not ctx.git_ops.has_remote_branch(repo, branch):
                unpushed_repos.append(repo)
                continue
        except Exception:
            unpushed_repos.append(repo)
            continue

        ready_repos.append(repo)

    # Report uncommitted changes
    if uncommitted_repos:
        console.print(
            "\n[red]Error:[/red] The following repositories have "
            "uncommitted changes:"
        )
        for repo in uncommitted_repos:
            status = ctx.git_ops.get_status(repo)
            console.print(
                f"  [red]*[/red] {repo} [dim]({len(status.modified_files)} "
                f"modified, {len(status.untracked_files)} untracked)[/dim]"
            )
        console.print("\nCommit your changes first:")
        console.print('  [cyan]gitweave commit -m "Your commit message" -a[/cyan]')

    # Report unpushed branches
    if unpushed_repos:
        console.print(
            "\n[red]Error:[/red] The following repositories have not been pushed:"
        )
        for repo in unpushed_repos:
            try:
                branch = ctx.git_ops.get_current_branch(repo)
                console.print(f"  [red]*[/red] {repo} [dim](branch: {branch})[/dim]")
            except Exception:
                console.print(f"  [red]*[/red] {repo}")
        console.print("\nPush your changes first:")
        console.print("  [cyan]gitweave push -u[/cyan]")

    # Exit if there are issues
    if uncommitted_repos or unpushed_repos:
        sys.exit(1)

    if not ready_repos:
        console.print(
            "[yellow]No repositories are ready for PR creation.[/yellow]"
        )
        return

    console.print(
        f"[green]All {len(ready_repos)} repositories are ready for "
        f"PR creation.[/green]"
    )

    modified_repos = ready_repos

    console.print(
        f"\n[bold]Found {len(modified_repos)} repositories to create PRs:[/bold]"
    )
    for repo in modified_repos:
        # Show current branch for each repo
        try:
            branch = ctx.git_ops.get_current_branch(repo)
            console.print(f"  [cyan]*[/cyan] {repo} [dim](branch: {branch})[/dim]")
        except Exception:
            console.print(f"  [cyan]*[/cyan] {repo}")
    console.print()

    # 4. Validate all repos can create PRs (especially important for atomic mode)
    console.print("[cyan]Validating GitHub repositories...[/cyan]")
    validation_results: dict[str, tuple[bool, str | None]] = {}
    validation_failed = False

    for repo in modified_repos:
        can_create, error = ctx.github_ops.can_create_pr(repo)
        validation_results[repo] = (can_create, error)
        if can_create:
            console.print(f"  [green]OK[/green] {repo}")
        else:
            console.print(f"  [red]FAIL[/red] {repo}: {error}")
            validation_failed = True

    if validation_failed:
        if atomic:
            console.print(
                "\n[red]Validation failed. Fix errors above and try again.[/red]"
            )
            console.print(
                "[dim]Hint: Push your branches with "
                "'git push -u origin <branch>'[/dim]"
            )
            sys.exit(1)
        else:
            # Filter to only repos that can create PRs
            valid_repos = [r for r, (ok, _) in validation_results.items() if ok]
            if not valid_repos:
                console.print(
                    "\n[red]No repositories can create PRs. "
                    "Fix errors above.[/red]"
                )
                sys.exit(1)
            console.print(
                f"\n[yellow]Warning:[/yellow] Skipping "
                f"{len(modified_repos) - len(valid_repos)} "
                "repositories with errors."
            )
            modified_repos = valid_repos

    console.print()

    # 5. Build per-repo summaries
    repo_summaries: dict[str, tuple[str, str]] = {}

    if interactive and not summaries_file:
        # Pure interactive mode: prompt for each repo
        console.print(
            "[bold]Interactive mode: Configure PR for each repository[/bold]"
        )
        for repo in modified_repos:
            branch = ctx.git_ops.get_current_branch(repo)
            repo_title, repo_body = prompt_interactive_summary(repo, branch)
            if not repo_title:
                err_console.print(f"[red]Error:[/red] Title is required for {repo}")
                sys.exit(1)
            repo_summaries[repo] = (repo_title, repo_body)
    elif summaries_file:
        # Use summaries file, with optional interactive fallback
        for repo in modified_repos:
            repo_title, repo_body = get_repo_summary(repo, summaries, title, body)
            if not repo_title:
                if interactive:
                    # Interactive fallback for repos not in summaries
                    console.print(
                        f"[yellow]No summary for {repo} in file, "
                        f"prompting...[/yellow]"
                    )
                    branch = ctx.git_ops.get_current_branch(repo)
                    repo_title, repo_body = prompt_interactive_summary(
                        repo, branch
                    )
                    if not repo_title:
                        err_console.print(
                            f"[red]Error:[/red] Title is required for {repo}"
                        )
                        sys.exit(1)
                else:
                    err_console.print(
                        f"[red]Error:[/red] No title found for {repo} "
                        f"in summaries file"
                    )
                    console.print(
                        "[dim]Add the repo to the summaries file or "
                        "use --interactive[/dim]"
                    )
                    sys.exit(1)
            repo_summaries[repo] = (repo_title, repo_body)
    else:
        # Standard mode: use single title/body for all repos
        if not title:
            title = click.prompt("PR Title")
        if not body:
            body = click.prompt(
                "PR Description (optional, press Enter to skip)",
                default="",
                show_default=False,
            )
        for repo in modified_repos:
            repo_summaries[repo] = (title, body)

    # 6. Sort repos by dependency order
    sorted_repos = ctx.config.topological_sort(modified_repos)

    # Reviewers (GitHub lookups) and wiki sections, only when asked for
    auto_reviewers = reviewers == "auto"
    reviewer_plans = plan_reviewers(ctx, sorted_repos, base) if auto_reviewers else {}
    notes = wiki_notes(ctx, sorted_repos, base) if wiki_notes_on else None
    # Wiki sections go at the end of each description, before the cross-links
    # that _format_pr_body adds (it rebuilds those when linking the PRs).
    for repo, extra in (notes or {}).items():
        repo_title, repo_body = repo_summaries[repo]
        repo_summaries[repo] = (repo_title, f"{repo_body}\n\n{extra}".lstrip())

    console.print("\n[bold cyan]Creating PRs in dependency order:[/bold cyan]")
    console.print(f"  {' -> '.join(sorted_repos)}")

    # Show per-repo titles if using per-repo summaries
    if summaries_file or interactive:
        console.print()
        console.print("[bold]PR titles per repository:[/bold]")
        for repo in sorted_repos:
            repo_title, _ = repo_summaries[repo]
            console.print(f"  [cyan]*[/cyan] {repo}: [dim]{repo_title}[/dim]")

    if notice := reviewer_notice(reviewer_plans, auto=auto_reviewers):
        console.print(notice, style="yellow", markup=False)
    _print_reviewer_plans(reviewer_plans or {})
    if wiki_notes_on:
        _print_wiki_notes(notes)
    console.print()

    # 7. Confirm
    if not click.confirm("Proceed with PR creation?"):
        console.print("[yellow]Cancelled.[/yellow]")
        return

    console.print()

    # 8. Create PRs with or without cross-linking
    if no_link:
        prs_created = _create_prs_simple(
            ctx, sorted_repos, repo_summaries, base, draft
        )
    else:
        # Create PRs, then go back and cross-link them
        prs_created = _create_prs_linked(
            ctx, sorted_repos, repo_summaries, base, draft
        )

    # 9. Display results
    display_pr_results(prs_created, no_link)
    if len(prs_created) < len(sorted_repos):
        sys.exit(1)

    if auto_reviewers:
        for warning in request_reviews(ctx, prs_created, reviewer_plans or {}):
            console.print(warning, style="yellow", markup=False)


plugin = command_to_plugin(
    name="create",
    description="Create PRs with cross-linking",
    command_factory=lambda: create_command,
)


__all__ = ["plugin"]
