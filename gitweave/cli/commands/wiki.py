"""`gitweave wiki`: a wiki of the workspace's repositories, built by quire.

quire (github.com/Heni-Loukil/quire), by Heni Loukil, reads the code and git
history of every repository and writes an interlinked Markdown wiki and a
graph of who built what. These commands run it on the workspace's ``repos/``
folder and keep the result in ``.workspace/wiki``.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Any

import click
from rich.markup import escape

from gitweave.cli.context import err_console, pass_context
from gitweave.cli.helpers import console, gitweave_error_handler
from gitweave.core.config import QUIRE_PROVIDERS
from gitweave.core.exceptions import GitWeaveError
from gitweave.integrations import quire as quire_adapter
from gitweave.integrations.quire import QUIRE_CREDIT

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from gitweave.cli.context import WorkspaceContext
    from gitweave.core.config import QuireSettings

__all__ = [
    "prepare_quire",
    "quire_model_options",
    "refresh_wiki_after_sync",
    "settings_from_options",
    "wiki_group",
    "workspace_wiki_dir",
]


def quire_model_options[F: Callable[..., Any]](func: F) -> F:
    """Add the model options (--provider, --model, --host, --num-ctx) to a command."""
    options = [
        click.option(
            "--provider",
            type=click.Choice(QUIRE_PROVIDERS),
            default=None,
            help="Model provider (default from registry.yaml, else ollama). "
            "Anything but ollama sends code to that provider. anthropic, gemini and "
            "openai need their SDK (pip install anthropic, google-genai or openai); "
            "claude-code needs the `claude` CLI.",
        ),
        click.option(
            "--model",
            default=None,
            help="Model name (default per provider; openai has none, so it needs --model).",
        ),
        click.option("--host", default=None, help="Where Ollama runs."),
        click.option(
            "--num-ctx", "num_ctx", type=int, default=None, help="Ollama context size, in tokens."
        ),
    ]
    for option in reversed(options):
        func = option(func)
    return func


def settings_from_options(
    base: QuireSettings,
    *,
    provider: str | None = None,
    model: str | None = None,
    host: str | None = None,
    num_ctx: int | None = None,
) -> QuireSettings:
    """Return ``base`` with every option that was given on the command line applied."""
    settings = base
    if provider is not None:
        settings = dataclasses.replace(settings, provider=provider)
    if model is not None:
        settings = dataclasses.replace(settings, model=model)
    if host is not None:
        settings = dataclasses.replace(settings, host=host)
    if num_ctx is not None:
        settings = dataclasses.replace(settings, num_ctx=num_ctx)
    return settings


def workspace_wiki_dir(ctx: WorkspaceContext) -> Path:
    """Return the workspace's wiki folder."""
    return quire_adapter.wiki_dir(ctx.config_manager.workspace_root)


def prepare_quire(
    ctx: WorkspaceContext,
    *,
    probe: bool,
    base: QuireSettings | None = None,
    provider: str | None = None,
    model: str | None = None,
    host: str | None = None,
    num_ctx: int | None = None,
) -> QuireSettings:
    """Check quire is installed, merge settings, print the privacy note, probe the model.

    Args:
        ctx: The workspace context.
        probe: Whether to check the model answers before going on.
        base: Settings the options apply to. Defaults to the registry's.
        provider: --provider, if given.
        model: --model, if given.
        host: --host, if given.
        num_ctx: --num-ctx, if given.

    Returns:
        The settings to use.

    Raises:
        QuireNotInstalledError: If quire is not installed.
        QuireProviderUnavailableError: If the provider's SDK, binary or model name is missing.
        QuireModelUnavailableError: If ``probe`` and Ollama does not answer.
    """
    quire_adapter.require_quire()
    settings = settings_from_options(
        base or ctx.config.quire, provider=provider, model=model, host=host, num_ctx=num_ctx
    )
    quire_adapter.check_provider(settings)
    notice = quire_adapter.hosted_provider_notice(settings)
    if notice:
        # stderr: stdout may be a description being redirected to a file
        err_console.print(notice, style="yellow", markup=False)
    if probe:
        quire_adapter.check_model_reachable(settings)
    return settings


