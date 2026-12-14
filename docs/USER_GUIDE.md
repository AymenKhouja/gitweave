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

1. **Prerequisites:**
   ```bash
   # Verify Python version
   python --version  # Should be 3.12 or higher

   # Install uv if not already installed
   curl -LsSf https://astral.sh/uv/install.sh | sh

   # Install GitHub CLI
   # macOS: brew install gh
   # Linux: https://github.com/cli/cli/blob/trunk/docs/install_linux.md
   ```

2. **Clone and Install:**
   ```bash
   git clone git@github.com:yourorg/gitweave-workspace.git
   cd gitweave-workspace
   uv pip install -e .
   ```

3. **Authenticate:**
   ```bash
   gh auth login
   ```

### Initial Configuration

Create `.workspace/registry.yaml` with your repository configuration:

```yaml
version: 1.0

repos:
  # Core library (no dependencies)
  shared-lib:
    url: git@github.com:GitWeave/shared-lib.git
    type: library
    depends_on: []
    test_command: pytest tests/

  # Services depending on core
  api-service:
    url: git@github.com:GitWeave/api-service.git
    type: deployment
    depends_on: [shared-lib]
    test_command: pytest tests/

  ml-models:
    url: git@github.com:GitWeave/ml-models.git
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
# Initialize workspace (clones all repos)
gitweave init

# Check status
gitweave status
```

## Core Concepts

### Workspace Structure

```
gitweave-workspace/
├── .workspace/
│   └── registry.yaml          # Configuration
├── repos/                     # Cloned repositories
│   ├── shared-lib/
│   ├── api-service/
│   └── ml-models/
├── gitweave                        # Main executable
├── gitweave/                   # Implementation
└── docs/                      # Documentation
```

### Repository Types

- **library**: Shared code, dependencies for other repos
- **deployment**: Deployable services/applications
- **research**: Notebooks, experiments, analysis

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
- PRs are created in dependency order (base libs first)
- Suggestions include dependent repos when base repos change
- Operations can be ordered by dependencies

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

#### `gitweave init`

Initialize workspace and clone all repositories.

```bash
gitweave init
```

**What it does:**
- Creates `repos/` directory
- Clones all repos from registry.yaml
- Sets up remote tracking branches

**Options:**
- None (reads from `.workspace/registry.yaml`)

**Example output:**
```
Initializing workspace...

📦 Cloning repositories...
  ✓ shared-lib cloned
  ✓ api-service cloned
  ✓ ml-models cloned

Workspace initialized successfully!
```

#### `gitweave status`

Show status of all repositories.

```bash
gitweave status [--repos REPOS]
```

**Options:**
- `--repos` - Check specific repos only

**Example:**
```bash
gitweave status
gitweave status --repos ml-models,api-service
```

**Output:**
```
Workspace Status

┏━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━┳━━━━━━━━┓
┃ Repository          ┃ Branch      ┃ Status ┃ Ahead  ┃ Behind ┃
┡━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━╇━━━━━━━━┩
│ shared-lib │ main        │ Clean  │ 0      │ 0      │
│ api-service       │ feat/auth   │ Dirty  │ 1      │ 0      │
│ ml-models          │ feat/auth   │ Dirty  │ 1      │ 0      │
└─────────────────────┴─────────────┴────────┴────────┴────────┘
```

#### `gitweave sync`

Pull latest changes from remote.

```bash
gitweave sync [--repos REPOS]
```

**Options:**
- `--repos` - Sync specific repos only

**Example:**
```bash
gitweave sync
gitweave sync --repos shared-lib
```

### Branch Management

#### `gitweave branch`

Create and checkout a new branch across repos.

```bash
gitweave branch <branch-name> [--repos REPOS]
```

**Options:**
- `--repos` - Create branch in specific repos only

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

Checkout existing branch across repos.

```bash
gitweave checkout <branch-name> [--repos REPOS]
```

**Options:**
- `--repos` - Checkout in specific repos only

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
gitweave diff [--full] [--repos REPOS]
```

**Options:**
- `--full` - Show complete diff (not just summary)
- `--repos` - Show diff for specific repos only

**Example:**
```bash
# Summary view
gitweave diff

# Full diff
gitweave diff --full

# Specific repos
gitweave diff --repos ml-models
```

**Output (summary):**
```
Changes Summary

shared-lib (feature/PROJ-456)
  2 files changed, 25 insertions(+), 3 deletions(-)
  Modified:
    - gitweave/validation.py
    - tests/test_validation.py

api-service (feature/PROJ-456)
  1 file changed, 15 insertions(+)
  New files:
    - src/routes/classifier.py

Total: 3 files changed, 40 insertions(+), 3 deletions(-)
```

### Committing Changes

#### `gitweave commit`

Commit changes across repositories.

```bash
gitweave commit -m "commit message" [-a] [--repos REPOS] [-y]
```

**Options:**
- `-m, --message` - Commit message (required)
- `-a` - Stage all changes before committing
- `--repos` - Commit specific repos only
- `-y` - Skip confirmation prompt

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
- Use `-a` flag to auto-stage changes

### Pushing Changes

#### `gitweave push`

Push branches to remote.

```bash
gitweave push [-u] [--remote REMOTE] [--repos REPOS] [-y]
```

**Options:**
- `-u` - Set upstream tracking (use for new branches)
- `--remote` - Specify remote (default: origin)
- `--repos` - Push specific repos only
- `-y` - Skip confirmation prompt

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
gitweave pr create [--base BASE] [--draft] [--reviewers auto] [--wiki-notes]
```

