"""Tests for the wiki stage and --deep in `gitweave suggest`."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner, Result

from gitweave.cli import cli
from gitweave.core.config import RepoConfig, SuggestionRule, WorkspaceConfig
from gitweave.detector import RepoSuggestionEngine, Suggestion
from gitweave.integrations.quire import AskResult
from gitweave.integrations.wiki import WIKI_MATCH_THRESHOLD, Wiki, load_wiki, score_pages

pytest.importorskip("quire")


def _texts(suggestion: Suggestion) -> list[str]:
    return [str(reason) for reason in suggestion.reasons]


def _wiki(path: Path) -> Wiki:
    wiki = load_wiki(path)
    assert wiki is not None
    return wiki


@pytest.fixture
def config() -> WorkspaceConfig:
    return WorkspaceConfig(
        version="1.0",
        repos={
            "api": RepoConfig(name="api", url="git@github.com:example/api.git"),
            "web": RepoConfig(name="web", url="git@github.com:example/web.git"),
        },
        suggestion_rules=[SuggestionRule(keywords=("billing",), repos=("api",))],
        pr_template="",
    )


# --- scoring -----------------------------------------------------------------


def test_score_pages_finds_paraphrase(fixture_wiki: Path) -> None:
    scored = score_pages(_wiki(fixture_wiki), "fix how uploaded images get stored")
    assert scored[0][0].slug == "upload-handling"
    assert all(score >= WIKI_MATCH_THRESHOLD for _, score in scored)
    assert [s for _, s in scored] == sorted((s for _, s in scored), reverse=True)


def test_score_pages_unrelated_text_matches_nothing(fixture_wiki: Path) -> None:
    assert score_pages(_wiki(fixture_wiki), "rotate the billing keys") == []


def test_score_pages_empty_wiki(tmp_path: Path) -> None:
    assert score_pages(Wiki(pages={}), "anything at all") == []


# --- engine ------------------------------------------------------------------


def test_engine_without_wiki_matches_old_results(config: WorkspaceConfig) -> None:
    old = RepoSuggestionEngine(config).suggest("billing in api", min_confidence=0.0)
    new = RepoSuggestionEngine(config, wiki=None).suggest("billing in api", min_confidence=0.0)
    assert old == new


def test_engine_wiki_adds_reason_and_repo(config: WorkspaceConfig, fixture_wiki: Path) -> None:
    engine = RepoSuggestionEngine(config, wiki=_wiki(fixture_wiki))
    suggestions = engine.suggest("fix how uploaded images get stored", min_confidence=0.0)
    by_repo = {s.repo: s for s in suggestions}
    assert 'wiki: "Upload handling"' in _texts(by_repo["api"])


def test_engine_wiki_reasons_capped_at_three(config: WorkspaceConfig) -> None:
    from gitweave.integrations.wiki import WikiPage

    pages = {
        f"p{i}": WikiPage(
            slug=f"p{i}",
            repo="api",
            title=f"Upload step {i}",
            summary="uploaded images stored",
            aliases=(),
            sources=(),
            authors=(),
        )
        for i in range(5)
    }
    pages["other"] = WikiPage(
        slug="other",
        repo="web",
        title="Billing",
        summary="invoices",
        aliases=(),
        sources=(),
        authors=(),
    )
    engine = RepoSuggestionEngine(config, wiki=Wiki(pages=pages))
    [api] = [s for s in engine.suggest("uploaded images stored", 0.0) if s.repo == "api"]
    assert len([r for r in _texts(api) if r.startswith("wiki: ")]) == 3


def test_engine_ignores_pages_of_repos_not_in_registry(
    config: WorkspaceConfig, fixture_wiki: Path
) -> None:
    del config.repos["web"]
    engine = RepoSuggestionEngine(config, wiki=_wiki(fixture_wiki))
    assert {s.repo for s in engine.suggest("browser form picture", 0.0)} <= {"api"}


# --- command -----------------------------------------------------------------


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "ws"
    (root / ".workspace").mkdir(parents=True)
    (root / ".workspace" / "registry.yaml").write_text(
        'version: "1.0"\nrepos:\n'
        '  api:\n    url: "git@github.com:example/api.git"\n'
        '  web:\n    url: "git@github.com:example/web.git"\n'
    )
    (root / "repos" / "api").mkdir(parents=True)
    (root / "repos" / "web").mkdir(parents=True)
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def ws_wiki(workspace: Path) -> Path:
    target = workspace / ".workspace" / "wiki"
    shutil.copytree(Path(__file__).parent.parent / "fixtures" / "wiki", target)
    return target


@pytest.fixture
def ollama_up(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    from types import SimpleNamespace

    client = MagicMock()
    client.return_value.list.return_value = SimpleNamespace(
        models=[SimpleNamespace(model="qwen3:8b")]
    )
    monkeypatch.setattr("ollama.Client", client)
    return client


def _suggest(*args: str) -> Result:
    return CliRunner().invoke(cli, ["suggest", *args])


def test_suggest_uses_wiki_when_present(workspace: Path, ws_wiki: Path) -> None:
    result = _suggest("fix how uploaded images get stored")
    assert result.exit_code == 0, result.output
    assert "Upload handling" in result.output


def test_suggest_deep_prints_answer_and_unverified(
    workspace: Path, ws_wiki: Path, ollama_up: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    questions: list[str] = []

    def fake_ask(out: Path, question: str, client: object) -> AskResult:
        questions.append(question)
        return AskResult(
            text="Only api: storage lives in src/upload.py.",
            pages=("upload-handling",),
            code=("src/upload.py:1-20",),
            unverified=("src/ghost.py:3",),
            trace=(),
        )

    monkeypatch.setattr("gitweave.integrations.quire.ask_wiki", fake_ask)
    result = _suggest("fix how uploaded images get stored", "--deep")
    assert result.exit_code == 0, result.output
    assert questions == [
        "Which of these repositories would this task need changes in, and why: "
        "fix how uploaded images get stored? Repositories: api, web."
    ]
    out = " ".join(result.output.split())
    assert "Only api: storage lives in src/upload.py." in out
    assert "src/upload.py:1-20" in out
    assert "src/ghost.py:3" in out


def test_suggest_deep_ollama_down_fails(
    workspace: Path, ws_wiki: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = MagicMock()
    client.return_value.list.side_effect = ConnectionError("refused")
    monkeypatch.setattr("ollama.Client", client)
    result = _suggest("anything", "--deep")
    assert result.exit_code != 0
    assert "ollama serve" in result.output


def test_suggest_deep_without_wiki_says_build_first(workspace: Path, ollama_up: MagicMock) -> None:
    result = _suggest("anything", "--deep")
    assert result.exit_code != 0
    assert "gitweave wiki build" in result.output


def test_suggest_quire_installed_no_wiki_prints_hint(workspace: Path) -> None:
    result = _suggest("billing")
    assert result.exit_code == 0, result.output
    assert "gitweave wiki build" in result.output


def test_suggest_quire_missing_prints_no_hint(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "quire", None)
    result = _suggest("billing")
    assert result.exit_code == 0, result.output
    assert "wiki" not in result.output.lower()


@pytest.mark.parametrize(
    "task",
    [
        "rename the database column for user emails",
        "store user preferences",
        "make the server send fewer logs",
    ],
)
def test_score_pages_ignores_incidental_words(fixture_wiki: Path, task: str) -> None:
    assert score_pages(_wiki(fixture_wiki), task) == []


def test_wiki_only_repo_is_not_full_confidence(config: WorkspaceConfig, fixture_wiki: Path) -> None:
    engine = RepoSuggestionEngine(config, wiki=_wiki(fixture_wiki))
    [api] = [
        s for s in engine.suggest("fix how uploaded images get stored", 0.0) if s.repo == "api"
    ]
    assert all(r.startswith("wiki: ") for r in _texts(api))
    assert api.confidence <= 0.6


# --- body words and SIMILAR edges ---------------------------------------------


def _page(slug: str, repo: str, title: str, summary: str, body: str = "") -> object:
    from gitweave.integrations.wiki import WikiPage

    return WikiPage(
        slug=slug,
        repo=repo,
        title=title,
        summary=summary,
        aliases=(),
        sources=(),
        authors=(),
        body=body,
    )


THIN_CONFIG = _page(
    "configuration-and-settings",
    "api",
    "Configuration and Settings",
    "HTTPX configuration and settings options.",
    "The Timeout class sets the default connect, read and write timeouts.",
)


FILLER = _page("logging", "web", "Logging", "Writes log lines.", "Formats and ships logs.")


def test_score_pages_counts_words_from_the_page_body() -> None:
    wiki = Wiki(pages={THIN_CONFIG.slug: THIN_CONFIG, FILLER.slug: FILLER})
    task = "add a default connect timeout setting used by the transport"
    assert [p.slug for p, _ in score_pages(wiki, task)] == ["configuration-and-settings"]


def test_body_words_alone_never_match_without_a_title_word() -> None:
    page = _page(
        "billing",
        "api",
        "Billing",
        "Invoices.",
        "Stores user preferences on the server for each user.",
    )
    wiki = Wiki(pages={page.slug: page, FILLER.slug: FILLER})
    assert score_pages(wiki, "store user preferences") == []


def test_related_links_section_is_not_body_text(tmp_path: Path) -> None:
    page = tmp_path / "concepts" / "api" / "billing.md"
    page.parent.mkdir(parents=True)
    page.write_text(
        "---\ntitle: Billing\nrepo: api\nsummary: Invoices.\n---\n\n# Billing\n\n"
        "Sends invoices.\n\n## Related\n- [[upload-handling]] Upload handling for images\n"
    )
    wiki = _wiki(tmp_path)
    assert "Sends invoices." in wiki.pages["billing"].body
    assert "Upload handling" not in wiki.pages["billing"].body


def test_page_body_is_loaded(fixture_wiki: Path) -> None:
    assert "validates files" in _wiki(fixture_wiki).pages["upload-handling"].body


def _similar_wiki() -> Wiki:
    api = _page("upload", "api", "Upload handling", "Stores uploaded images.")
    web = _page("picker", "web", "Picture picker", "A browser widget.")
    return Wiki(
        pages={"upload": api, "picker": web, FILLER.slug: FILLER},
        similar={"upload": ("picker",), "picker": ("upload",)},
    )


def test_engine_follows_similar_edges_to_other_repos(config: WorkspaceConfig) -> None:
    engine = RepoSuggestionEngine(config, wiki=_similar_wiki())
    by_repo = {s.repo: s for s in engine.suggest("fix how uploaded images get stored", 0.0)}
    assert _texts(by_repo["web"]) == ['wiki: same idea as "Upload handling" in api']
    assert by_repo["web"].confidence <= 0.6


def test_similar_target_already_matched_gets_no_second_reason(
    config: WorkspaceConfig, fixture_wiki: Path
) -> None:
    engine = RepoSuggestionEngine(config, wiki=_wiki(fixture_wiki))
    by_repo = {s.repo: s for s in engine.suggest("fix the image upload form", 0.0)}
    assert _texts(by_repo["web"]) == ['wiki: "Image upload form"']


def test_similar_edges_to_repos_not_in_registry_are_ignored(config: WorkspaceConfig) -> None:
    del config.repos["web"]
    engine = RepoSuggestionEngine(config, wiki=_similar_wiki())
    assert {s.repo for s in engine.suggest("fix how uploaded images get stored", 0.0)} == {"api"}


# --- ranking: direct matches above repos reached through another ---------------


@pytest.fixture
def linked_config() -> WorkspaceConfig:
    """web depends on api; docs is unrelated."""
    return WorkspaceConfig(
        version="1.0",
        repos={
            "api": RepoConfig(name="api", url="git@github.com:example/api.git"),
            "web": RepoConfig(
                name="web", url="git@github.com:example/web.git", depends_on=("api",)
            ),
            "docs": RepoConfig(name="docs", url="git@github.com:example/docs.git"),
        },
        suggestion_rules=[SuggestionRule(keywords=("billing",), repos=("docs",))],
        pr_template="",
    )


def _ranked(config: WorkspaceConfig, wiki: Wiki | None, task: str) -> list[tuple[str, float]]:
    engine = RepoSuggestionEngine(config, wiki=wiki)
    return [(s.repo, s.confidence) for s in engine.suggest(task, 0.0)]


def test_owner_of_the_idea_ranks_above_its_dependent(linked_config: WorkspaceConfig) -> None:
    # The review's repro: web has a weaker page plus "depends on api"; api owns the idea.
    owner = _page("upload-validation", "api", "Upload validation", "Checks upload size and type.")
    weaker = _page("file-uploads", "web", "File uploads", "A form that sends files.")
    wiki = Wiki(pages={owner.slug: owner, weaker.slug: weaker, FILLER.slug: FILLER})
    ranked = _ranked(linked_config, wiki, "validate the upload size")
    assert [repo for repo, _ in ranked] == ["api", "web"]
    assert ranked[0][1] > ranked[1][1]


def test_dependency_only_repo_ranks_below_every_direct_match(
    linked_config: WorkspaceConfig,
) -> None:
    # api is matched strongly, docs by keyword; web only depends on api.
    page = _page("session-store", "api", "Session store", "Keeps user sessions.")
    wiki = Wiki(pages={page.slug: page, FILLER.slug: FILLER})
    ranked = dict(_ranked(linked_config, wiki, "session store for billing"))
    assert ranked["web"] < min(ranked["api"], ranked["docs"])
    assert ranked["web"] <= RepoSuggestionEngine.INDIRECT_FACTOR * ranked["api"]


def test_similar_only_repo_ranks_below_the_matched_repo(config: WorkspaceConfig) -> None:
    ranked = _ranked(config, _similar_wiki(), "fix how uploaded images get stored")
    assert [repo for repo, _ in ranked] == ["api", "web"]
    assert ranked[1][1] < ranked[0][1]


def test_explicit_mention_beats_several_wiki_hits(config: WorkspaceConfig) -> None:
    pages = [
        _page("upload-handling", "api", "Upload handling", "Stores uploaded images."),
        _page("image-resize", "api", "Image resize", "Resizes uploaded images."),
        _page("image-store", "api", "Image store", "Keeps uploaded images on disk."),
    ]
    wiki = Wiki(pages={p.slug: p for p in pages})
    task = "web: image upload handling, image resize and image store for uploaded images"
    ranked = _ranked(config, wiki, task)
    assert ranked[0] == ("web", 1.0)
    assert ranked[1][0] == "api"
    assert ranked[1][1] <= RepoSuggestionEngine.WIKI_ONLY_FACTOR


def test_wiki_pages_count_as_one_reason(linked_config: WorkspaceConfig) -> None:
    # Three pages on api must not outweigh a keyword match on docs.
    pages = [
        _page(f"upload-{i}", "api", f"Upload step {i}", "uploaded images stored")
        for i in range(3)
    ]
    wiki = Wiki(pages={p.slug: p for p in [*pages, FILLER]})
    ranked = _ranked(linked_config, wiki, "uploaded images stored for billing")
    assert ranked[0] == ("docs", 1.0)
    assert dict(ranked)["api"] == pytest.approx(RepoSuggestionEngine.WIKI_ONLY_FACTOR)


def test_better_wiki_match_gets_higher_confidence(config: WorkspaceConfig) -> None:
    strong = _page("upload-validation", "api", "Upload validation", "Validates the upload size.")
    weak = _page("upload-form", "web", "Upload form", "A browser form that shows the upload size.")
    wiki = Wiki(pages={strong.slug: strong, weak.slug: weak, FILLER.slug: FILLER})
    ranked = _ranked(config, wiki, "validate the upload size")
    assert [repo for repo, _ in ranked] == ["api", "web"]
    assert ranked[0][1] == pytest.approx(RepoSuggestionEngine.WIKI_ONLY_FACTOR)
    assert ranked[1][1] < ranked[0][1]


# --- printing: wiki titles are text, never markup ----------------------------


@pytest.mark.parametrize(
    "title",
    ["Retry config [/] and what the client depends on", "Dict[str] parsing", "[bold]Loud[/bold]"],
)
def test_suggest_prints_wiki_titles_literally(workspace: Path, title: str) -> None:
    page = workspace / ".workspace" / "wiki" / "concepts" / "api" / "odd.md"
    page.parent.mkdir(parents=True)
    page.write_text(
        f'---\ntitle: "{title}"\nrepo: api\nsummary: Retry parsing settings.\n---\n\n# x\n'
    )
    (page.parent / "filler.md").write_text(
        "---\ntitle: Logging\nrepo: api\nsummary: Writes log lines.\n---\n\n# Logging\n"
    )
    result = _suggest(title, "retry parsing")
    assert result.exit_code == 0, result.output
    out = " ".join(result.output.split())
    assert f'wiki: "{title}"' in out
    assert "depends on:" not in out
