"""Tests for detecting whether a branch still has work not on the base branch.

Uses real git repositories: a bare "origin" and a clone under repos/.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from gitweave.git.operations import GitOperations

if TYPE_CHECKING:
    from pathlib import Path


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


@pytest.fixture
def workspace(tmp_path: Path) -> tuple[GitOperations, Path, Path]:
    """Workspace with repos/app cloned from a bare origin, on a feature branch."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))

    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "-q", str(origin), str(seed))
    _git(seed, "checkout", "-q", "-b", "main")
    (seed / "base.txt").write_text("base\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "init")
    _git(seed, "push", "-q", "origin", "main")

    repos = tmp_path / "ws" / "repos"
    repos.mkdir(parents=True)
    app = repos / "app"
    _git(repos, "clone", "-q", str(origin), "app")
    _git(app, "checkout", "-q", "-b", "feature/x")
    (app / "feature.txt").write_text("one\n")
    _git(app, "add", ".")
    _git(app, "commit", "-qm", "feat: one")
    (app / "feature.txt").write_text("one\ntwo\n")
    _git(app, "commit", "-qam", "feat: two")

    return GitOperations(tmp_path / "ws"), seed, app


def _squash_merge_on_origin(seed: Path, app: Path) -> None:
    """Land the branch's content on origin/main as one new commit (like GitHub squash)."""
    _git(seed, "pull", "-q", "origin", "main")
    (seed / "feature.txt").write_text((app / "feature.txt").read_text())
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "feat: x (squashed)")
    _git(seed, "push", "-q", "origin", "main")


def test_new_work_is_unmerged(workspace: tuple[GitOperations, Path, Path]) -> None:
    ops, _, _ = workspace
    assert ops.has_unmerged_changes("app", "main") is True


def test_squash_merged_work_is_not_unmerged(workspace: tuple[GitOperations, Path, Path]) -> None:
    ops, seed, app = workspace
    _squash_merge_on_origin(seed, app)
    assert ops.has_unmerged_changes("app", "main") is False


def test_new_commit_after_squash_is_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _squash_merge_on_origin(seed, app)
    (app / "feature.txt").write_text("one\ntwo\nthree\n")
    _git(app, "commit", "-qam", "feat: three")
    assert ops.has_unmerged_changes("app", "main") is True


def test_branch_with_no_commits_is_not_unmerged(tmp_path: Path) -> None:
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "-q", str(origin), str(seed))
    _git(seed, "checkout", "-q", "-b", "main")
    (seed / "a.txt").write_text("a\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "init")
    _git(seed, "push", "-q", "origin", "main")
    repos = tmp_path / "ws" / "repos"
    repos.mkdir(parents=True)
    _git(repos, "clone", "-q", str(origin), "app")
    _git(repos / "app", "checkout", "-q", "-b", "feature/empty")

    assert GitOperations(tmp_path / "ws").has_unmerged_changes("app", "main") is False


def test_squash_merged_then_base_edits_same_file_reads_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    # Put real context in the file so a later, unrelated edit doesn't touch the branch's lines
    _git(seed, "pull", "-q", "origin", "main")
    (seed / "feature.txt").write_text("".join(f"line {i}\n" for i in range(20)))
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "seed feature file")
    _git(seed, "push", "-q", "origin", "main")
    _git(app, "fetch", "-q")
    _git(app, "reset", "-q", "--hard", "origin/main")
    _git(app, "checkout", "-q", "-B", "feature/y")
    feature = app / "feature.txt"
    feature.write_text(feature.read_text().replace("line 2\n", "line 2 changed\n"))
    _git(app, "commit", "-qam", "feat: change line 2")

    _squash_merge_on_origin(seed, app)
    content = (seed / "feature.txt").read_text().replace("line 15\n", "line 15 teammate\n")
    (seed / "feature.txt").write_text(content)
    _git(seed, "commit", "-qam", "teammate edit")
    _git(seed, "push", "-q", "origin", "main")

    # Accepted cost of the exact rule: the base changed a touched file again
    # after landing, so it reads as unmerged (pr create checks GitHub first)
    assert ops.has_unmerged_changes("app", "main") is True


