#!/usr/bin/env python3
"""Quick test for git operations module.

Before running:
1. Have at least one repo cloned in repos/
2. Run from workspace root: python test_scripts/test_git_ops.py
"""

import sys
from pathlib import Path

# Add gitweave to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from gitweave.git.operations import GitOperations


def test_git_ops():
    """Test git operations."""
    print("=" * 60)
    print("Testing Git Operations Module")
    print("=" * 60)

    # Initialize
    workspace_root = Path.cwd()
    print(f"\nWorkspace: {workspace_root}")

    git_ops = GitOperations(workspace_root)
    repos_dir = workspace_root / "repos"

    # Find available repos
    print(f"\n1. Looking for repositories in {repos_dir}...")
    if not repos_dir.exists():
        print("   ✗ repos/ directory not found!")
        print("   Create it and clone a test repo first.")
        return False

    available_repos = [d.name for d in repos_dir.iterdir() if d.is_dir() and not d.name.startswith('.')]
    if not available_repos:
        print("   ✗ No repositories found in repos/")
        print("   Clone a test repo first: cd repos && git clone <url>")
        return False

    print(f"   ✓ Found {len(available_repos)} repo(s): {', '.join(available_repos)}")

    # Test with first repo
    test_repo = available_repos[1]
    print(f"\n2. Testing with repo: {test_repo}")

    # Get status
    print("\n3. Getting status...")
    try:
        status = git_ops.get_status(test_repo)
        print(f"   ✓ Current branch: {status.current_branch}")
        print(f"   ✓ Is dirty: {status.is_dirty}")
        print(f"   ✓ Untracked files: {len(status.untracked_files)}")
        print(f"   ✓ Modified files: {len(status.modified_files)}")
        print(f"   ✓ Staged files: {len(status.staged_files)}")
        print(f"   ✓ Ahead: {status.ahead}, Behind: {status.behind}")
    except Exception as e:
        print(f"   ✗ Error: {e}")
        return False

    # Get current branch
    print("\n4. Getting current branch...")
    try:
        branch = git_ops.get_current_branch(test_repo)
        print(f"   ✓ Branch: {branch}")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # Check uncommitted changes
    print("\n5. Checking for uncommitted changes...")
    try:
        has_changes = git_ops.has_uncommitted_changes(test_repo)
        print(f"   ✓ Has uncommitted changes: {has_changes}")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # Get modified repos
    print("\n6. Getting all modified repos...")
    try:
        modified = git_ops.get_modified_repos()
        if modified:
            print(f"   ✓ Modified repos: {', '.join(modified)}")
        else:
            print("   ✓ No modified repos")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # Get remote URL
    print("\n7. Getting remote URL...")
    try:
        remote_url = git_ops.get_remote_url(test_repo)
        if remote_url:
            print(f"   ✓ Remote URL: {remote_url}")
        else:
            print("   ! No remote configured")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # List branches
    print("\n8. Listing branches...")
    try:
        branches = git_ops.list_branches(test_repo, include_remote=False)
        print(f"   ✓ Local branches: {', '.join(branches)}")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    print("\n" + "=" * 60)
    print("Git operations test complete!")
    print("=" * 60)
    return True


if __name__ == "__main__":
    success = test_git_ops()
    sys.exit(0 if success else 1)
