# Advanced PR Workflows

Guide to using GitWeave's enhanced PR features for different summaries per repository.

## Table of Contents

- [Multiple PR Summaries](#multiple-pr-summaries)
- [Editing Existing PRs](#editing-existing-prs)
- [AI-Generated PR Descriptions](#ai-generated-pr-descriptions)
- [Complete Workflows](#complete-workflows)

## Multiple PR Summaries

When creating PRs across multiple repositories, you often need different titles and descriptions for each repo since the changes are contextual to each codebase.

### Method 1: Summaries File (Recommended for Multi-Repo)

Create a `summaries.yaml` file with per-repo titles and descriptions, or have
GitWeave write one with a model, from each repo's diff and commits:

```bash
gitweave pr describe --summaries summaries.yaml   # every repo with changes
gitweave pr describe api-service ml-models --summaries summaries.yaml
```

It never overwrites an existing file. The format:

```yaml
default:
  title: "feat: add text classification feature"
  body: |
    Adds text classification capabilities across the platform.

    See related PRs for complete picture.

repos:
  shared-lib:
    title: "feat: add input text validation utilities"
    body: |
      ## Summary
      Adds validation functions for input texts to support the new
      text classification feature.

      ## Changes
      - Add `validate_input_text()` function
      - Add language validation
      - Add sequence length checks

      ## Testing
      - [x] Unit tests added
      - [x] Edge cases covered

  api-service:
    title: "feat: add text classification API endpoint"
    body: |
      ## Summary
      Adds new `/classifier/predict` API endpoint that integrates with the
      ml-models text classification service.

      ## Changes
      - Add POST /classifier/predict route
      - Integrate with validation from shared-lib
      - Add request/response models

      ## Dependencies
      - Requires shared-lib changes for validation
      - Requires ml-models deployment for inference

      ## Testing
      - [x] API integration tests
      - [x] Manual testing with curl

  ml-models:
    title: "feat: add text classification model deployment"
    body: |
      ## Summary
      Deploys the text classification model as a Ray Serve endpoint.

      ## Changes
      - Add TextClassifier deployment
      - Configure model loading from GCS
      - Set up GPU resource allocation

      ## Technical Details
      - Uses DistilBERT model
      - Requires 1 GPU per replica
      - Average inference time: 2-5 seconds

      ## Testing
      - [x] Local testing with Docker Compose
      - [x] Load testing (100 req/min sustained)
```

Then create PRs with:

```bash
gitweave pr create --summaries-file summaries.yaml
```

**What happens:**
- Each repo gets its custom title and description
- Cross-linking still works automatically
- Falls back to `default` for any repo not explicitly listed

**Output example:**
```
Creating PRs with custom summaries from summaries.yaml

Phase 1: Creating PRs in dependency order...

  [1/3] shared-lib
    Title: feat: add input text validation utilities
    ✓ PR #123 created
    https://github.com/GitWeave/shared-lib/pull/123

  [2/3] api-service
    Title: feat: add text classification API endpoint
    ✓ PR #456 created
    https://github.com/GitWeave/api-service/pull/456
    → Linked to: shared-lib#123

  [3/3] ml-models
    Title: feat: add text classification model deployment
    ✓ PR #789 created
    https://github.com/GitWeave/ml-models/pull/789
    → Linked to: shared-lib#123

Phase 2: Updating earlier PRs with forward links...
  ✓ Updated shared-lib#123
  ✓ Updated api-service#456
```

### Method 2: Interactive Mode

For ad-hoc PR creation, use interactive mode:

```bash
gitweave pr create --interactive
```

**Interactive flow:**
```
Found 3 repositories to create PRs:
  * shared-lib
  * api-service
  * ml-models

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Repository: shared-lib
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

PR Title: feat: add input validation
PR Description (press Enter for editor, Ctrl+D to finish):
Adds validation utilities for input texts.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Repository: api-service
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

PR Title: feat: add text classification endpoint
PR Description (press Enter for editor, Ctrl+D to finish):
Adds /classifier/predict API endpoint.

[... continues for each repo ...]

Proceed with PR creation? [y/N]: y
```

**Benefits:**
- See each repo's context before writing description
- Can adjust on the fly
- No need to maintain a file

**Drawbacks:**
- More time-consuming
- Can't easily reuse descriptions
- Not ideal for repetitive workflows

### Method 3: Default Title + Per-Repo Summaries File

Use a common title but different bodies:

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

Then:

```bash
gitweave pr create --title "feat: add text classification" --summaries-file summaries-bodies-only.yaml
```

All PRs get the same title, but different bodies.

## Editing Existing PRs

After creating PRs, you might need to update them based on review feedback or new information.

### Edit PR Title

```bash
gitweave pr edit ml-models --title "feat: add text classification model (v2 architecture)"
```

**Output:**
```
Editing PR for ml-models

Finding PR for current branch (feature/PROJ-456)...
  ✓ Found PR #789

Updating PR title...
  ✓ Title updated

https://github.com/GitWeave/ml-models/pull/789
```

### Edit PR Body

```bash
gitweave pr edit ml-models --body "## Summary\nUpdated description with new details."
```

### Edit Both Title and Body

```bash
gitweave pr edit ml-models \
  --title "feat: add text classification (DistilBERT)" \
  --body "Uses DistilBERT architecture instead of original plan."
```

### Interactive Edit (Opens Editor)

```bash
gitweave pr edit ml-models --interactive
```

**What happens:**
1. Fetches current PR body from GitHub
2. Opens your default editor (vim/nano/code) with the content
3. You edit the content
4. Saves when you close the editor
5. Updates the PR on GitHub

**Example editor session:**
```markdown
# This will be the new PR body
# Lines starting with # are ignored

## Summary
Deploys the text classification model using DistilBERT.

## Changes
- Add TextClassifier deployment
- Configure model loading from GCS
- Set up GPU resource allocation

[... edit as needed ...]
```

**When editor closes:**
```
✓ PR body updated
https://github.com/GitWeave/ml-models/pull/789
```

### Edit Multiple PRs

Update all PRs in a batch:

```bash
# Update all PRs with same title
for repo in shared-lib api-service ml-models; do
  gitweave pr edit $repo --title "feat: add text classification feature (rebased)"
done
```

Or with different bodies:

```bash
gitweave pr edit shared-lib --body "Core validation utilities."
gitweave pr edit api-service --body "API endpoint implementation."
gitweave pr edit ml-models --body "Model deployment with Ray Serve."
```

## Writing PR Descriptions

`gitweave pr describe` gathers what a description is written from: the branch, the
commits and the diff of the work not yet on the base branch. If the repo has a pull
request template (`.github/pull_request_template.md`, or the other places GitHub reads
it from), it is included, so the description follows your team's format.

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

What to do next (`gitweave pr create --body ...`, or `--summaries-file` for several
repos) is printed on stderr, so it stays out of `> file` and pipes.

Write the description yourself from it, paste it into a chat, or pipe it to a model:

```bash
gitweave pr describe ml-models | claude -p "Write the PR description for this change"
```

With [quire](https://github.com/Heni-Loukil/quire) installed, `--local` has a model write
the description itself, and `--apply` sets it on the open PR.

### Save to File

```bash
gitweave pr describe ml-models --output pr_description.md
```

Then review/edit and use for PR:

```bash
gitweave pr edit ml-models --body "$(cat pr_description.md)"
```

### Specify Base Branch

```bash
gitweave pr describe ml-models --base develop
```

Compares against `develop` instead of `main`.

### Generate for All Repos

Generate descriptions for all repos in a workflow:

```bash
#!/bin/bash
# generate_pr_descriptions.sh

repos=(shared-lib api-service ml-models)

for repo in "${repos[@]}"; do
  echo "Generating description for $repo..."
  gitweave pr describe "$repo" --output "pr_desc_${repo}.md"
done

echo "Descriptions saved to pr_desc_*.md"
echo "Review and create summaries.yaml from these files"
```

## Complete Workflows

### Workflow 1: Multi-Repo Feature with Different Contexts

**Scenario:** Adding a new feature that touches multiple repos, each with different responsibilities.

```bash
# 1. Create feature branch
gitweave branch feature/PROJ-456-text-classification

# 2. Make changes across repos
# ... edit files in repos/shared-lib/
# ... edit files in repos/api-service/
# ... edit files in repos/ml-models/

# 3. Let the model title and describe every repo with changes (needs the
#    quire extra and Ollama, or --provider claude-code)
gitweave pr describe --summaries summaries.yaml

# 4. Review and edit summaries.yaml: one title and body per repo

# 5. Commit and push
gitweave commit -m "feat: add text classification feature" -a
gitweave push -u

# 6. Create PRs with custom summaries
gitweave pr create --summaries-file summaries.yaml
```

**Time saved:**
- Manual: 30-45 min writing descriptions + 10-15 min creating PRs = 40-60 min
- With GitWeave: 5 min reviewing AI descriptions + 2 min creating PRs = 7 min
- **Savings: 85%**

### Workflow 2: Quick Fix Across Repos

**Scenario:** Quick bug fix with same title but context-specific descriptions.

```bash
# 1. Create fix branch
gitweave branch fix/PROJ-789-auth-token

# 2. Make fixes
# ... edit files ...

# 3. Commit and push
gitweave commit -m "fix: correct token validation logic" -a
gitweave push -u

# 4. Create PRs interactively
gitweave pr create --interactive

# Answer prompts for each repo with specific context
```

**Time saved:**
- Manual: 20-30 min
- With GitWeave: 5-7 min
- **Savings: 75%**

### Workflow 3: Update PR After Review

**Scenario:** Reviewer asks for changes to PR description or title.

```bash
# 1. Update based on feedback
gitweave pr edit ml-models --interactive

# 2. Or update title to clarify scope
gitweave pr edit ml-models --title "feat: add text classification (DistilBERT v2)"

# 3. Or add missing information to body
gitweave pr edit ml-models --body "$(cat << 'EOF'
## Summary
Deploys text classification model using DistilBERT v2.

## Breaking Changes
- Requires GPU nodes with at least 16GB VRAM
- Python 3.12+ required

## Migration Steps
1. Upgrade Python to 3.10
2. Update GPU node pool configuration
3. Deploy with new resource limits
EOF
)"
```

### Workflow 4: Standardize PR Format

**Scenario:** Ensure all PRs follow team's PR template.

```bash
# 1. Create template file
cat > pr_template.yaml << 'EOF'
default:
  body: |
    ## Summary
    [Describe the change]

    ## Changes
    - [Key change 1]
    - [Key change 2]

    ## Technical Details
    [Implementation notes]

    ## Testing
    - [ ] Unit tests added
    - [ ] Integration tests pass
    - [ ] Manual testing completed

    ## Breaking Changes
    [List breaking changes or write "None"]
EOF

# 2. Generate AI descriptions that fill in the template
for repo in $(gitweave status --repos all | grep "Dirty" | awk '{print $1}'); do
  echo "Analyzing $repo..."
  # Any model CLI works; this one uses Claude Code
  gitweave pr describe "$repo" | \
    claude -p "Fill in this PR template from the diff: $(cat pr_template.yaml)" \
      > "pr_${repo}.md"
done

# 3. Use generated descriptions
# ... create summaries.yaml from pr_*.md files ...
gitweave pr create --summaries-file summaries.yaml
```

## Best Practices

### When to Use Each Method

**Summaries File:**
- ✅ Multi-repo features with different contexts
- ✅ Repeatable workflows (CI/CD integration)
- ✅ Team coordination (file in git, reviewed before PRs)
- ✅ Complex descriptions with formatting

**Interactive Mode:**
- ✅ One-off changes
- ✅ Simple descriptions
- ✅ Quick iterations
- ✅ When you want to see each repo's context

**AI-Generated:**
- ✅ Large changesets (hard to summarize manually)
- ✅ Consistent formatting across team
- ✅ Saving time on description writing
- ✅ Ensuring completeness (AI catches details you might miss)

### PR Description Quality

**Good PR descriptions have:**
- Clear summary (what changed and why)
- Bullet points for key changes
- Technical details (how it works)
- Testing approach
- Breaking changes noted
- Links to related issues/PRs

**Use AI generation for:**
- Initial draft (then refine)
- Catching all file changes
- Consistent formatting
- Technical implementation details

**Manually add:**
- Business context (why this change matters)
- Decision rationale (why this approach)
- Future considerations
- Team-specific context

### PR Editing Workflow

**When to edit:**
1. **After review feedback** - Add clarifications
2. **Breaking changes discovered** - Update warnings
3. **Scope changes** - Update title/description
4. **Migration steps needed** - Add detailed instructions
5. **Testing results** - Add performance numbers

**Pro tip:** Use `--interactive` for major rewrites, `--body` for quick additions:

```bash
# Quick addition
gitweave pr edit ml-models --body "$(cat << 'EOF'
$(gitweave pr describe ml-models)

## Performance Results
- Latency: 50ms (p50), 120ms (p99)
- Throughput: 100 req/sec sustained
- Memory: 2.5 GB per replica
EOF
)"
```

## Integration with Development Workflow

### Git Hooks

Auto-generate summaries when committing:

```bash
# .git/hooks/pre-push
#!/bin/bash

echo "Generating PR descriptions..."
for repo in $(gitweave status --repos all | grep "Dirty" | awk '{print $1}'); do
  gitweave pr describe "$repo" --output ".pr_desc_${repo}.md"
done

echo "PR descriptions saved to .pr_desc_*.md"
echo "Review before creating PRs"
```

### CI/CD Integration

```yaml
# .github/workflows/pr-descriptions.yml
name: Generate PR Descriptions

on:
  push:
    branches-ignore:
      - main
      - develop

jobs:
  generate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Generate descriptions
        run: |
          gitweave pr describe --output pr_description.md
          # Upload as artifact for review
```

### Team Collaboration

Share summaries file in git:

```bash
# Create summaries
gitweave pr describe core --output desc_core.md
gitweave pr describe api --output desc_api.md

# Create summaries file
cat > summaries.yaml << EOF
# Generated: $(date)
# Review before creating PRs
...
EOF

# Commit to branch
git add summaries.yaml
git commit -m "chore: add PR summaries for review"
git push

# Team reviews, then:
gitweave pr create --summaries-file summaries.yaml
```

---

## Summary

GitWeave's enhanced PR features provide three powerful ways to handle different PR summaries:

1. **Summaries File** - Best for complex multi-repo changes
2. **Interactive Mode** - Best for ad-hoc simple changes
3. **AI Generation** - Best for well-formatted descriptions

Combined with PR editing, this covers the full life of a multi-repo PR from the command line.

**Next Steps:**
- Try `gitweave pr create --interactive` for your next feature
- Create a summaries template for your team
- Add a pull request template to your repos: `pr describe` includes it
- Share best practices with your team

For more information:
- [User Guide](USER_GUIDE.md) - Complete GitWeave usage guide
- [Troubleshooting](TROUBLESHOOTING.md) - Common issues
- [README](../README.md) - Getting started