**Options:**
- `--base` - Base branch (default: main)
- `--draft` - Create as draft PR
- `--reviewers auto` - Request reviews from the people who wrote the changed code (needs a
  wiki; looks their commits up on GitHub). See [Workspace Wiki](#workspace-wiki-quire).
- `--wiki-notes` - Add "Same idea elsewhere" and "Knowledge risk" sections from the wiki to
  each PR description. They are shown before you confirm.

**What it does:**
1. **Validates:**
   - `gh` is installed and signed in (checked first)
   - Only repos listed in `registry.yaml` are considered
   - All changes are committed
   - Branches are pushed to remote
   - Not on base branch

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

**Example output:**
```
🔍 Validating repositories...
  ✓ All repos have committed changes
  ✓ All branches are pushed to remote
  ✓ Not on base branch

Creating pull requests...

Phase 1: Creating PRs in dependency order...

  [1/3] shared-lib
    ✓ PR #123 created
    https://github.com/GitWeave/shared-lib/pull/123

  [2/3] api-service
    ✓ PR #456 created
    https://github.com/GitWeave/api-service/pull/456
    → Linked to: shared-lib#123

  [3/3] ml-models
    ✓ PR #789 created
    https://github.com/GitWeave/ml-models/pull/789
    → Linked to: shared-lib#123

Phase 2: Updating earlier PRs...

  ✓ Updated shared-lib#123
    → Added links to: api-service#456, ml-models#789

Created 3 pull requests with automatic cross-linking!
```

#### `gitweave pr describe`

Gathers what a PR description is written from: the branch, the commits and the diff of
the work not yet on the base branch (work that already reached it another way, say by a
merge from main, is left out).

```bash
gitweave pr describe REPO [--base BASE] [-o FILE]
```

The context goes to stdout. If the repo has a pull request template
(`.github/pull_request_template.md`, `pull_request_template.md` or
`docs/pull_request_template.md`, any case), it is included so the description follows
it. What to do next (`gitweave pr create --body ...`, or `--summaries-file` for several
repos) goes to stderr, so `> file` and pipes get only the context. Write the description
from it yourself, or pipe it to a model; with quire, `--local` writes it (see below).

#### `gitweave pr list`

List open pull requests.

```bash
gitweave pr list [--repos REPOS] [--all]
```

**Options:**
- `--repos` - Show PRs for specific repos only
- `--all` - Show all PRs (not just open)

**Example:**
```bash
# List open PRs
gitweave pr list

# List PRs for specific repos
gitweave pr list --repos ml-models
```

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

# Lower confidence threshold
gitweave suggest "refactor auth" --min-confidence 0.2

# Show all suggestions
gitweave suggest "optimize queries" --all
```

**Output:**
```
Repository Suggestions

For task: "add text classification validation"

HIGH confidence:
  ml-models (85%)
    • keyword: classifier
    • keyword: classification
    • primary repository

MEDIUM confidence:
  shared-lib (65%)
    • keyword: validation
    • dependency of ml-models

LOW confidence:
  api-service (35%)
    • depends on: shared-lib

💡 Tip: Modified repos: ml-models
   Consider also updating: api-service
```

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
# Create branch in specific repos only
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
# - shared-lib (medium confidence)
# - api-service (low confidence)

# Now you know where to focus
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
- Changes to `core` likely require changes to `api` and `models`
- gitweave will create PRs in order: core → api → models
- gitweave will link PRs automatically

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
       url: git@github.com:GitWeave/new-repo.git
       type: library
       depends_on: []
       test_command: pytest tests/
   ```

2. Clone it:
   ```bash
   cd repos
   git clone git@github.com:GitWeave/new-repo.git
   cd ..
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

**"Uncommitted changes detected"**
```bash
gitweave commit -m "message" -a
```

**"Branches not pushed"**
```bash
gitweave push -u
```

**"Currently on base branch"**
```bash
gitweave branch feature/your-feature
```

**"gh CLI not authenticated"**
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

Yes, use `--repos`:

```bash
# Status of specific repos only
gitweave status --repos ml-models,api-service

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

Draft PRs won't trigger CI/CD in some setups and won't notify reviewers.

### How do I clean up after a feature is merged?

```bash
# Switch to main
gitweave checkout main

# Pull latest (includes your merged changes)
gitweave sync

# Delete feature branches locally (per repo)
cd repos/shared-lib && git branch -d feature/PROJ-456 && cd ../..
cd repos/ml-models && git branch -d feature/PROJ-456 && cd ../..
# ... repeat for other repos ...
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

When creating PRs, they'll target the default branch of your fork.

---

For more help:
- [Architecture](ARCHITECTURE.md) - Technical details
- [Troubleshooting](TROUBLESHOOTING.md) - Common issues
- [End-to-End Test Plan](../END_TO_END_TEST_PLAN.md) - Complete example
