"""Repository suggestion engine for gitweave.

This module provides intelligent repository suggestions based on task descriptions.
It analyzes keywords and dependency relationships to recommend which repositories
are likely to need changes for a given task.

Example:
    >>> from gitweave.config import ConfigManager
    >>> from gitweave.detector import RepoSuggestionEngine
    >>>
    >>> config_manager = ConfigManager()
    >>> config = config_manager.load_registry()
    >>> engine = RepoSuggestionEngine(config)
    >>> suggestions = engine.suggest("add model deployment endpoint")
    >>> for s in suggestions:
    ...     print(s)
    ml-models (85%): keyword: model, keyword: deploy
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from gitweave.core.exceptions import ValidationError

if TYPE_CHECKING:
    from gitweave.core.config import WorkspaceConfig
    from gitweave.integrations.wiki import Wiki


class ReasonKind(StrEnum):
    """Why a repo was suggested. KEYWORD, MENTION and WIKI_PAGE are direct matches."""

    KEYWORD = "keyword"
    MENTION = "mention"
    WIKI_PAGE = "wiki_page"
    WIKI_SIMILAR = "wiki_similar"
    DEPENDENCY = "dependency"


DIRECT_KINDS = frozenset({ReasonKind.KEYWORD, ReasonKind.MENTION, ReasonKind.WIKI_PAGE})


# A CamelCase or acronym run, a lowercase run, or digits: "ModelsAPI2" -> models, api, 2
_NAME_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")


def _repo_name_pattern(repo_name: str) -> re.Pattern[str]:
    """Regex matching ``repo_name`` as a whole word in lowercase text, any separator."""
    parts = [part.lower() for part in _NAME_PART.findall(repo_name)] or [repo_name.lower()]
    body = r"[-_. ]?".join(re.escape(part) for part in parts)
    return re.compile(rf"(?<!\w){body}(?!\w)")


@dataclass(frozen=True, slots=True)
class Reason:
    """One reason a repo was suggested.

    Attributes:
        kind: What matched.
        subject: The keyword (KEYWORD), the wiki page title (WIKI_PAGE, WIKI_SIMILAR)
            or the repo depended on (DEPENDENCY). Empty for MENTION.
        via: For WIKI_SIMILAR, the repo of the page the task matched.
        score: For WIKI_PAGE, how well the page matched (score_pages).

    Example:
        >>> str(Reason(ReasonKind.KEYWORD, "model"))
        'keyword: model'
    """

    kind: ReasonKind
    subject: str = ""
    via: str = ""
    score: float = field(default=0.0, compare=False)

    @property
    def source_repo(self) -> str:
        """The repo an indirect reason was reached from ("" for direct ones)."""
        if self.kind is ReasonKind.DEPENDENCY:
            return self.subject
        if self.kind is ReasonKind.WIKI_SIMILAR:
            return self.via
        return ""

    def __str__(self) -> str:
        """Plain-text form, e.g. ``keyword: model`` or ``depends on api``."""
        if self.kind is ReasonKind.KEYWORD:
            return f"keyword: {self.subject}"
        if self.kind is ReasonKind.MENTION:
            return "mentioned explicitly"
        if self.kind is ReasonKind.WIKI_PAGE:
            return f'wiki: "{self.subject}"'
        if self.kind is ReasonKind.WIKI_SIMILAR:
            return f'wiki: same idea as "{self.subject}" in {self.via}'
        return f"depends on {self.subject}"


@dataclass(slots=True)
class Suggestion:
    """Repository suggestion with confidence score and reasoning.

    This immutable dataclass represents a single repository suggestion,
    including the confidence level and reasons for the suggestion.

    Attributes:
        repo: The repository name being suggested.
        confidence: Confidence score from 0.0 (no confidence) to 1.0 (high confidence).
        reasons: Why this repo was suggested; ``str()`` of each reads as plain text.

    Example:
        >>> suggestion = Suggestion(
        ...     repo="ml-models",
        ...     confidence=0.85,
        ...     reasons=[Reason(ReasonKind.KEYWORD, "model"), Reason(ReasonKind.KEYWORD, "deploy")]
        ... )
        >>> print(suggestion)
        ml-models (85%): keyword: model, keyword: deploy
        >>> suggestion.confidence >= 0.5
        True
    """

    repo: str
    confidence: float
    reasons: list[Reason] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Validate confidence score is within bounds.

        Raises:
            ValidationError: If confidence is not between 0.0 and 1.0.
        """
        if not 0.0 <= self.confidence <= 1.0:
            raise ValidationError(
                f"Confidence must be between 0.0 and 1.0, got {self.confidence}",
                field="confidence",
                value=self.confidence,
                suggestion="Provide a confidence value between 0.0 and 1.0.",
            )

    def __str__(self) -> str:
        """Format suggestion as human-readable string.

        Returns:
            Formatted string with repo name, confidence percentage, and reasons.
        """
        confidence_pct = int(self.confidence * 100)
        reasons_str = ", ".join(map(str, self.reasons)) if self.reasons else "no specific reason"
        return f"{self.repo} ({confidence_pct}%): {reasons_str}"


