# Quick Test Scripts

Simple scripts to verify gitweave modules are working.

## Setup

### 1. Configure Your Test Repos

Edit `.workspace/registry.yaml` with your test repositories:

```yaml
version: 1.0

repos:
  your-repo-1:
    url: git@github.com:yourorg/repo1.git
    primary: true
    type: deployment
    depends_on: []
    test_command: pytest

  your-repo-2:
    url: git@github.com:yourorg/repo2.git
    type: library
    depends_on: []
    test_command: pytest

suggestion_rules:
  - keywords: [test, example]
    repos: [your-repo-1]

pr_template: |
  ## Summary
  {description}

  ## Related Changes
  {related_prs}
```

**Important:** Use your own test repositories, not production repos!

### 2. Clone at Least One Test Repo

```bash
cd gitweave-workspace
mkdir -p repos
cd repos
git clone git@github.com:yourorg/your-test-repo.git
```

### 3. Install gh CLI (for GitHub tests)

```bash
# macOS
brew install gh

# Linux
# See: https://github.com/cli/cli/blob/trunk/docs/install_linux.md

# Authenticate
gh auth login
```

## Running Tests

From the workspace root:

```bash
# Test configuration loading
python test_scripts/test_config.py

# Test git operations
python test_scripts/test_git_ops.py

# Test GitHub operations (requires gh CLI)
python test_scripts/test_github_ops.py
```

## What Each Script Tests

### test_config.py
- Finding workspace root
- Loading registry.yaml
- Parsing repository configurations
- Dependency resolution
- Topological sorting

### test_git_ops.py
- Repository discovery
- Getting git status
- Checking branches
- Detecting uncommitted changes
- Getting remote URLs

### test_github_ops.py
- gh CLI installation check
- gh CLI authentication check
- Getting current/default branches
- Checking if PR can be created
- Finding existing PRs

## Expected Output

Each script will show:
- ✓ Success markers for passing checks
- ✗ Error markers for failures
- ! Warning markers for non-critical issues

## Troubleshooting

**"Workspace root not found"**
- Make sure you're running from `/home/a-khouja/gitweave-workspace/`
- The `.workspace/` directory must exist

**"No repositories found"**
- Clone at least one test repo in `repos/` directory
- Make sure the cloned directory contains a `.git` folder

**"gh CLI not found"**
- Install gh CLI: https://cli.github.com/
- Add to PATH after installation

**"Registry not found"**
- Create `.workspace/registry.yaml` with your test repos
- Use the template above as starting point