def _require_wiki(wiki: Path) -> None:
    if not (wiki / "concepts").is_dir():
        raise GitWeaveError(
            f"No wiki at {wiki}.",
            suggestion="Run `gitweave wiki build` first.",
        )


@click.group(name="wiki", epilog=QUIRE_CREDIT)
def wiki_group() -> None:
    """A wiki and knowledge graph of the workspace's repositories."""


def _print_build_line(line: str) -> None:
    """Print one line of quire's build output, except where the wiki went: we say that last."""
    if not line.lower().startswith("wiki written to"):
        console.print(line, markup=False, highlight=False)


@wiki_group.command(name="build", epilog=QUIRE_CREDIT)
@click.option("--full", is_flag=True, help="Rebuild every repository, not only changed ones.")
@quire_model_options
@pass_context
@gitweave_error_handler
def build_command(
    ctx: WorkspaceContext,
    full: bool,
    provider: str | None,
    model: str | None,
    host: str | None,
    num_ctx: int | None,
) -> None:
    """Build or update the wiki in .workspace/wiki.

    Only repositories with new commits are written again, so a rebuild with
    nothing new is quick. Without --provider, it uses the provider and model
    the wiki was last built with, so one wiki is written by one model, unless
    registry.yaml's provider or model was changed since then.
    """
    wiki = workspace_wiki_dir(ctx)
    # --provider starts from the registry: the recorded model belongs to another provider
    base = ctx.config.quire if provider else _last_build_settings(ctx, wiki)
    settings = prepare_quire(
        ctx, probe=True, base=base, provider=provider, model=model, host=host, num_ctx=num_ctx
    )
    if not full:
        _note_model_change(wiki, settings)
    quire_adapter.build_wiki(
        ctx.config_manager.get_repos_path(),
        wiki,
        quire_adapter.make_client(settings),
        full=full,
        report=_print_build_line,
    )
    # sync's refresh reuses this provider and model, so one wiki is written by one model
    quire_adapter.save_build_settings(wiki, settings, registry=ctx.config.quire)
    console.print(f"[green]Wiki written to[/green] {escape(str(wiki))}", soft_wrap=True)


@wiki_group.command(name="view", epilog=QUIRE_CREDIT)
@click.option("--no-open", is_flag=True, help="Write graph.html without opening it.")
@pass_context
@gitweave_error_handler
def view_command(ctx: WorkspaceContext, no_open: bool) -> None:
    """Write the wiki's graph viewer (graph.html) and open it."""
    quire_adapter.require_quire()
    wiki = workspace_wiki_dir(ctx)
    _require_wiki(wiki)
    page = quire_adapter.view_wiki(wiki)
    console.print(f"Graph written to {page}", markup=False, highlight=False, soft_wrap=True)
    if not no_open:
        click.launch(str(page))


@wiki_group.command(name="ask", epilog=QUIRE_CREDIT)
@click.argument("question")
@click.option("--trace", is_flag=True, help="Print each step the agent took.")
@quire_model_options
@pass_context
@gitweave_error_handler
def ask_command(
    ctx: WorkspaceContext,
    question: str,
    trace: bool,
    provider: str | None,
    model: str | None,
    host: str | None,
    num_ctx: int | None,
) -> None:
    """Answer a question from the wiki and the code, with checked citations."""
    quire_adapter.require_quire()
    wiki = workspace_wiki_dir(ctx)
    _require_wiki(wiki)
    settings = prepare_quire(
        ctx, probe=True, provider=provider, model=model, host=host, num_ctx=num_ctx
    )
    result = quire_adapter.ask_wiki(wiki, question, quire_adapter.make_client(settings))
    if trace:
        for step in result.trace:
            console.print(f"  . {step}", style="dim", markup=False, highlight=False)
        console.print()
    console.print(result.text, markup=False, highlight=False)
    console.print()
    if result.pages:
        console.print(f"pages: {', '.join(result.pages)}", markup=False, highlight=False)
    if result.code:
        console.print(f"code:  {', '.join(result.code)}", markup=False, highlight=False)
    for citation in result.unverified:
        console.print(
            f"warning: {citation} is cited but was never opened",
            style="yellow",
            markup=False,
            highlight=False,
        )


