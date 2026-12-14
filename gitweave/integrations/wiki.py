"""Read a quire wiki without calling a model.

A quire wiki (built by ``gitweave wiki build``) holds one Markdown page per
idea under ``concepts/<repo>/<slug>.md``, each with frontmatter naming its
source files and authors, and a ``graph.json`` of links between pages. This
module reads both so suggest, describe and pr create can use them cheaply.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from gitweave.integrations.quire import parse_frontmatter, quire_available, text_stems

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from pathlib import Path

__all__ = [
    "WIKI_MATCH_THRESHOLD",
    "Wiki",
    "WikiPage",
    "load_wiki",
    "same_idea_section",
    "score_pages",
]

# Cosine similarity a page needs with a task description to count as a match.
WIKI_MATCH_THRESHOLD = 0.05
# Word stems a task must share with a page, at least one from its title or aliases.
MIN_SHARED_STEMS = 2
# How much a word of a page's body weighs against one of its summary (1).
BODY_WEIGHT = 0.5


@dataclass(frozen=True, slots=True)
class WikiPage:
    """One concept page of the wiki.

    Attributes:
        slug: The page's unique id (its file name without ``.md``).
        repo: The repository the page describes.
        title: The idea's name.
        summary: One line on what the idea is.
        aliases: Other names for the idea.
        sources: Source files behind the page, relative to the repo root.
        authors: People who changed those files, from git history.
        body: The page's prose, without quire's generated Related section.
    """

    slug: str
    repo: str
    title: str
    summary: str
    aliases: tuple[str, ...]
    sources: tuple[str, ...]
    authors: tuple[str, ...]
    body: str = ""


@dataclass
class Wiki:
    """The pages of a wiki and the cross-repo links between them."""

    pages: dict[str, WikiPage]
    similar: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def pages_for_files(self, repo: str, files: Iterable[str]) -> list[WikiPage]:
        """Return the pages of ``repo`` whose sources include any of ``files``.

        Paths are compared as exact strings, relative to the repo root.

        Args:
            repo: The repository name.
            files: Changed file paths, relative to the repo root.

        Returns:
            Matching pages, each once, sorted by slug.
        """
        wanted = set(files)
        return sorted(
            (p for p in self.pages.values() if p.repo == repo and wanted & set(p.sources)),
            key=lambda p: p.slug,
        )

    def similar_to(self, slug: str) -> list[WikiPage]:
        """Return pages in other repos that quire judged to be the same idea."""
        page = self.pages.get(slug)
        if page is None:
            return []
        found = (self.pages[s] for s in self.similar.get(slug, ()) if s in self.pages)
        return sorted((p for p in found if p.repo != page.repo), key=lambda p: p.slug)


def _text(fields: dict[str, str | list[str]], key: str) -> str:
    value = fields.get(key, "")
    return value if isinstance(value, str) else ""


def _items(fields: dict[str, str | list[str]], key: str) -> tuple[str, ...]:
    value = fields.get(key, [])
    return tuple(value) if isinstance(value, list) else ()


def _read_page(path: Path) -> WikiPage | None:
    try:
        fields, body = parse_frontmatter(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return None
    title = _text(fields, "title")
    if not title:
        return None
    return WikiPage(
        slug=path.stem,
        repo=_text(fields, "repo") or path.parent.name,
        title=title,
        summary=_text(fields, "summary"),
        aliases=_items(fields, "aliases"),
        sources=_items(fields, "sources"),
        authors=_items(fields, "authors"),
        body=body.split("\n## Related", 1)[0].strip(),
    )


def _read_similar(path: Path) -> dict[str, tuple[str, ...]]:
    try:
        graph = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    raw = graph.get("edges") if isinstance(graph, dict) else None
    if not isinstance(raw, list):
        return {}
    edges = [e for e in raw if isinstance(e, dict) and e.get("kind") == "SIMILAR"]
    links: dict[str, set[str]] = {}
    for edge in edges:
        source, target = edge.get("source"), edge.get("target")
        if isinstance(source, str) and isinstance(target, str):
            links.setdefault(source, set()).add(target)
            links.setdefault(target, set()).add(source)
    return {slug: tuple(sorted(others)) for slug, others in links.items()}


def load_wiki(path: Path) -> Wiki | None:
    """Load a wiki, or return None if there is none or quire is not installed.

    Pages that can't be read or have no frontmatter are skipped. A missing or
    corrupt ``graph.json`` means no cross-repo links.

    Args:
        path: The wiki folder (``.workspace/wiki``).

    Returns:
        The wiki, or None.
    """
    concepts = path / "concepts"
    if not concepts.is_dir() or not quire_available():
        return None
    pages: dict[str, WikiPage] = {}
    for file in sorted(concepts.glob("*/*.md")):
        page = _read_page(file)
        if page is not None:
            pages[page.slug] = page
    return Wiki(pages=pages, similar=_read_similar(path / "graph.json"))


def _unit(weights: dict[str, float]) -> dict[str, float]:
    norm = math.sqrt(sum(w * w for w in weights.values())) or 1.0
    return {stem: w / norm for stem, w in weights.items() if w > 0}


def score_pages(wiki: Wiki, text: str) -> list[tuple[WikiPage, float]]:
    """Rank the wiki's pages by how close their description is to ``text``.

    TF-IDF over word stems, weighted like quire's own same-idea detection:
    title and aliases count twice, since they name the idea; the summary once.
    Words of the page body count at BODY_WEIGHT, each once however often it
    appears, so a page with a thin summary is still found by what it explains.

    Args:
        wiki: The wiki.
        text: A task description.

    Returns:
        Pages sharing at least MIN_SHARED_STEMS stems with ``text`` (one of them
        in the page's title or aliases) and scoring at least WIKI_MATCH_THRESHOLD,
        highest first.
    """
    bags: dict[str, dict[str, float]] = {}
    names: dict[str, set[str]] = {}
    for slug, page in wiki.pages.items():
        named = text_stems(" ".join([page.title, *page.aliases]))
        names[slug] = named
        bag = dict.fromkeys(text_stems(page.body), BODY_WEIGHT)
        for stem in text_stems(page.summary):
            bag[stem] = bag.get(stem, 0.0) + 1
        for stem in named:
            bag[stem] = bag.get(stem, 0.0) + 2
        bags[slug] = bag
    if not bags:
        return []
    frequency = Counter(stem for bag in bags.values() for stem in bag)
    total = len(bags)

    def idf(stem: str) -> float:
        return math.log((1 + total) / (1 + frequency[stem]))

    stems = text_stems(text)
    query = _unit({stem: idf(stem) for stem in stems})
    scored = []
    for slug, bag in bags.items():
        shared = stems & set(bag)
        # One shared word ("user", "server") is coincidence, not a match: ask for
        # two, and for at least one of them to be in the idea's name.
        if len(shared) < MIN_SHARED_STEMS or not shared & names[slug]:
            continue
        vector = _unit({stem: count * idf(stem) for stem, count in bag.items()})
        score = sum(weight * vector.get(stem, 0.0) for stem, weight in query.items())
        if score >= WIKI_MATCH_THRESHOLD:
            scored.append((wiki.pages[slug], score))
    return sorted(scored, key=lambda item: (-item[1], item[0].slug))


def same_idea_section(pages: Sequence[WikiPage], wiki: Wiki) -> str:
    """The PR-body section naming the same ideas in other repos, or "" if none.

    Args:
        pages: Pages the PR's changes touch.
        wiki: The wiki, for its cross-repo links.

    Returns:
        A "### Same idea elsewhere" section, or an empty string.
    """
    lines = [
        f"- {page.title} also exists in {other.repo}: {other.title}"
        for page in pages
        for other in wiki.similar_to(page.slug)
    ]
    return "\n".join(["### Same idea elsewhere", *lines]) if lines else ""