class RepoSuggestionEngine:
    """Intelligent repository suggestion engine based on task descriptions.

    Analyzes task descriptions using keyword matching and dependency inference
    to suggest which repositories are likely to need changes. This helps developers
    identify the scope of multi-repo changes early in the development process.

    The engine uses several heuristics:
    1. Keyword matching from configured suggestion_rules
    2. Explicit repository name mentions in the task description
    3. Dependency inference (if base lib is mentioned, suggest dependents)
    4. Confidence boosting for primary repositories

    Attributes:
        config: The workspace configuration containing repos and rules.

    Example:
        >>> engine = RepoSuggestionEngine(config)
        >>> suggestions = engine.suggest("fix TPU autoscaling in ml-models")
        >>> for s in suggestions:
        ...     print(f"{s.repo}: {s.confidence:.0%}")
        ml-models: 100%
        api-service: 60%  # depends on ml-models
    """

    # Pattern for extracting words from text (alphanumeric sequences with hyphens/underscores)
    _WORD_PATTERN = re.compile(r"[a-zA-Z0-9][\w-]*[a-zA-Z0-9]|[a-zA-Z0-9]")

    # Wiki pages listed per repo, so one big repo can't drown out the rest
    MAX_WIKI_REASONS = 3

    # A repo matched only through the wiki: the wiki guesses from page text, so
    # its best match is worth this much of a keyword or name match.
    WIKI_ONLY_FACTOR = 0.6

    # A repo reached only through another (depends on it, or the same idea in
    # the wiki) gets this share of that repo's confidence.
    INDIRECT_FACTOR = 0.5

    def __init__(self, config: WorkspaceConfig, wiki: Wiki | None = None) -> None:
        """Initialize the suggestion engine with workspace configuration.

        Args:
            config: Workspace configuration containing repositories and suggestion rules.
            wiki: The quire wiki, if one was built; adds a wiki matching stage.

        Note:
            The keyword index is now cached at the WorkspaceConfig level via
            a @cached_property, so multiple RepoSuggestionEngine instances
            sharing the same config will reuse the same keyword index.
        """
        self.config = config
        self.wiki = wiki
        # Use the cached keyword index from the config
        self._keyword_index = config.keyword_index

    def suggest(
        self,
        task_description: str,
        min_confidence: float = 0.1,
    ) -> list[Suggestion]:
        """Suggest repositories for a task based on description analysis.

        Analyzes the task description using multiple strategies:
        1. Keyword matching against configured suggestion_rules
        2. Detection of explicit repository name mentions
        3. Dependency inference (suggest dependents of matched repos)
        4. Confidence scoring based on match strength

        Args:
            task_description: Natural language description of the task.
            min_confidence: Minimum confidence threshold (0.0 to 1.0).
                            Only suggestions meeting this threshold are returned.

        Returns:
            List of Suggestion objects sorted by confidence (highest first).

        Raises:
            ValidationError: If min_confidence is not between 0.0 and 1.0.

        Example:
            >>> engine = RepoSuggestionEngine(config)
            >>> suggestions = engine.suggest("add model deployment")
            >>> len(suggestions) > 0
            True
            >>> all(s.confidence >= 0.1 for s in suggestions)
            True
        """
        if not 0.0 <= min_confidence <= 1.0:
            raise ValidationError(
                f"min_confidence must be between 0.0 and 1.0, got {min_confidence}",
                field="min_confidence",
                value=min_confidence,
                suggestion="Use --min-confidence with a value between 0.0 and 1.0.",
            )

        if not task_description.strip():
            return []

        # Normalize description for matching
        description_lower = task_description.lower()

        # Track repo scores: repo_name -> list of reasons
        repo_scores: dict[str, list[Reason]] = {}

        # Strategy 1: Keyword matching
        self._apply_keyword_matching(description_lower, repo_scores)

        # Strategy 2: Explicit repository mentions
        self._apply_repo_mention_detection(description_lower, repo_scores)

        # Strategy 2b: What each repo's code does, from the quire wiki
        if self.wiki is not None:
            self._apply_wiki_matching(task_description, repo_scores)

        # Strategy 3: Dependency inference (suggest dependents of matched repos)
        self._apply_dependency_inference(repo_scores)

        # Calculate confidence scores and build suggestions
        suggestions = self._calculate_suggestions(repo_scores, min_confidence)

        # Sort by confidence (descending); at equal confidence a direct match
        # comes first, then by repo name (ascending) for stability
        suggestions.sort(key=lambda s: (-s.confidence, not _is_direct(s.reasons), s.repo))

        return suggestions

    def _apply_keyword_matching(
        self,
        description_lower: str,
        repo_scores: dict[str, list[Reason]],
    ) -> None:
        """Apply keyword matching strategy to find relevant repos.

        Matches keywords from suggestion_rules against the task description,
        using word boundary detection to avoid false positives from substrings.

        Args:
            description_lower: Lowercase task description.
            repo_scores: Dictionary to update with matched repos and reasons.
        """
        # Extract words from description for word-boundary matching
        description_words = set(self._extract_keywords(description_lower))

        for keyword, repos in self._keyword_index.items():
            # Check for word-boundary match (not just substring)
            keyword_matched = self._keyword_matches(keyword, description_lower, description_words)

            if keyword_matched:
                for repo in repos:
                    # Only add if repo exists in config
                    if repo in self.config.repos:
                        _add_reason(repo_scores, repo, Reason(ReasonKind.KEYWORD, keyword))

    def _keyword_matches(
        self,
        keyword: str,
        description_lower: str,
        description_words: set[str],
    ) -> bool:
        """Check if keyword matches in the description with word boundaries.

        Performs intelligent matching that considers:
        - Exact word matches (preferred)
        - Substring matches with word boundary verification

        Args:
            keyword: The keyword to match (lowercase).
            description_lower: The lowercase description text.
            description_words: Set of extracted words from description.

        Returns:
            True if keyword matches with appropriate word boundaries.
        """
        # First check for exact word match
        if keyword in description_words:
            return True

        # Check for substring match with word boundaries
        # This handles cases like "model" matching in "ml-models"
        if keyword in description_lower:
            # Verify it's not just a random substring in the middle of a word
            # Build pattern that checks for word boundaries or common separators
            pattern = rf"(?:^|[\s\-_./,;:!?()]){re.escape(keyword)}(?:[\s\-_./,;:!?()]|s(?:[\s\-_./,;:!?()]|$)|$)"
            if re.search(pattern, description_lower):
                return True

        return False

    def _apply_repo_mention_detection(
        self,
        description_lower: str,
        repo_scores: dict[str, list[Reason]],
    ) -> None:
        """Detect explicit repository name mentions in the description.

        Looks for repo names in various formats:
        - Exact: ml-models
        - Underscore variant: models_hub
        - Compact (no separators): modelshub

        Args:
            description_lower: Lowercase task description.
            repo_scores: Dictionary to update with mentioned repos.
        """
        mentioned_repos = self._extract_repo_mentions(description_lower)

        for repo in mentioned_repos:
            _add_reason(repo_scores, repo, Reason(ReasonKind.MENTION))

    def _apply_wiki_matching(
        self,
        description: str,
        repo_scores: dict[str, list[Reason]],
    ) -> None:
        """Add a reason per wiki page that matches the description (at most 3 per repo).

        Only the best page per repo counts toward confidence (see _calculate_suggestions).

        Args:
            description: The task description.
            repo_scores: Dictionary to update with matched repos.
        """
        from gitweave.integrations.wiki import score_pages

        if self.wiki is None:
            return
        scored = score_pages(self.wiki, description)
        for page, score in scored:
            reason = Reason(ReasonKind.WIKI_PAGE, page.title, score=score)
            self._add_wiki_reason(repo_scores, page.repo, reason)
        # The same idea in another repo (quire's SIMILAR edges) is often the
        # copy people forget to change: one hop, from pages the task matched.
        matched_slugs = {page.slug for page, _score in scored}
        for page, _score in scored:
            for other in self.wiki.similar_to(page.slug):
                if other.slug not in matched_slugs:
                    reason = Reason(ReasonKind.WIKI_SIMILAR, page.title, via=page.repo)
                    self._add_wiki_reason(repo_scores, other.repo, reason)

    def _add_wiki_reason(
        self, repo_scores: dict[str, list[Reason]], repo: str, reason: Reason
    ) -> None:
        """Add a wiki reason to ``repo``, at most MAX_WIKI_REASONS, for registry repos only."""
        if repo not in self.config.repos:
            return
        reasons = repo_scores.setdefault(repo, [])
        wiki_kinds = (ReasonKind.WIKI_PAGE, ReasonKind.WIKI_SIMILAR)
        wiki_count = sum(1 for r in reasons if r.kind in wiki_kinds)
        if wiki_count < self.MAX_WIKI_REASONS and reason not in reasons:
            reasons.append(reason)

    def _apply_dependency_inference(
        self,
        repo_scores: dict[str, list[Reason]],
    ) -> None:
        """Infer additional repos based on dependency relationships.

        If a low-level library is matched, its dependents are likely to need
        changes too. This adds dependent repos with appropriate reasons.

        Args:
            repo_scores: Dictionary to update with inferred dependent repos.
        """
        # Get list of currently matched repos (avoid modifying dict during iteration)
        matched_repos = list(repo_scores.keys())

        for repo in matched_repos:
            if repo not in self.config.repos:
                continue

            # Get all dependents of this repo
            try:
                dependents = self.config.get_dependents(repo)
            except (KeyError, Exception):
                continue

            for dependent in dependents:
                _add_reason(repo_scores, dependent, Reason(ReasonKind.DEPENDENCY, repo))

    def _calculate_suggestions(
        self,
        repo_scores: dict[str, list[Reason]],
        min_confidence: float,
    ) -> list[Suggestion]:
        """Calculate confidence scores and build Suggestion objects.

        Repos the task matched directly (keyword, name, or one of their own wiki
        pages) are scored first:

        - Strength: one point per keyword or explicit mention, plus the repo's
          best wiki page score relative to the best wiki match overall (0 to 1,
          so wiki pages count as at most one reason), normalised by the
          strongest repo.
        - Explicit mention boost (1.5x), primary repository boost (1.2x).
        - Wiki-only matches are scaled by WIKI_ONLY_FACTOR.

        A repo reached only through another (depends on it, or holds the same
        idea in the wiki) gets INDIRECT_FACTOR of that repo's confidence, and
        never more than any directly matched repo.

        Args:
            repo_scores: Dictionary mapping repo names to lists of reasons.
            min_confidence: Minimum confidence threshold.

        Returns:
            List of Suggestion objects meeting the minimum confidence.
        """
        scores = {repo: r for repo, r in repo_scores.items() if repo in self.config.repos}
        if not scores:
            return []

        best_wiki = max(
            (r.score for rs in scores.values() for r in rs if r.kind is ReasonKind.WIKI_PAGE),
            default=0.0,
        )
        strengths = {
            repo: _direct_strength(reasons, best_wiki)
            for repo, reasons in scores.items()
            if _is_direct(reasons)
        }
        max_strength = max(strengths.values(), default=0.0) or 1.0

        confidences: dict[str, float] = {}
        for repo, strength in strengths.items():
            reasons = scores[repo]
            confidence = strength / max_strength
            # Boost for explicit mentions (strongest signal)
            if any(r.kind is ReasonKind.MENTION for r in reasons):
                confidence *= 1.5
            # Boost for primary repositories
            if self.config.repos[repo].primary:
                confidence *= 1.2
            # The wiki guesses from page text: weaker than a keyword or a name
            if all(r.kind is ReasonKind.WIKI_PAGE for r in reasons if r.kind in DIRECT_KINDS):
                confidence *= self.WIKI_ONLY_FACTOR
            confidences[repo] = min(1.0, confidence)

        # Reached only through another repo: a share of that repo's confidence,
        # never above a repo the task matched directly. Dicts keep insertion
        # order, and a repo is always added after the repo it was reached from.
        floor = min(confidences.values(), default=1.0)
        for repo, reasons in scores.items():
            if repo in confidences:
                continue
            inherited = max((confidences.get(r.source_repo, 0.0) for r in reasons), default=0.0)
            confidences[repo] = min(floor, self.INDIRECT_FACTOR * inherited)

        return [
            Suggestion(repo=repo, confidence=confidences[repo], reasons=reasons.copy())
            for repo, reasons in scores.items()
            if confidences[repo] >= min_confidence
        ]

    def _extract_keywords(self, text: str) -> list[str]:
        """Extract normalized keywords from text.

        Extracts alphanumeric words, normalizing to lowercase and
        handling common separators like hyphens and underscores.

        Args:
            text: Input text to extract keywords from.

        Returns:
            List of lowercase keyword strings.
        """
        # Find all word-like sequences
        words = self._WORD_PATTERN.findall(text.lower())
        return words

    def _extract_repo_mentions(self, text: str) -> set[str]:
        """Extract explicit repository mentions from text.

        A repo counts as mentioned when its name appears as a whole word, with
        any of ``-``, ``_``, ``.``, a space or nothing between its parts: ``models-api``
        matches "models-api", "models_api", "models api" and "modelsapi", and a
        CamelCase name like ``ModelsAPI`` has the parts "models" and "api". A name
        inside a longer word ("api" in "capital" or "api_key") does not count, but a
        hyphenated word does: "gateway-side" mentions ``gateway``. Where two
        repo names overlap, only the longer counts: with repos ``models``, ``api``
        and ``models-api``, "models-api" mentions ``models-api`` alone.

        Args:
            text: Lowercase input text.

        Returns:
            Set of repository names that were mentioned.
        """
        spans = {
            repo_name: [m.span() for m in _repo_name_pattern(repo_name).finditer(text)]
            for repo_name in self.config.repo_names
        }
        everywhere = [span for found in spans.values() for span in found]

        def inside_longer(span: tuple[int, int]) -> bool:
            start, end = span
            return any(s <= start and end <= e and e - s > end - start for s, e in everywhere)

        return {
            repo_name
            for repo_name, found in spans.items()
            if any(not inside_longer(span) for span in found)
        }

    def suggest_from_changes(self, modified_repos: list[str]) -> list[str]:
        """Suggest additional repositories based on modified repos.

        When low-level libraries are modified, their dependents often need
        updates too. This method identifies those dependent repositories.

        Args:
            modified_repos: List of repositories that have been modified.

        Returns:
            List of suggested repository names that might need updates.
            Does not include repos that are already in modified_repos.

        Example:
            >>> engine = RepoSuggestionEngine(config)
            >>> # If api-service depends on ml-models
            >>> engine.suggest_from_changes(["ml-models"])
            ['api-service']
        """
        suggestions: set[str] = set()

        for repo in modified_repos:
            if repo not in self.config.repos:
                continue

            # Get all dependents
            try:
                dependents = self.config.get_dependents(repo)
                suggestions.update(dependents)
            except (KeyError, Exception):
                continue

        # Remove already modified repos
        suggestions -= set(modified_repos)

        return sorted(suggestions)

    def _calculate_keyword_score(
        self,
        description: str,
        repo: str,
    ) -> tuple[float, list[str]]:
        """Calculate keyword match score for a specific repository.

        This method can be used for more granular analysis of why a
        particular repo was suggested.

        Args:
            description: Task description to analyze.
            repo: Repository name to calculate score for.

        Returns:
            Tuple of (score, list of matching keywords).
        """
        description_lower = description.lower()
        description_words = set(self._extract_keywords(description_lower))

        matching_keywords: list[str] = []

        for keyword, repos in self._keyword_index.items():
            if repo not in repos:
                continue

            if self._keyword_matches(keyword, description_lower, description_words):
                matching_keywords.append(keyword)

        if not matching_keywords:
            return 0.0, []

        # Score based on keyword matches (normalized by total keywords for this repo)
        total_keywords_for_repo = sum(
            1 for repos in self._keyword_index.values() if repo in repos
        )
        if total_keywords_for_repo == 0:
            score = 0.0
        else:
            score = len(matching_keywords) / total_keywords_for_repo

        return score, matching_keywords


def _add_reason(repo_scores: dict[str, list[Reason]], repo: str, reason: Reason) -> None:
    """Add ``reason`` to ``repo`` unless it is already there."""
    reasons = repo_scores.setdefault(repo, [])
    if reason not in reasons:
        reasons.append(reason)


def _is_direct(reasons: list[Reason]) -> bool:
    """Whether the task matched this repo itself, not only a repo it is linked to."""
    return any(r.kind in DIRECT_KINDS for r in reasons)


def _direct_strength(reasons: list[Reason], best_wiki: float) -> float:
    """Keywords and mentions count 1 each; the best wiki page adds its score over ``best_wiki``."""
    strength = float(sum(1 for r in reasons if r.kind in (ReasonKind.KEYWORD, ReasonKind.MENTION)))
    wiki = max((r.score for r in reasons if r.kind is ReasonKind.WIKI_PAGE), default=0.0)
    if wiki and best_wiki:
        strength += wiki / best_wiki
    return strength
