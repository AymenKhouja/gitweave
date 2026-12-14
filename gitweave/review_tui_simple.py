"""Simple Terminal User Interface for reviewing cross-repo PRs."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Footer, Header, Static

if TYPE_CHECKING:
    from gitweave.cli import WorkspaceContext
    from gitweave.providers.github import PRReviewStatus


class SimplePRReviewApp(App[None]):
    """Simple interactive TUI for reviewing cross-repo PRs."""

    CSS = """
    #main {
        height: 100%;
    }

    #content {
        height: 1fr;
        border: solid $primary;
        padding: 1;
        overflow-y: scroll;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("1", "show_diff", "Diff"),
        Binding("2", "show_files", "Files"),
        Binding("3", "show_comments", "Comments"),
        Binding("n", "next_pr", "Next PR"),
        Binding("p", "prev_pr", "Prev PR"),
    ]

    TITLE = "GitWeave PR Review (Simple)"

    def __init__(self, ctx: WorkspaceContext, pr_statuses: dict[str, PRReviewStatus], **kwargs):
        super().__init__(**kwargs)
        self.ctx = ctx
        self.pr_statuses = pr_statuses
        self.pr_list = list(pr_statuses.items())
        self.current_index = 0
        self.current_view = "info"

    def compose(self) -> ComposeResult:
        yield Header()

        with Vertical(id="main"), VerticalScroll(id="content"):
            yield Static("Loading...", id="display")

        yield Footer()

    def on_mount(self) -> None:
        self.show_pr_info()

    def show_pr_info(self) -> None:
        """Show current PR info."""
        if not self.pr_list:
            self.get_widget_by_id("display", Static).update("No PRs found")
            return

        repo_name, status = self.pr_list[self.current_index]
        pr = status.pr_info

        info = f"""[bold cyan]{repo_name}[/bold cyan] #{pr.number}
[bold]{pr.title}[/bold]

Status: {status.review_decision or 'PENDING'}
Checks: {'PASSING' if status.checks_passing else 'FAILING'}
Approvals: {status.num_approvals}
Changes Requested: {status.num_changes_requested}
Mergeable: {status.mergeable}

[dim]Press 1=Diff, 2=Files, 3=Comments, n/p=Next/Prev PR, q=Quit[/dim]
"""

        self.get_widget_by_id("display", Static).update(info)
        self.current_view = "info"

    def action_show_diff(self) -> None:
        """Show diff for current PR."""
        if not self.pr_list:
            return

        repo_name, status = self.pr_list[self.current_index]
        pr_number = status.pr_info.number

        display = self.get_widget_by_id("display", Static)
        display.update("[yellow]Loading diff...[/yellow]")

        repo_path = self.ctx.github_ops.repos_dir / repo_name

        try:
            result = subprocess.run(
                ["gh", "pr", "diff", str(pr_number)],
                cwd=repo_path,
                capture_output=True,
                text=True,
                timeout=10,
            )

            if result.returncode == 0 and result.stdout:
                diff_text = f"[bold]Diff for {repo_name} #{pr_number}[/bold]\n\n{result.stdout}"
                display.update(diff_text)
            else:
                display.update(f"[red]Error: {result.stderr}[/red]")
        except Exception as e:
            display.update(f"[red]Error: {e}[/red]")

        self.current_view = "diff"

    def action_show_files(self) -> None:
        """Show changed files for current PR."""
        if not self.pr_list:
            return

        repo_name, status = self.pr_list[self.current_index]
        pr_number = status.pr_info.number

        display = self.get_widget_by_id("display", Static)
        display.update("[yellow]Loading files...[/yellow]")

        repo_path = self.ctx.github_ops.repos_dir / repo_name

        try:
            result = subprocess.run(
                ["gh", "pr", "diff", str(pr_number), "--name-only"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                timeout=10,
            )

            if result.returncode == 0 and result.stdout:
                files = result.stdout.strip().split("\n")
                files_text = f"[bold]Changed Files for {repo_name} #{pr_number}[/bold]\n\n"
                files_text += "\n".join(f"  {f}" for f in files if f)
                display.update(files_text)
            else:
                display.update("[dim]No files found[/dim]")
        except Exception as e:
            display.update(f"[red]Error: {e}[/red]")

        self.current_view = "files"

    def action_show_comments(self) -> None:
        """Show comments for current PR."""
        if not self.pr_list:
            return

        repo_name, status = self.pr_list[self.current_index]
        pr_number = status.pr_info.number

        display = self.get_widget_by_id("display", Static)
        display.update("[yellow]Loading comments...[/yellow]")

        repo_path = self.ctx.github_ops.repos_dir / repo_name

        try:
            import json

            result = subprocess.run(
                ["gh", "pr", "view", str(pr_number), "--json", "comments"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                timeout=10,
            )

            if result.returncode == 0:
                data = json.loads(result.stdout)
                comments = data.get("comments", [])

                if comments:
                    comments_text = f"[bold]Comments for {repo_name} #{pr_number}[/bold]\n\n"
                    for comment in comments:
                        author = comment.get("author", {}).get("login", "Unknown")
                        body = comment.get("body", "")
                        comments_text += f"[cyan]{author}[/cyan]:\n{body}\n\n---\n\n"
                    display.update(comments_text)
                else:
                    display.update("[dim]No comments[/dim]")
            else:
                display.update(f"[red]Error: {result.stderr}[/red]")
        except Exception as e:
            display.update(f"[red]Error: {e}[/red]")

        self.current_view = "comments"

    def action_next_pr(self) -> None:
        """Navigate to next PR."""
        if self.pr_list:
            self.current_index = (self.current_index + 1) % len(self.pr_list)
            self.show_pr_info()

    def action_prev_pr(self) -> None:
        """Navigate to previous PR."""
        if self.pr_list:
            self.current_index = (self.current_index - 1) % len(self.pr_list)
            self.show_pr_info()

    def action_quit(self) -> None:
        """Quit the app."""
        self.exit()


def run_simple_review_tui(ctx: WorkspaceContext, pr_statuses: dict[str, PRReviewStatus]) -> None:
    """Run the simple PR review TUI."""
    app = SimplePRReviewApp(ctx, pr_statuses)
    app.run()
