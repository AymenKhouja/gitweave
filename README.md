<p align="center">
  <img src="docs/assets/logo.svg" alt="GitWeave logo: three woven strands" width="120">
</p>

# GitWeave

**One change, many repos: open and merge the PRs in dependency order, and keep typing `git`.**

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

GitWeave is a CLI for people who work in a few related repositories that depend on
each other, like a shared library, an API that uses it, and a service that uses both.

## The problem

A feature that touches `shared-lib`, `api-service` and `ml-models` turns into three
branches, three commits, three pushes and three PRs. Then the usual mistakes happen:

- The PRs don't mention each other, so reviewers only see one third of the change.
- Someone merges `api-service` before `shared-lib`, and `main` breaks.
- You lose track of which repo is on which branch.

## What GitWeave does differently

**1. PRs that know their dependencies.** You declare `depends_on` once. `gitweave pr create`
opens the PRs in dependency order, and every PR links to all the others. `gitweave pr merge`
merges in that same order, and it refuses to merge a repo while one of its dependencies
is still open.

**2. It *is* git.** Any git command works across every repo: `gitweave stash`,
`gitweave log --oneline -3`, `gitweave tag v1.2.0`. You can `alias git=gitweave`: inside any
of the workspace's repos, it hands off to the real `git` binary, so `git` stays plain git.
Outside a workspace it does too, except for the commands git doesn't have (`setup`, `pr`,
`wiki`, `suggest`, `info`), which run GitWeave. At the workspace level (the root, or any folder that
isn't one of the repos), `git` means GitWeave. There, `setup`, `status`, `diff`, `branch`,
`checkout`, `commit` and `push` are GitWeave's own commands with their own options, so
`git status --short` fails and `git checkout -- file` is read as a branch name. The hand-off
costs about 0.2 s of Python startup per call.

**3. Built to be driven by an AI agent.** Every step is a plain command with plain output.
`gitweave pr describe` packages a repo's diff and commits for an agent to summarize, and
`pr create --summaries-file` takes the agent's per-repo titles and descriptions.

**4. Optional: it knows your code.** With [quire](https://github.com/Heni-Loukil/quire)
by Heni Loukil, GitWeave builds a wiki of every repo on a local model. That wiki then
picks the repos a task touches, writes PR titles and descriptions, and suggests reviewers.
Everything in point 4 is quire's work; see [Built on quire](#built-on-quire).

## Quick start

You need Python 3.12+ and git. The `pr` commands also need the
[GitHub CLI](https://cli.github.com/) (`gh`), logged in with `gh auth login`.

```bash
pip install git+https://github.com/AymenKhouja/gitweave.git
```

In a [uv](https://docs.astral.sh/uv/) virtual environment, use `uv pip install` with the same URL.

Make an empty folder. It becomes the workspace root, and the repos are cloned into its
`repos/` folder:

```bash
mkdir my-ws && cd my-ws
```

Describe your repos in `.workspace/registry.yaml`:

```yaml
repos:
  shared-lib:
    url: git@github.com:your-org/shared-lib.git
    depends_on: []
  api-service:
    url: git@github.com:your-org/api-service.git
    depends_on: [shared-lib]
  ml-models:
    url: git@github.com:your-org/ml-models.git
    depends_on: [shared-lib]

# Optional: words in a task that point to a repo, for `gitweave suggest`
suggestion_rules:
  - keywords: [timeout, retry, http]
    repos: [shared-lib]
  - keywords: [auth, endpoint]
    repos: [api-service]
  - keywords: [model, training]
    repos: [ml-models]
```

Then clone everything into `repos/`:

```bash
gitweave setup
```

It keeps your `registry.yaml` and clones every repo. With no registry yet, it writes a
template to fill in and stops; run it again once the registry lists your repos.

## A typical change

```bash
gitweave branch feature/add-auth          # same branch in every repo
# ...edit code in repos/shared-lib and repos/api-service...
gitweave status                           # what changed, where
gitweave commit -a -m "feat: add auth"    # commits only the repos that changed
gitweave push -u
gitweave pr create                        # shared-lib first, then api-service; each links the other
gitweave pr merge                         # merges in dependency order, stops on blockers
```

`branch`, `commit` and `push` show what they will do and ask before doing it. Pass `-y` to
skip the question, for example when an agent runs them. `commit -a` stages everything with
`git add -A` first, so unlike `git commit -a` it also commits new, untracked files.

## Git pass-through

Any command GitWeave doesn't define itself goes to git, once per repo, with a `[repo]` label before each repo's output:

```bash
gitweave log --oneline -3
gitweave stash --gw-repos=api-service     # only some repos
gitweave reset --hard                     # destructive commands ask first
gitweave reset --hard --gw-yes            # ...unless you skip the prompt
gitweave help rebase                      # git's own man page
```

When the output is piped and more than one repo runs, the `[repo]` label lines go to stdout too,
so scripts that expect raw git output should pass `--gw-no-label` or target one repo.
Interactive commands such as `rebase -i` run one repo at a time. `gw` is a short alias
for `gitweave`. Commands GitWeave defines itself (`setup`, `status`, `diff`, `branch`,
`checkout`, `commit`, `push`) don't pass through: see `gitweave <command> --help` for their
options.

## The workflow, with and without a model

Without a model, GitWeave is plain git across repos. You (or your AI agent) write the
PR text:

```bash
gitweave sync                              # pull every repo
gitweave suggest "add a request timeout"   # repos from your keyword rules and depends_on
gitweave branch feature/timeout            # every repo
# ...edit repos/shared-lib and repos/api-service...
gitweave commit -a -m "feat: default request timeout"
gitweave push -u
gitweave pr describe api-service           # context to write from: commits, diff, PR template
gitweave pr create -s summaries.yaml       # one title and body per repo, written by you
```

`pr describe` prints context, not a description. Read it, or pipe it to the model you use:
`gitweave pr describe api-service | claude -p "Write a PR title and description for this change"`.
The summaries file format is in [examples/summaries.yaml](examples/summaries.yaml).
`pr create` skips repos whose branch has nothing new compared to `main`, like `ml-models` here.

With quire and a model, the same steps get help. Steps marked `model` call it:

```bash
gitweave wiki build                        # model, once: a wiki of every repo
gitweave sync                              # model (Ollama): updates the wiki for repos with new commits
gitweave suggest "add a request timeout"   # also matches what each repo's code does
gitweave suggest --deep "add a request timeout"   # model: quire's agent, with file:line citations
gitweave branch feature/timeout
# ...edit...
gitweave commit -a -m "feat: default request timeout"
gitweave push -u
gitweave pr describe --summaries summaries.yaml   # model: a title and body per repo
gitweave pr create -s summaries.yaml --reviewers auto --wiki-notes
```

Check `summaries.yaml` before `pr create`: a model wrote it. Steps without `model` run no
model and work without quire installed; `suggest` reads the wiki if one exists. `pr create`
uses the wiki only when asked: `--reviewers auto` looks the authors up on GitHub, and
`--wiki-notes` adds wiki sections to the PR descriptions. The model can be local (Ollama, the
default) or Claude (`--provider claude-code`, which uses your Claude Code login).

## A wiki of your repos, on a local model

GitWeave can use [quire](https://github.com/Heni-Loukil/quire) to build a Markdown wiki of
every repo in `repos/`: one page per idea, written from the code, with who worked on it
from git history. Install it with
`pip install 'gitweave[quire] @ git+https://github.com/AymenKhouja/gitweave.git'` and pull a
model for [Ollama](https://ollama.com) (`ollama pull qwen3:8b`). Then:

```bash
gitweave wiki build                        # writes .workspace/wiki (ignored by git)
gitweave wiki view                         # opens the graph of ideas, people and repos
gitweave wiki ask "where are uploads validated?"
```

Once the wiki exists, other commands use it:

- `gitweave sync` keeps it up to date, with the provider and model of the last `wiki build`.
  Repos with no new commits cost no model call. Sync only refreshes a wiki built with Ollama:
  for any other provider it would send code out on every sync, so it says to run
  `gitweave wiki build` instead.
- `gitweave pr describe <repo> --local` writes the PR description on your machine, from the
  diff, with the wiki pages it touches as background. `--apply` puts it on the open PR. If
  the model can't run, it fails and prints nothing on stdout.
- `gitweave pr describe --summaries summaries.yaml` writes a title and description for every
  registered repo with changes, ready for `gitweave pr create -s summaries.yaml`. It never
  overwrites the file.
- `gitweave suggest` also matches the task against the wiki's pages (titles, summaries and
  text). When quire found the same idea in another repo, that repo is suggested too. A repo
  the task matches itself (by name, keyword or its own page) ranks above one it only reaches
  through `depends_on` or the same idea.
  `--deep` asks quire's agent, which answers with checked `file:line` citations.
- `gitweave pr create --reviewers auto` requests reviews from the people who wrote the code
  you changed (it looks their commits up on GitHub). `--wiki-notes` adds two sections to each
  PR description, shown before you confirm: "Same idea elsewhere" (names the other repo and
  its idea, so leave it off when a public PR should not mention a private repo) and
  "Knowledge risk" (ideas only one person has committed to recently, from the git log).

With Ollama, your code stays on your machine. Other providers (`--provider claude-code`,
`anthropic`, `gemini`, `openai`) send it to that provider; all five come from quire.
`anthropic`, `gemini` and `openai` need their SDK (`pip install anthropic`, `google-genai` or
`openai`), `openai` has no default model so it needs `--model`, and `claude-code` needs the
`claude` CLI. Settings go in a `quire:` block in `.workspace/registry.yaml`;
see the [user guide](docs/USER_GUIDE.md#workspace-wiki-quire).

### Built on quire

The wiki, the question-answering agent and the people graph are
[quire](https://github.com/Heni-Loukil/quire), by Heni Loukil, which builds on Andrej
Karpathy's [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)
pattern. GitWeave only runs it on the workspace and reads what it writes.

## Commands

| Command | What it does |
|---------|-------------|
| `gitweave setup` | Clone every repo in the registry into `repos/` |
| `gitweave status` | Branch, changes and ahead/behind for each repo |
| `gitweave sync` | Pull the latest changes in every repo (skips branches with nothing to pull, says why) |
| `gitweave branch <name>` / `checkout <branch>` | Same branch across every repo (`--repos a,b` for some) |
| `gitweave diff [--full]` | Summary or full diff across repos |
| `gitweave commit -m <msg> [-a]` | Commit in every repo that has changes |
| `gitweave push [-u]` | Push every repo that has new commits (sets the upstream on first push) |
| `gitweave pr create` | Open cross-linked PRs in dependency order |
| `gitweave pr merge` | Merge in dependency order, with checks |
| `gitweave pr list` / `checks` / `review-status` | See PR state across repos |
| `gitweave pr describe <repo>` | Print the context a PR description is written from (`--local`: a model writes it) |
| `gitweave pr describe --summaries <file>` | A model writes a title and body per changed repo, for `pr create -s` |
| `gitweave suggest <task>` | Which repos a task probably touches |
| `gitweave wiki build` / `view` / `ask` | A wiki of the repos, built by quire (optional) |
| `gitweave <any git command>` | Run it in every repo |

`branch`, `checkout`, `commit`, `push` and `sync` accept `--repos a,b` to limit them to some repos.

## How it compares

| Tool | Runs git across repos | Linked PRs | Merges in dependency order |
|------|:---:|:---:|:---:|
| **GitWeave** | ✅ (and falls back to plain git) | ✅ | ✅ from `depends_on` |
| [gitgrip](https://github.com/synapt-dev/grip) | ✅ (`gr forall`) | ✅ | Declared order or a hand-written list |
| [gita](https://github.com/nosarthur/gita), [mani](https://github.com/alajmo/mani) | ✅ | ❌ | ❌ |
| [git-xargs](https://github.com/gruntwork-io/git-xargs), [multi-gitter](https://github.com/lindell/multi-gitter) | Runs a script | Opens PRs, not linked | ❌ |
| GitHub stacked PRs | ❌ | Within one repo only | Within one repo only |

## Docs

- [User guide](docs/USER_GUIDE.md)
- [PR workflows](docs/PR_WORKFLOWS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)

## Development

```bash
git clone https://github.com/AymenKhouja/gitweave.git && cd gitweave
uv pip install -e ".[dev]"
pytest
```

## Acknowledgements

The wiki, its knowledge graph, the question-answering agent and the model providers come
from [quire](https://github.com/Heni-Loukil/quire) by
[Heni Loukil](https://github.com/Heni-Loukil) (MIT). quire builds on Andrej Karpathy's
[LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) pattern.
GitWeave runs quire on the workspace and reads what it writes; it does not copy its code.

## License

MIT. See [LICENSE](LICENSE).
