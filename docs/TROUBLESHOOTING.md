# GitWeave Troubleshooting Guide

Common issues and solutions when using GitWeave.

## Table of Contents

- [Installation Issues](#installation-issues)
- [Workspace Issues](#workspace-issues)
- [Git Operation Issues](#git-operation-issues)
- [GitHub/PR Issues](#github-pr-issues)
- [Configuration Issues](#configuration-issues)
- [General Tips](#general-tips)

## Installation Issues

### "command not found: gitweave"

**Problem:** Shell can't find the gitweave executable.

**Solutions:**

1. Make sure you installed the package:
   ```bash
   cd gitweave-workspace
   uv pip install -e .
   ```

2. Use the explicit path:
   ```bash
   gitweave status
   ```

3. Add to PATH (optional):
   ```bash
   export PATH="$PATH:$(pwd)"
   ```

### "ModuleNotFoundError: No module named 'gitweave'"

**Problem:** Python can't find the gitweave package.

**Solutions:**

1. Ensure you're running from the workspace directory:
   ```bash
   cd /path/to/gitweave-workspace
   gitweave status
   ```

2. Reinstall the package:
   ```bash
   uv pip install -e .
   ```

3. Check Python path:
   ```python
   import sys
   print(sys.path)
   ```

### "uv: command not found"

**Problem:** uv package manager is not installed.

**Solution:**

Install uv:
```bash
# Linux/macOS
curl -LsSf https://astral.sh/uv/install.sh | sh

# Or use pip
pip install uv
```

## Workspace Issues

### "Workspace not initialized"

**Problem:** GitWeave can't find `.workspace/registry.yaml`.

**Full error:**
```
✗ Error: Workspace not initialized

💡 Suggestion: Run `gitweave init` to create workspace structure
```

**Solutions:**

1. You're not in the workspace directory:
   ```bash
   cd /path/to/gitweave-workspace
   gitweave status
   ```

2. The `.workspace` directory doesn't exist:
   ```bash
   mkdir -p .workspace
   # Create registry.yaml with your repo config
   ```

3. Registry file is missing:
   ```bash
   # Create .workspace/registry.yaml
   # See USER_GUIDE.md for template
   ```

### "Registry not found"

**Problem:** `.workspace/registry.yaml` doesn't exist.

**Solution:**

Create the file:
```bash
cat > .workspace/registry.yaml << 'EOF'
version: 1.0

repos:
  your-repo:
    url: git@github.com:yourorg/your-repo.git
    type: library
    depends_on: []
    test_command: pytest tests/

suggestion_rules:
  - keywords: [test]
    repos: [your-repo]

pr_template: |
  ## Summary
  {description}

  ## Related Changes
  {related_prs}
EOF
```

### "No repositories found in repos/"

**Problem:** No cloned repositories in `repos/` directory.

**Solutions:**

1. Run `gitweave init` to clone all repos:
   ```bash
   gitweave init
   ```

2. Manually clone repos:
   ```bash
   cd repos
   git clone git@github.com:yourorg/your-repo.git
   cd ..
   ```

3. Check registry.yaml has repos configured:
   ```bash
   cat .workspace/registry.yaml
   ```

## Git Operation Issues

### "Uncommitted changes detected"

**Problem:** Trying to create PRs with uncommitted changes.

**Full error:**
```
✗ Error: Uncommitted changes detected in: ml-models, api-service

💡 Suggestion: Commit your changes first:
   gitweave commit -m 'Your message' -a
```

**Solutions:**

1. Commit your changes:
   ```bash
   gitweave commit -m "feat: add new feature" -a
   ```

2. Stash changes temporarily:
   ```bash
   cd repos/ml-models
   git stash
   cd ../..
   ```

3. View what's uncommitted:
   ```bash
   gitweave diff
   ```

### "Branches not pushed to remote"

**Problem:** Trying to create PRs without pushing branches.

**Full error:**
```
✗ Error: Branches not pushed to remote: ml-models, api-service

💡 Suggestion: Push your changes first:
   gitweave push -u
```

**Solutions:**

1. Push your branches:
   ```bash
   gitweave push -u
   ```

2. Check remote tracking:
   ```bash
   cd repos/ml-models
   git branch -vv
   cd ../..
   ```

3. Set upstream manually:
   ```bash
   cd repos/ml-models
   git push -u origin feature/your-branch
   cd ../..
   ```

### "Currently on base branch"

**Problem:** Trying to create PRs while on main/master branch.

**Full error:**
```
✗ Error: Cannot create PR from base branch

💡 Suggestion: Create a feature branch first:
   gitweave branch feature/DC-XXX-description
```

**Solutions:**

1. Create a feature branch:
   ```bash
   gitweave branch feature/PROJ-456-new-feature
   ```

2. Check which branch you're on:
   ```bash
   gitweave status
   ```

3. Switch to existing feature branch:
   ```bash
   gitweave checkout feature/existing-branch
   ```

### "fatal: refusing to merge unrelated histories"

**Problem:** Git can't merge branches with no common ancestor.

**Solutions:**

1. Allow unrelated histories (if intentional):
   ```bash
   cd repos/your-repo
   git merge --allow-unrelated-histories main
   cd ../..
   ```

2. Rebase instead of merge:
   ```bash
   cd repos/your-repo
   git rebase main
   cd ../..
   ```

3. Start fresh from main:
   ```bash
   cd repos/your-repo
   git checkout main
   git pull
   git checkout -b feature/new-branch
   cd ../..
   ```

### "Permission denied (publickey)"

**Problem:** SSH authentication failed.

**Solutions:**

1. Check SSH keys are set up:
   ```bash
   ssh -T git@github.com
   ```

2. Add SSH key to GitHub:
   ```bash
   # Generate key if needed
   ssh-keygen -t ed25519 -C "your_email@example.com"

   # Copy public key
   cat ~/.ssh/id_ed25519.pub

   # Add to GitHub: Settings → SSH and GPG keys → New SSH key
   ```

3. Use HTTPS instead of SSH:
   ```yaml
   # In .workspace/registry.yaml
   repos:
     your-repo:
       url: https://github.com/yourorg/your-repo.git
   ```

### "Repository not found"

**Problem:** Git can't find the specified repository path.

**Solutions:**

1. Check the repo exists:
   ```bash
   ls repos/
   ```

2. Check spelling in command:
   ```bash
   gitweave status --repos your-repo  # Make sure name matches
   ```

3. Re-clone the repository:
   ```bash
   cd repos
   git clone git@github.com:yourorg/your-repo.git
   cd ..
   ```

## GitHub/PR Issues

### "gh CLI not found"

**Problem:** GitHub CLI (`gh`) is not installed.

**Full error:**
```
✗ Error: GitHub CLI (gh) not found

💡 Suggestion: Install gh CLI:
   macOS: brew install gh
   Linux: https://cli.github.com/
```

**Solutions:**

1. Install gh CLI:
   ```bash
   # macOS
   brew install gh

   # Ubuntu/Debian
   sudo apt install gh

   # Fedora
   sudo dnf install gh

   # From source
   # https://github.com/cli/cli/releases
   ```

2. Verify installation:
   ```bash
   gh --version
   ```

### "gh CLI not authenticated"

**Problem:** GitHub CLI is not authenticated.

**Full error:**
```
✗ Error: GitHub CLI not authenticated

💡 Suggestion: Run: gh auth login
```

**Solutions:**

1. Authenticate:
   ```bash
   gh auth login
   ```

2. Choose authentication method:
   - Login via browser (recommended)
   - Use personal access token

3. Verify authentication:
   ```bash
   gh auth status
   ```

### "PR already exists for this branch"

**Problem:** A PR already exists for the current branch.

**Solutions:**

1. View existing PR:
   ```bash
   gitweave pr list
   ```

2. Push more commits to update existing PR:
   ```bash
   # Make changes
   gitweave commit -m "feat: additional changes" -a
   gitweave push
   # PR automatically updates
   ```

3. Close old PR and create new one:
   ```bash
   cd repos/your-repo
   gh pr close your-branch
   cd ../..
   gitweave pr create
   ```

### "PR creation failed"

**Problem:** gh CLI couldn't create the PR.

**Possible causes:**

1. **No permission:**
   ```bash
   # Verify you have write access to the repo
   gh repo view yourorg/your-repo
   ```

2. **No commits on branch:**
   ```bash
   # Make sure you have commits
   gitweave diff
   ```

3. **Branch not pushed:**
   ```bash
   gitweave push -u
   ```

4. **Default branch doesn't exist:**
   ```bash
   # Check remote branches
   cd repos/your-repo
   git branch -r
   cd ../..
   ```

### "Rate limit exceeded"

**Problem:** GitHub API rate limit reached.

**Solutions:**

1. Wait for rate limit reset:
   ```bash
   gh api rate_limit
   ```

2. Authenticate if not already:
   ```bash
   gh auth login
   ```

3. Use authenticated requests (higher limit):
   ```bash
   gh auth status  # Should show "Logged in"
   ```

## Configuration Issues

### "Invalid configuration format"

**Problem:** `registry.yaml` has syntax errors.

**Solutions:**

1. Validate YAML syntax:
   ```bash
   python -c "import yaml; yaml.safe_load(open('.workspace/registry.yaml'))"
   ```

2. Common issues:
   ```yaml
   # ✗ Wrong: inconsistent indentation
   repos:
     repo1:
       url: ...
        type: ...  # Too much indent

   # ✓ Correct: consistent indentation
   repos:
     repo1:
       url: ...
       type: ...

   # ✗ Wrong: missing colon
   repos
     repo1:

   # ✓ Correct: colon after key
   repos:
     repo1:
   ```

3. Use a YAML validator online or in your IDE

### "Circular dependency detected"

**Problem:** Repositories have circular dependencies.

**Full error:**
```
✗ Error: Circular dependency detected

💡 Suggestion: Check your registry.yaml for circular depends_on relationships
```

**Solutions:**

1. Find the cycle:
   ```yaml
   # Example of circular dependency
   repos:
     repo-a:
       depends_on: [repo-b]
     repo-b:
       depends_on: [repo-a]  # Circular!
   ```

2. Fix by removing circular dependency:
   ```yaml
   # Fixed: one-way dependency
   repos:
     repo-a:
       depends_on: []
     repo-b:
       depends_on: [repo-a]
   ```

3. Visualize dependencies to find the cycle:
   ```bash
   # Create a simple visualization
   grep -A 3 "depends_on" .workspace/registry.yaml
   ```

### "Unknown repository type"

**Problem:** Repository type is not valid.

**Valid types:**
- `library`
- `deployment`
- `research`

**Solution:**

Fix the type in registry.yaml:
```yaml
repos:
  your-repo:
    type: library  # Must be library, deployment, or research
```

### "Missing dependency"

**Problem:** Repository depends on a repo not in registry.yaml.

**Full error:**
```
✗ Error: Missing dependency: repo-x

💡 Suggestion: Add repo-x to your registry.yaml
```

**Solution:**

Add the missing repository:
```yaml
repos:
  repo-x:
    url: git@github.com:yourorg/repo-x.git
    type: library
    depends_on: []

  repo-y:
    depends_on: [repo-x]  # Now repo-x is defined
```

## General Tips

### Debug Mode

Enable verbose output:

```bash
# Set environment variable
export GITWEAVE_DEBUG=1
gitweave status

# Or inline
GITWEAVE_DEBUG=1 gitweave status
```

### Check Git Status Manually

When gitweave status seems wrong:

```bash
cd repos/your-repo
git status
git log --oneline -5
git remote -v
cd ../..
```

### Verify Configuration

```bash
# Pretty-print your config
python -c "import yaml; import json; print(json.dumps(yaml.safe_load(open('.workspace/registry.yaml')), indent=2))"
```

### Check Dependency Order

```bash
# View repos in dependency order
python << 'EOF'
from pathlib import Path
import sys
sys.path.insert(0, str(Path.cwd()))
from gitweave.config import ConfigManager

config_mgr = ConfigManager()
config = config_mgr.load_registry()
repos = list(config.repos.keys())
sorted_repos = config.topological_sort(repos)
print(" -> ".join(sorted_repos))
EOF
```

### Clean Slate

If everything is broken, start fresh:

```bash
# 1. Backup your work
cp -r repos repos.backup

# 2. Remove repos directory
rm -rf repos

# 3. Re-initialize
gitweave init

# 4. Restore your changes if needed
# (Copy specific files from repos.backup)
```

### Update GitWeave

```bash
cd gitweave-workspace
git pull origin main
uv pip install -e .
```

### Get Help

```bash
# Command help
gitweave --help
gitweave pr create --help

# Version info
gitweave --version
```

## Still Having Issues?

### Gather Debug Info

```bash
# System info
python --version
gh --version
git --version
uv --version

# GitWeave info
gitweave status
cat .workspace/registry.yaml

# Git info
cd repos/your-repo
git status
git log --oneline -5
git remote -v
cd ../..
```

### Check Logs

GitWeave doesn't have persistent logs yet, but you can capture output:

```bash
gitweave pr create 2>&1 | tee gitweave-debug.log
```

### Common Patterns

**"It works manually but not with gitweave"**
- Probably a path issue (check absolute vs relative paths)
- Or authentication issue (check gh auth status)

**"It works for some repos but not others"**
- Check repo-specific configuration
- Verify remote URLs
- Check branch names match across repos

**"It worked yesterday but not today"**
- Pull latest changes: `gitweave sync`
- Check if registry.yaml changed
- Verify GitHub authentication: `gh auth status`

### Report Issues

When reporting issues, include:
1. GitWeave version
2. Python version
3. Operating system
4. Full error message
5. Steps to reproduce
6. Registry.yaml (redacted if needed)
7. Output of `gitweave status`

---

## Quick Reference

| Issue | Solution |
|-------|----------|
| Command not found | `gitweave` or install with `uv pip install -e .` |
| Workspace not initialized | Create `.workspace/registry.yaml` |
| Uncommitted changes | `gitweave commit -m "message" -a` |
| Branches not pushed | `gitweave push -u` |
| gh not authenticated | `gh auth login` |
| Permission denied | Set up SSH keys for GitHub |
| PR already exists | Push more commits to update |
| Invalid YAML | Check indentation and syntax |
| Circular dependency | Remove circular depends_on |

For more help, see:
- [User Guide](USER_GUIDE.md) - Complete usage guide
- [Architecture](ARCHITECTURE.md) - Technical details
- [README](../README.md) - Getting started
