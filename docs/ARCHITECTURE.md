# GitWeave Architecture

How the code is laid out and how a command runs. For usage, see the [user guide](USER_GUIDE.md).

## Module layout

```
gitweave/
├── cli/
│   ├── __init__.py       # main(), GitWeaveGroup (pass-through), lazy command registration
│   ├── context.py        # WorkspaceContext: config, git ops, provider, loaded on first use
│   ├── helpers.py        # error display, resolve_repos, pass-through runner
│   ├── validators.py, progress.py  # repo checks, per-repo progress and summaries
│   ├── pr_router.py      # `pr` group that loads its commands from the provider
│   └── commands/         # setup, status, diff, sync, push, branch, checkout,
│                         # commit, suggest, help, wiki
├── core/
│   ├── config.py         # ConfigManager, WorkspaceConfig, RepoConfig, QuireSettings
│   ├── exceptions.py     # GitWeaveError hierarchy
│   ├── protocols.py      # GitOperationsProtocol, GitHubOperationsProtocol
│   └── types.py          # RepoType, MergeMethod and other literals
├── git/operations.py     # GitOperations (GitPython), find_real_git / get_real_git
├── providers/
│   ├── base.py           # ProviderPlugin and ProviderOperationsProtocol
│   ├── registry.py       # ProviderRegistry, detect_provider_from_url
│   └── github/
│       ├── provider.py   # GitHubProvider.get_pr_commands()
│       ├── operations.py # GitHubOperations: runs the `gh` CLI
│       └── plugins/      # pr_create, pr_list, pr_edit, pr_describe, pr_merge,
│                         # pr_open, pr_checks, pr_review_status, pr_review, shared
├── plugins/              # PRCommandPlugin protocol, loaders, registry, command_to_plugin
├── integrations/         # optional quire support: quire, wiki, describe, reviewers
├── detector.py           # RepoSuggestionEngine (`gitweave suggest`)
├── utils/retry.py        # retry_on_network_error for gh calls
├── review_tui*.py        # `pr review-tui` (experimental, Textual)
└── cli.py                # old import path, re-exports gitweave.cli
```

## How a command is routed

The `gitweave` (and `gw`) entry point is `main()` in `gitweave/cli/__init__.py`.

1. **Find the workspace.** `_find_workspace_root_fast()` walks up from the current folder
   looking for a `.workspace/` directory. It reads no config, so this is cheap.
2. **Inside a repo: plain git.** If the current folder is under `<root>/repos/<name>`,
   `main()` replaces itself with the real git (`os.execvp`), passing all arguments
   unchanged.
3. **Outside a workspace.** Commands git doesn't have (`setup`, `pr`, `wiki`, `suggest`)
   run GitWeave. Everything else, including `--help`, `--version` and `init`, is handed
   to the real git. So `alias git=gitweave` is safe: outside a workspace, `git` stays git,
   and `gitweave setup --help` still shows GitWeave's help.
