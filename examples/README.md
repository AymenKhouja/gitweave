# GitWeave Examples

This directory contains example files and workflows to help you get the most out of GitWeave.

## Files in This Directory

### [summaries.yaml](summaries.yaml)
Complete example of a summaries file for creating PRs with different titles and descriptions per repository.

**Use it:**
```bash
cp examples/summaries.yaml .
# Edit summaries.yaml with your content
gitweave pr create --summaries-file summaries.yaml
```

**What it shows:**
- Default title/body for all repos
- Per-repo customization
- Full PR template with all sections
- Alternative minimal formats

### [QUICK_REFERENCE.md](QUICK_REFERENCE.md)
One-page quick reference card with all common commands and workflows.

**Use it:**
```bash
# View in terminal
cat examples/QUICK_REFERENCE.md

# Or open in editor
code examples/QUICK_REFERENCE.md
```

**What it covers:**
- Basic workflow
- All PR creation methods
- PR editing commands
- AI description generation
- Common options and flags
- Example workflows
- Troubleshooting quick fixes

## Example Workflows

### 1. Simple Multi-Repo Feature

**Scenario:** Add a feature that touches 2-3 repos with similar changes.

```bash
# Create branch
gitweave branch feature/PROJ-123-add-caching

# Make changes
# ... edit files in repos/core/ and repos/api/ ...

# Commit and push
gitweave commit -m "feat: add Redis caching layer" -a
gitweave push -u

# Create PRs with same description
gitweave pr create
```

### 2. Complex Multi-Repo Feature (Different Contexts)

**Scenario:** Add a feature where each repo has different responsibilities and needs different PR descriptions.

```bash
# Create branch
gitweave branch feature/PROJ-456-text-classification

# Make changes
# ... edit files across multiple repos ...

# Generate AI descriptions for each repo
gitweave pr describe shared-lib --output pr_core.md
gitweave pr describe api-service --output pr_api.md
gitweave pr describe ml-models --output pr_models.md

# Review AI-generated descriptions and create summaries file
cat > summaries.yaml << 'EOF'
default:
  title: "feat: add text classification"
  body: "See related PRs"

repos:
  shared-lib:
    title: "feat: add input validation"
    body: |
EOF
cat pr_core.md >> summaries.yaml
cat >> summaries.yaml << 'EOF'

  api-service:
    title: "feat: add classification API"
    body: |
EOF
cat pr_api.md >> summaries.yaml
cat >> summaries.yaml << 'EOF'

  ml-models:
    title: "feat: deploy classifier model"
    body: |
EOF
cat pr_models.md >> summaries.yaml

# Commit and push
gitweave commit -m "feat: add text classification feature" -a
gitweave push -u

# Create PRs with custom descriptions
gitweave pr create --summaries-file summaries.yaml

# Clean up
rm pr_*.md
```

### 3. Quick Bug Fix with Interactive PRs

**Scenario:** Quick fix across 2 repos, want to customize descriptions on the fly.

```bash
# Create fix branch
gitweave branch fix/PROJ-789-auth-token

# Make fixes
# ... edit files ...

# Commit and push
gitweave commit -m "fix: correct token validation" -a
gitweave push -u

# Create PRs interactively
gitweave pr create --interactive
# Prompts you for title/description for each repo

# Later: Update PR based on review feedback
gitweave pr edit shared-lib --interactive
```

### 4. Updating PRs After Review

**Scenario:** Reviewer asks for clarifications in PR description.

```bash
# Update one PR
gitweave pr edit ml-models --interactive

# Or add specific information
gitweave pr edit ml-models --body "$(cat << 'EOF'
## Summary
Deploys text classification model using DistilBERT.

## Breaking Changes
- Requires GPU nodes with 16GB VRAM
- Python 3.12+ required

## Migration Steps
1. Upgrade Python to 3.10
2. Update GPU node pool
3. Deploy with new resource limits
EOF
)"

# Update title to clarify scope
gitweave pr edit ml-models --title "feat: deploy text classification (DistilBERT v2)"
```

