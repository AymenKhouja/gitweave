# GitWeave User Guide

Complete guide to using GitWeave for multi-repo development.

## Table of Contents

- [Getting Started](#getting-started)
- [Core Concepts](#core-concepts)
- [Command Reference](#command-reference)
- [Workflows](#workflows)
- [Best Practices](#best-practices)
- [FAQ](#faq)

## Getting Started

### Installation

1. **Prerequisites:** Python 3.12 or higher and git. The `pr` commands also need the
   [GitHub CLI](https://cli.github.com/) (`gh`).

2. **Install:**
   ```bash
   pip install git+https://github.com/AymenKhouja/gitweave.git
   ```
   In a [uv](https://docs.astral.sh/uv/) virtual environment, use `uv pip install` with the
   same URL. This installs two commands, `gitweave` and its short alias `gw`.

3. **Authenticate** (only needed for the `pr` commands):
   ```bash
   gh auth login
   ```

### Initial Configuration

Make an empty folder for the workspace. It becomes the workspace root:

```bash
mkdir my-ws && cd my-ws
```

Create `.workspace/registry.yaml` in it with your repository configuration:

```yaml
repos:
  # Core library (no dependencies)
  shared-lib:
    url: git@github.com:your-org/shared-lib.git
    type: library
    depends_on: []
    test_command: pytest tests/

  # Services depending on core
  api-service:
    url: git@github.com:your-org/api-service.git
    type: deployment
    depends_on: [shared-lib]
    test_command: pytest tests/

  ml-models:
    url: git@github.com:your-org/ml-models.git
    primary: true  # Mark as primary repo
    type: deployment
    depends_on: [shared-lib]
    test_command: pytest tests/

suggestion_rules:
  # Keywords that suggest ml-models
  - keywords: [model, inference, serve, ray, deployment]
    repos: [ml-models]

  # Keywords that suggest api-service
  - keywords: [api, gateway, route, endpoint, fastapi]
    repos: [api-service]

  # Keywords that suggest core library
  - keywords: [validation, utility, common, shared, helper]
    repos: [shared-lib]

pr_template: |
  ## Summary
  {description}

  ## Related Changes
  {related_prs}

  ## Testing
  - [ ] Tests pass locally
  - [ ] Manual testing completed

  ## Checklist
  - [ ] Code follows style guidelines
  - [ ] Documentation updated
  - [ ] Breaking changes documented
```

### First Run

```bash
# Clone all repos into repos/
gitweave setup

# Check status
gitweave status
```

It keeps your `registry.yaml` and clones every repo. With no registry yet, it writes a
template to fill in and stops; run it again once the registry lists your repos.

## Core Concepts

### Workspace Structure

```
my-ws/                         # The workspace root (any folder name)
├── .workspace/
│   ├── registry.yaml          # Configuration
│   └── wiki/                  # Only if you run `gitweave wiki build`
└── repos/                     # Cloned repositories
    ├── shared-lib/
    ├── api-service/
    └── ml-models/
```

GitWeave finds the workspace by looking for `.workspace/` in the current folder and its
parents. Inside one of the repos (`repos/<name>/...`), `gitweave` hands off to plain git.

### Repository Types

`type` is one of:

- **library** (the default): Shared code, dependencies for other repos
- **framework**: A base that other repos build on
- **deployment**: Deployable services/applications
- **research**: Notebooks, experiments, analysis

An unknown value is read as `library`. No command uses `type` or `test_command` yet: they
describe the repo for you and for tools that read the registry.

### Dependencies

Dependencies are declared in `registry.yaml`:

```yaml
repos:
  repo-a:
    depends_on: []  # No dependencies

  repo-b:
    depends_on: [repo-a]  # Depends on repo-a

  repo-c:
    depends_on: [repo-a, repo-b]  # Depends on both
```

**Key behaviors:**
- PRs are created and merged in dependency order (base libs first)
- `suggest` adds the repos that depend on a matched repo

### Suggestion Rules

Suggestion rules help gitweave recommend which repos need changes:

```yaml
suggestion_rules:
  - keywords: [model, neural, training]
    repos: [ml-models, ml-research]

  - keywords: [api, rest, graphql]
    repos: [api-service]
```

When you run `gitweave suggest "add new model API"`, gitweave matches keywords and suggests relevant repos.

## Command Reference

### Workspace Management

#### `gitweave setup`

Create the workspace folders and clone all repositories. It works anywhere, also outside
an existing workspace.

```bash
gitweave setup [--workspace-dir DIR] [--registry FILE] [-y]
```

**What it does:**
- Creates `.workspace/` and `repos/` (in the current folder, or `--workspace-dir`)
- With no registry, writes a template `registry.yaml` and stops, so you can fill it in
- With `--registry FILE`, copies it into `.workspace/` (asking first if one is there)
- Clones every repo in the registry into `repos/<name>`, skipping ones already cloned
- Exits 1 if any clone fails

**Options:**
- `--workspace-dir DIR` - Workspace folder (default: current folder)
- `--registry FILE` - Copy this registry.yaml into `.workspace/`
- `-y, --yes` - Replace an existing registry with `--registry FILE` without asking

Run it again after adding repos to the registry: it clones only the new ones.

#### `gitweave status`

Show status of all repositories.

```bash
gitweave status [-v]
```

**Options:**
- `-v, --verbose` - Also list the staged, modified and untracked files (first 5 of each)

It always shows every repo in the registry.

**Output:**
```
                     Repository Status
┏━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━┳━━━━━━━━┓
┃ Repository  ┃ Branch          ┃ Status ┃ Ahead ┃ Behind ┃
┡━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━╇━━━━━━━━┩
│ shared-lib  │ feature/timeout │ dirty  │     - │      - │
│ api-service │ feature/timeout │ dirty  │     - │      - │
│ ml-models   │ feature/timeout │ clean  │     - │      - │
└─────────────┴─────────────────┴────────┴───────┴────────┘

Modified repositories: shared-lib, api-service
```

#### `gitweave sync`

Pull latest changes from remote.

```bash
gitweave sync [--repos REPOS] [--remote REMOTE] [-y] [--no-wiki]
```

**Options:**
- `--repos` - Sync specific repos only (default: all)
- `--remote` - Remote to pull from (default: origin)
- `-y, --yes` - Don't ask; repos with uncommitted changes are skipped
- `--no-wiki` - Don't refresh the wiki afterwards (see [Workspace Wiki](#workspace-wiki-quire))

**Example:**
```bash
gitweave sync
gitweave sync --repos shared-lib
```

### Branch Management

#### `gitweave branch`

Create and check out a new branch across repos.

```bash
gitweave branch <branch-name> [--repos REPOS] [--from-branch BRANCH] [-y]
```

**Options:**
- `--repos` - `all` (the default), `auto` (only repos with uncommitted changes), or a
  comma-separated list
- `--from-branch` - Branch to start from (default: each repo's current branch)
- `-y, --yes` - Skip the confirmation prompt

**Example:**
```bash
# Create feature branch in all repos
gitweave branch feature/PROJ-456-new-endpoint

# Create in specific repos
gitweave branch fix/validation --repos shared-lib
```

**Best practices:**
- Use consistent branch naming: `feature/`, `fix/`, `refactor/`
- Include ticket number: `feature/PROJ-456-description`
- Keep names short but descriptive

#### `gitweave checkout`

Check out an existing branch across repos. If the branch exists only on the remote, a local
tracking branch is created. Repos without the branch are skipped.

```bash
gitweave checkout <branch-name> [--repos REPOS]
```

**Options:**
- `--repos` - `all` (the default) or a comma-separated list

**Example:**
```bash
# Checkout main in all repos
gitweave checkout main

# Checkout feature branch in specific repos
gitweave checkout feature/PROJ-456 --repos ml-models,api-service
```

### Viewing Changes

#### `gitweave diff`

Show changes across repositories.

```bash
gitweave diff [--repo REPO] [--staged] [--summary] [--full]
```

**Options:**
- `--repo` - One repo only (default: every repo with changes)
- `--staged` - Only staged changes
- `--summary` - Only the number of files, insertions and deletions per repo
- `--full` - The full diff

By default it shows a table of changed files. Like `git diff`, it doesn't show untracked
files.

**Example:**
```bash
# Changed files per repo
gitweave diff

# Full diff
gitweave diff --full

# One repo
gitweave diff --repo ml-models
```

**Output (default):**
```
            Modified Files
┏━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━━┓
┃ Repository  ┃ File       ┃ Changes ┃
┡━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━┩
│ api-service │ README.md  │   +1/-0 │
│ shared-lib  │ client.py  │   +8/-2 │
└─────────────┴────────────┴─────────┘

Total: 2 files, +9 insertions, -2 deletions
```

### Committing Changes

#### `gitweave commit`

Commit changes across repositories.

```bash
gitweave commit -m "commit message" [-a] [--repos REPOS] [-y]
```

**Options:**
- `-m, --message` - Commit message (required)
- `-a, --all` - Stage everything with `git add -A` first. Unlike `git commit -a`, this
  includes new, untracked files.
- `--repos` - `auto` (the default: repos with uncommitted changes), `all`, or a
  comma-separated list. Only repos with changes are committed either way.
- `-y, --yes` - Skip the confirmation prompt

**Example:**
```bash
# Commit with staging
gitweave commit -m "feat: add classification endpoint" -a

# Commit specific repos
gitweave commit -m "fix: validation bug" --repos shared-lib

# Skip confirmation
gitweave commit -m "docs: update README" -y
```

**Best practices:**
- Use conventional commits: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`
- Keep messages concise but descriptive
- Use `-a` to stage changes, and check `gitweave status -v` first so no stray file gets in

### Pushing Changes

#### `gitweave push`

Push branches to remote.

```bash
gitweave push [-u] [--remote REMOTE] [--repos REPOS] [-y]
```

**Options:**
- `-u, --set-upstream` - Set upstream tracking (use for new branches)
- `--remote` - Specify remote (default: origin)
- `--repos` - `auto` (the default: repos with commits not on the remote yet), `all`, or a
  comma-separated list
- `-y, --yes` - Skip the confirmation prompt

**Example:**
```bash
# Push new branch (first time)
gitweave push -u

# Push existing branch
gitweave push

# Push specific repos
gitweave push --repos ml-models,api-service
```

### Pull Request Operations

#### `gitweave pr create`

Create cross-linked pull requests.

```bash
gitweave pr create [-t TITLE] [-b BODY] [-s FILE] [-i] [--base BASE] [--draft] [--atomic]
                   [--no-link] [--reviewers auto] [--wiki-notes]
```

**Options:**
- `-t, --title` / `-b, --body` - One title and body for every PR (asked for if missing)
- `-s, --summaries-file FILE` - A title and body per repo, from a YAML file (see
  [PR Workflows](PR_WORKFLOWS.md#per-repository-summaries))
- `-i, --interactive` - Ask for a title and body per repo
- `--base` - Base branch (default: main)
- `--draft` - Create as draft PR
- `--atomic` - Stop before creating any PR if one repo fails validation
- `--no-link` - Don't add the cross-links
- `--reviewers auto` - Request reviews from the people who wrote the changed code (needs a
  wiki; looks their commits up on GitHub). See [Workspace Wiki](#workspace-wiki-quire).
- `--wiki-notes` - Add "Same idea elsewhere" and "Knowledge risk" sections from the wiki to
  each PR description. They are shown before you confirm.

**What it does:**
1. **Validates:**
   - `gh` is installed and signed in (checked first)
   - Only cloned repos listed in `registry.yaml` are considered, and only those whose
     branch is not the base branch and has work not on it yet
   - All changes are committed
   - Branches are pushed to remote

2. **Creates PRs in dependency order:**
   - Base library repos first
   - Dependent repos second
   - Each PR links to dependencies

3. **Updates PRs bidirectionally:**
   - Earlier PRs updated to reference later PRs
   - Creates complete cross-reference network

**Example:**
```bash
# Create PRs with validation
gitweave pr create

# Create draft PRs
gitweave pr create --draft

# Use different base branch
gitweave pr create --base develop
```

**Example output (abbreviated):**
```
Validating branches are ready for PR...
All 2 repositories are ready for PR creation.

Found 2 repositories to create PRs:
  * api-service (branch: feature/timeout)
  * shared-lib (branch: feature/timeout)

Validating GitHub repositories...
  OK api-service
  OK shared-lib

Creating PRs in dependency order:
  shared-lib -> api-service

Proceed with PR creation? [y/N]: y

Successfully created 2 PR(s):
  (a table of repository, PR number and URL)

OK Each PR includes links to related PRs in other repos!
```

#### `gitweave pr describe`

Gathers what a PR description is written from: the branch, the commits and the diff of
the work not yet on the base branch (work that already reached it another way, say by a
merge from main, is left out).

```bash
gitweave pr describe REPO [--base BASE] [-o FILE]
```

It reads committed work only: commit first. Pushing is not needed.

The context goes to stdout. If the repo has a pull request template
(`.github/pull_request_template.md`, `pull_request_template.md` or
`docs/pull_request_template.md`, any case), it is included so the description follows
it. What to do next (`gitweave pr create --body ...`, or `--summaries-file` for several
repos) goes to stderr, so `> file` and pipes get only the context. Write the description
from it yourself, or pipe it to a model; with quire, `--local` writes it (see below).

#### `gitweave pr list`

List the open PR of each repo's current branch. It has no options.

```bash
gitweave pr list
```

For the rest of the `pr` group (`edit`, `merge`, `checks`, `review-status`, `open`), see
[PR Workflows](PR_WORKFLOWS.md).

### Repository Suggestions

#### `gitweave suggest`

Get intelligent repository suggestions.

```bash
gitweave suggest "<task description>" [--min-confidence THRESHOLD] [--all]
```

**Options:**
- `--min-confidence` - Minimum confidence threshold (0.0-1.0, default: 0.1)
- `--all` - Show all suggestions regardless of confidence

A repo the task matches itself (its name, a keyword rule, or one of its wiki pages) always
ranks above a repo reached only through `depends_on` or the wiki's "same idea" links. Naming
a repo in the task gives it the biggest single boost, though a repo that matches several
keywords can still rank above it. A name counts only as a whole word, with `-`, `_`, `.`, a
space or nothing between its parts: `models-api` matches "models api" and "ModelsAPI", but
`api` does not match "capital" or "api_key". A hyphenated word counts ("gateway-side"
mentions `gateway`), and where two repo names overlap only the longer one counts.

**Example:**
```bash
# Get suggestions
gitweave suggest "add text classification validation"

# Raise the confidence threshold
gitweave suggest "refactor auth" --min-confidence 0.4

# Show all suggestions
gitweave suggest "optimize queries" --all
```

**Output** (with the registry above):
```
Task: add a shared helper for model inference

Suggested repositories (min confidence: 10%):

  ml-models (100%) HIGH
    - matched keyword: model
    - matched keyword: inference
    - depends on: shared-lib

  shared-lib (100%) HIGH
    - matched keyword: shared
    - matched keyword: helper

  api-service (50%) MEDIUM
    - depends on: shared-lib
```

Below that it prints a short tip, and, if you already have changes, the repos that depend on
the ones you changed.

### Workspace Wiki (quire)

These commands are optional. They need [quire](https://github.com/Heni-Loukil/quire), by
Heni Loukil, and a model. Install with
`pip install 'gitweave[quire] @ git+https://github.com/AymenKhouja/gitweave.git'`
(gitweave is not on PyPI); for a local model, install [Ollama](https://ollama.com/download)
and run `ollama pull qwen3:8b`.

#### `gitweave wiki build`

```bash
gitweave wiki build [--full] [--provider P] [--model M] [--host URL] [--num-ctx N]
```

Builds a wiki of every repo in `repos/` into `.workspace/wiki`, including folders the
registry doesn't list, so keep stray clones out of `repos/` (with a hosted provider their
code is sent too). That folder holds a
`.gitignore` of `*`, so it is never committed: it summarizes your code and names its
authors. Only repos with new commits are written again; `--full` rebuilds all of them.
The provider and model are saved in that folder (`.gitweave-build.json`). `sync` and later
`wiki build` runs reuse them, so one wiki is written by one model. To switch, pass `--provider`
(the model then comes from `registry.yaml` or the provider's default), or change `quire:` in
`registry.yaml`: an edit made after the last build wins. A build with a different model
rewrites only repos with new commits, and says so; add `--full` to rewrite them all.

#### `gitweave wiki view` and `gitweave wiki ask`

```bash
gitweave wiki view [--no-open]
gitweave wiki ask "<question>" [--trace]
```

`view` writes and opens `graph.html`. `ask` answers from the wiki and the code; a citation
to lines the agent never opened is printed as a warning.

#### Commands that use the wiki

| Command | With a wiki |
|---------|-------------|
| `gitweave sync [--no-wiki]` | Brings the wiki up to date after pulling, with the provider and model of the last `wiki build`. Only a wiki built with `ollama` is refreshed: with a hosted provider, sync would send code on every run, so it prints one dim line saying to run `gitweave wiki build`. A problem prints one `wiki not updated:` line and never fails the sync. |
| `gitweave pr describe <repo> --local [--apply]` | Writes the description with the model, from the diff and the commits. The wiki pages for the changed files are given as background only: the description states what the diff does. `--apply` sets it on the open PR (not with `-o`). If the model can't run (Ollama down, model not pulled, provider SDK missing), it fails with exit 1 and prints nothing on stdout, so `> pr.md` never saves a prompt. |
| `gitweave pr describe --summaries FILE [REPO]...` | A title and description for every registered repo with changes, or for the REPOs named. Without REPOs, repos that can't be compared (not cloned, no base branch) are skipped with a note. A repo whose diff is too large for the model is left out: the file is written for the others and the command exits 1. |
| `gitweave suggest "<task>" [--deep]` | Adds a `wiki: "<page>"` reason per matching idea (up to 3 per repo). The pages count as one reason, weighted by how well the best one matches. `--deep` also asks quire's agent. |
| `gitweave pr create --reviewers auto` | Prints the reviewers per repo before you confirm and requests them once the PRs exist. Without the flag, pr create makes no reviewer lookups. |
| `gitweave pr create --wiki-notes` | Adds "Same idea elsewhere" and "Knowledge risk" sections to each PR description, and shows them before you confirm. Off by default. |

Reviewers come from the recent commits on the changed code. GitHub turns each commit into a
login (cached in `.workspace/wiki/.logins.json`); commits it can't link fall back to the
`people:` map below. You are left out of your own list.

"Same idea elsewhere" names other repos and their ideas: leave `--wiki-notes` off when a
public PR should not mention a private repo. "Knowledge risk" lists ideas whose files only
one person has committed to recently (the last 20 commits per file), from the live git log,
not the authors stored when the wiki was built.

#### Settings

```yaml
# .workspace/registry.yaml (every key optional)
quire:
  provider: ollama        # ollama | anthropic | gemini | openai | claude-code
  model: qwen3:8b
  host: http://localhost:11434
  num_ctx: 8192           # Ollama context size; raise it if a diff does not fit
  reviewers: 2            # how many --reviewers auto requests per PR
  people:                 # git name or email -> GitHub login, for commits GitHub can't link
    "Ada Lovelace": ada-l
```

Command-line options override the file. Any provider other than `ollama` sends your code to
that provider. `anthropic`, `gemini` and `openai` need their SDK, which `gitweave[quire]` does
not install: `pip install anthropic`, `pip install google-genai` or `pip install openai`.
`openai` has no default model, so give `--model` (or `model:` above). `claude-code` runs the
[Claude Code](https://claude.com/claude-code) CLI, `claude`, and uses its login. `--num-ctx`
only sets Ollama's window.

## Workflows

### Basic Feature Development

Complete workflow for adding a feature:

```bash
# 1. Start fresh
gitweave status
gitweave sync

# 2. Create feature branch
gitweave branch feature/PROJ-456-text-classification

# 3. Make changes
# ... edit files in repos/shared-lib/
# ... edit files in repos/ml-models/

# 4. Review changes
gitweave diff

# 5. Commit
gitweave commit -m "feat: add text classification endpoint with validation" -a

# 6. Push
gitweave push -u

# 7. Create PRs
gitweave pr create

# 8. Check PR status
gitweave pr list
```

### Bug Fix Across Multiple Repos

```bash
# 1. Check which repos need fixing
gitweave suggest "fix authentication token validation"

# 2. Create fix branch
gitweave branch fix/PROJ-789-auth-token

# 3. Make fixes in suggested repos
# ... edit files ...

# 4. Verify changes
gitweave diff --full

# 5. Commit and push
gitweave commit -m "fix: correct token validation logic" -a
gitweave push -u

# 6. Create PRs
gitweave pr create
```

### Working on Specific Repos

Sometimes you only need to work on specific repos:

```bash
# Create the branch in some repos only (the default is all of them)
gitweave branch feature/PROJ-123 --repos shared-lib,api-service

# Make changes...

# Commit specific repos
gitweave commit -m "feat: add new validator" --repos shared-lib -a

# Push specific repos
gitweave push -u --repos shared-lib

# Note: PR creation will only create PRs for repos with changes
gitweave pr create
```

### Switching Between Features

```bash
# Save current work
gitweave commit -m "wip: in-progress feature" -a

# Switch to different feature
gitweave checkout feature/PROJ-456

# Work on it...

# Switch back
gitweave checkout feature/PROJ-789

# Resume work
```

### Updating from Main

```bash
# Save current work
gitweave commit -m "wip: checkpoint" -a

# Switch to main
gitweave checkout main

# Pull latest
gitweave sync

# Switch back to feature
gitweave checkout feature/PROJ-456

# Merge or rebase main (do this per-repo as needed)
cd repos/shared-lib && git merge main && cd ../..
```

## Best Practices

### Branch Naming

Use consistent, descriptive branch names:

```bash
# Good
gitweave branch feature/PROJ-456-text-classification
gitweave branch fix/PROJ-789-auth-validation
gitweave branch refactor/PROJ-101-improve-caching

# Avoid
gitweave branch test
gitweave branch ahmed-changes
gitweave branch temp
```

### Commit Messages

Follow conventional commits:

```bash
# Features
gitweave commit -m "feat: add text classification endpoint" -a

# Bug fixes
gitweave commit -m "fix: correct validation logic" -a

# Documentation
gitweave commit -m "docs: update API reference" -a

# Refactoring
gitweave commit -m "refactor: simplify error handling" -a

# Tests
gitweave commit -m "test: add integration tests for auth" -a
```

### PR Creation Strategy

**When to create PRs:**
- ✅ All changes committed
- ✅ All changes pushed
- ✅ Feature is complete (not WIP)
- ✅ Tests pass locally

**PR workflow:**
```bash
# Verify everything is ready
gitweave status  # Should show clean or only intentional changes
gitweave diff    # Review what's changing

# Create PRs
gitweave pr create
```

### Repository Suggestions

Use suggestions to plan your work:

```bash
# Before starting, check which repos might need changes
gitweave suggest "add caching to model inference"

# Output might show:
# - ml-models (high confidence)
# - api-service (medium confidence, depends on a matched repo)

# Now you know where to focus. The branch goes in every repo;
# pr create later skips the ones you didn't change.
gitweave branch feature/PROJ-456
# Make changes in suggested repos
```

### Dependency Management

Understand your dependencies:

```yaml
# In registry.yaml
repos:
  core:
    depends_on: []  # Base library

  api:
    depends_on: [core]  # Depends on core

  models:
    depends_on: [core]  # Also depends on core
```

**Key insight:**
- Changes to `core` may require changes to `api` and `models`
- gitweave creates PRs with `core` first, then `api` and `models`
- gitweave links the PRs automatically

### Selective Operations

Don't always work on all repos:

```bash
# Only commit repos you changed
gitweave commit -m "fix: bug" --repos shared-lib,api-service -a

# Only push what you committed
gitweave push --repos shared-lib,api-service -u

# PR creation will handle only modified repos
gitweave pr create
```

## FAQ

### How do I add a new repository?

1. Add to `.workspace/registry.yaml`:
   ```yaml
   repos:
     new-repo:
       url: git@github.com:your-org/new-repo.git
       type: library
       depends_on: []
   ```

2. Clone it (from the workspace root; repos already cloned are skipped):
   ```bash
   gitweave setup
   ```

3. Use it:
   ```bash
   gitweave status  # Will now include new-repo
   ```

### Can I use different branch names per repo?

Yes, but it's not recommended. GitWeave works best with consistent branch names.

If you need different branches:
```bash
# Create branch in some repos
gitweave branch feature/PROJ-456 --repos ml-models,api-service

# Manually handle others
cd repos/shared-lib
git checkout -b different-branch-name
cd ../..
```

### What if PR creation fails?

GitWeave validates before creating PRs. Common failures:

**"The following repositories have uncommitted changes"**
```bash
gitweave commit -m "message" -a
```

**"The following repositories have not been pushed"**
```bash
gitweave push -u
```

**"No repositories with feature branches found."** (every repo is on the base branch, or
has nothing new)
```bash
gitweave branch feature/your-feature
```

**"GitHub CLI is not authenticated."**
```bash
gh auth login
```

### How do I update an existing PR?

Just push more commits:

```bash
# Make more changes
# ... edit files ...

# Commit and push
gitweave commit -m "feat: additional changes" -a
gitweave push

# PR automatically updates
```

### Can I create PRs for some repos only?

Yes! GitWeave only creates PRs for repos with changes on the current branch.

```bash
# Only commit specific repos
gitweave commit -m "fix: bug" --repos shared-lib -a
gitweave push --repos shared-lib -u

# PR creation will only create PR for shared-lib
gitweave pr create
```

### How do I handle merge conflicts?

GitWeave doesn't auto-merge. Handle conflicts manually per repo:

```bash
# In each repo with conflicts
cd repos/ml-models
git merge main  # or git rebase main
# ... resolve conflicts ...
git add .
git commit
cd ../..

# Then continue with gitweave
gitweave push
```

### Can I skip repos during operations?

Yes, `branch`, `checkout`, `commit`, `push` and `sync` take `--repos`. `status` always
shows every repo; `diff --repo` shows one.

```bash
# Diff of one repo only
gitweave diff --repo ml-models

# Sync specific repos only
gitweave sync --repos shared-lib

# Commit specific repos only
gitweave commit -m "message" --repos ml-models -a
```

### What if I want to test without creating real PRs?

Use the `--draft` flag:

```bash
# Create draft PRs
gitweave pr create --draft
```

Draft PRs are still real PRs on GitHub, but they can't be merged until marked ready.

### How do I clean up after a feature is merged?

```bash
# Switch to main
gitweave checkout main

# Pull latest (includes your merged changes)
gitweave sync

# Delete the feature branch in every repo (git pass-through)
gitweave branch -d feature/PROJ-456
```

### Can I use GitWeave with forks?

Yes, but configure remotes carefully:

```yaml
repos:
  my-fork:
    url: git@github.com:yourname/forked-repo.git  # Your fork
    type: library
    depends_on: []
```

`gitweave pr create` runs `gh pr create` in the repo, so the PR is opened against the
`--base` branch (default `main`) of the repo `gh` picks for that clone. Check which one that
is with `gh repo set-default --view` in `repos/<name>`.

---

For more help:
- [PR Workflows](PR_WORKFLOWS.md) - Summaries files, editing, merging
- [Architecture](ARCHITECTURE.md) - Technical details
- [Troubleshooting](TROUBLESHOOTING.md) - Common issues