4. **At the workspace level** (the root, or any folder that isn't one of the repos), the
   Click group `_cli_group` runs. It is a `GitWeaveGroup`:
   - A name it knows (`setup`, `status`, `diff`, `sync`, `push`, `branch`, `checkout`,
     `commit`, `suggest`, `pr`, `wiki`, `help`, `version`, `info`) runs GitWeave's own
     command with its own options.
   - Any other name becomes a pass-through command built on the fly in
     `GitWeaveGroup.get_command()`. It runs `git <name> <args>` in each repo.

The real git is found by `find_real_git()` in `gitweave/git/operations.py`: the
`GITWEAVE_GIT_PATH` environment variable if set, else the first `git` on `PATH` that
isn't GitWeave itself. `get_real_git()` caches the result. If none is found, it raises
`GitBinaryNotFoundError`.

Commands are registered lazily by `_register_commands()`, called through the
`_LazyCliWrapper` that `cli` points to. This avoids circular imports between plugins and
`gitweave.cli`.

### Pass-through

The pass-through command takes three options of its own; everything else goes to git:

- `--gw-repos=a,b` limits it to some repos (default: all). Unknown names are an error.
- `--gw-yes` skips the confirmation for destructive commands.
- `--gw-no-label` drops the `[repo]` line before each repo's output when piped.

`is_destructive_command()` in `cli/helpers.py` matches a fixed list of patterns
(`reset --hard`, `clean -f`, `clean -fd`, `push --force`, `push -f`, `checkout .`,
`restore .`, `branch -D`). `is_interactive_command()` flags `-i`, `--interactive`, `-p`,
`--patch`, and the `mergetool`, `citool` and `gui` sub-commands.

`run_git_in_repos()` then runs git in one of three modes:

- **Terminal:** colored output, with a `[repo]` header per repo.
- **Piped:** no color, stderr lines prefixed with the repo, and a `[repo]` line before
  each repo's stdout unless `--gw-no-label`.
- **Interactive:** one repo at a time, asking before each one.

`print_passthrough_summary()` prints failures on stderr and sets the exit code.

## Workspace context

Every native command gets a `WorkspaceContext` (`cli/context.py`) through
`@pass_context`. It loads what it needs on first use:

- `config_manager` and `config`: find the root and parse `registry.yaml` once.
- `git_ops`: a `GitOperations` for `<root>/repos`.
- `provider`: detected from the first repo's remote URL, GitHub if detection fails.
- `provider_ops` / `github_ops`: the provider's operations object.

Tests inject fakes by setting the private fields (`_config`, `_git_ops`, `_provider_ops`, ...).

## Configuration

`ConfigManager.load_registry()` (`core/config.py`) reads `.workspace/registry.yaml` and
returns a `WorkspaceConfig`. Keys:

| Key | Meaning |
|-----|---------|
| `version` | Parsed and stored, not used for anything. |
| `repos` | Name to `RepoConfig`: `url` (required, checked), `depends_on` (list), `type` (`library`, `framework`, `deployment` or `research`; anything else becomes `library`), `primary` (bool), `test_command`. |
| `suggestion_rules` | List of `{keywords: [...], repos: [...]}` for `suggest`. |
| `pr_template` | A string template for PR bodies. |
| `plugin_paths` | Extra folders to load PR command plugins from. |
| `quire` | Optional: `provider`, `model`, `host`, `num_ctx`, `reviewers`, `people`. |

`WorkspaceConfig` gives the dependency graph: `get_dependencies()` (transitive, and it
raises `CircularDependencyError` on a cycle), `get_dependents()`, and
`topological_sort()` (Kahn's algorithm, dependencies first). `pr create` and `pr merge`
use that order.

## Git operations

`GitOperations` (`git/operations.py`) wraps GitPython for one workspace: clone, status
(`GitStatus`: branch, staged, modified, untracked, ahead, behind), branch create and
checkout, pull, fetch, push, diff summaries, and the comparisons the PR commands need
(`resolve_base_ref`, `has_unmerged_changes`, `changed_files_not_in_base`,
`commits_not_in_base`).

`resolve_repos()` in `cli/helpers.py` turns a `--repos` value into names: `all`, a
comma-separated list, or `auto` (repos with uncommitted changes). `push` reads `auto` as
"repos with commits not on the remote" (`get_unpushed_repos`).

## PR commands: providers and plugins

`gitweave pr` is a `PRCommandGroup` (`cli/pr_router.py`). On first use it asks the
workspace's provider for its command group with `provider.get_pr_commands()` and copies
those commands in. If the workspace can't be loaded, it uses the default provider, so
`gitweave pr --help` works anywhere.

GitHub is the only provider today. `GitHubProvider` (`providers/github/provider.py`)
registers the built-in commands from `providers/github/plugins/`, then discovers extra
plugins with `ProviderPluginLoader`. Plugin folders, in order: the built-in ones,
`~/.gitweave/plugins/github/`, `GITWEAVE_PLUGIN_PATH`, and `plugin_paths` from the
registry. A plugin whose name clashes with a built-in command is skipped with a warning.
A plugin is any object that follows `PRCommandPlugin` (`plugins/base.py`);
`command_to_plugin()` in `plugins/helpers.py` wraps a plain Click command.

`GitHubOperations` (`providers/github/operations.py`) calls the `gh` CLI with
`subprocess`, and retries network failures with `retry_on_network_error`.

### pr create

1. Check `gh` is installed and logged in.
2. Pick repos whose branch has work not on `--base`; skip the rest with a note.
3. Stop if any of them has uncommitted changes or an unpushed branch.
4. Get a title and body per repo: `--summaries-file`, `--interactive`, or one
   `--title`/`--body` for all.
5. Sort by dependency order, show the plan, ask to confirm.
6. Create the PRs in order, then edit the earlier ones so every PR lists all the others
   (`_create_prs_linked`). `--no-link` skips the links.

### pr merge

`_validate_merge_readiness()` checks each PR (approvals, checks, conflicts) and blocks a
repo while one of its `depends_on` repos is not merged yet, including a dependency
outside this merge that still has an open PR on the same branch. `_merge_prs_in_order()`
then merges in dependency order and stops at the first failure.

## Repo suggestions

`RepoSuggestionEngine` (`detector.py`) collects reasons per repo:

- **keyword:** a `suggestion_rules` keyword appears in the task, as a whole word.
- **mention:** the repo's name appears in the task (any separator, or none).
- **wiki page:** with a quire wiki, the task matches one of the repo's pages
  (`score_pages` in `integrations/wiki.py`); at most 3 wiki reasons per repo.
- **wiki similar:** the same idea in another repo, from quire's similarity links.
- **dependency:** the repo depends on a matched repo. Suggest adds the **dependents** of
  a match, since they may need to change too.

Scoring, in `_calculate_suggestions()`:

1. For repos matched directly (keyword, mention or own wiki page), strength is 1 per
   keyword or mention, plus the repo's best wiki score divided by the best wiki score of
   all repos.
2. Confidence is strength over the strongest repo's strength, times 1.5 if mentioned by
   name, times 1.2 if `primary`, times 0.6 if only wiki pages matched. Capped at 1.0.
3. A repo reached only through another (dependency or wiki similar) gets half of that
   repo's confidence, and never more than the lowest directly matched repo.

Results below `--min-confidence` (default 0.1) are dropped. `suggest --deep` also asks quire's agent.

## quire integration

Everything in `integrations/` and `cli/commands/wiki.py` is optional. It needs the
`quire` extra (`pip install 'gitweave[quire] @ git+https://github.com/AymenKhouja/gitweave.git'`);
without it, `require_quire()` raises `QuireNotInstalledError` with the install command.

- `integrations/quire.py` is the only module that imports quire: building the wiki,
  the graph viewer, the question agent, and model clients for the five providers
  (`ollama`, `anthropic`, `gemini`, `openai`, `claude-code`).
- `integrations/wiki.py` reads the wiki in `.workspace/wiki` (pages, similarity links)
  without quire.
- `integrations/describe.py` builds the prompt for `pr describe --local` and
  `--summaries`, and writes the summaries YAML.
- `integrations/reviewers.py` finds who wrote the changed code (git log), maps them to
  GitHub logins (`gh`, cached in `.workspace/wiki/.logins.json`) for
  `pr create --reviewers auto`, and finds sole owners for `--wiki-notes`.

Who uses it:

- `wiki build` / `view` / `ask`: build the wiki, open its graph, ask questions.
- `sync`: after pulling, `refresh_wiki_after_sync()` updates the wiki, but only if it
  was built with Ollama. For any other provider it prints a note instead, so code is not
  sent out on every sync. `--no-wiki` skips it.
- `suggest`: reads the wiki if one exists.
- `pr describe <repo>`: with no flag, it runs no model. It prints the branch, commits,
  diff and the repo's PR template on stdout, and next steps on stderr. `--local` has a
  model write the description; `--apply` puts it on the open PR. `--summaries FILE`
  writes a title and body per changed repo for `pr create -s`, and never overwrites FILE.
- `pr create --reviewers auto` and `--wiki-notes`.

## Errors

All expected errors derive from `GitWeaveError` (`core/exceptions.py`), which carries a
`message` and an optional `suggestion`:

```
GitWeaveError
├── WorkspaceError > WorkspaceNotFoundError
├── ConfigError > RegistryNotFoundError, InvalidConfigError, CircularDependencyError
├── GitError > RepositoryNotFoundError, BranchNotFoundError, CloneError,
│              RemoteOperationError, UncommittedChangesError, GitBinaryNotFoundError
├── GitHubError > GitHubAuthError, GitHubCLINotFoundError, PRCreationError,
│                 PRUpdateError, PRNotFoundError, MergeBlockedError, MergeConflictError
├── DependencyError > MissingDependencyError
├── ValidationError
└── QuireError > QuireNotInstalledError, QuireProviderUnavailableError,
                 QuireModelUnavailableError (> QuireModelNotPulledError), DiffTooLargeError
```

The `@gitweave_error_handler` decorator (`cli/helpers.py`) catches them, and
`display_error()` prints a red "GitWeave Error" panel with the message and the
suggestion, then exits with code 1. Other exceptions get a Rich traceback;
`--debug` or `GITWEAVE_DEBUG=1` adds local variables.

Commands that run per repo (`setup`, `branch`, `commit`, `push`, `sync`, ...) wrap each
repo's work in `handle_repo_operation()`, so one repo failing is reported in the summary
and the others still run. The command exits 1 if any repo failed.
