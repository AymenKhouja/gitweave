"""Suggest command for gitweave CLI.

This module provides the suggest command for repository suggestion based on task descriptions.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import click
from rich.markup import escape

from gitweave.cli.commands.wiki import prepare_quire, quire_model_options, workspace_wiki_dir
from gitweave.cli.context import pass_context
from gitweave.cli.helpers import gitweave_error_handler
from gitweave.core.exceptions import GitWeaveError
from gitweave.detector import Reason, ReasonKind, RepoSuggestionEngine
from gitweave.integrations import quire as quire_adapter
from gitweave.integrations.wiki import load_wiki

if TYPE_CHECKING:
    from gitweave.cli.context import WorkspaceContext
    from gitweave.core.config import QuireSettings
    from gitweave.integrations.wiki import Wiki


@click.command()
@click.argument("task_description", nargs=-1, required=True)
@click.option(
    "--min-confidence",
    type=float,
    default=0.1,
    help="Minimum confidence threshold (0.0 to 1.0).",
)
@click.option(
    "--all",
    "show_all",
    is_flag=True,
    help="Show all suggestions (no minimum threshold).",
)
@click.option(
    "--deep",
    is_flag=True,
    help="Also ask quire's agent, which reads the wiki and the code (needs a model).",
)
@quire_model_options
@pass_context
@gitweave_error_handler
def suggest(
    ctx: WorkspaceContext,
    task_description: tuple[str, ...],
    min_confidence: float,
    show_all: bool,
    deep: bool,
    provider: str | None,
    model: str | None,
    host: str | None,
    num_ctx: int | None,
) -> None:
    """Suggest which repositories might need changes for a task.

    Analyzes the task description and suggests repositories based on
    keyword matching and dependency relationships. This helps identify
    the scope of multi-repo changes early in the development process.

    The suggestion engine uses several strategies:

    \b
    1. KEYWORD MATCHING - Matches against configured suggestion_rules
    2. REPO MENTIONS - Detects explicit repository names in description
    3. DEPENDENCY INFERENCE - Suggests dependents of matched repositories
    4. WIKI MATCHING - Compares the task with what each repo's code does,
       from the quire wiki (after `gitweave wiki build`)

    Confidence scores indicate how likely a repo needs changes:

    \b
    - 70%+ (green)  - High confidence, almost certainly needs changes
    - 40-69% (yellow) - Medium confidence, likely needs changes
    - <40% (dim)    - Low confidence, might need changes

    Examples:
    \b
        gitweave suggest "add authentication to model endpoint"

        gitweave suggest "fix TPU autoscaling bug in ml-models"

        gitweave suggest "update schema contract" --min-confidence=0.3

        gitweave suggest "refactor deployment" --all
    """
    ctx.initialize()

    # Join task description parts into single string
    description = " ".join(task_description)

    if not description.strip():
        ctx.console.print("[red]Error:[/red] Task description cannot be empty")
        return

    # Display the task being analyzed
    ctx.console.print(f"\n[bold cyan]Task:[/bold cyan] {escape(description)}\n")

    # Apply --all flag
    effective_min_confidence = 0.0 if show_all else min_confidence

    # Validate min_confidence
    if not 0.0 <= effective_min_confidence <= 1.0:
        ctx.console.print(
            f"[red]Error:[/red] min-confidence must be between 0.0 and 1.0, got {min_confidence}"
        )
        return

    # Get suggestions using the engine
    wiki, settings = _wiki_and_settings(
        ctx, deep=deep, provider=provider, model=model, host=host, num_ctx=num_ctx
    )
    engine = RepoSuggestionEngine(ctx.config, wiki=wiki)
    suggestions = engine.suggest(description, min_confidence=effective_min_confidence)
    _print_wiki_part(ctx, description, wiki, settings)

    if not suggestions:
        ctx.console.print("[yellow]No repository suggestions found.[/yellow]")
        ctx.console.print()
        ctx.console.print("[dim]Possible reasons:[/dim]")
        ctx.console.print("  - No keywords matched the task description")
        ctx.console.print("  - No repository names were detected")
        ctx.console.print()
        ctx.console.print(
            "[dim]Tip: Check .workspace/registry.yaml suggestion_rules to add relevant keywords.[/dim]"
        )
        return

    # Display suggestions header
    if show_all:
        ctx.console.print("[cyan]Suggested repositories (showing all):[/cyan]\n")
    else:
        ctx.console.print(
            f"[cyan]Suggested repositories (min confidence: {int(min_confidence * 100)}%):[/cyan]\n"
        )

    # Display each suggestion with appropriate styling
    for suggestion in suggestions:
        confidence_pct = int(suggestion.confidence * 100)

        # Color based on confidence level
        if confidence_pct >= 70:
            color = "green"
            indicator = "[green bold]HIGH[/green bold]"
        elif confidence_pct >= 40:
            color = "yellow"
            indicator = "[yellow]MEDIUM[/yellow]"
        else:
            color = "dim"
            indicator = "[dim]LOW[/dim]"

        # Display repo name and confidence
        ctx.console.print(
            f"  [{color}]{suggestion.repo}[/{color}] "
            f"[bold]({confidence_pct}%)[/bold] {indicator}"
        )

        # Display reasons with indentation
        for reason in suggestion.reasons:
            ctx.console.print(f"    [dim]-[/dim] {_reason_markup(reason)}")

        ctx.console.print()  # Blank line between suggestions

    # Additional context
    ctx.console.print("[dim]" + "-" * 50 + "[/dim]")

    # Check for modified repos that might warrant additional suggestions
    try:
        modified_repos = ctx.git_ops.get_modified_repos()
        if modified_repos:
            additional = engine.suggest_from_changes(modified_repos)
            if additional:
                ctx.console.print()
                ctx.console.print(
                    "[yellow]Note:[/yellow] Based on your current changes, "
                    "you might also need to update:"
                )
                for repo in additional:
                    ctx.console.print(f"  [dim]-[/dim] {repo}")
    except Exception:
        # Don't fail if we can't check modified repos
        pass

    ctx.console.print()
    ctx.console.print(
        "[dim]Tip: If you modify low-level libraries, their dependents may also need updates.[/dim]"
    )
    ctx.console.print(
        "[dim]Use 'gitweave status' to see current repository state.[/dim]"
    )


__all__ = ["suggest"]


def _reason_markup(reason: Reason) -> str:
    """Rich markup for one reason; wiki titles and keywords are escaped, never parsed."""
    subject = escape(reason.subject)
    if reason.kind is ReasonKind.KEYWORD:
        return f"matched keyword: [cyan]{subject}[/cyan]"
    if reason.kind is ReasonKind.MENTION:
        return "[green]mentioned explicitly[/green]"
    if reason.kind is ReasonKind.DEPENDENCY:
        return f"depends on: [blue]{subject}[/blue]"
    return escape(str(reason))


def _print_deep_answer(ctx: WorkspaceContext, description: str, settings: QuireSettings) -> None:
    """Ask quire's agent which repos the task touches, and print its checked answer."""
    repos = ", ".join(sorted(ctx.config.repos))
    question = (
        "Which of these repositories would this task need changes in, and why: "
        f"{description}? Repositories: {repos}."
    )
    result = quire_adapter.ask_wiki(
        workspace_wiki_dir(ctx), question, quire_adapter.make_client(settings)
    )
    ctx.console.print("[bold cyan]quire says:[/bold cyan]")
    ctx.console.print(result.text, markup=False, highlight=False)
    if result.code:
        ctx.console.print(f"code: {', '.join(result.code)}", markup=False, highlight=False)
    for citation in result.unverified:
        ctx.console.print(
            f"warning: {citation} is cited but was never opened",
            style="yellow",
            markup=False,
            highlight=False,
        )
    ctx.console.print()