### 5. Working on Subset of Repos

**Scenario:** Feature only needs changes in 2 of 5 repos.

```bash
# Create branch in all repos (consistency)
gitweave branch feature/PROJ-101-api-optimization

# Make changes only in specific repos
# ... edit files in repos/api-service/ ...
# ... edit files in repos/shared-lib/ ...

# Commit only changed repos
gitweave commit -m "feat: optimize API response caching" --repos api-service,shared-lib -a

# Push only changed repos
gitweave push --repos api-service,shared-lib -u

# PR creation automatically handles only modified repos
gitweave pr create --interactive
```

### 6. Using AI Descriptions as Templates

**Scenario:** Let AI write first draft, then customize.

```bash
# Generate AI description
gitweave pr describe ml-models --output pr_draft.md

# Edit the draft
code pr_draft.md
# ... customize with business context, decision rationale, etc. ...

# Use edited description for PR
gitweave pr edit ml-models --body "$(cat pr_draft.md)"

# Or use for initial PR creation
cat > summaries.yaml << EOF
repos:
  ml-models:
    title: "feat: deploy classifier model"
    body: |
$(cat pr_draft.md)
EOF

gitweave pr create --summaries-file summaries.yaml
```

### 7. Standardized Team PR Format

**Scenario:** Ensure all PRs follow team's template.

```bash
# Create team template
cat > pr_template.yaml << 'EOF'
default:
  body: |
    ## Summary
    [What changed and why]

    ## Changes
    - [Key change 1]
    - [Key change 2]

    ## Technical Details
    [Implementation notes]

    ## Testing
    - [ ] Unit tests added/updated
    - [ ] Integration tests pass
    - [ ] Manual testing completed
    - [ ] Load testing (if applicable)

    ## Breaking Changes
    [List breaking changes or "None"]

    ## Migration Steps
    [Required steps or "None"]

    ## Rollback Plan
    [How to rollback or "Standard rollback"]
EOF

# Generate AI descriptions that fill template
for repo in $(gitweave status --repos all | awk '{print $1}'); do
  echo "Generating for $repo..."
  gitweave pr describe "$repo" --output "pr_${repo}.md"
  # Manually merge AI output with template
done

# Create final summaries
# ... merge template with AI-generated content ...

gitweave pr create --summaries-file summaries.yaml
```

## Tips and Best Practices

### Summaries File Management

**Option 1: Version in Git**
```bash
# Add summaries.yaml to your feature branch
git add summaries.yaml
git commit -m "chore: add PR summaries for review"

# Team reviews before creating PRs
# Then:
gitweave pr create --summaries-file summaries.yaml

# After PRs created, remove file
git rm summaries.yaml
git commit -m "chore: remove PR summaries (PRs created)"
```

**Option 2: Keep Local Only**
```bash
# Add to .gitignore
echo "summaries.yaml" >> .gitignore

# Create as needed
gitweave pr create --summaries-file summaries.yaml
```

### AI Description Quality

**Make AI descriptions better:**
1. Write good commit messages (AI uses them)
2. Make focused commits (easier to describe)
3. Add comments explaining non-obvious changes
4. Use AI draft as starting point, add context

**What to add manually:**
- Business context (why this change matters)
- Decision rationale (why this approach)
- Alternatives considered
- Future considerations
- Team-specific context

### Interactive vs File

**Use Interactive when:**
- Quick, ad-hoc changes
- Simple descriptions
- Only 2-3 repos involved
- First time doing similar change

**Use Summaries File when:**
- Complex multi-repo changes
- Need to review descriptions before creating PRs
- Want team to review PR plans
- Repetitive workflows (save and reuse)
- CI/CD integration

## Common Patterns

### Pattern: Reusable Summaries Template

Create templates for common change types:

