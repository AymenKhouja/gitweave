"""Unit tests for package metadata and structure."""

from __future__ import annotations

from pathlib import Path

import click
import gitweave
import rich
import yaml
from gitweave._version import __version__
from gitweave.cli import GitWeaveContext, cli, main

import git


class TestPackageMetadata:
    """Tests for package metadata correctness."""

    def test_version_is_string(self) -> None:
        """Test that version is a string."""
        assert isinstance(__version__, str)

    def test_version_format(self) -> None:
        """Test that version follows semantic versioning format."""
        parts = __version__.split(".")
        assert len(parts) >= 2, "Version should have at least major.minor"

        # First two parts should be numeric
        assert parts[0].isdigit(), "Major version should be numeric"
        assert parts[1].isdigit(), "Minor version should be numeric"

    def test_package_exports_version(self) -> None:
        """Test that package exports __version__."""
        assert hasattr(gitweave, "__version__")
        assert gitweave.__version__ == __version__

    def test_package_is_typed(self) -> None:
        """Test that package has py.typed marker (PEP 561)."""
        package_dir = Path(gitweave.__file__).parent
        py_typed = package_dir / "py.typed"
        assert py_typed.exists(), "Package should have py.typed marker"


class TestImports:
    """Tests for package import functionality."""

    def test_import_gitweave(self) -> None:
        """Test that gitweave can be imported."""
        assert gitweave is not None

    def test_import_cli_module(self) -> None:
        """Test that cli module can be imported."""
        assert cli is not None

    def test_import_main_function(self) -> None:
        """Test that main function can be imported."""
        assert callable(main)

    def test_import_cli_command(self) -> None:
        """Test that cli command group can be imported."""
        assert cli is not None

    def test_import_context_class(self) -> None:
        """Test that GitWeaveContext class can be imported."""
        assert GitWeaveContext is not None


class TestDependencies:
    """Tests for required dependencies availability."""

    def test_click_available(self) -> None:
        """Test that click is available."""
        assert click is not None

    def test_yaml_available(self) -> None:
        """Test that yaml is available."""
        assert yaml is not None

    def test_git_available(self) -> None:
        """Test that git module is available."""
        assert git is not None

    def test_rich_available(self) -> None:
        """Test that rich is available."""
        assert rich is not None
