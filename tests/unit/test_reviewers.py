"""Tests for reviewer suggestions from the quire wiki and GitHub."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from gitweave.integrations.reviewers import (
    Committer,
    LoginResolver,
    request_reviewers,
    git_identity,
    sole_owner_lines,
    suggest_reviewers,
)
from gitweave.integrations.wiki import Wiki, WikiPage


def _git(cwd: Path, *args: str, name: str = "t", email: str = "t@t") -> str:
    return subprocess.run(
        ["git", "-c", f"user.name={name}", "-c", f"user.email={email}", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _commit(repo: Path, file: str, text: str, name: str, email: str) -> str:
    (repo / file).write_text(text)
    _git(repo, "add", file)
    _git(repo, "commit", "-qm", f"edit {file}", name=name, email=email)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repos(tmp_path: Path) -> Path:
    root = tmp_path / "repos"
    api = root / "api"
    api.mkdir(parents=True)
    _git(api, "init", "-q", "-b", "main")
    return root


class FakeGh:
    """Answers `gh api .../commits/<sha>` from a dict; None for anything else."""

    def __init__(
        self, logins: dict[str, str | None], me: str | None = None, default: str | None = None
    ) -> None:
        self.logins = logins
        self.me = me
        self.default = default
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], cwd: Path) -> str | None:
        self.calls.append(args)
        if args[:2] == ["api", "user"]:
            return self.me
        if args[0] == "api" and "/commits/" in args[1]:
            return self.logins.get(args[1].rsplit("/", 1)[1], self.default)
        if args[:3] == ["api", "--method", "POST"]:
            return ""
        return None


def _page(slug: str, sources: tuple[str, ...], authors: tuple[str, ...] = ()) -> WikiPage:
    return WikiPage(
        slug=slug,
        repo="api",
        title=slug.replace("-", " ").capitalize(),
        summary="",
        aliases=(),
        sources=sources,
        authors=authors,
    )


# --- login resolution --------------------------------------------------------


def test_logins_come_from_github_and_are_cached(repos: Path, tmp_path: Path) -> None:
    sha = _commit(repos / "api", "up.py", "x\n", "Ada Lovelace", "ada@example.com")
    gh = FakeGh({sha: "ada-l"})
    cache = tmp_path / "logins.json"
    resolver = LoginResolver(repos, cache, gh)

    assert resolver.logins_for_file("api", "up.py") == [
        Committer(name="Ada Lovelace", email="ada@example.com", login="ada-l")
    ]
    assert json.loads(cache.read_text()) == {f"api/{sha}": "ada-l"}

    fresh = LoginResolver(repos, cache, FakeGh({}))
    assert fresh.logins_for_file("api", "up.py")[0].login == "ada-l"


def test_github_failure_is_not_cached_and_not_fatal(repos: Path, tmp_path: Path) -> None:
    sha = _commit(repos / "api", "up.py", "x\n", "Ada Lovelace", "ada@example.com")
    cache = tmp_path / "logins.json"
    resolver = LoginResolver(repos, cache, FakeGh({sha: None}))
    assert resolver.logins_for_file("api", "up.py")[0].login is None
    assert not cache.exists() or json.loads(cache.read_text()) == {}


def test_only_20_most_recent_commits_are_looked_up(repos: Path, tmp_path: Path) -> None:
    for i in range(25):
        _commit(repos / "api", "up.py", f"{i}\n", "Ada Lovelace", "ada@example.com")
    gh = FakeGh({}, default="")  # answered, but no linked account
    LoginResolver(repos, tmp_path / "c.json", gh).logins_for_file("api", "up.py")
    assert len([c for c in gh.calls if c[0] == "api"]) == 20


def test_file_with_odd_name(repos: Path, tmp_path: Path) -> None:
    sha = _commit(repos / "api", "my file é.py", "x\n", "Ada Lovelace", "ada@example.com")
    resolver = LoginResolver(repos, tmp_path / "c.json", FakeGh({sha: "ada-l"}))
    assert resolver.logins_for_file("api", "my file é.py")[0].login == "ada-l"


def test_current_login(repos: Path, tmp_path: Path) -> None:
    assert (
        LoginResolver(repos, tmp_path / "c.json", FakeGh({}, me="bob")).current_login("api")
        == "bob"
    )


# --- suggestions -------------------------------------------------------------


@pytest.fixture
def history(repos: Path) -> dict[str, str]:
    api = repos / "api"
    return {
        "ada1": _commit(api, "up.py", "1\n", "Ada Lovelace", "ada@example.com"),
        "bob1": _commit(api, "up.py", "2\n", "Bob Ng", "bob@example.com"),
        "ada2": _commit(api, "store.py", "1\n", "Ada Lovelace", "ada@example.com"),
        "old": _commit(api, "store.py", "2\n", "Ada L", "ada@old-laptop.local"),
        "eve": _commit(api, "store.py", "3\n", "Eve Unknown", "eve@nowhere"),
    }


@pytest.fixture
def wiki() -> Wiki:
    return Wiki(
        pages={
            "upload-handling": _page("upload-handling", ("up.py",), ("Ada Lovelace", "Bob Ng")),
            "session-store": _page("session-store", ("store.py",), ("Ada Lovelace",)),
        }
    )


def _suggest(
    repos: Path,
    tmp_path: Path,
    history: dict[str, str],
    wiki: Wiki,
    *,
    people: dict[str, str] | None = None,
    exclude: str | None = None,
    top_n: int = 2,
    changed: tuple[str, ...] = ("up.py", "store.py"),
):  # type: ignore[no-untyped-def]
    gh = FakeGh({history["ada1"]: "ada-l", history["bob1"]: "bobng", history["ada2"]: "ada-l"})
    resolver = LoginResolver(repos, tmp_path / "c.json", gh)
    return suggest_reviewers(
        "api", changed, wiki, resolver, people or {}, exclude=exclude, top_n=top_n
    )


def test_ranked_by_pages_touched(
    repos: Path, tmp_path: Path, history: dict[str, str], wiki: Wiki
) -> None:
    s = _suggest(repos, tmp_path, history, wiki)
    assert s.logins == ("ada-l", "bobng")


def test_people_map_fallback_by_name_then_email(
    repos: Path, tmp_path: Path, history: dict[str, str], wiki: Wiki
) -> None:
    s = _suggest(
        repos,
        tmp_path,
        history,
        wiki,
        people={"ada@old-laptop.local": "ada-l", "Eve Unknown": "eve"},
        top_n=5,
    )
    assert "eve" in s.logins
    assert "Ada L" not in s.unmatched


def test_unmatched_names_listed_but_not_logins(
    repos: Path, tmp_path: Path, history: dict[str, str], wiki: Wiki
) -> None:
    s = _suggest(repos, tmp_path, history, wiki)
    assert s.unmatched == ("Ada L", "Eve Unknown")
    assert "Eve Unknown" not in s.logins


def test_pr_author_excluded_and_top_n_applied(
    repos: Path, tmp_path: Path, history: dict[str, str], wiki: Wiki
) -> None:
    s = _suggest(repos, tmp_path, history, wiki, exclude="ada-l", top_n=1)
    assert s.logins == ("bobng",)


def test_pr_author_left_out_of_unmatched(
    repos: Path, tmp_path: Path, history: dict[str, str], wiki: Wiki
) -> None:
    gh = FakeGh({history["ada1"]: "ada-l", history["bob1"]: "bobng", history["ada2"]: "ada-l"})
    resolver = LoginResolver(repos, tmp_path / "c.json", gh)
    s = suggest_reviewers(
        "api",
        ("up.py", "store.py"),
        wiki,
        resolver,
        {},
        exclude="ada-l",
        top_n=2,
        author=("Eve Unknown", "EVE@nowhere"),
    )
    assert s.unmatched == ("Ada L",)


def test_git_identity_reads_local_config(repos: Path) -> None:
    _git(repos / "api", "config", "user.name", "Ada Lovelace")
    _git(repos / "api", "config", "user.email", "ada@example.com")
    assert git_identity(repos / "api") == ("Ada Lovelace", "ada@example.com")


def test_no_matching_pages_means_no_suggestions(
    repos: Path, tmp_path: Path, history: dict[str, str], wiki: Wiki
) -> None:
    s = _suggest(repos, tmp_path, history, wiki, changed=("README.md",))
    assert (s.logins, s.unmatched) == ((), ())


# --- knowledge risk ----------------------------------------------------------


def test_sole_owner_lines_come_from_live_git_log(repos: Path, history: dict[str, str]) -> None:
    # The wiki's stored authors are stale on purpose: they must be ignored.
    pages = [
        _page("upload-handling", ("up.py",), ("Ada Lovelace",)),  # git: Ada and Bob
        _page("session-store", ("store.py",), ("Ada Lovelace",)),  # git: three people
        _page("billing", ("bill.py",), ("Ada Lovelace", "Bob Ng")),  # git: Bob only
    ]
    _commit(repos / "api", "bill.py", "1\n", "Bob Ng", "bob@example.com")
    assert sole_owner_lines(repos / "api", pages) == (
        "Only Bob Ng has worked on Billing recently.",
    )


def test_sole_owner_lines_make_no_github_calls(repos: Path) -> None:
    # sole_owner_lines takes no gh runner at all; a file with no history gives no line.
    assert sole_owner_lines(repos / "api", [_page("x", ("nothing.py",))]) == ()


# --- adding reviewers --------------------------------------------------------


def test_request_reviewers_uses_the_rest_api(tmp_path: Path) -> None:
    # REST, not `gh pr edit`, which fails on repos with Projects (classic)
    gh = FakeGh({})
    assert request_reviewers(tmp_path, 7, ("ada-l", "bobng"), gh) is None
    assert gh.calls == [
        [
            "api", "--method", "POST", "repos/{owner}/{repo}/pulls/7/requested_reviewers",
            "-f", "reviewers[]=ada-l", "-f", "reviewers[]=bobng",
        ]
    ]


def test_request_reviewers_failure_returns_a_reason(tmp_path: Path) -> None:
    reason = request_reviewers(tmp_path, 7, ("ada-l",), lambda args, cwd: None)
    assert reason == "gh refused the request"


def test_request_reviewers_shows_gh_s_own_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "gh"
    fake.write_text("#!/bin/sh\necho 'HTTP 422: Reviews may only be requested from collaborators.' >&2\nexit 1\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    reason = request_reviewers(tmp_path, 7, ("ada-l",))
    assert reason == "HTTP 422: Reviews may only be requested from collaborators."


def test_request_reviewers_nothing_to_add(tmp_path: Path) -> None:
    gh = FakeGh({})
    assert request_reviewers(tmp_path, 7, (), gh) is None
    assert gh.calls == []


def _api_calls(gh: FakeGh) -> list[list[str]]:
    return [c for c in gh.calls if c[0] == "api" and "/commits/" in c[1]]


def test_a_failed_sha_is_looked_up_once_per_run(repos: Path, tmp_path: Path) -> None:
    api = repos / "api"
    (api / "a.py").write_text("1\n")
    (api / "b.py").write_text("1\n")
    _git(api, "add", ".")
    _git(api, "commit", "-qm", "both", name="Ada", email="ada@x")
    gh = FakeGh({})
    resolver = LoginResolver(repos, tmp_path / "c.json", gh)
    resolver.logins_for_file("api", "a.py")
    resolver.logins_for_file("api", "b.py")
    assert len(_api_calls(gh)) == 1


def test_logins_for_file_is_memoized(repos: Path, tmp_path: Path) -> None:
    _commit(repos / "api", "up.py", "x\n", "Ada", "ada@x")
    gh = FakeGh({}, default="")
    resolver = LoginResolver(repos, tmp_path / "c.json", gh)
    first = resolver.logins_for_file("api", "up.py")
    assert resolver.logins_for_file("api", "up.py") == first
    assert len(_api_calls(gh)) == 1


def test_lookups_stop_after_consecutive_failures(repos: Path, tmp_path: Path) -> None:
    for i in range(10):
        _commit(repos / "api", "up.py", f"{i}\n", "Ada", "ada@x")
    gh = FakeGh({})  # every call fails: offline or rate-limited
    resolver = LoginResolver(repos, tmp_path / "c.json", gh)
    committers = resolver.logins_for_file("api", "up.py")
    assert len(committers) == 10
    assert len(_api_calls(gh)) == 3


def test_unlinked_answers_do_not_stop_lookups(repos: Path, tmp_path: Path) -> None:
    for i in range(5):
        _commit(repos / "api", "up.py", f"{i}\n", "Ada", "ada@x")
    gh = FakeGh({}, default="")
    LoginResolver(repos, tmp_path / "c.json", gh).logins_for_file("api", "up.py")
    assert len(_api_calls(gh)) == 5


def test_lookups_are_capped_per_run(repos: Path, tmp_path: Path) -> None:
    from gitweave.integrations.reviewers import MAX_LOOKUPS_PER_RUN

    for f in range(3):
        for i in range(20):
            _commit(repos / "api", f"f{f}.py", f"{i}\n", "Ada", "ada@x")
    gh = FakeGh({}, default="")
    resolver = LoginResolver(repos, tmp_path / "c.json", gh)
    for f in range(3):
        resolver.logins_for_file("api", f"f{f}.py")
    assert len(_api_calls(gh)) == MAX_LOOKUPS_PER_RUN
