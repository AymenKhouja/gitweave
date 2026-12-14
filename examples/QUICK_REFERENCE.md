# GitWeave Quick Reference Card

Fast lookup for common GitWeave commands and workflows.

## Basic Workflow

```bash
# 1. Initialize workspace (first time)
gitweave init

# 2. Check status
gitweave status

# 3. Create feature branch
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

## AI-Generated Descriptions

### Generate Description
```bash
# Output to stdout
gitweave pr describe ml-models

# Save to file
gitweave pr describe ml-models --output pr_desc.md

# Compare against different base
gitweave pr describe ml-models --base develop
```

### Use AI Description for PR
```bash
# Generate description
gitweave pr describe ml-models --output pr_desc.md

# Review/edit pr_desc.md, then:
gitweave pr edit ml-models --body "$(cat pr_desc.md)"
```

### Workflow: AI Descriptions for All Repos
```bash
# Generate for all repos
for repo in shared-lib api-service ml-models; do
  gitweave pr describe $repo --output "pr_${repo}.md"
done

# Review and create summaries.yaml
# Then:
gitweave pr create --summaries-file summaries.yaml
```

## Core Commands

### Workspace Management
```bash
gitweave init                     # Initialize workspace, clone repos
gitweave status                   # Show status of all repos
gitweave sync                     # Pull latest from all repos
```

### Branch Operations
```bash
gitweave branch <name>            # Create and checkout branch
gitweave checkout <branch>        # Checkout existing branch
gitweave diff                     # Show changes summary
gitweave diff --full              # Show full diff
```

### Commit & Push
```bash
gitweave commit -m "message"      # Commit (only staged files)
gitweave commit -m "message" -a   # Commit (stage all first)
gitweave push                     # Push to remote
gitweave push -u                  # Push and set upstream (first time)
```

### PR Operations
```bash
gitweave pr create                # Create cross-linked PRs
gitweave pr list                  # List open PRs
gitweave pr edit <repo>           # Edit existing PR
gitweave pr describe <repo>       # Generate AI description
```

### Repository Suggestions
```bash
gitweave suggest "task description"    # Get repo suggestions
gitweave suggest "task" --all          # Show all suggestions
gitweave suggest "task" --min-confidence 0.2   # Lower threshold
```

## Common Options

### --repos (Works with most commands)
```bash
# Operate on specific repos only
gitweave status --repos ml-models,api-service
gitweave commit -m "fix" --repos shared-lib -a
gitweave push --repos ml-models,api-service
```

### Other Common Flags
```bash
-a               # (commit) Stage all changes first
-u               # (push) Set upstream tracking
-y               # (commit/push) Skip confirmation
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

# Generate AI descriptions
gitweave pr describe shared-lib -o pr_core.md
gitweave pr describe api-service -o pr_api.md
gitweave pr describe ml-models -o pr_models.md

# Create summaries.yaml from pr_*.md files
# Then:
gitweave commit -m "feat: add text classification" -a
gitweave push -u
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
# Only commit changed repos
gitweave commit -m "fix: bug" --repos core,api -a
gitweave push --repos core,api -u

# PR creation automatically handles only modified repos
gitweave pr create
```

## Troubleshooting Quick Fixes

### "Uncommitted changes"
```bash
gitweave commit -m "Your message" -a
```

### "Branches not pushed"
```bash
gitweave push -u
```

### "On base branch"
```bash
gitweave branch feature/your-feature
```

### "gh not authenticated"
```bash
gh auth login
```

### "Workspace not initialized"
```bash
gitweave init
```

## Git Aliases (Optional)

Add to `~/.gitconfig`:

```ini
[alias]
    gitweave-status = !gitweave status
    gitweave-branch = !gitweave branch
    gitweave-commit = !gitweave commit -a -m
    gitweave-pr = !gitweave pr create
```

Then use:
```bash
git gitweave-status
git gitweave-branch feature/my-feature
git gitweave-commit "feat: add feature"
git gitweave-pr
```

## Shell Aliases (Optional)

Add to `~/.bashrc` or `~/.zshrc`:

```bash
alias ds='gitweave status'
alias db='gitweave branch'
alias dc='gitweave commit -a -m'
alias dp='gitweave push -u'
alias dpr='gitweave pr create'
```

## Help

```bash
gitweave --help                   # General help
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
3. Open issue on GitHub

---

**Pro Tip:** Keep this file handy or print it for quick reference during development!
