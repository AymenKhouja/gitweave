# PR Workflows

How to give each repo's PR its own title and description, edit PRs after they are open,
write descriptions with a model, and merge in dependency order.

## Table of Contents

- [Per-Repository Summaries](#per-repository-summaries)
- [Editing Existing PRs](#editing-existing-prs)
- [Writing PR Descriptions](#writing-pr-descriptions)
- [Checking and Merging](#checking-and-merging)
- [Complete Workflows](#complete-workflows)

## Per-Repository Summaries

A change that spans several repos usually needs a different title and description in each
one. `gitweave pr create` has three ways to give them.

### Method 1: Summaries File (Recommended for Multi-Repo)

Write a `summaries.yaml` file with per-repo titles and descriptions, or have a model write
one from each repo's diff and commits (needs [quire](https://github.com/Heni-Loukil/quire),
see the [user guide](USER_GUIDE.md#workspace-wiki-quire)):

```bash
gitweave pr describe --summaries summaries.yaml   # every repo with changes
gitweave pr describe api-service ml-models --summaries summaries.yaml
```

It never overwrites an existing file. The format:

```yaml
default:
  title: "feat: add text classification feature"
  body: |
    Adds text classification across the platform.

    See the related PRs for the full change.

repos:
  shared-lib:
    title: "feat: add input text validation utilities"
    body: |
      ## Summary
      Adds validation functions for input texts, used by the new
      text classification feature.

      ## Changes
      - Add `validate_input_text()`
      - Add language validation
      - Add length checks

  api-service:
    title: "feat: add text classification API endpoint"
    body: |
      ## Summary
      Adds a `/classifier/predict` endpoint that calls the ml-models
      text classification service.

      ## Changes
      - Add POST /classifier/predict route
      - Use the validation from shared-lib
      - Add request/response models

  ml-models:
    title: "feat: add text classification model deployment"
    body: |
      ## Summary
      Deploys the text classification model.

      ## Changes
      - Add TextClassifier deployment
      - Load the model from object storage
```

Then create the PRs:

```bash
gitweave pr create --summaries-file summaries.yaml
```

**How each PR's text is picked:** the title and the body are looked up separately. For each
repo, GitWeave uses the repo's own entry under `repos:`, then `default:`, then `--title` /
`--body` from the command line. A repo with no title anywhere is an error, unless you also
pass `--interactive`, which then asks for it. Cross-linking works the same as without a file.
A complete example is in [examples/summaries.yaml](../examples/summaries.yaml).

**Output (abbreviated):**
```
Loaded summaries from: summaries.yaml
  Per-repo summaries defined for: shared-lib, api-service, ml-models

Validating branches are ready for PR...
All 3 repositories are ready for PR creation.
...
Creating PRs in dependency order:
  shared-lib -> api-service -> ml-models

PR titles per repository:
  * shared-lib: feat: add input text validation utilities
  * api-service: feat: add text classification API endpoint
  * ml-models: feat: add text classification model deployment

Proceed with PR creation? [y/N]:
```

### Method 2: Interactive Mode

GitWeave asks for a title and body for each repo:

```bash
gitweave pr create --interactive
```

**What you see (abbreviated):**
```
Interactive mode: Configure PR for each repository

Configure PR for shared-lib
  Branch: feature/PROJ-456-text-classification

  Title: feat: add input validation
  Body (optional, press Enter to skip): Adds validation utilities for input texts.

Configure PR for api-service
  Branch: feature/PROJ-456-text-classification

  Title: feat: add text classification endpoint
  Body (optional, press Enter to skip): Adds the /classifier/predict endpoint.
...
Proceed with PR creation? [y/N]: y
```

The body is one line. For longer text, use a summaries file, or `pr edit -i` afterwards.

### Method 3: One Title, Per-Repo Bodies

Give a common title on the command line and only bodies in the file:

```yaml
# summaries-bodies-only.yaml
default:
  body: "Default description"

repos:
  ml-models:
    body: "Custom description for ml-models"

  api-service:
    body: "Custom description for api-service"
```

```bash
gitweave pr create --title "feat: add text classification" --summaries-file summaries-bodies-only.yaml
```

Every PR gets the same title. `ml-models` and `api-service` get their own body; any other
repo gets the `default` body.

## Editing Existing PRs

`gitweave pr edit REPO` changes the PR of that repo's current branch.

### Edit the Title

```bash
gitweave pr edit ml-models --title "feat: add text classification model (v2 architecture)"
```

**Output:**
```
Editing PR #789: feat: add text classification model deployment
Repository: ml-models
Branch: feature/PROJ-456-text-classification
URL: https://github.com/your-org/ml-models/pull/789

Updating title...
  OK Title updated to: feat: add text classification model (v2 architecture)

PR updated successfully!
View at: https://github.com/your-org/ml-models/pull/789
```

### Edit the Body

`--body` replaces the whole body:

```bash
gitweave pr edit ml-models --body "Updated description with new details."
```

### Edit Both

```bash
gitweave pr edit ml-models \
  --title "feat: add text classification (DistilBERT)" \
  --body "Uses DistilBERT instead of the original plan."
```

### Edit in Your Editor

```bash
gitweave pr edit ml-models --interactive
```

GitWeave fetches the current body, opens it in your editor (`$EDITOR` or `$VISUAL`), and
sets the PR body to whatever you save. Every line is kept, including lines that start
with `#`. If you close the editor without saving, nothing changes.

### Edit Several PRs

```bash
for repo in shared-lib api-service ml-models; do
  gitweave pr edit "$repo" --title "feat: add text classification feature (rebased)"
done
```

## Writing PR Descriptions

`gitweave pr describe REPO` gathers what a description is written from: the branch, the
commits and the diff of the work not yet on the base branch. It reads committed work only,
so commit first (pushing is not needed). If the repo has a pull request template
(`.github/pull_request_template.md`, or the other places GitHub reads it from), it is
included, so the description can follow your team's format.

The output is context, not a description.

### Gather the Context for a Repository

```bash
gitweave pr describe ml-models
```

**Output** (on stdout):
````
# Pull request context: ml-models

- Repository: ml-models
- Branch: feature/PROJ-456-text-classification
- Base branch: main

## Commits
```
abc1234 feat: add text classification model deployment
def5678 fix: configure GPU resources correctly
```

## Changes (git diff)
```diff
[... the diff ...]
```

## The repository's pull request template
```markdown
[... only if the repo has one ...]
```
````

What to do next is printed on stderr, so it stays out of `> file` and pipes.

Write the description yourself from it, paste it into a chat, or pipe it to a model:

```bash
gitweave pr describe ml-models | claude -p "Write the PR description for this change"
```

With quire installed, `--local` has a model write the description itself, and `--apply`
sets it on the open PR:

```bash
gitweave pr describe ml-models --local > pr_description.md
gitweave pr describe ml-models --local --apply
```

### Save to a File

```bash
gitweave pr describe ml-models --output context.md
```

### Use Another Base Branch

```bash
gitweave pr describe ml-models --base develop
```

### From Context to PR Text

Pipe each repo's context to a model, then put the results in a summaries file:

```bash
for repo in shared-lib api-service ml-models; do
  gitweave pr describe "$repo" | \
    claude -p "Write a PR title and description for this change" > "pr_${repo}.md"
done
# Copy each title and body into summaries.yaml, then:
gitweave pr create --summaries-file summaries.yaml
```

A repo with nothing new compared to the base branch prints a note on stderr and nothing on
stdout.

## Checking and Merging

```bash
gitweave pr list                      # the open PR of each repo's current branch
gitweave pr checks [-v] [--failed-only] [--repos a,b]
gitweave pr review-status [--watch] [--repos a,b]
gitweave pr open [--repos a,b]        # open the PRs in your browser, dependencies first
gitweave pr merge [--method squash|merge|rebase] [-d] [--auto] [-y] [--repos a,b]
```

`pr merge` merges in dependency order. Before merging, it checks each PR: it exists, it has
the approvals and passing checks GitHub requires, it has no conflicts, and the PRs of the
repos it depends on are merged or about to be. A repo that fails a check is listed with its
blockers, and you can merge only the ready ones. `--skip-validation` skips these checks.

## Complete Workflows

### Workflow 1: Multi-Repo Feature with Different Contexts

```bash
# 1. Create the feature branch in every repo
gitweave branch feature/PROJ-456-text-classification

# 2. Make changes across repos
# ... edit files in repos/shared-lib/
# ... edit files in repos/api-service/
# ... edit files in repos/ml-models/

# 3. Commit and push
gitweave commit -m "feat: add text classification feature" -a
gitweave push -u

# 4. Let the model title and describe every repo with changes (needs the
#    quire extra and Ollama, or --provider claude-code)
gitweave pr describe --summaries summaries.yaml

# 5. Review and edit summaries.yaml: one title and body per repo

# 6. Create the PRs
gitweave pr create --summaries-file summaries.yaml
```

### Workflow 2: Quick Fix Across Repos

```bash
# 1. Create the fix branch
gitweave branch fix/PROJ-789-auth-token

# 2. Make fixes
# ... edit files ...

# 3. Commit and push
gitweave commit -m "fix: correct token validation logic" -a
gitweave push -u

# 4. Create PRs, answering the prompts for each repo
gitweave pr create --interactive
```

### Workflow 3: Update a PR After Review

```bash
# Rewrite the body in your editor
gitweave pr edit ml-models --interactive

# Or clarify the title
gitweave pr edit ml-models --title "feat: add text classification (DistilBERT v2)"

# Or replace the body from a heredoc
gitweave pr edit ml-models --body "$(cat << 'EOF'
## Summary
Deploys the text classification model using DistilBERT v2.

## Breaking Changes
- Requires GPU nodes with at least 16GB VRAM
- Requires Python 3.12+

## Migration Steps
1. Upgrade Python to 3.12
2. Update the GPU node pool configuration
3. Deploy with the new resource limits
EOF
)"
```

### Workflow 4: Add to a PR Body

`--body` replaces the body. To add a section, read the current body first (here with `gh`,
in the repo's folder), or use `--interactive`:

```bash
current="$(cd repos/ml-models && gh pr view --json body -q .body)"
gitweave pr edit ml-models --body "$current

## Performance Results
- Latency: 50ms (p50), 120ms (p99)
- Throughput: 100 req/sec sustained"
```

### Workflow 5: Follow Your Team's PR Format

Add a pull request template to each repo (`.github/pull_request_template.md`).
`pr describe` includes it in the context, so a model fills it in:

```bash
gitweave pr describe api-service | \
  claude -p "Write the PR description for this change, following the repo's PR template"
```

## Best Practices

**Summaries file:**
- Multi-repo features with different contexts
- Descriptions with formatting
- Text a model wrote: review the file before `pr create`

**Interactive mode:**
- One-off changes with one-line descriptions

**`pr describe`:**
- Large changes that are hard to summarize by hand
- Start from the model's draft, then add what the diff can't show: why the change
  matters, why this approach, what comes next

---

For more information:
- [User Guide](USER_GUIDE.md) - Complete GitWeave usage guide
- [Troubleshooting](TROUBLESHOOTING.md) - Common issues
- [README](../README.md) - Getting started