def test_glob_characters_in_paths_are_literal(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _git(seed, "pull", "-q", "origin", "main")
    (seed / "pages").mkdir()
    (seed / "pages" / "d.tsx").write_text("d\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "add pages")
    _git(seed, "push", "-q", "origin", "main")
    _git(app, "fetch", "-q")
    _git(app, "checkout", "-q", "-B", "feature/glob", "origin/main")
    (app / "pages").mkdir(exist_ok=True)
    (app / "pages" / "[id].tsx").write_text("id\n")
    _git(app, "add", ".")
    _git(app, "commit", "-qm", "add [id] page")

    # Land it, then a teammate edits a file that only a glob would match
    _git(seed, "pull", "-q", "origin", "main")
    (seed / "pages" / "[id].tsx").write_text("id\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "squash")
    (seed / "pages" / "d.tsx").write_text("d2\n")
    _git(seed, "commit", "-qam", "teammate")
    _git(seed, "push", "-q", "origin", "main")

    base_ref = ops.resolve_base_ref("app", "main")
    assert ops.changed_files_not_in_base("app", base_ref) == []


def test_branch_unmerged_while_base_moved_elsewhere(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, _ = workspace
    _git(seed, "pull", "-q", "origin", "main")
    (seed / "other.txt").write_text("other\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "unrelated")
    _git(seed, "push", "-q", "origin", "main")

    base_ref = ops.resolve_base_ref("app", "main")
    assert ops.changed_files_not_in_base("app", base_ref) == ["feature.txt"]


def test_commits_not_in_base_drops_squash_merged_commits(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _squash_merge_on_origin(seed, app)
    (app / "feature.txt").write_text("one\ntwo\nthree\n")
    _git(app, "commit", "-qam", "feat: three")

    base_ref = ops.resolve_base_ref("app", "main")
    assert [c.split(" ", 1)[1] for c in ops.commits_not_in_base("app", base_ref)] == [
        "feat: three"
    ]


def test_commits_not_in_base_lists_all_when_nothing_landed(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, _, _ = workspace
    base_ref = ops.resolve_base_ref("app", "main")
    assert [c.split(" ", 1)[1] for c in ops.commits_not_in_base("app", base_ref)] == [
        "feat: two",
        "feat: one",
    ]


def _branch_from_origin(seed: Path, app: Path, files: dict[str, str], branch: str) -> None:
    """Commit ``files`` on origin/main, then start ``branch`` in app from it."""
    _git(seed, "pull", "-q", "origin", "main")
    for name, text in files.items():
        (seed / name).write_text(text)
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "seed files")
    _git(seed, "push", "-q", "origin", "main")
    _git(app, "fetch", "-q")
    _git(app, "checkout", "-q", "-B", branch, "origin/main")


def test_same_text_elsewhere_in_base_does_not_count_as_landed(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    block = "host = a\nport = 1\ntimeout = 5\n\n"
    with_retries = block.replace("port = 1\n", "port = 1\nretries = 3\n")
    # Base already has the line in the first of three identical blocks
    _branch_from_origin(
        seed, app, {"conf.ini": "\n" + with_retries + block + block}, "feature/retries"
    )
    # The branch adds the same line to the second block
    (app / "conf.ini").write_text("\n" + with_retries + with_retries + block)
    _git(app, "commit", "-qam", "retries in two")

    assert ops.has_unmerged_changes("app", "main") is True


def test_squash_merged_then_base_edits_nearby_line_reads_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    lines = "".join(f"line {i}\n" for i in range(8))
    _branch_from_origin(seed, app, {"feature.txt": lines}, "feature/near")
    (app / "feature.txt").write_text(lines.replace("line 2\n", "line 2 changed\n"))
    _git(app, "commit", "-qam", "feat: line 2")

    _squash_merge_on_origin(seed, app)
    content = (seed / "feature.txt").read_text().replace("line 4\n", "line 4 teammate\n")
    (seed / "feature.txt").write_text(content + "appended\n")
    _git(seed, "commit", "-qam", "teammate edit")
    _git(seed, "push", "-q", "origin", "main")

    # Accepted cost of the exact rule: the base changed a touched file again
    # after landing, so it reads as unmerged (pr create checks GitHub first)
    assert ops.has_unmerged_changes("app", "main") is True


def test_rename_counts_the_old_path(workspace: tuple[GitOperations, Path, Path]) -> None:
    ops, seed, app = workspace
    _branch_from_origin(seed, app, {"old.txt": "content\n"}, "feature/rename")
    _git(app, "mv", "old.txt", "new.txt")
    _git(app, "commit", "-qm", "rename")
    # Base gains new.txt but still has old.txt: the rename has not landed
    _git(seed, "pull", "-q", "origin", "main")
    (seed / "new.txt").write_text("content\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "copy")
    _git(seed, "push", "-q", "origin", "main")

    base_ref = ops.resolve_base_ref("app", "main")
    assert ops.changed_files_not_in_base("app", base_ref) == ["old.txt"]


def test_missing_base_branch_raises_base_not_found(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    from gitweave.core.exceptions import BranchNotFoundError

    ops, _, _ = workspace
    with pytest.raises(BranchNotFoundError):
        ops.has_unmerged_changes("app", "trunk")


def test_mode_only_change_is_unmerged(workspace: tuple[GitOperations, Path, Path]) -> None:
    ops, seed, app = workspace
    _branch_from_origin(seed, app, {"run.sh": "echo hi\n"}, "feature/exec")
    _git(app, "update-index", "--chmod=+x", "run.sh")
    _git(app, "commit", "-qm", "make executable")

    assert ops.has_unmerged_changes("app", "main") is True


def test_submodule_bump_is_unmerged(workspace: tuple[GitOperations, Path, Path]) -> None:
    ops, seed, app = workspace
    _git(seed, "pull", "-q", "origin", "main")
    sha_a = _git(seed, "rev-parse", "HEAD").strip()
    _git(seed, "update-index", "--add", "--cacheinfo", f"160000,{sha_a},lib")
    _git(seed, "commit", "-qm", "add submodule entry")
    _git(seed, "push", "-q", "origin", "main")
    sha_b = _git(seed, "rev-parse", "HEAD").strip()
    _git(app, "fetch", "-q")
    _git(app, "checkout", "-q", "-B", "feature/bump", "origin/main")
    _git(app, "update-index", "--cacheinfo", f"160000,{sha_b},lib")
    _git(app, "commit", "-qm", "bump lib")

    assert ops.has_unmerged_changes("app", "main") is True


def test_added_file_landed_then_edited_on_base_reads_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    """Accepted trade-off: content alone can't tell, so lean to "not applied".

    pr create relies on GitHub's merged-PR record for this case.
    """
    ops, seed, app = workspace
    _squash_merge_on_origin(seed, app)
    (seed / "feature.txt").write_text((seed / "feature.txt").read_text() + "teammate\n")
    _git(seed, "commit", "-qam", "teammate edit")
    _git(seed, "push", "-q", "origin", "main")

    assert ops.has_unmerged_changes("app", "main") is True


def test_squash_merged_then_reverted_on_base_is_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _squash_merge_on_origin(seed, app)
    _git(seed, "revert", "--no-edit", "HEAD")
    _git(seed, "push", "-q", "origin", "main")

    assert ops.has_unmerged_changes("app", "main") is True
    base_ref = ops.resolve_base_ref("app", "main")
    assert ops.changed_files_not_in_base("app", base_ref) == ["feature.txt"]


def test_base_only_mode_change_reads_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _branch_from_origin(seed, app, {"run.sh": "echo hi\n"}, "feature/edit")
    (app / "run.sh").write_text("echo hello\n")
    _git(app, "commit", "-qam", "edit run.sh")
    # Base makes the file executable, then squash-merges the content edit
    (seed / "run.sh").chmod(0o755)
    _git(seed, "commit", "-qam", "chmod")
    (seed / "run.sh").write_text("echo hello\n")
    _git(seed, "commit", "-qam", "edit run.sh (squashed)")
    _git(seed, "push", "-q", "origin", "main")

    # Accepted cost of the exact rule: the base changed a touched file again
    # after landing, so it reads as unmerged (pr create checks GitHub first)
    assert ops.has_unmerged_changes("app", "main") is True


def test_revert_after_further_base_edit_is_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    lines = "".join(f"line {i}\n" for i in range(20))
    _branch_from_origin(seed, app, {"feature.txt": lines}, "feature/revert")
    (app / "feature.txt").write_text(lines.replace("line 2\n", "line 2 changed\n"))
    _git(app, "commit", "-qam", "feat: line 2")

    _squash_merge_on_origin(seed, app)
    squash = _git(seed, "rev-parse", "HEAD").strip()
    content = (seed / "feature.txt").read_text().replace("line 18\n", "line 18 teammate\n")
    (seed / "feature.txt").write_text(content)
    _git(seed, "commit", "-qam", "teammate edit")
    _git(seed, "revert", "--no-edit", squash)
    _git(seed, "push", "-q", "origin", "main")

    assert ops.has_unmerged_changes("app", "main") is True


def test_landed_then_rewritten_on_same_lines_reads_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    lines = "".join(f"line {i}\n" for i in range(8))
    _branch_from_origin(seed, app, {"feature.txt": lines}, "feature/rewrite")
    (app / "feature.txt").write_text(lines.replace("line 2\n", "line 2 changed\n"))
    _git(app, "commit", "-qam", "feat: line 2")

    _squash_merge_on_origin(seed, app)
    content = (seed / "feature.txt").read_text().replace("line 2 changed\n", "line 2 v2\n")
    (seed / "feature.txt").write_text(content)
    _git(seed, "commit", "-qam", "teammate rewrites line 2")
    _git(seed, "push", "-q", "origin", "main")

    # Accepted trade-off: lean to "not applied" when the merge conflicts
    assert ops.has_unmerged_changes("app", "main") is True
    base_ref = ops.resolve_base_ref("app", "main")
    assert [c.split(" ", 1)[1] for c in ops.commits_not_in_base("app", base_ref)] == [
        "feat: line 2"
    ]


def test_revert_then_adjacent_base_edit_is_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    lines = "".join(f"line {i}\n" for i in range(10))
    _branch_from_origin(seed, app, {"feature.txt": lines}, "feature/adjacent")
    (app / "feature.txt").write_text(lines.replace("line 2\n", "line 2 branch\n"))
    _git(app, "commit", "-qam", "feat: line 2")

    _squash_merge_on_origin(seed, app)
    _git(seed, "revert", "--no-edit", "HEAD")
    content = (seed / "feature.txt").read_text().replace("line 3\n", "line 3 teammate\n")
    (seed / "feature.txt").write_text(content)
    _git(seed, "commit", "-qam", "teammate edit next to it")
    _git(seed, "push", "-q", "origin", "main")

    assert ops.has_unmerged_changes("app", "main") is True


def test_commit_undoing_part_of_landed_work_is_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    lines = "".join(f"line {i}\n" for i in range(20))
    _branch_from_origin(seed, app, {"feature.txt": lines}, "feature/undo")
    changed = lines.replace("line 1\n", "line 1 x\n").replace("line 15\n", "line 15 x\n")
    (app / "feature.txt").write_text(changed)
    _git(app, "commit", "-qam", "feat: lines 1 and 15")
    _squash_merge_on_origin(seed, app)
    # Follow-up commit on the branch undoes the line 15 part
    (app / "feature.txt").write_text(changed.replace("line 15 x\n", "line 15\n"))
    _git(app, "commit", "-qam", "undo line 15")

    assert ops.has_unmerged_changes("app", "main") is True
    base_ref = ops.resolve_base_ref("app", "main")
    assert ops.changed_files_not_in_base("app", base_ref) == ["feature.txt"]
    assert [c.split(" ", 1)[1] for c in ops.commits_not_in_base("app", base_ref)] == [
        "undo line 15"
    ]


def test_commit_deleting_a_landed_file_is_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _squash_merge_on_origin(seed, app)
    _git(app, "rm", "-q", "feature.txt")
    _git(app, "commit", "-qm", "drop feature file")

    assert ops.has_unmerged_changes("app", "main") is True
    base_ref = ops.resolve_base_ref("app", "main")
    assert ops.changed_files_not_in_base("app", base_ref) == ["feature.txt"]
    assert [c.split(" ", 1)[1] for c in ops.commits_not_in_base("app", base_ref)] == [
        "drop feature file"
    ]


def _three_line_change(seed: Path, app: Path) -> str:
    lines = "".join(f"line {i}\n" for i in range(40))
    _branch_from_origin(seed, app, {"f.txt": lines}, "feature/multi")
    changed = lines
    for n in (1, 15, 30):
        changed = changed.replace(f"line {n}\n", f"line {n} x\n")
    (app / "f.txt").write_text(changed)
    _git(app, "commit", "-qam", "lines 1, 15, 30")
    _git(seed, "pull", "-q", "origin", "main")
    (seed / "f.txt").write_text(changed)
    _git(seed, "commit", "-qam", "lines 1, 15, 30 (squashed)")
    _git(seed, "push", "-q", "origin", "main")
    return changed


def test_partial_redo_after_undo_is_unmerged(workspace: tuple[GitOperations, Path, Path]) -> None:
    ops, seed, app = workspace
    changed = _three_line_change(seed, app)
    undone = changed.replace("line 15 x\n", "line 15\n").replace("line 30 x\n", "line 30\n")
    (app / "f.txt").write_text(undone)
    _git(app, "commit", "-qam", "undo 15 and 30")
    (app / "f.txt").write_text(undone.replace("line 15\n", "line 15 x\n"))
    _git(app, "commit", "-qam", "redo 15")

    assert ops.has_unmerged_changes("app", "main") is True
    base_ref = ops.resolve_base_ref("app", "main")
    assert [c.split(" ", 1)[1] for c in ops.commits_not_in_base("app", base_ref)] == [
        "redo 15",
        "undo 15 and 30",
    ]


def test_undo_then_cherry_picked_hotfix_is_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    changed = _three_line_change(seed, app)
    (app / "f.txt").write_text(changed.replace("line 30 x\n", "line 30\n"))
    _git(app, "commit", "-qam", "undo 30")
    # Main gets a hotfix in another file, and the branch cherry-picks it
    (seed / "hotfix.txt").write_text("fix\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "hotfix")
    _git(seed, "push", "-q", "origin", "main")
    _git(app, "fetch", "-q")
    _git(app, "cherry-pick", "origin/main")

    assert ops.has_unmerged_changes("app", "main") is True


def test_full_revert_after_base_changed_part_of_it_is_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _branch_from_origin(seed, app, {"f.txt": "a\n", "g.txt": "b\n"}, "feature/two")
    (app / "f.txt").write_text("a\nY\n")
    (app / "g.txt").write_text("b\nZ\n")
    _git(app, "commit", "-qam", "add Y and Z")
    _git(seed, "pull", "-q", "origin", "main")
    (seed / "f.txt").write_text("a\nY\n")
    (seed / "g.txt").write_text("b\nZ\n")
    _git(seed, "commit", "-qam", "squash")
    (seed / "g.txt").write_text("b\n")
    _git(seed, "commit", "-qam", "main drops Z")
    _git(seed, "push", "-q", "origin", "main")
    _git(app, "revert", "--no-edit", "HEAD")

    assert ops.has_unmerged_changes("app", "main") is True
    base_ref = ops.resolve_base_ref("app", "main")
    assert ops.changed_files_not_in_base("app", base_ref) == ["f.txt"]


def test_change_made_inside_a_merge_commit_is_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _squash_merge_on_origin(seed, app)
    (seed / "other.txt").write_text("main moved on\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "main moves on")
    _git(seed, "push", "-q", "origin", "main")
    # Merge main into the branch and slip an edit into the merge commit
    _git(app, "fetch", "-q")
    _git(app, "merge", "-q", "--no-commit", "--no-ff", "origin/main")
    (app / "g.txt").write_text("only in the merge\n")
    _git(app, "add", "g.txt")
    _git(app, "commit", "-qm", "merge main")

    assert ops.has_unmerged_changes("app", "main") is True
    base_ref = ops.resolve_base_ref("app", "main")
    assert ops.changed_files_not_in_base("app", base_ref) == ["g.txt"]
    assert [c.split(" ", 1)[1] for c in ops.commits_not_in_base("app", base_ref)] == [
        "merge main"
    ]


def test_path_named_like_the_base_ref_works(workspace: tuple[GitOperations, Path, Path]) -> None:
    ops, _, app = workspace
    (app / "origin").mkdir()
    (app / "origin" / "main").write_text("tricky\n")
    _git(app, "add", ".")
    _git(app, "commit", "-qm", "add origin/main file")

    base_ref = ops.resolve_base_ref("app", "main")
    assert ops.changed_files_not_in_base("app", base_ref) == ["feature.txt", "origin/main"]


def _land_then_main_changes(seed: Path, app: Path, name: str, text: str) -> None:
    _squash_merge_on_origin(seed, app)
    (seed / name).write_text(text)
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", f"main changes {name}")
    _git(seed, "push", "-q", "origin", "main")
    _git(app, "fetch", "-q")


def test_merge_that_keeps_old_copy_of_a_base_change_is_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _land_then_main_changes(seed, app, "base.txt", "base v2\n")
    # Merge main in but keep the branch's old base.txt
    _git(app, "merge", "-q", "--no-commit", "--no-ff", "origin/main")
    _git(app, "checkout", "HEAD", "--", "base.txt")
    _git(app, "commit", "-qm", "merge main, keep old base.txt")

    assert ops.has_unmerged_changes("app", "main") is True
    base_ref = ops.resolve_base_ref("app", "main")
    assert ops.changed_files_not_in_base("app", base_ref) == ["base.txt"]
    assert [c.split(" ", 1)[1] for c in ops.commits_not_in_base("app", base_ref)] == [
        "merge main, keep old base.txt"
    ]


def test_merge_strategy_ours_dropping_base_changes_is_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _land_then_main_changes(seed, app, "base.txt", "base v2\n")
    _git(app, "merge", "-q", "-s", "ours", "-m", "merge main (ours)", "origin/main")

    assert ops.has_unmerged_changes("app", "main") is True


def test_clean_merge_of_base_then_base_edits_its_file_is_not_unmerged(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    # Main changes other.txt, the branch merges main cleanly, its work lands,
    # then main edits other.txt again: the branch never authored other.txt
    _git(seed, "pull", "-q", "origin", "main")
    (seed / "other.txt").write_text("v1\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "main adds other.txt")
    _git(seed, "push", "-q", "origin", "main")
    _git(app, "fetch", "-q")
    _git(app, "merge", "-q", "--no-edit", "origin/main")
    _land_then_main_changes(seed, app, "other.txt", "v2\n")

    assert ops.has_unmerged_changes("app", "main") is False


def _pending_diff(ops: GitOperations, app: Path) -> str:
    base_ref = ops.resolve_base_ref("app", "main")
    start = ops.pending_diff_start("app", base_ref)
    return _git(app, "diff", start, "HEAD", "--", *ops.changed_files_not_in_base("app", base_ref))


def test_pending_diff_leaves_out_squash_landed_lines(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _squash_merge_on_origin(seed, app)
    (app / "feature.txt").write_text("one\ntwo\nthree\n")
    _git(app, "commit", "-qam", "feat: three")

    diff = _pending_diff(ops, app)

    assert "+three" in diff
    assert "+one" not in diff
    assert "+two" not in diff


def test_pending_diff_leaves_out_base_merged_in_after_landing(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, seed, app = workspace
    _land_then_main_changes(seed, app, "base.txt", "base v2\n")
    _git(app, "merge", "-q", "--no-edit", "origin/main")
    (app / "feature.txt").write_text("one\ntwo\nthree\n")
    _git(app, "commit", "-qam", "feat: three")

    diff = _pending_diff(ops, app)

    assert "+three" in diff
    assert "+one" not in diff
    assert "base v2" not in diff


def test_pending_diff_starts_at_fork_when_nothing_landed(
    workspace: tuple[GitOperations, Path, Path],
) -> None:
    ops, _, app = workspace

    diff = _pending_diff(ops, app)

    assert "+one" in diff
    assert "+two" in diff
