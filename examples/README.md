# GitWeave Examples

Example files and workflows for GitWeave. The examples use a workspace with three repos:
`shared-lib`, and `api-service` and `ml-models`, which both depend on it.

## Files in This Directory

### [summaries.yaml](summaries.yaml)
A summaries file: a different PR title and description per repository.

**Use it:**
```bash
cp examples/summaries.yaml .
# Edit summaries.yaml with your content
gitweave pr create --summaries-file summaries.yaml
```

**What it shows:**
- A default title and body
- Per-repo titles and bodies
- How title and body fall back, each on its own
- Shorter variants: titles only, bodies only

### [QUICK_REFERENCE.md](QUICK_REFERENCE.md)
A one-page list of the common commands and workflows.

## Example Workflows

`branch`, `commit` and `push` ask before they act; add `-y` to skip the question (for
example in scripts or when an agent runs them). `pr create` always asks.

### 1. Simple Multi-Repo Feature

**Scenario:** A feature that touches 2 or 3 repos, with one PR description for all.

```bash
# Create the branch in every repo
gitweave branch feature/PROJ-123-add-caching

# Make changes
# ... edit files in repos/shared-lib/ and repos/api-service/ ...

# Commit and push (only the repos with changes)
gitweave commit -m "feat: add Redis caching layer" -a
gitweave push -u

# Create PRs with the same title and description (it asks for them)
gitweave pr create
```

### 2. Multi-Repo Feature with Different Descriptions

**Scenario:** Each repo does a different part of the feature, so each PR needs its own
description.

```bash
# Create the branch in every repo
gitweave branch feature/PROJ-456-text-classification

# Make changes
# ... edit files across the repos ...

# Commit and push first: pr describe reads committed work only
gitweave commit -m "feat: add text classification feature" -a
gitweave push -u

# Have a model write each description from the repo's context
for repo in shared-lib api-service ml-models; do
  gitweave pr describe "$repo" | \
    claude -p "Write a PR description for this change. Markdown, no title." \
    > "desc_${repo}.md"
done

# Review and edit desc_*.md, then build summaries.yaml from them
python3 << 'EOF'
import yaml

titles = {
    "shared-lib": "feat: add input validation",
    "api-service": "feat: add classification API",
    "ml-models": "feat: deploy classifier model",
}
summaries = {
    "default": {"title": "feat: add text classification", "body": "See related PRs"},
    "repos": {
        repo: {"title": title, "body": open(f"desc_{repo}.md").read()}
        for repo, title in titles.items()
    },
}
with open("summaries.yaml", "w") as f:
    yaml.safe_dump(summaries, f, sort_keys=False, allow_unicode=True)
EOF

# Create PRs with the per-repo descriptions
gitweave pr create --summaries-file summaries.yaml

# Clean up
rm desc_*.md summaries.yaml
```