# quire's lines that it prints on every build, changed or not
_ROUTINE_PREFIXES = ("found ", "wiki written to", "open ")
_ROUTINE_PARTS = ("committer names", "unchanged since the last build")


class _RebuildReporter:
    """Show quire's progress only when it rewrites something with the model.

    A sync with nothing new stays quiet; one that rebuilds a repo (minutes on
    a laptop GPU) says so, so the user doesn't take it for a hang.
    """

    def __init__(self) -> None:
        self.started = False

    def __call__(self, line: str) -> None:
        if line.startswith(_ROUTINE_PREFIXES) or any(p in line for p in _ROUTINE_PARTS):
            return
        if not self.started:
            console.print(
                "Updating the wiki: the model rewrites repos with new commits...", style="dim"
            )
            self.started = True
        console.print(f"  {line}", style="dim", markup=False, highlight=False)


def _note_model_change(wiki: Path, settings: QuireSettings) -> None:
    """Say so when this build's model differs from the one the wiki was built with."""
    built_with = quire_adapter.load_build_settings(wiki)
    if built_with is None or built_with == (settings.provider, settings.model):
        return
    before = "/".join(part for part in built_with if part)
    now = "/".join(part for part in (settings.provider, settings.model) if part)
    console.print(
        f"The wiki was built with {before}, this build uses {now}. Repos without new "
        "commits keep their old pages: add --full to rewrite them all.",
        style="dim",
        markup=False,
        highlight=False,
    )


def _last_build_settings(ctx: WorkspaceContext, wiki: Path) -> QuireSettings:
    """The registry's settings with the provider and model of the wiki's last build.

    The registry's own wins when it was edited after that build.
    """
    settings = ctx.config.quire
    built_with = quire_adapter.load_build_settings(wiki, registry=settings)
    if built_with is None:
        return settings
    provider, model = built_with
    return dataclasses.replace(settings, provider=provider, model=model)


def refresh_wiki_after_sync(ctx: WorkspaceContext) -> str | None:
    """Bring the wiki up to date after a sync, if there is one.

    It uses the provider and model the wiki was last built with. Only a local
    (ollama) wiki is refreshed: a hosted provider would get the new code on
    every sync, so then a one-line note says how to update it by hand.

    Never fails the sync: quire missing or no wiki means nothing to do, and
    any other problem comes back as a one-line warning.

    Args:
        ctx: The workspace context.

    Returns:
        A warning to print, or None.
    """
    wiki = workspace_wiki_dir(ctx)
    if not (wiki / "concepts").is_dir() or not quire_adapter.quire_available():
        return None
    settings = _last_build_settings(ctx, wiki)
    if settings.provider != "ollama":
        console.print(
            f"The wiki may be out of date: it was built with {settings.provider}, and sync "
            "refreshes only an ollama wiki, so no code leaves this machine. "
            "Run `gitweave wiki build` to update it.",
            style="dim",
            markup=False,
            highlight=False,
        )
        return None
    try:
        quire_adapter.check_model_reachable(settings)
        quire_adapter.build_wiki(
            ctx.config_manager.get_repos_path(),
            wiki,
            quire_adapter.make_client(settings),
            full=False,
            report=_RebuildReporter(),
        )
    except Exception as e:
        reason = e.message if isinstance(e, GitWeaveError) else str(e)
        return f"wiki not updated: {reason}"
    console.print("Wiki updated.", style="dim")
    return None
