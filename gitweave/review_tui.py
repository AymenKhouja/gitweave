"""Terminal User Interface for reviewing cross-repo PRs.

This module provides a powerful TUI for reviewers to stay in the terminal
to view diffs, navigate between PRs, see dependency relationships, and
understand cross-repo changes.

Example:
    >>> from gitweave.review_tui import PRReviewApp
    >>> app = PRReviewApp(ctx, pr_statuses)
    >>> app.run()
"""

from __future__ import annotations

import asyncio
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.reactive import reactive
from textual.widgets import (
    Footer,
    Header,
    Label,
    ListItem,
    ListView,
    Static,
)

if TYPE_CHECKING:
    from gitweave.cli import WorkspaceContext
    from gitweave.providers.github import PRReviewStatus


# =============================================================================
# Data Classes
# =============================================================================


@dataclass(slots=True)
class PRDisplayData:
    """Display data for a single PR in the TUI.

    Attributes:
        repo_name: Name of the repository.
        pr_number: The PR number.
        title: PR title.
        url: URL to the PR.
        review_status: Overall review decision.
        checks_passing: Whether all checks are passing.
        num_approvals: Number of approving reviews.
        num_changes_requested: Number of changes-requested reviews.
        mergeable: Merge state (MERGEABLE, CONFLICTING, UNKNOWN).
        dependencies: Repos this PR depends on.
        dependents: Repos that depend on this PR.
    """

    repo_name: str
    pr_number: int
    title: str
    url: str
    review_status: str | None
    checks_passing: bool
    num_approvals: int
    num_changes_requested: int
    mergeable: str
    dependencies: list[str] = field(default_factory=list)
    dependents: list[str] = field(default_factory=list)

    @property
    def status_icon(self) -> str:
        """Get status icon for the PR.

        Returns:
            Status emoji based on review and check status.
        """
        if self.review_status == "APPROVED" and self.checks_passing:
            return "[green]OK[/green]"
        if self.review_status == "CHANGES_REQUESTED":
            return "[red]!![/red]"
        if not self.checks_passing:
            return "[red]X[/red]"
        if self.review_status == "APPROVED":
            return "[yellow]~[/yellow]"
        return "[yellow]?[/yellow]"

    @property
    def checks_icon(self) -> str:
        """Get checks status icon.

        Returns:
            Icon representing check status.
        """
        return "[green]+[/green]" if self.checks_passing else "[red]X[/red]"

    @property
    def approval_text(self) -> str:
        """Get approval status text.

        Returns:
            Text describing approval status.
        """
        parts = []
        if self.num_approvals > 0:
            parts.append(f"[green]{self.num_approvals} approval(s)[/green]")
        if self.num_changes_requested > 0:
            parts.append(f"[red]{self.num_changes_requested} changes requested[/red]")
        if not parts:
            return "[dim]No reviews[/dim]"
        return ", ".join(parts)


# =============================================================================
# Custom Widgets
# =============================================================================