def _wiki_and_settings(
    ctx: WorkspaceContext,
    *,
    deep: bool,
    provider: str | None,
    model: str | None,
    host: str | None,
    num_ctx: int | None,
) -> tuple[Wiki | None, QuireSettings | None]:
    """Load the wiki; with --deep, also check quire, the wiki and the model are ready.

    Returns:
        The wiki (None without one) and, with --deep, the settings to ask with.

    Raises:
        GitWeaveError: With --deep, if quire, the wiki or the model is missing.
    """
    wiki_path = workspace_wiki_dir(ctx)
    wiki = load_wiki(wiki_path)
    if not deep:
        return wiki, None
    settings = prepare_quire(
        ctx, probe=False, provider=provider, model=model, host=host, num_ctx=num_ctx
    )
    if wiki is None:
        raise GitWeaveError(
            f"No wiki at {wiki_path}.", suggestion="Run `gitweave wiki build` first."
        )
    quire_adapter.check_model_reachable(settings)
    return wiki, settings


def _print_wiki_part(
    ctx: WorkspaceContext,
    description: str,
    wiki: Wiki | None,
    settings: QuireSettings | None,
) -> None:
    """Print quire's answer (--deep), or a tip to build the wiki when quire is installed."""
    if settings is not None:
        _print_deep_answer(ctx, description, settings)
    elif wiki is None and quire_adapter.quire_available():
        ctx.console.print(
            "[dim]Tip: run `gitweave wiki build` so suggest can also match what each "
            "repo's code does.[/dim]\n"
        )