Any model CLI works in place of `claude -p`. With the optional quire extra,
`gitweave pr describe --summaries summaries.yaml` writes the whole file with a model in one
step (see the [user guide](../docs/USER_GUIDE.md#workspace-wiki-quire)).

### 3. Quick Bug Fix with Interactive PRs

**Scenario:** A quick fix across 2 repos, with descriptions typed in as you go.

```bash
# Create the fix branch
gitweave branch fix/PROJ-789-auth-token

# Make fixes
# ... edit files ...

# Commit and push
gitweave commit -m "fix: correct token validation" -a
gitweave push -u

# Create PRs: asks for a title and a one-line body for each repo
gitweave pr create --interactive

# Later: rewrite a PR body in your editor after review
gitweave pr edit shared-lib --interactive
```

### 4. Updating PRs After Review

**Scenario:** A reviewer asks for more detail in a PR description.

```bash
# Rewrite the body in your editor
gitweave pr edit ml-models --interactive

# Or replace the body (--body replaces it, it does not append)
gitweave pr edit ml-models --body "$(cat << 'EOF'
## Summary
Deploys the text classification model using DistilBERT.

## Breaking Changes
- Requires GPU nodes with 16GB VRAM
- Requires Python 3.12+

## Migration Steps
1. Upgrade Python to 3.12
2. Update the GPU node pool
3. Deploy with the new resource limits
EOF
)"

# Clarify the title
gitweave pr edit ml-models --title "feat: deploy text classification (DistilBERT v2)"
```

### 5. Working on Some of the Repos

**Scenario:** The feature only needs changes in 2 of the repos.

```bash
# Create the branch in every repo, so they all stay on the same branch
gitweave branch feature/PROJ-101-api-optimization

# Make changes only in some repos
# ... edit files in repos/api-service/ ...
# ... edit files in repos/shared-lib/ ...

# commit and push only touch repos with changes, so no --repos is needed
gitweave commit -m "feat: optimize API response caching" -a
gitweave push -u

# pr create skips ml-models: its branch has nothing new compared to main
gitweave pr create --interactive
```

### 6. Model Draft, Then Your Edits

**Scenario:** Let a model write the first draft, then add what the diff can't show.

```bash
# Draft a description from the context
gitweave pr describe ml-models | \
  claude -p "Write a PR description for this change" > pr_draft.md

# Edit the draft: add business context, decision rationale, etc.
"${EDITOR:-vi}" pr_draft.md

# Use it for an open PR
gitweave pr edit ml-models --body "$(cat pr_draft.md)"
```

To use the draft when creating the PR instead, put it in a summaries file with the Python
snippet from workflow 2: it indents the text correctly, which appending with `cat` does not.

### 7. Your Team's PR Format

**Scenario:** Every PR should follow the team's template.

Put the template in each repo as `.github/pull_request_template.md`. `pr describe` adds the
repo's template to the context, so the model fills it in:

```bash
for repo in shared-lib api-service ml-models; do
  gitweave pr describe "$repo" | \
    claude -p "Write the PR description for this change, following the repo's PR template" \
    > "desc_${repo}.md"
done
# Build summaries.yaml from desc_*.md as in workflow 2, then:
gitweave pr create --summaries-file summaries.yaml
```

## Tips

### Where to Keep the Summaries File

The workspace root is not a git repository, so a `summaries.yaml` there is never committed.
Keep it until the PRs are open, then delete it. If someone should read the descriptions
before the PRs exist, send them the file.

### Better Model Drafts

1. Write good commit messages: they are part of the context
2. Make focused commits
3. Add comments that explain non-obvious changes
4. Treat the draft as a start, and add:
   - Why the change matters
   - Why this approach, and what else was considered
   - What comes next

### Interactive vs File

**Use interactive mode when:**
- The change is small and each repo needs one line
- Only 2 or 3 repos are involved

**Use a summaries file when:**
- The descriptions are long or formatted
- You want to review the descriptions before the PRs exist
- A model writes them

## Common Patterns

### Reusable Summaries Template

Keep a template for a common kind of change:

```yaml
# templates/feature-template.yaml
default:
  title: "feat: [FEATURE NAME]"
  body: |
    ## Summary
    [DESCRIPTION]

    ## Changes
    - [CHANGE 1]
    - [CHANGE 2]

    ## Testing
    - [ ] Unit tests added
    - [ ] Integration tests pass
```

```bash
cp templates/feature-template.yaml summaries.yaml
# Edit summaries.yaml
gitweave pr create --summaries-file summaries.yaml
```

### PRs in Two Steps

`pr create` has no `--repos` option. It takes every repo whose branch has work not on the
base branch yet, and stops if one of them has uncommitted changes. To open the `shared-lib`
PR first while `api-service` is still in progress, stash `api-service`'s changes for a
moment:

```bash
gitweave commit -m "feat: add core validation" --repos shared-lib -a
gitweave push -u
gitweave stash -u --gw-repos=api-service  # git pass-through; -u also stashes new files
gitweave pr create
gitweave stash pop --gw-repos=api-service
```

On a later `pr create`, a repo that already has a PR shows as `FAIL ... PR already exists`
and is skipped (unless you pass `--atomic`). The new PRs link to each other, not to the
earlier one: add those links with `gitweave pr edit`.

## Need Help?

- [User Guide](../docs/USER_GUIDE.md) - Complete guide
- [PR Workflows](../docs/PR_WORKFLOWS.md) - Summaries, editing, merging
- [Troubleshooting](../docs/TROUBLESHOOTING.md) - Common issues
- [Quick Reference](QUICK_REFERENCE.md) - Command cheat sheet

## Feedback

Found a useful workflow that isn't here? Open an issue or a pull request.
