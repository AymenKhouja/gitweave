# GitWeave Quick Reference Card

Fast lookup for common GitWeave commands and workflows.

## Basic Workflow

```bash
# 1. Clone the repos (first time, in a folder holding .workspace/registry.yaml)
gitweave setup

# 2. Check status
gitweave status

# 3. Create the feature branch in all repos
gitweave branch feature/PROJ-456-new-feature

# 4. Make changes across repos
# ... edit files ...

# 5. Commit changes
gitweave commit -m "feat: add new feature" -a

# 6. Push to remote
gitweave push -u

# 7. Create PRs
gitweave pr create
```

`branch`, `commit` and `push` ask before acting: add `-y` to skip the question.

## PR Creation Methods

### Standard PR Creation
```bash
# Same title/description for all repos
gitweave pr create
# Prompts for: title, description
```

### Per-Repo Summaries (File)
```bash
# Different title/description per repo
gitweave pr create --summaries-file summaries.yaml
```

```yaml
# summaries.yaml
default:
  title: "Default title"
  body: "Default description"

repos:
  ml-models:
    title: "Custom title for ml-models"
    body: "Custom description for ml-models"
```

### Per-Repo Summaries (Interactive)
```bash
# Prompt for title/description for each repo
gitweave pr create --interactive
```

### Advanced Options
```bash
# Draft PRs
gitweave pr create --draft

# Custom base branch
gitweave pr create --base develop

# Skip cross-linking
gitweave pr create --no-link

# Combine options
gitweave pr create --summaries-file summaries.yaml --draft --base develop
```

## PR Editing

### Edit Title
```bash
gitweave pr edit ml-models --title "New title"
```

### Edit Description
```bash
gitweave pr edit ml-models --body "New description"
```

### Edit Both
```bash
gitweave pr edit ml-models --title "New title" --body "New description"
```

### Interactive Edit (Opens Editor)
```bash
gitweave pr edit ml-models --interactive
```

## PR Descriptions

