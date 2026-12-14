"""Adapter for quire (github.com/Heni-Loukil/quire), by Heni Loukil.

quire turns a folder of git repositories into an interlinked wiki and a
knowledge graph of who built what, on a local LLM. This is the only GitWeave
module that imports quire: the functions used are quire internals (v0.1.0), so
keeping them in one place means one file to change when quire's API moves.

quire is optional (``pip install 'gitweave[quire] @
git+https://github.com/AymenKhouja/gitweave.git'``). Every function that needs it
imports it lazily.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from gitweave.core.exceptions import (
    GitWeaveError,
    QuireError,
    QuireModelNotPulledError,
    QuireModelUnavailableError,
    QuireNotInstalledError,
    QuireProviderUnavailableError,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    # Explicit re-export, so other modules can name the type without importing quire.
    from quire.model import ModelClient as ModelClient  # noqa: PLC0414

    from gitweave.core.config import QuireSettings

QUIRE_CREDIT: Final[str] = "Powered by quire (github.com/Heni-Loukil/quire)."
DEFAULT_OLLAMA_MODEL: Final[str] = "qwen3:8b"
# The reachability probe gives up after this long, so a wrong host costs seconds, not minutes.
PROBE_TIMEOUT_SECONDS: Final[float] = 5.0
# In the wiki folder (git-ignored): the provider and model the wiki was last built with.
BUILD_SETTINGS_FILE: Final[str] = ".gitweave-build.json"

# Hosted providers whose SDK quire imports only when chosen:
# provider -> (module to look for, pip package, quire's extra that pulls it)
_PROVIDER_SDKS: Final[dict[str, tuple[str, str, str]]] = {
    "anthropic": ("anthropic", "anthropic", "cloud"),
    "gemini": ("google.genai", "google-genai", "gemini"),
    "openai": ("openai", "openai", "openai"),
}

__all__ = [
    "DEFAULT_OLLAMA_MODEL",
    "PROBE_TIMEOUT_SECONDS",
    "QUIRE_CREDIT",
    "AskResult",
    "ask_wiki",
    "build_wiki",
    "check_model_reachable",
    "check_provider",
    "estimate_tokens",
    "hosted_provider_notice",
    "load_build_settings",
    "make_client",
    "parse_frontmatter",
    "prompt_budget",
    "quire_available",
    "require_quire",
    "save_build_settings",
    "text_stems",
    "view_wiki",
    "wiki_dir",
]


def quire_available() -> bool:
    """Return True if quire can be imported."""
    try:
        importlib.import_module("quire")
    except ImportError:
        return False
    return True


def require_quire() -> None:
    """Raise if quire is not installed.

    Raises:
        QuireNotInstalledError: If quire cannot be imported.
    """
    if not quire_available():
        raise QuireNotInstalledError()


def wiki_dir(workspace_root: Path) -> Path:
    """Return where the workspace's wiki lives: ``.workspace/wiki``."""
    return workspace_root / ".workspace" / "wiki"


def save_build_settings(
    out: Path, settings: QuireSettings, registry: QuireSettings | None = None
) -> None:
    """Record in the wiki folder the provider and model the wiki was built with.

    ``gitweave sync`` and the next ``wiki build`` read it back, so they use the
    same model as the last build rather than the registry's default.

    Args:
        out: The wiki folder.
        settings: The settings the wiki was built with.
        registry: The registry's settings at build time. Kept so an edit to the
            registry made after the build can be told apart from a one-off
            ``--provider``: see ``load_build_settings``.
    """
    data: dict[str, object] = {"provider": settings.provider, "model": settings.model}
    if registry is not None:
        data["registry"] = {"provider": registry.provider, "model": registry.model}
    (out / BUILD_SETTINGS_FILE).write_text(json.dumps(data) + "\n")


