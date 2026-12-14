"""Suggest PR reviewers: quire's wiki picks the code, GitHub names the people.

The wiki maps a PR's changed files to the ideas (pages) they belong to, and
each page lists its source files. Whoever recently committed to those files
is a candidate reviewer. Git only knows committer names and emails, and
`gh --reviewer` needs GitHub logins, so each commit is looked up on GitHub,
which links it to the author's account. A ``people:`` map in registry.yaml
covers commits GitHub can't link.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence
    from pathlib import Path

    from gitweave.integrations.wiki import Wiki, WikiPage

    GhRunner = Callable[[list[str], Path], str | None]

__all__ = [
    "COMMITS_PER_FILE",
    "MAX_LOOKUPS_PER_RUN",
    "Committer",
    "LoginResolver",
    "ReviewerSuggestion",
    "file_log",
    "git_identity",
    "request_reviewers",
    "run_gh",
    "sole_owner_lines",
    "suggest_reviewers",
]

# Recent commits looked up per source file: one GitHub API call each.
COMMITS_PER_FILE = 20
# GitHub calls one pr create may make, so it never stalls before its prompt.
MAX_LOOKUPS_PER_RUN = 40
# Failed calls in a row (offline, rate-limited) after which lookups stop for the run.
MAX_FAILURES_IN_A_ROW = 3
# Seconds one gh call may take.
GH_TIMEOUT_SECONDS = 10


@dataclass(frozen=True, slots=True)
class Committer:
    """The author of one commit, and their GitHub login if known."""

    name: str
    email: str
    login: str | None


@dataclass(frozen=True, slots=True)
class ReviewerSuggestion:
    """Who should review a PR, by the code it touches.

    Attributes:
        logins: GitHub logins to ask, best first.
        unmatched: People with no known login, by git name.
    """

    logins: tuple[str, ...]
    unmatched: tuple[str, ...]


def file_log(repo_path: Path, path: str) -> list[tuple[str, str, str]]:
    """Return ``(sha, author name, author email)`` of the file's recent commits.

    Local git only, no GitHub. Newest first, at most COMMITS_PER_FILE; empty
    if git fails. Reviewer suggestions and the knowledge-risk lines both read
    this, so they always name the same people.
    """
    try:
        log = subprocess.run(
            ["git", "log", f"-n{COMMITS_PER_FILE}", "--format=%H%x00%an%x00%ae", "--", path],
            cwd=repo_path,
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "GIT_LITERAL_PATHSPECS": "1"},
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    commits = []
    for line in log.splitlines():
        sha, name, email = line.split("\0")
        commits.append((sha, name, email))
    return commits


def git_identity(repo_path: Path) -> tuple[str, ...]:
    """Return the name and email git commits as in ``repo_path`` (the PR's author)."""
    found = []
    for key in ("user.name", "user.email"):
        try:
            value = subprocess.run(
                ["git", "config", key],
                cwd=repo_path,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            continue
        if value:
            found.append(value)
    return tuple(found)


def sole_owner_lines(repo_path: Path, pages: Sequence[WikiPage]) -> tuple[str, ...]:
    """One line per page whose source files only one person committed to recently.

    Reads the live git log (file_log), not the authors stored in the wiki,
    which date from when the wiki was built.
    """
    lines = []
    for page in pages:
        names = {name for source in page.sources for _, name, _ in file_log(repo_path, source)}
        if len(names) == 1:
            lines.append(f"Only {names.pop()} has worked on {page.title} recently.")
    return tuple(lines)


def run_gh(args: list[str], cwd: Path) -> str | None:
    """Run ``gh`` in ``cwd``; return its trimmed output, or None on any failure."""
    try:
        result = subprocess.run(
            ["gh", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
            timeout=GH_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip()


class LoginResolver:
    """Look up the GitHub login behind commits, with an on-disk cache.

    A commit's author never changes, so a found login is cached on disk for
    good. Anything else (no linked account, or a failed call) is remembered for
    this run only, so it is tried again next time. Each run makes at most
    MAX_LOOKUPS_PER_RUN calls, and stops after MAX_FAILURES_IN_A_ROW failures:
    offline or rate-limited, more calls would only add waiting.
    """

    def __init__(self, repos_dir: Path, cache_path: Path, gh: GhRunner = run_gh) -> None:
        """Initialize the resolver.

        Args:
            repos_dir: Folder holding the repositories.
            cache_path: JSON file mapping ``<repo>/<sha>`` to a login.
            gh: Runs a gh command in a folder; returns output or None.
        """
        self._repos_dir = repos_dir
        self._cache_path = cache_path
        self._gh = gh
        self._cache: dict[str, str] | None = None
        self._misses: set[str] = set()
        self._files: dict[tuple[str, str], list[Committer]] = {}
        self._lookups = 0
        self._failures_in_a_row = 0

    def _load(self) -> dict[str, str]:
        if self._cache is None:
            try:
                data = json.loads(self._cache_path.read_text(encoding="utf-8"))
                self._cache = {k: v for k, v in data.items() if isinstance(v, str)}
            except (OSError, ValueError, AttributeError):
                self._cache = {}
        return self._cache

    def _login(self, repo: str, sha: str) -> str | None:
        cache = self._load()
        key = f"{repo}/{sha}"
        if key in cache:
            return cache[key]
        if (
            key in self._misses
            or self._lookups >= MAX_LOOKUPS_PER_RUN
            or self._failures_in_a_row >= MAX_FAILURES_IN_A_ROW
        ):
            return None
        self._lookups += 1
        login = self._gh(
            ["api", f"repos/{{owner}}/{{repo}}/commits/{sha}", "--jq", ".author.login // empty"],
            self._repos_dir / repo,
        )
        # None: the call failed. "": GitHub answered, the commit has no linked account.
        self._failures_in_a_row = self._failures_in_a_row + 1 if login is None else 0
        if not login:
            self._misses.add(key)
            return None
        cache[key] = login
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            self._cache_path.write_text(json.dumps(cache, indent=1, sort_keys=True))
        except OSError:
            pass
        return login

    def logins_for_file(self, repo: str, path: str) -> list[Committer]:
        """Return the authors of the file's most recent commits, newest first.

        Args:
            repo: Repository name.
            path: File path relative to the repository root.

        Returns:
            One Committer per commit (at most COMMITS_PER_FILE).
        """
        if (repo, path) in self._files:
            return self._files[(repo, path)]
        committers = [
            Committer(name=name, email=email, login=self._login(repo, sha))
            for sha, name, email in file_log(self._repos_dir / repo, path)
        ]
        self._files[(repo, path)] = committers
        return committers

    def current_login(self, repo: str) -> str | None:
        """Return the login gh is signed in as, or None."""
        return self._gh(["api", "user", "--jq", ".login"], self._repos_dir / repo) or None


def suggest_reviewers(
    repo: str,
    changed: Sequence[str],
    wiki: Wiki,
    resolver: LoginResolver,
    people: Mapping[str, str],
    *,
    exclude: str | None,
    top_n: int,
    author: Collection[str] = (),
) -> ReviewerSuggestion:
    """Suggest reviewers for the changed files of one repository.

    Args:
        repo: Repository name.
        changed: Changed file paths, relative to the repository root.
        wiki: The quire wiki.
        resolver: Looks up GitHub logins.
        people: Fallback map from git name or email to login.
        exclude: Login to leave out (the PR's author).
        top_n: How many logins to return.
        author: The PR author's git name and email, left out of ``unmatched``.

    Returns:
        The suggestion.
    """
    pages = wiki.pages_for_files(repo, changed)
    me = {value.casefold() for value in author}
    pages_by_login: dict[str, set[str]] = defaultdict(set)
    unmatched: set[str] = set()
    for page in pages:
        for source in page.sources:
            for c in resolver.logins_for_file(repo, source):
                login = c.login or people.get(c.name) or people.get(c.email)
                if login:
                    pages_by_login[login].add(page.slug)
                elif c.name.casefold() not in me and c.email.casefold() not in me:
                    unmatched.add(c.name)
    ranked = sorted(
        (login for login in pages_by_login if login != exclude),
        key=lambda login: (-len(pages_by_login[login]), login),
    )
    return ReviewerSuggestion(logins=tuple(ranked[:top_n]), unmatched=tuple(sorted(unmatched)))


def request_reviewers(
    repo_path: Path, pr_number: int, logins: Sequence[str], gh: GhRunner | None = None
) -> str | None:
    """Request reviews on an existing PR; return why gh refused, or None.

    Reviewers are added after the PR exists, so a login GitHub rejects (not a
    collaborator, say) costs a warning rather than the PR itself. Uses the REST
    API: ``gh pr edit`` fails on repos that use Projects (classic).

    Args:
        repo_path: The repository's folder.
        pr_number: The PR to request reviews on.
        logins: GitHub logins to ask.
        gh: Runs a gh command (for tests). By default gh runs directly, so its
            own error message can be shown.

    Returns:
        None on success, else gh's error message.
    """
    if not logins:
        return None
    endpoint = f"repos/{{owner}}/{{repo}}/pulls/{pr_number}/requested_reviewers"
    args = ["api", "--method", "POST", endpoint]
    for login in logins:
        args += ["-f", f"reviewers[]={login}"]
    if gh is not None:
        return None if gh(args, repo_path) is not None else "gh refused the request"
    try:
        result = subprocess.run(
            ["gh", *args],
            cwd=repo_path,
            capture_output=True,
            text=True,
            check=False,
            timeout=GH_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return str(e)
    if result.returncode == 0:
        return None
    return result.stderr.strip() or f"gh exited with code {result.returncode}"