class PRListItem(ListItem):
    """A list item representing a PR in the PR list."""

    def __init__(
        self,
        pr_data: PRDisplayData,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        """Initialize the PR list item.

        Args:
            pr_data: The PR display data.
            name: The name of the widget.
            id: The ID of the widget in the DOM.
            classes: The CSS classes of the widget.
            disabled: Whether the widget is disabled.
        """
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self.pr_data = pr_data

    def compose(self) -> ComposeResult:
        """Compose the PR list item content.

        Yields:
            Widget content for the list item.
        """
        text = Text()
        text.append(f"{self.pr_data.status_icon} ", style="bold")
        text.append(f"{self.pr_data.repo_name}", style="cyan")
        text.append(f" #{self.pr_data.pr_number}", style="dim")
        yield Label(text)


class PRListWidget(ListView):
    """Widget displaying list of PRs with status indicators."""

    class PRSelected(Message):
        """Message sent when a PR is selected."""

        def __init__(self, pr_data: PRDisplayData) -> None:
            """Initialize the message.

            Args:
                pr_data: The selected PR data.
            """
            self.pr_data = pr_data
            super().__init__()

    def __init__(
        self,
        pr_list: list[PRDisplayData],
        *,
        initial_index: int | None = 0,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        """Initialize the PR list widget.

        Args:
            pr_list: List of PR display data.
            initial_index: The index to initially select.
            name: The name of the widget.
            id: The ID of the widget in the DOM.
            classes: The CSS classes of the widget.
            disabled: Whether the widget is disabled.
        """
        super().__init__(
            initial_index=initial_index,
            name=name,
            id=id,
            classes=classes,
            disabled=disabled,
        )
        self.pr_list = pr_list

    def compose(self) -> ComposeResult:
        """Compose the PR list items.

        Yields:
            PRListItem for each PR.
        """
        for pr_data in self.pr_list:
            yield PRListItem(pr_data, id=f"pr-{pr_data.repo_name}")

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        """Handle PR selection.

        Args:
            event: The selection event.
        """
        if isinstance(event.item, PRListItem):
            self.post_message(self.PRSelected(event.item.pr_data))


class DependencyInfoWidget(Static):
    """Widget showing PR dependency relationships."""

    def __init__(
        self,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        """Initialize the dependency info widget.

        Args:
            name: The name of the widget.
            id: The ID of the widget in the DOM.
            classes: The CSS classes of the widget.
            disabled: Whether the widget is disabled.
        """
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self._pr_data: PRDisplayData | None = None

    def set_pr(self, pr_data: PRDisplayData) -> None:
        """Update the displayed PR data.

        Args:
            pr_data: The PR to display dependencies for.
        """
        self._pr_data = pr_data
        self._refresh_content()

    def _refresh_content(self) -> None:
        """Refresh the widget content."""
        if self._pr_data is None:
            self.update("[dim]No PR selected[/dim]")
            return

        lines = ["[bold]Dependencies:[/bold]"]

        if self._pr_data.dependencies:
            for dep in self._pr_data.dependencies:
                lines.append(f"  [cyan]{dep}[/cyan]")
        else:
            lines.append("  [dim](none)[/dim]")

        lines.append("")
        lines.append("[bold]Dependents:[/bold]")

        if self._pr_data.dependents:
            for dep in self._pr_data.dependents:
                lines.append(f"  [magenta]{dep}[/magenta]")
        else:
            lines.append("  [dim](none)[/dim]")

        self.update("\n".join(lines))


class DetailsHeaderWidget(Static):
    """Widget showing PR metadata."""

    def __init__(
        self,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        """Initialize the details header widget.

        Args:
            name: The name of the widget.
            id: The ID of the widget in the DOM.
            classes: The CSS classes of the widget.
            disabled: Whether the widget is disabled.
        """
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self._pr_data: PRDisplayData | None = None

    def set_pr(self, pr_data: PRDisplayData) -> None:
        """Update the displayed PR data.

        Args:
            pr_data: The PR to display details for.
        """
        self._pr_data = pr_data
        self._refresh_content()

    def _refresh_content(self) -> None:
        """Refresh the widget content."""
        if self._pr_data is None:
            self.update("[dim]No PR selected[/dim]")
            return

        pr = self._pr_data
        lines = [
            f"[bold cyan]{pr.repo_name}[/bold cyan] [dim]#{pr.pr_number}[/dim]",
            f"[bold]{pr.title}[/bold]",
            "",
            f"Status: {pr.status_icon}  Checks: {pr.checks_icon}  {pr.approval_text}",
            f"Mergeable: {self._format_mergeable(pr.mergeable)}",
        ]

        self.update("\n".join(lines))

    @staticmethod
    def _format_mergeable(state: str) -> str:
        """Format mergeable state.

        Args:
            state: The mergeable state string.

        Returns:
            Formatted mergeable text.
        """
        if state == "MERGEABLE":
            return "[green]Yes[/green]"
        if state == "CONFLICTING":
            return "[red]Conflicts[/red]"
        return "[yellow]Unknown[/yellow]"


class DiffViewerWidget(Static):
    """Widget for displaying git diffs with syntax highlighting."""

    DEFAULT_CSS: ClassVar[str] = """
    DiffViewerWidget {
        height: 100%;
        overflow-y: scroll;
        overflow-x: scroll;
    }
    """

    def __init__(
        self,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        """Initialize the diff viewer widget.

        Args:
            name: The name of the widget.
            id: The ID of the widget in the DOM.
            classes: The CSS classes of the widget.
            disabled: Whether the widget is disabled.
        """
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self._diff_content = "[dim]No diff loaded yet[/dim]"
        self._repo_path: Path | None = None

    def render(self) -> str:
        """Render the diff content.

        Returns:
            The diff content to display.
        """
        return self._diff_content

    def set_diff(self, diff: str) -> None:
        """Update displayed diff.

        Args:
            diff: The diff content to display.
        """
        if diff and not diff.startswith("[red]"):
            # Valid diff content - just render as plain text for now
            lines = diff.split("\n")
            # Create a simple text representation
            self._diff_content = f"[bold]Diff ({len(lines)} lines):[/bold]\n\n{diff}"
            # Notify that diff was loaded
            if hasattr(self.app, "notify"):
                self.app.notify(f"Diff loaded: {len(lines)} lines", timeout=2)
        else:
            # Error or no content
            self._diff_content = diff if diff else "[dim]No diff available[/dim]"

        self.refresh()

    def show_loading(self) -> None:
        """Show loading state."""
        self._diff_content = "[yellow]Loading diff...[/yellow]"
        self.refresh()

    async def fetch_diff(self, repo_path: Path, pr_number: int) -> None:
        """Fetch diff from GitHub.

        Args:
            repo_path: Path to the repository.
            pr_number: The PR number to fetch diff for.
        """
        self._repo_path = repo_path

        # Check if repo path exists
        if not repo_path.exists():
            self.set_diff(f"[red]Error: Repository path not found:[/red]\n{repo_path}")
            return

        try:
            # Use asyncio subprocess for proper async execution
            process = await asyncio.create_subprocess_exec(
                "gh",
                "pr",
                "diff",
                str(pr_number),
                cwd=repo_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(), timeout=30.0
                )

                if process.returncode == 0:
                    diff_content = stdout.decode("utf-8")
                    if diff_content.strip():
                        self.set_diff(diff_content)
                    else:
                        self.set_diff("[dim]No diff available (empty response)[/dim]")
                else:
                    error_msg = stderr.decode("utf-8")
                    self.set_diff(f"[red]Error (code {process.returncode}):[/red]\n{error_msg}")
            except asyncio.TimeoutError:
                process.kill()
                self.set_diff("[red]Timeout fetching diff[/red]")

        except FileNotFoundError:
            self.set_diff("[red]gh CLI not found[/red]")
        except Exception as e:
            self.set_diff(f"[red]Error: {e}[/red]")


class FileTreeWidget(Static):
    """Widget showing changed files in tree structure."""

    def __init__(
        self,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        """Initialize the file tree widget.

        Args:
            name: The name of the widget.
            id: The ID of the widget in the DOM.
            classes: The CSS classes of the widget.
            disabled: Whether the widget is disabled.
        """
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self._files: list[str] = []
        self._content: str = "[dim]No files loaded yet[/dim]"

    def render(self) -> str:
        """Render the file tree.

        Returns:
            The file tree content to display.
        """
        return self._content

    def set_files(self, files: list[str]) -> None:
        """Update the file list.

        Args:
            files: List of changed file paths.
        """
        self._files = files
        self._refresh_content()

    def show_loading(self) -> None:
        """Show loading state."""
        self._content = "[yellow]Loading files...[/yellow]"
        self.refresh()

    def _refresh_content(self) -> None:
        """Refresh the widget content."""
        if not self._files:
            self._content = "[dim]No changed files[/dim]"
            self.refresh()
            return

        lines = ["[bold]Changed Files:[/bold]", ""]
        for file_path in self._files:
            # Color-code by file extension
            if file_path.endswith(".py"):
                lines.append(f"  [green]{file_path}[/green]")
            elif file_path.endswith((".yaml", ".yml", ".json", ".toml")):
                lines.append(f"  [yellow]{file_path}[/yellow]")
            elif file_path.endswith(".md"):
                lines.append(f"  [cyan]{file_path}[/cyan]")
            else:
                lines.append(f"  {file_path}")

        self._content = "\n".join(lines)
        self.refresh()

        # Notify that files were loaded
        if hasattr(self.app, "notify"):
            self.app.notify(f"Files loaded: {len(self._files)} files", timeout=2)

    async def fetch_files(self, repo_path: Path, pr_number: int) -> None:
        """Fetch changed files from GitHub.

        Args:
            repo_path: Path to the repository.
            pr_number: The PR number to fetch files for.
        """
        try:
            # Use asyncio subprocess for proper async execution
            process = await asyncio.create_subprocess_exec(
                "gh",
                "pr",
                "diff",
                str(pr_number),
                "--name-only",
                cwd=repo_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            try:
                stdout, _ = await asyncio.wait_for(
                    process.communicate(), timeout=30.0
                )

                if process.returncode == 0:
                    files = [
                        f for f in stdout.decode("utf-8").strip().split("\n") if f
                    ]
                    self.set_files(files)
                else:
                    self.set_files([])
            except asyncio.TimeoutError:
                process.kill()
                self.set_files([])

        except Exception:
            self.set_files([])


class CommentsWidget(Static):
    """Widget showing PR comments."""

    def __init__(
        self,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        """Initialize the comments widget.

        Args:
            name: The name of the widget.
            id: The ID of the widget in the DOM.
            classes: The CSS classes of the widget.
            disabled: Whether the widget is disabled.
        """
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self._comments: list[dict[str, str]] = []
        self._content: str = "[dim]No comments loaded yet[/dim]"

    def render(self) -> str:
        """Render the comments.

        Returns:
            The comments content to display.
        """
        return self._content

    def set_comments(self, comments: list[dict[str, str]]) -> None:
        """Update the comments.

        Args:
            comments: List of comment dictionaries with 'author' and 'body' keys.
        """
        self._comments = comments
        self._refresh_content()

    def show_loading(self) -> None:
        """Show loading state."""
        self._content = "[yellow]Loading comments...[/yellow]"
        self.refresh()

    def _refresh_content(self) -> None:
        """Refresh the widget content."""
        if not self._comments:
            self._content = "[dim]No comments[/dim]"
            self.refresh()
            return

        lines = []
        for i, comment in enumerate(self._comments):
            if i > 0:
                lines.append("---")
            author = comment.get("author", "Unknown")
            body = comment.get("body", "")
            lines.append(f"[bold cyan]{author}[/bold cyan]:")
            lines.append(body[:500] + ("..." if len(body) > 500 else ""))
            lines.append("")

        self._content = "\n".join(lines)
        self.refresh()

    async def fetch_comments(self, repo_path: Path, pr_number: int) -> None:
        """Fetch PR comments from GitHub.

        Args:
            repo_path: Path to the repository.
            pr_number: The PR number to fetch comments for.
        """
        import asyncio
        import json

        try:
            # Use asyncio subprocess for proper async execution
            process = await asyncio.create_subprocess_exec(
                "gh",
                "pr",
                "view",
                str(pr_number),
                "--json",
                "comments",
                cwd=repo_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            try:
                stdout, _ = await asyncio.wait_for(
                    process.communicate(), timeout=30.0
                )

                if process.returncode == 0:
                    data = json.loads(stdout.decode("utf-8"))
                    comments = []
                    for comment in data.get("comments", []):
                        author_data = comment.get("author", {})
                        comments.append(
                            {
                                "author": author_data.get("login", "Unknown"),
                                "body": comment.get("body", ""),
                            }
                        )
                    self.set_comments(comments)
                else:
                    self.set_comments([])
            except asyncio.TimeoutError:
                process.kill()
                self.set_comments([])

        except Exception:
            self.set_comments([])


class KeybindingsHelp(Static):
    """Widget showing keybindings help."""

    DEFAULT_CSS: ClassVar[str] = """
    KeybindingsHelp {
        dock: bottom;
        height: auto;
        padding: 0 1;
        background: $surface;
    }
    """

    def compose(self) -> ComposeResult:
        """Compose the keybindings help content.

        Yields:
            Label with keybindings help.
        """
        help_text = (
            "[dim]"
            "[b]n/p[/b] Next/Prev PR  "
            "[b]o[/b] Open in browser  "
            "[b]r[/b] Refresh  "
            "[b]q[/b] Quit"
            "[/dim]"
        )
        yield Label(help_text)


# =============================================================================
# Main Application
# =============================================================================


class PRReviewApp(App[None]):
    """Interactive TUI for reviewing cross-repo PRs."""

    CSS: ClassVar[str] = """
    #main-container {
        layout: horizontal;
    }

    #left-panel {
        width: 35;
        min-width: 30;
        border-right: solid $primary;
        padding: 1;
    }

    #right-panel {
        width: 1fr;
        padding: 1;
    }

    #pr-list {
        height: 1fr;
        border: round $primary;
        margin-bottom: 1;
    }

    #dep-info {
        height: auto;
        min-height: 6;
        border: round $secondary;
        padding: 0 1;
    }

    #details-header {
        height: auto;
        min-height: 5;
        border: round $primary;
        padding: 0 1;
        margin-bottom: 1;
    }

    #help {
        height: auto;
        padding: 0 1;
        margin-bottom: 1;
    }

    #diff-viewer {
        display: none;
        width: 100%;
        height: 1fr;
        overflow-y: auto;
        overflow-x: auto;
        padding: 1;
        border: round $secondary;
    }

    #diff-viewer.visible {
        display: block;
    }

    #file-tree {
        display: none;
        width: 100%;
        height: 1fr;
        overflow-y: auto;
        padding: 1;
        border: round $secondary;
    }

    #file-tree.visible {
        display: block;
    }

    #comments {
        display: none;
        width: 100%;
        height: 1fr;
        overflow-y: auto;
        padding: 1;
        border: round $secondary;
    }

    #comments.visible {
        display: block;
    }

    PRListItem {
        padding: 0 1;
    }

    PRListItem:hover {
        background: $surface;
    }

    PRListItem.-highlight {
        background: $accent;
    }
    """

    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("q", "quit", "Quit", priority=True),
        Binding("d", "show_diff", "Show Diff"),
        Binding("f", "show_files", "Show Files"),
        Binding("c", "show_comments", "Show Comments"),
        Binding("o", "open_browser", "Open in browser"),
        Binding("r", "refresh", "Refresh"),
        Binding("n", "next_pr", "Next PR"),
        Binding("p", "prev_pr", "Previous PR"),
    ]

    TITLE = "GitWeave PR Review"
    SUB_TITLE = "Cross-Repo Pull Request Review"

    current_pr_index: reactive[int] = reactive(0)

    def __init__(
        self,
        ctx: WorkspaceContext,
        pr_statuses: dict[str, PRReviewStatus],
    ) -> None:
        """Initialize the PR review app.

        Args:
            ctx: The workspace context.
            pr_statuses: Dictionary mapping repo names to PR review statuses.
        """
        super().__init__()
        self.ctx = ctx
        self.pr_statuses = pr_statuses
        self.pr_list = self._build_pr_list()

    def _build_pr_list(self) -> list[PRDisplayData]:
        """Build the list of PR display data.

        Returns:
            List of PRDisplayData objects.
        """
        pr_list = []

        # Get dependency information for each repo
        for repo_name, status in self.pr_statuses.items():
            dependencies: list[str] = []
            dependents: list[str] = []

            try:
                deps = self.ctx.config.get_dependencies(repo_name)
                dependencies = [d for d in deps if d in self.pr_statuses]
            except (KeyError, Exception):
                pass

            try:
                deps = self.ctx.config.get_dependents(repo_name)
                dependents = [d for d in deps if d in self.pr_statuses]
            except (KeyError, Exception):
                pass

            pr_list.append(
                PRDisplayData(
                    repo_name=repo_name,
                    pr_number=status.pr_info.number,
                    title=status.pr_info.title,
                    url=status.pr_info.url,
                    review_status=status.review_decision,
                    checks_passing=status.checks_passing,
                    num_approvals=status.num_approvals,
                    num_changes_requested=status.num_changes_requested,
                    mergeable=status.mergeable,
                    dependencies=dependencies,
                    dependents=dependents,
                )
            )

        # Sort by dependency order if possible
        try:
            repo_order = self.ctx.config.topological_sort(
                [pr.repo_name for pr in pr_list]
            )
            pr_list.sort(key=lambda pr: repo_order.index(pr.repo_name))
        except Exception:
            pass

        return pr_list

    def compose(self) -> ComposeResult:
        """Create child widgets.

        Yields:
            Widget components for the app.
        """
        yield Header()

        with Horizontal(id="main-container"):
            # Left panel: PR list and dependency info
            with Vertical(id="left-panel"):
                yield PRListWidget(self.pr_list, id="pr-list")
                yield DependencyInfoWidget(id="dep-info")

            # Right panel: Details and content
            with Vertical(id="right-panel"):
                yield DetailsHeaderWidget(id="details-header")
                yield Label("[dim]Press d=Diff, f=Files, c=Comments[/dim]", id="help")
                yield DiffViewerWidget(id="diff-viewer")
                yield FileTreeWidget(id="file-tree")
                yield CommentsWidget(id="comments")

        yield Footer()

    def on_mount(self) -> None:
        """Initialize when app mounts."""
        if self.pr_list:
            self._load_pr_data(0)
            # Show diff view by default
            self.query_one("#diff-viewer").add_class("visible")

    def watch_current_pr_index(self, new_index: int) -> None:
        """React to PR index changes.

        Args:
            new_index: The new PR index.
        """
        self._load_pr_data(new_index)

    def _load_pr_data(self, index: int) -> None:
        """Load data for PR at given index.

        Args:
            index: Index of the PR in the list.
        """
        if not self.pr_list or index < 0 or index >= len(self.pr_list):
            return

        pr_data = self.pr_list[index]

        # Update all widgets with new PR data
        dep_info = self.query_one("#dep-info", DependencyInfoWidget)
        dep_info.set_pr(pr_data)

        details_header = self.query_one("#details-header", DetailsHeaderWidget)
        details_header.set_pr(pr_data)

        # Fetch async data
        self._fetch_pr_details(pr_data)

    def _fetch_pr_details(self, pr_data: PRDisplayData) -> None:
        """Fetch PR details asynchronously.

        Args:
            pr_data: The PR to fetch details for.
        """
        repo_path = self.ctx.github_ops.repos_dir / pr_data.repo_name

        if not repo_path.is_dir():
            return

        # Set loading states before fetching
        diff_viewer = self.query_one("#diff-viewer", DiffViewerWidget)
        diff_viewer.show_loading()

        file_tree = self.query_one("#file-tree", FileTreeWidget)
        file_tree.show_loading()

        comments = self.query_one("#comments", CommentsWidget)
        comments.show_loading()

        # Schedule async fetches using run_worker for proper async handling
        self.run_worker(diff_viewer.fetch_diff(repo_path, pr_data.pr_number))
        self.run_worker(file_tree.fetch_files(repo_path, pr_data.pr_number))
        self.run_worker(comments.fetch_comments(repo_path, pr_data.pr_number))

    @on(PRListWidget.PRSelected)
    def handle_pr_selected(self, event: PRListWidget.PRSelected) -> None:
        """Handle PR selection from list.

        Args:
            event: The PR selection event.
        """
        try:
            index = next(
                i
                for i, pr in enumerate(self.pr_list)
                if pr.repo_name == event.pr_data.repo_name
            )
            self.current_pr_index = index
        except StopIteration:
            pass

    async def action_quit(self) -> None:
        """Quit the app."""
        self.exit()

    def action_open_browser(self) -> None:
        """Open current PR in browser."""
        if not self.pr_list:
            return

        pr_data = self.pr_list[self.current_pr_index]
        repo_path = self.ctx.github_ops.repos_dir / pr_data.repo_name

        if repo_path.is_dir():
            try:
                subprocess.run(
                    ["gh", "pr", "view", str(pr_data.pr_number), "--web"],
                    cwd=repo_path,
                    capture_output=True,
                    check=False,
                )
                self.notify(f"Opened {pr_data.repo_name} #{pr_data.pr_number}")
            except Exception as e:
                self.notify(f"Failed to open: {e}", severity="error")

    def action_refresh(self) -> None:
        """Refresh current PR data."""
        if self.pr_list:
            self._load_pr_data(self.current_pr_index)
            self.notify("Refreshed")

    def action_next_pr(self) -> None:
        """Navigate to next PR."""
        if self.pr_list:
            self.current_pr_index = (self.current_pr_index + 1) % len(self.pr_list)
            # Update list selection
            pr_list = self.query_one("#pr-list", PRListWidget)
            pr_list.index = self.current_pr_index

    def action_prev_pr(self) -> None:
        """Navigate to previous PR."""
        if self.pr_list:
            self.current_pr_index = (self.current_pr_index - 1) % len(self.pr_list)
            # Update list selection
            pr_list = self.query_one("#pr-list", PRListWidget)
            pr_list.index = self.current_pr_index

    def action_show_diff(self) -> None:
        """Show diff view."""
        self.query_one("#diff-viewer").add_class("visible")
        self.query_one("#file-tree").remove_class("visible")
        self.query_one("#comments").remove_class("visible")

    def action_show_files(self) -> None:
        """Show files view."""
        self.query_one("#diff-viewer").remove_class("visible")
        self.query_one("#file-tree").add_class("visible")
        self.query_one("#comments").remove_class("visible")

    def action_show_comments(self) -> None:
        """Show comments view."""
        self.query_one("#diff-viewer").remove_class("visible")
        self.query_one("#file-tree").remove_class("visible")
        self.query_one("#comments").add_class("visible")


def run_review_tui(
    ctx: WorkspaceContext, pr_statuses: dict[str, PRReviewStatus]
) -> None:
    """Run the PR review TUI.

    Args:
        ctx: The workspace context.
        pr_statuses: Dictionary mapping repo names to PR review statuses.

    Raises:
        ImportError: If Textual is not installed.
    """
    app = PRReviewApp(ctx, pr_statuses)
    app.run()