def load_build_settings(
    out: Path, registry: QuireSettings | None = None
) -> tuple[str, str | None] | None:
    """The ``(provider, model)`` the wiki was last built with, or None if unknown.

    Args:
        out: The wiki folder.
        registry: The registry's settings now. When given, and the registry's
            provider or model changed since the build, the answer is None: the
            edit is newer than the build, so the registry wins.
    """
    try:
        data = json.loads((out / BUILD_SETTINGS_FILE).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    provider, model = data.get("provider"), data.get("model")
    if not isinstance(provider, str) or not (model is None or isinstance(model, str)):
        return None
    then = data.get("registry")
    if (
        registry is not None
        and isinstance(then, dict)
        and (then.get("provider"), then.get("model")) != (registry.provider, registry.model)
    ):
        return None  # the registry was edited after this build
    return provider, model


def _module_installed(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except ImportError:  # the parent package (``google`` of ``google.genai``) is missing
        return False


def check_provider(settings: QuireSettings) -> None:
    """Fail early, with the fix, if the chosen provider cannot run here.

    Hosted SDKs are quire extras that ``gitweave[quire]`` does not pull in; the
    openai provider has no default model; claude-code runs the ``claude`` CLI.

    Args:
        settings: The workspace's quire settings.

    Raises:
        QuireProviderUnavailableError: If the provider's SDK, binary or model name is missing.
    """
    provider = settings.provider
    if provider == "openai" and not settings.model:
        raise QuireProviderUnavailableError(
            provider,
            "The openai provider needs a model name: it has no default.",
            suggestion="Pass --model (the name your OpenAI-compatible server serves), "
            "or set quire.model in registry.yaml.",
        )
    if provider in _PROVIDER_SDKS:
        module, package, extra = _PROVIDER_SDKS[provider]
        if not _module_installed(module):
            raise QuireProviderUnavailableError(
                provider,
                f"The {provider} provider needs the {package} package "
                f"(quire's `{extra}` extra), which is not installed.",
                suggestion=f"pip install {package}",
            )
    if provider == "claude-code" and shutil.which("claude") is None:
        raise QuireProviderUnavailableError(
            provider,
            "The claude-code provider needs the Claude Code CLI (`claude`), which is not on PATH.",
            suggestion="Install Claude Code (https://claude.com/claude-code) and sign in, "
            "or choose another --provider.",
        )


@contextmanager
def model_errors(what: str = "The model") -> Iterator[None]:
    """Turn a failure mid-run (not signed in, out of memory, HTTP 401) into a QuireError.

    The model call's own errors are plain exceptions, which would otherwise end
    as a traceback on stdout.

    Args:
        what: What failed, for the message. Name the whole step ("The wiki
            build") when the block does more than call the model, so a disk or
            permission error is not blamed on the model.
    """
    try:
        yield
    except GitWeaveError:
        raise
    except Exception as e:
        raise QuireError(f"{what} failed: {e}") from e


def make_client(settings: QuireSettings) -> ModelClient:
    """Build the quire model client the settings describe.

    Args:
        settings: The workspace's quire settings.

    Returns:
        A quire ModelClient.

    Raises:
        QuireProviderUnavailableError: If the provider cannot run (see check_provider).
        QuireError: If quire refuses the settings.
    """
    from quire import model as quire_model

    check_provider(settings)
    try:
        if settings.provider == "ollama":
            return quire_model.make_client(
                "ollama",
                host=settings.host,
                model=settings.model or DEFAULT_OLLAMA_MODEL,
                num_ctx=settings.num_ctx,
            )
        return quire_model.make_client(settings.provider, model=settings.model)
    except ImportError as e:
        # check_provider looks for the SDK; this catches one it could not foresee.
        raise QuireProviderUnavailableError(
            settings.provider,
            f"The {settings.provider} provider cannot load: {e}.",
            suggestion="Install that provider's SDK, or choose another --provider.",
        ) from e
    except (ValueError, FileNotFoundError) as e:
        raise QuireError(
            f"quire cannot use the {settings.provider} provider: {e}.",
            suggestion="Check --provider and --model, or the quire block in registry.yaml.",
        ) from e


def check_model_reachable(settings: QuireSettings) -> None:
    """Fail early if the Ollama server does not answer or lacks the model.

    Hosted providers are not probed: their errors name the problem already.

    Args:
        settings: The workspace's quire settings.

    Raises:
        QuireModelUnavailableError: If Ollama cannot be reached.
        QuireModelNotPulledError: If it answers but the model is not downloaded.
    """
    if settings.provider != "ollama":
        return
    import ollama

    try:
        listing = ollama.Client(host=settings.host, timeout=PROBE_TIMEOUT_SECONDS).list()
    except Exception as e:
        raise QuireModelUnavailableError(settings.host) from e
    wanted = _with_tag(settings.model or DEFAULT_OLLAMA_MODEL)
    pulled = {_with_tag(str(m.model)) for m in getattr(listing, "models", []) or []}
    if wanted not in pulled:
        raise QuireModelNotPulledError(settings.host, wanted)


def _with_tag(model: str) -> str:
    """Ollama reads a model name without a tag as ``<name>:latest``."""
    return model if ":" in model else f"{model}:latest"


def hosted_provider_notice(settings: QuireSettings) -> str | None:
    """Return a privacy note when the provider is not local, else None."""
    if settings.provider == "ollama":
        return None
    return f"Note: provider '{settings.provider}' sends your code to that provider."


def parse_frontmatter(text: str) -> tuple[dict[str, str | list[str]], str]:
    """Split a quire page into its frontmatter fields and its body.

    Args:
        text: The page's full text.

    Returns:
        The fields (strings or lists of strings) and the body. A page without
        frontmatter gives an empty dict.
    """
    from quire import frontmatter

    fields, body = frontmatter.parse(text)
    return dict(fields), str(body)


@dataclass(frozen=True, slots=True)
class AskResult:
    """quire's answer to a question about the workspace.

    Attributes:
        text: The answer.
        pages: Wiki pages it read.
        code: ``file:line`` ranges it opened.
        unverified: Citations in the answer to lines it never opened.
        trace: The steps it took.
    """

    text: str
    pages: tuple[str, ...]
    code: tuple[str, ...]
    unverified: tuple[str, ...]
    trace: tuple[str, ...]


class _KeptPages(list[Any]):
    """An empty page list that quire's pipeline treats as reusable."""

    def __bool__(self) -> bool:
        return True


def _listed_pages(wiki: Path, repo: str) -> list[str]:
    """The concept pages quire's manifest says it wrote for one repository."""
    from quire import assemble

    prefix = f"concepts/{repo}/"
    return [f for f in assemble.read_manifest(wiki).get("files", []) if f.startswith(prefix)]


def build_wiki(
    repos_path: Path,
    out: Path,
    client: ModelClient,
    *,
    full: bool,
    report: Callable[[str], None],
) -> None:
    """Build or update the wiki of the workspace's repositories.

    The wiki folder gets a ``.gitignore`` of ``*`` first, so it is never
    committed by accident: it summarizes code and names its authors.

    Raises:
        QuireError: If the wiki was built from another folder, or there are no repositories.

    Args:
        repos_path: The folder holding the repositories.
        out: The wiki folder.
        client: The model client.
        full: Rebuild every repository, not only new and changed ones.
        report: Receives progress lines.
    """
    from quire import assemble, pipeline

    # quire refuses, through its report alone, to build into a wiki made from
    # another folder (for example after the workspace moved): make that an error.
    previous = assemble.built_from(out)
    if previous and Path(previous).resolve() != repos_path.resolve():
        raise QuireError(
            f"{out} holds the wiki of {previous}, not of {repos_path}.",
            suggestion=f"If the workspace moved, delete {out} and run `gitweave wiki build`.",
        )
    out.mkdir(parents=True, exist_ok=True)
    (out / ".gitignore").write_text("*\n")
    lines: list[str] = []

    def tee(line: str) -> None:
        lines.append(line)
        report(line)

    # quire reuses an unchanged repository only if it had pages, so a repository
    # the model found nothing in would go back to the model on every update.
    # Its loader answers None both for pages it cannot trust and for no pages at
    # all; a repository the manifest lists no pages for is the second case, and
    # counts as kept. quire only asks for repositories with no new commits.
    load_pages = pipeline.load_repo_pages

    def load_pages_keeping_none(
        wiki: Path, repo: str, files_by_author: dict[str, set[str]]
    ) -> list[Any] | None:
        pages: list[Any] | None = load_pages(wiki, repo, files_by_author)
        if pages is None and not _listed_pages(wiki, repo):
            return _KeptPages()
        return pages

    pipeline.load_repo_pages = load_pages_keeping_none
    try:
        with model_errors("The wiki build"):
            pipeline.build(repos_path, out, client, report=tee, full=full)
    finally:
        pipeline.load_repo_pages = load_pages
    if any(line.startswith("no git repositories") for line in lines):
        raise QuireError(
            f"quire found no git repositories in {repos_path}.",
            suggestion="Run `gitweave setup` to clone the workspace's repositories.",
        )


def view_wiki(out: Path) -> Path:
    """Write the wiki's graph viewer and return the path of ``graph.html``."""
    from quire import viewer

    return Path(viewer.write_viewer(out))


def ask_wiki(out: Path, question: str, client: ModelClient) -> AskResult:
    """Ask quire's agent a question about the workspace's code.

    Args:
        out: The wiki folder.
        question: The question.
        client: The model client.

    Returns:
        The answer and what it was based on.
    """
    from quire import ask

    with model_errors("Answering from the wiki"):
        answer = ask.ask(out, question, client)
    return AskResult(
        text=answer.text,
        pages=tuple(answer.pages_used),
        code=tuple(answer.code_used),
        unverified=tuple(answer.unverified),
        trace=tuple(answer.trace),
    )


def estimate_tokens(text: str) -> int:
    """Estimate tokens the way quire does, without a provider (on the safe side)."""
    from quire import model as quire_model

    return int(quire_model.estimate_tokens(text))


def prompt_budget(client: ModelClient) -> int:
    """Tokens a prompt may use with this client: window minus reply minus a margin."""
    from quire import model as quire_model

    return int(quire_model.prompt_budget(client))


def text_stems(text: str) -> set[str]:
    """Stems of the meaningful words in ``text``, as quire compares descriptions."""
    from quire import link

    return set(link.content_stems(text))