`pr describe` prints the context a description is written from (branch, commits, diff,
the repo's PR template). It reads committed work only, so commit first.

### Get the Context
```bash
# Output to stdout
gitweave pr describe ml-models

# Save to file
gitweave pr describe ml-models --output context.md

# Compare against a different base
gitweave pr describe ml-models --base develop
```

### Turn It Into a Description
```bash
# Pipe it to a model
gitweave pr describe ml-models | claude -p "Write a PR description for this change" > pr_desc.md

# Review/edit pr_desc.md, then:
gitweave pr edit ml-models --body "$(cat pr_desc.md)"

# Or, with the optional quire extra, a model writes it
gitweave pr describe ml-models --local --apply           # set it on the open PR
gitweave pr describe --summaries summaries.yaml          # a title and body per repo
```

## Core Commands

### Workspace Management
```bash
gitweave setup                    # Create the workspace folders, clone repos
gitweave status                   # Show status of all repos
gitweave sync                     # Pull latest from all repos
```

### Branch Operations
```bash
gitweave branch <name>            # Create and check out a branch in all repos
gitweave checkout <branch>        # Check out an existing branch in all repos
gitweave diff                     # Changed files per repo
gitweave diff --full              # Show full diff
```

### Commit & Push
```bash
gitweave commit -m "message"      # Commit (only staged files)
gitweave commit -m "message" -a   # Commit (git add -A first, so new files too)
gitweave push                     # Push to remote
gitweave push -u                  # Push and set upstream (first time)
```

### PR Operations
```bash
gitweave pr create                # Create cross-linked PRs
gitweave pr list                  # List open PRs
gitweave pr edit <repo>           # Edit existing PR
gitweave pr describe <repo>       # Context to write a description from
gitweave pr checks                # CI status of each PR
gitweave pr merge                 # Merge in dependency order
```

### Repository Suggestions
```bash
gitweave suggest "task description"    # Get repo suggestions
gitweave suggest "task" --all          # Show all suggestions
gitweave suggest "task" --min-confidence 0.4   # Higher threshold (default 0.1)
```

## Common Options

### --repos (branch, checkout, commit, push, sync)
```bash
# Operate on specific repos only
gitweave branch fix/typo --repos shared-lib
gitweave commit -m "fix" --repos shared-lib -a
gitweave push --repos ml-models,api-service
gitweave diff --repo ml-models               # diff takes one repo
gitweave log --oneline -3 --gw-repos=shared-lib   # git pass-through
```

### Other Common Flags
```bash
-a               # (commit) Stage all changes first, untracked files included
-u               # (push) Set upstream tracking
-y               # (branch/commit/push/sync/setup) Skip confirmation
--draft          # (pr create) Create draft PRs
--interactive    # (pr create/edit) Interactive mode
--full           # (diff) Show full diff
--all            # (suggest) Show all suggestions
```

## Example Workflows

### Quick Bug Fix
```bash
gitweave branch fix/PROJ-789-auth-bug
# ... make fixes ...
gitweave commit -m "fix: correct auth token validation" -a
gitweave push -u
gitweave pr create --interactive
```

### Feature Across 3 Repos
```bash
gitweave branch feature/PROJ-456-text-classification
# ... make changes in all repos ...
gitweave commit -m "feat: add text classification" -a
gitweave push -u

# Context for each description (pipe each to a model, or read it)
gitweave pr describe shared-lib -o ctx_shared-lib.md
gitweave pr describe api-service -o ctx_api-service.md
gitweave pr describe ml-models -o ctx_ml-models.md

# Write summaries.yaml (see summaries.yaml in this folder), then:
gitweave pr create --summaries-file summaries.yaml
```

### Update PR After Review
```bash
# Add missing information
gitweave pr edit ml-models --interactive

# Or specific changes
gitweave pr edit ml-models --title "feat: add feature (includes migration steps)"
```

### Work on Specific Repos
```bash
# Commit only some of the changed repos
gitweave commit -m "fix: bug" --repos shared-lib,api-service -a
gitweave push --repos shared-lib,api-service -u

# PR creation only takes repos whose branch has new work
gitweave pr create
```

## Troubleshooting Quick Fixes

### "The following repositories have uncommitted changes"
```bash
gitweave commit -m "Your message" -a
```

### "The following repositories have not been pushed"
```bash
gitweave push -u
```

### "No repositories with feature branches found."
```bash
gitweave branch feature/your-feature
```

### "GitHub CLI is not authenticated."
```bash
gh auth login
```

### A command acts like plain git, or says "not a git repository"
You are outside a workspace (or inside one of its repos). Go to the folder that holds
`.workspace/`. To make a new workspace there:
```bash
gitweave setup
```

## Shell Aliases (Optional)

`gw` is already a short alias for `gitweave`. Add to `~/.bashrc` or `~/.zshrc` for more:

```bash
alias gws='gitweave status'
alias gwb='gitweave branch'
alias gwc='gitweave commit -a -m'
alias gwp='gitweave push -u'
alias gwpr='gitweave pr create'
```

## Help

```bash
gitweave --help                   # General help (run it in a workspace: outside one it is git's)
gitweave pr --help                # PR commands help
gitweave pr create --help         # Specific command help
```

## Documentation

- [User Guide](../docs/USER_GUIDE.md) - Complete usage guide
- [PR Workflows](../docs/PR_WORKFLOWS.md) - Advanced PR features
- [Troubleshooting](../docs/TROUBLESHOOTING.md) - Common issues
- [Architecture](../docs/ARCHITECTURE.md) - Technical details

## Support

For issues or questions:
1. Check [Troubleshooting Guide](../docs/TROUBLESHOOTING.md)
2. Run with debug: `GITWEAVE_DEBUG=1 gitweave <command>`
3. Open an issue on GitHub
