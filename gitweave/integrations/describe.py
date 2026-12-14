"""Write a PR description with a local model, from the diff and the quire wiki.

The diff is the one thing the model must see whole, so it is never cut: when
the prompt is too big, the wiki context goes first (page summaries, then the
whole concepts section), and a diff that still does not fit is an error.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import yaml

from gitweave.core.exceptions import DiffTooLargeError
from gitweave.integrations.quire import estimate_tokens, model_errors

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from gitweave.integrations.quire import ModelClient
    from gitweave.integrations.wiki import WikiPage

__all__ = [
    "INSTRUCTIONS",
    "TITLE_INSTRUCTION",
    "build_describe_prompt",
    "describe_locally",
    "split_title",
    "summaries_yaml",
    "unwrap_reply",
]

INSTRUCTIONS = """\
Write a pull request description for the change below, in Markdown, with these sections:
## Summary: two or three sentences on what changes and why.
## Changes: bullet points, grouped by area.
## Testing: how the change was or can be tested.
State only what the commits and the diff show this change does. The background notes,
if any, describe the code around the change as it already was: use them to name and
place things, never as a source for what this change does. If the diff adds a stub or
an empty function, say that it does; do not credit it with behavior a note describes.
Do not invent tickets, numbers or behavior. Reply with the description only."""

TITLE_INSTRUCTION = """\
Start with one line `Title: <the PR title>`: imperative, under 72 characters, in the
style of the commit messages (for example `feat: ...` if they use it). Then a blank line,
then the description."""

# "Title: x", "**Title:** `x`", "# Title: x": the label in any light Markdown dress
_TITLE_LINE = re.compile(r"^[#*\s]*title[*\s]*:[*\s]*(?P<title>.+?)\s*$", re.IGNORECASE)

_FENCE = re.compile(r"^\s*```[\w-]*\s*$")

# What may follow a lead-in line ("Here is the description:") that can then be dropped
_AFTER_LEAD_IN = re.compile(r"^\s*(```|#{1,6}\s)")

BACKGROUND_HEADING = (
    "Background: existing code near this change (from the wiki, not part of the change)"
)

SUMMARIES_HEADER = """\
# PR titles and descriptions per repository, written by a model: check them.
# Then: gitweave pr create -s {path}
"""


def _concepts(
    pages: Sequence[WikiPage],
    similar: Mapping[str, Sequence[WikiPage]],
    *,
    summaries: bool,
) -> str:
    lines = [f"## {BACKGROUND_HEADING}"]
    for page in pages:
        lines.append(f"- {page.title}: {page.summary}" if summaries else f"- {page.title}")
        lines.extend(
            f"  also exists in {other.repo}: {other.title}" for other in similar.get(page.slug, ())
        )
    return "\n".join(lines)


def build_describe_prompt(
    *,
    repo: str,
    branch: str,
    commits: str,
    diff: str,
    pages: Sequence[WikiPage],
    similar: Mapping[str, Sequence[WikiPage]],
    budget_tokens: int,
    num_ctx: int,
    with_title: bool = False,
    provider: str = "ollama",
) -> str:
    """Build the prompt for a PR description, fitted to the model's budget.

    Args:
        repo: Repository name.
        branch: The PR's branch.
        commits: The branch's commits, one per line.
        diff: The branch's diff against its base.
        pages: Wiki pages for the changed files.
        similar: Per page slug, pages describing the same idea in other repos.
        budget_tokens: Tokens the prompt may use.
        num_ctx: The configured context size, for the error message.
        with_title: Also ask for a title line (see split_title).
        provider: The model provider, for the error message.

    Returns:
        The prompt.

    Raises:
        DiffTooLargeError: If instructions, commits and diff alone exceed the budget.
    """
    instructions = f"{INSTRUCTIONS}\n{TITLE_INSTRUCTION}" if with_title else INSTRUCTIONS
    head = f"{instructions}\n\nRepository: {repo} (branch {branch})"
    # The background comes before the change, so the commits and the diff are what
    # the model reads last.
    change = f"## Commits\n{commits.strip()}\n\n## Diff\n```diff\n{diff}\n```"
    candidates = []
    if pages:
        candidates += [
            _concepts(pages, similar, summaries=True),
            _concepts(pages, similar, summaries=False),
        ]
    candidates.append("")
    for concepts in candidates:
        prompt = "\n\n".join(part for part in (head, concepts, change) if part)
        if estimate_tokens(prompt) <= budget_tokens:
            return prompt
    raise DiffTooLargeError(
        diff_tokens=estimate_tokens(prompt),
        budget_tokens=budget_tokens,
        num_ctx=num_ctx,
        provider=provider,
    )


def describe_locally(prompt: str, client: ModelClient) -> str:
    """Ask the model for the description and return it, trimmed."""
    with model_errors():
        return str(client.complete(prompt)).strip()


def unwrap_reply(text: str) -> str:
    """The reply without a lead-in line ("Here is the description:") or a code fence round it.

    The lead-in is dropped only when what follows it, after any blank lines, is a
    ``Title:`` line, a code fence or a Markdown heading: then it cannot be the
    description's own first sentence.
    """
    lines = text.strip().splitlines()
    if lines and lines[0].rstrip().endswith(":") and not _TITLE_LINE.match(lines[0]):
        rest = lines[1:]
        while rest and not rest[0].strip():
            rest = rest[1:]
        if rest and (_TITLE_LINE.match(rest[0]) or _AFTER_LEAD_IN.match(rest[0])):
            lines = rest
    if len(lines) > 1 and _FENCE.match(lines[0]) and lines[-1].strip() == "```":
        lines = lines[1:-1]
    return "\n".join(lines).strip()


def split_title(text: str) -> tuple[str | None, str]:
    """Split a model's reply into its ``Title:`` line and the description.

    Small models often wrap their answer in a lead-in line and a code fence;
    both are dropped.

    Returns:
        ``(title, body)``; title is None when the reply has no title line first.
    """
    text = unwrap_reply(text)
    first, _, rest = text.partition("\n")
    match = _TITLE_LINE.match(first)
    if not match:
        return None, text.strip()
    title = match.group("title").strip().strip("`*\"'").strip()
    return (title or None), rest.strip()


class _BlockDumper(yaml.SafeDumper):
    """Writes multi-line strings as ``|`` blocks, so a person can edit them."""


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_BlockDumper.add_representer(str, _represent_str)


def _editable(text: str) -> str:
    """Text YAML can write as a ``|`` block: no tabs, no spaces at line ends."""
    return "\n".join(line.expandtabs(4).rstrip() for line in text.splitlines())


def summaries_yaml(entries: Mapping[str, tuple[str, str]], path: str = "summaries.yaml") -> str:
    """The text of a summaries file for ``gitweave pr create -s``.

    Args:
        entries: Per repository, its PR (title, body).
        path: The file's name, for the how-to-use comment at its top.

    Returns:
        YAML with a ``repos`` mapping of title and body per repository.
    """
    data = {
        "repos": {
            repo: {"title": _editable(title), "body": _editable(body)}
            for repo, (title, body) in entries.items()
        }
    }
    body = yaml.dump(data, Dumper=_BlockDumper, sort_keys=False, allow_unicode=True, width=1000)
    return SUMMARIES_HEADER.format(path=path) + body