```bash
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

# Copy and customize
cp templates/feature-template.yaml summaries.yaml
# Edit summaries.yaml
gitweave pr create --summaries-file summaries.yaml
```

### Pattern: AI-Assisted Workflow

```bash
# 1. Make changes
# ... code ...

# 2. Generate AI descriptions
gitweave pr describe core --output desc_core.md
gitweave pr describe api --output desc_api.md
gitweave pr describe models --output desc_models.md

# 3. Review and adjust
# ... edit desc_*.md files ...

# 4. Create summaries from descriptions
python << 'EOF'
import yaml

summaries = {
    "default": {
        "title": "feat: add text classification",
        "body": "See related PRs"
    },
    "repos": {
        "shared-lib": {
            "title": "feat: add input validation",
            "body": open("desc_core.md").read()
        },
        "api-service": {
            "title": "feat: add classification API",
            "body": open("desc_api.md").read()
        },
        "ml-models": {
            "title": "feat: deploy classifier model",
            "body": open("desc_models.md").read()
        }
    }
}

with open("summaries.yaml", "w") as f:
    yaml.dump(summaries, f, default_flow_style=False, sort_keys=False)
EOF

# 5. Create PRs
gitweave pr create --summaries-file summaries.yaml
```

### Pattern: Incremental PR Creation

```bash
# Create PRs for ready repos first
gitweave commit -m "feat: add core validation" --repos shared-lib -a
gitweave push --repos shared-lib -u
gitweave pr create --repos shared-lib

# Continue working on other repos
# ... make changes ...

# Create remaining PRs later
gitweave commit -m "feat: add API and deployment" -a
gitweave push -u
gitweave pr create

# PRs will still be cross-linked correctly
```

## Automation Ideas

### Git Hook for AI Descriptions

```bash
# .git/hooks/pre-push
#!/bin/bash

echo "Generating AI PR descriptions..."
for repo in shared-lib api-service ml-models; do
  if gitweave status --repos $repo | grep -q "Dirty\|Ahead"; then
    gitweave pr describe $repo --output ".pr_desc_${repo}.md"
    echo "  ✓ Generated for $repo"
  fi
done

echo ""
echo "AI descriptions saved to .pr_desc_*.md"
echo "Review before creating PRs:"
echo "  gitweave pr create --summaries-file <your-summaries-file>"
```

### Shell Script for Common Workflow

```bash
#!/bin/bash
# create-prs.sh

# Generate descriptions
echo "Generating AI descriptions..."
for repo in $(gitweave status | grep -E "Dirty|Ahead" | awk '{print $1}'); do
  gitweave pr describe "$repo" --output "desc_${repo}.md"
done

# Create summaries file
echo "Creating summaries file..."
# ... logic to create summaries.yaml from desc_*.md ...

# Commit and push
gitweave commit -m "${1:-feat: add changes}" -a
gitweave push -u

# Create PRs
gitweave pr create --summaries-file summaries.yaml

# Cleanup
rm desc_*.md summaries.yaml
```

Usage:
```bash
./create-prs.sh "feat: add text classification"
```

## Learning Path

**Week 1: Basics**
- Use standard `gitweave pr create` (same title/description)
- Practice `gitweave pr edit` to fix mistakes

**Week 2: Interactive Mode**
- Use `gitweave pr create --interactive`
- Get comfortable with per-repo customization

**Week 3: AI Descriptions**
- Try `gitweave pr describe` for complex changes
- Learn to refine AI-generated descriptions

**Week 4: Summaries Files**
- Create reusable templates
- Integrate into team workflow
- Set up automation

## Need Help?

- [User Guide](../docs/USER_GUIDE.md) - Complete guide
- [PR Workflows](../docs/PR_WORKFLOWS.md) - Advanced PR features (detailed)
- [Troubleshooting](../docs/TROUBLESHOOTING.md) - Common issues
- [Quick Reference](QUICK_REFERENCE.md) - Command cheat sheet

## Feedback

Found a useful workflow not documented here? Please share it with the team!
