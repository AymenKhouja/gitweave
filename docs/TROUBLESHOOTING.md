# GitWeave Troubleshooting Guide

Common issues and solutions when using GitWeave.

## Table of Contents

- [Installation Issues](#installation-issues)
- [Workspace Issues](#workspace-issues)
- [Git Operation Issues](#git-operation-issues)
- [GitHub/PR Issues](#githubpr-issues)
- [Configuration Issues](#configuration-issues)
- [General Tips](#general-tips)

## How errors look

Most GitWeave errors are printed in a red box titled "GitWeave Error":

```
╭─────────────────── GitWeave Error ───────────────────╮
│ Error: <what went wrong>                             │
│                                                      │
│ Suggestion: <what to do about it>                    │
╰──────────────────────────────────────────────────────╯
```

Some checks (for example in `pr create`) print a plain `Error:` line instead. The messages
below are the ones the code prints.

## Installation Issues

### "command not found: gitweave"

**Problem:** Your shell can't find the `gitweave` command.

**Solutions:**

1. Install the package:
   ```bash
   pip install git+https://github.com/AymenKhouja/gitweave.git
   # in a uv virtual environment:
   uv pip install git+https://github.com/AymenKhouja/gitweave.git
   ```

2. Make sure the environment you installed into is active. The install adds two
   commands, `gitweave` and `gw` (a short alias), to that environment's `bin/` folder.

3. Check that the command is found:
   ```bash
   which gitweave gw
   ```

### "ModuleNotFoundError: No module named 'gitweave'"

**Problem:** The `gitweave` command runs a Python that doesn't have the package.

**Solutions:**

1. Reinstall into the environment you are using:
   ```bash
   pip install git+https://github.com/AymenKhouja/gitweave.git
   ```

2. Check which Python is used:
   ```bash
   python -c "import sys; print(sys.executable)"
   ```

## Workspace Issues

### A command behaves like plain git, or says "not a git repository"

**Problem:** You ran GitWeave outside a workspace, or inside one of its repos.

GitWeave looks for a `.workspace/` folder in the current directory and its parents.

- **Outside a workspace**, only the commands git doesn't have (`setup`, `pr`, `wiki`,
  `suggest`) run GitWeave. Everything else, including `--help`, `--version` and `init`,
  is plain git. So `gitweave status` outside a workspace prints git's own error:
  ```
  fatal: not a git repository (or any of the parent directories): .git
  ```
- **Inside one of the repos** (`repos/<name>/...`), every command is plain git.
- **`pr` or `suggest` outside a workspace** fail with:
  ```
  Error: Could not find workspace root (.workspace directory) starting from: /your/dir

  Suggestion: Run `gitweave setup` to create a new workspace, or navigate to an
  existing workspace directory.
  ```

**Solutions:**

1. Go to your workspace root (the folder that holds `.workspace/`):
   ```bash
   cd ~/my-ws
   gitweave status
   ```

2. No workspace yet? Make one: write `.workspace/registry.yaml` (see below), then:
   ```bash
   gitweave setup
   ```

### "Registry not found"

**Problem:** There is a `.workspace/` folder but no `.workspace/registry.yaml`.

**Full error:**
```
Error: Registry not found: /your/ws/.workspace/registry.yaml (in /your/ws/.workspace/registry.yaml)

Suggestion: Ensure you are in a gitweave workspace directory with a .workspace folder.
Run `gitweave setup` to create a new workspace.
```

**Solution:**

Create the file, or run `gitweave setup`, which writes a template registry when none
exists. A minimal registry:
```bash
cat > .workspace/registry.yaml << 'EOF'
repos:
  shared-lib:
    url: git@github.com:your-org/shared-lib.git
    type: library
    depends_on: []
    test_command: pytest tests/
  api-service:
    url: git@github.com:your-org/api-service.git
    depends_on: [shared-lib]

suggestion_rules:
  - keywords: [auth, login]
    repos: [shared-lib, api-service]
EOF
```

### Repos are missing from repos/

**Problem:** `gitweave status` shows "not cloned", or prints:
```
Repos directory does not exist.
Run 'gitweave setup' to clone repositories.
```

**Solutions:**

1. Clone every repo in the registry:
   ```bash
   gitweave setup
   ```

2. Clone one by hand, into `repos/` under the name used in the registry:
   ```bash
   git clone git@github.com:your-org/shared-lib.git repos/shared-lib
   ```

3. Check that the registry lists your repos:
   ```bash
   cat .workspace/registry.yaml
   ```

## Git Operation Issues

### "The following repositories have uncommitted changes"

**Problem:** `gitweave pr create` found repos with uncommitted changes.

**Full error:**
```
Error: The following repositories have uncommitted changes:
  * ml-models (2 modified, 1 untracked)

Commit your changes first:
  gitweave commit -m "Your commit message" -a
```

**Solutions:**

1. Commit your changes (`-a` stages everything, untracked files included, like `git add -A`):
   ```bash
   gitweave commit -m "feat: add new feature" -a
   ```

2. Stash changes in one repo:
   ```bash
   gitweave stash --gw-repos=ml-models
   ```

3. See what's uncommitted:
   ```bash
   gitweave diff
   ```

### "The following repositories have not been pushed"

**Problem:** `gitweave pr create` found branches that aren't on the remote yet.

**Full error:**
```
Error: The following repositories have not been pushed:
  * ml-models (branch: feature/PROJ-123-description)

Push your changes first:
  gitweave push -u
```

**Solutions:**

1. Push your branches:
   ```bash
   gitweave push -u
   ```

2. Check remote tracking (`branch` is GitWeave's own command at the workspace root, so
   ask git inside the repo):
   ```bash
   cd repos/ml-models
   git branch -vv
   cd ../..
   ```

### "No repositories with feature branches found"

**Problem:** `gitweave pr create` found no repo with work that isn't on the base branch.
Repos on the base branch itself (default `main`) are left out.

**Full error:**
```
No repositories with feature branches found.
Hint: Create a branch with 'gitweave branch <name>' first.
```

**Solutions:**

1. Create a feature branch (in every repo by default) and commit to it:
   ```bash
   gitweave branch feature/PROJ-123-description
   ```

2. Check which branch each repo is on:
   ```bash
   gitweave status
   ```

3. Switch to an existing feature branch:
   ```bash
   gitweave checkout feature/existing-branch
   ```

4. If your base branch isn't `main`, say so: `gitweave pr create --base develop`.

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

2. Add an SSH key to GitHub:
   ```bash
   # Generate key if needed
   ssh-keygen -t ed25519 -C "your_email@example.com"

   # Copy public key
   cat ~/.ssh/id_ed25519.pub

   # Add to GitHub: Settings > SSH and GPG keys > New SSH key
   ```

3. Use HTTPS instead of SSH:
   ```yaml
   # In .workspace/registry.yaml
   repos:
     your-repo:
       url: https://github.com/your-org/your-repo.git
   ```

### A repo name isn't recognised

**Problem:** A command says a repo doesn't exist, or skips it.

**Solutions:**

1. Check the repo is cloned:
   ```bash
   ls repos/
   ```

2. Check the name matches the registry exactly:
   ```bash
   gitweave status                         # lists every registered repo
   gitweave commit -m "fix" --repos=api-service
   ```

3. Clone it again:
   ```bash
   gitweave setup
   ```

## GitHub/PR Issues

Only the `pr` commands need the GitHub CLI (`gh`).

### "GitHub CLI (gh) is not installed"

**Full error:**
```
Error: GitHub CLI (gh) is not installed.
Install it from: https://cli.github.com/
```

**Solutions:**

1. Install gh:
   ```bash
   # macOS
   brew install gh

   # Ubuntu/Debian
   sudo apt install gh

   # Fedora
   sudo dnf install gh

   # Other: https://github.com/cli/cli/releases
   ```

2. Verify installation:
   ```bash
   gh --version
   ```

### "GitHub CLI is not authenticated"

**Full error:**
```
Error: GitHub CLI is not authenticated.
Run: gh auth login
```

**Solutions:**

1. Authenticate:
   ```bash
   gh auth login
   ```

2. Choose an authentication method:
   - Login via browser
   - Personal access token

3. Verify authentication:
   ```bash
   gh auth status
   ```

### "PR already exists for this branch"

**Problem:** A PR already exists for the current branch.

**Solutions:**

1. View existing PRs:
   ```bash
   gitweave pr list
   ```

2. Push more commits to update the existing PR:
   ```bash
   gitweave commit -m "feat: additional changes" -a
   gitweave push
   # The PR updates on its own
   ```

3. Change its title or body:
   ```bash
   gitweave pr edit api-service --title "New title"
   ```

4. Close the old PR and create a new one:
   ```bash
   cd repos/your-repo
   gh pr close your-branch
   cd ../..
   gitweave pr create
   ```

### "PR creation failed"

**Problem:** gh couldn't create the PR.

**Possible causes:**

1. **No permission:**
   ```bash
   # Verify you have write access to the repo
   gh repo view your-org/your-repo
   ```

2. **No commits on branch:**
   ```bash
   gitweave log --oneline main..HEAD
   ```

3. **Branch not pushed:**
   ```bash
   gitweave push -u
   ```

4. **Base branch doesn't exist.** `pr create` targets `--base` (default `main`) and
   skips repos without it:
   ```
   Skipping repositories with no 'main' branch: ml-models
   ```
   Pass the right one: `gitweave pr create --base develop`.

### "Rate limit exceeded"

**Problem:** GitHub API rate limit reached.

**Solutions:**

1. Check when the limit resets:
   ```bash
   gh api rate_limit
   ```

2. Make sure gh is authenticated (authenticated requests have a higher limit):
   ```bash
   gh auth status
   ```

## Configuration Issues

### "Failed to parse registry.yaml"

**Problem:** `registry.yaml` has YAML syntax errors.

**Full error:**
```
Error: Failed to parse registry.yaml: <YAML parser message> (in /your/ws/.workspace/registry.yaml)

Suggestion: Check your YAML syntax. Common issues include incorrect indentation or
missing colons.
```

**Solutions:**

1. Validate YAML syntax:
   ```bash
   python -c "import yaml; yaml.safe_load(open('.workspace/registry.yaml'))"
   ```

2. Common issues:
   ```yaml
   # Wrong: inconsistent indentation
   repos:
     repo1:
       url: ...
        type: ...  # Too much indent

   # Right: consistent indentation
   repos:
     repo1:
       url: ...
       type: ...

   # Wrong: missing colon
   repos
     repo1:

   # Right: colon after key
   repos:
     repo1:
   ```

### "Circular dependency detected"

**Problem:** Repositories depend on each other in a loop. This shows up when GitWeave
sorts repos by dependency, for example in `pr create` and `pr merge`.

**Full error:**
```
Error: Circular dependency detected: repo-a -> repo-b -> repo-a

Suggestion: Review the depends_on configuration in .workspace/registry.yaml and remove
the circular reference.
```

**Solutions:**

1. Find the cycle (the error names it):
   ```yaml
   repos:
     repo-a:
       depends_on: [repo-b]
     repo-b:
       depends_on: [repo-a]  # Circular
   ```

2. Make the dependency one-way:
   ```yaml
   repos:
     repo-a:
       depends_on: []
     repo-b:
       depends_on: [repo-a]
   ```

### Repository type

Valid types are `library`, `framework`, `deployment` and `research`. The default is
`library`. An unknown type is not an error: it is quietly read as `library`, so check
the spelling.

```yaml
repos:
  your-repo:
    type: library  # library, framework, deployment or research
```

### A dependency that isn't in the registry

A name in `depends_on` that isn't a repo in the registry is ignored, with no error. The
repo is then ordered as if that dependency didn't exist. If the order of PRs or merges
looks wrong, check that every `depends_on` name matches a repo:

```yaml
repos:
  shared-lib:
    url: git@github.com:your-org/shared-lib.git
    depends_on: []

  api-service:
    url: git@github.com:your-org/api-service.git
    depends_on: [shared-lib]  # must match a repo name above
```

## General Tips

### Debug Mode

Show full tracebacks, with local variables, for unexpected errors:

```bash
export GITWEAVE_DEBUG=1
gitweave status

# Or for one command
gitweave --debug status
```

### Check Git Status Manually

When `gitweave status` seems wrong:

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
python -c "import yaml, json; print(json.dumps(yaml.safe_load(open('.workspace/registry.yaml')), indent=2))"
```

### Check Dependency Order

Run this from the workspace root:

```bash
python << 'EOF'
from gitweave.core.config import ConfigManager

config = ConfigManager().load_registry()
print(" -> ".join(config.topological_sort()))
EOF
```

### Clean Slate

If everything is broken, start fresh:

```bash
# 1. Back up your work
cp -r repos repos.backup

# 2. Remove repos directory
rm -rf repos

# 3. Clone everything again
gitweave setup

# 4. Restore your changes if needed
# (copy specific files from repos.backup)
```

### Update GitWeave

```bash
pip install --upgrade git+https://github.com/AymenKhouja/gitweave.git
```

### Get Help

Run these from the workspace root (outside a workspace, `--help` and `--version` are
git's):

```bash
gitweave --help
gitweave pr create --help
gitweave --version
```

## Still Having Issues?

### Gather Debug Info

```bash
# System info
python --version
gh --version
git --version

# GitWeave info (from the workspace root)
gitweave --version
gitweave status
cat .workspace/registry.yaml

# Git info
cd repos/your-repo
git status
git log --oneline -5
git remote -v
cd ../..
```

### Capture Output

GitWeave doesn't keep logs, but you can capture output:

```bash
gitweave pr create 2>&1 | tee gitweave-debug.log
```

### Common Patterns

**"It works manually but not with gitweave"**
- Check you are at the workspace root, not inside a repo (there, `gitweave` is plain git)
- Or an authentication issue (check `gh auth status`)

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
6. registry.yaml (redacted if needed)
7. Output of `gitweave status`

---

## Quick Reference

| Issue | Solution |
|-------|----------|
| Command not found | `pip install git+https://github.com/AymenKhouja/gitweave.git` |
| Acts like plain git / no workspace | `cd` to the workspace root, or `gitweave setup` |
| Registry not found | Create `.workspace/registry.yaml` |
| Uncommitted changes | `gitweave commit -m "message" -a` |
| Branches not pushed | `gitweave push -u` |
| gh not authenticated | `gh auth login` |
| Permission denied | Set up SSH keys for GitHub |
| PR already exists | Push more commits to update |
| Invalid YAML | Check indentation and syntax |
| Circular dependency | Remove circular depends_on |

For more help, see:
- [User Guide](USER_GUIDE.md): complete usage guide
- [Architecture](ARCHITECTURE.md): technical details
- [README](../README.md): getting started
