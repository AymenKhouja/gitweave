"""Tests for the optional `quire:` block in registry.yaml."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
import yaml
from gitweave.core.config import ConfigManager, QuireSettings, WorkspaceConfig
from gitweave.core.exceptions import ConfigError

if TYPE_CHECKING:
    from pathlib import Path

REPOS = {"api": {"url": "git@github.com:example/api.git"}}


def _load(tmp_path: Path, data: dict[str, Any]) -> WorkspaceConfig:
    (tmp_path / ".workspace").mkdir(exist_ok=True)
    (tmp_path / "repos").mkdir(exist_ok=True)
    (tmp_path / ".workspace" / "registry.yaml").write_text(yaml.dump(data))
    return ConfigManager(workspace_root=tmp_path).load_registry()


def test_quire_block_missing_gives_defaults(tmp_path: Path) -> None:
    cfg = _load(tmp_path, {"repos": REPOS})
    assert cfg.quire == QuireSettings()
    assert cfg.quire.provider == "ollama"
    assert cfg.quire.host == "http://localhost:11434"
    assert cfg.quire.num_ctx == 8192
    assert cfg.quire.reviewers == 2
    assert cfg.quire.model is None
    assert dict(cfg.quire.people) == {}


def test_quire_block_overrides(tmp_path: Path) -> None:
    cfg = _load(
        tmp_path,
        {
            "repos": REPOS,
            "quire": {
                "provider": "anthropic",
                "model": "qwen3:14b",
                "host": "http://gpu-box:11434",
                "num_ctx": 16384,
                "reviewers": 3,
                "people": {"Ada Lovelace": "ada-l", "ada@old-laptop.local": "ada-l"},
            },
        },
    )
    assert cfg.quire.provider == "anthropic"
    assert cfg.quire.model == "qwen3:14b"
    assert cfg.quire.host == "http://gpu-box:11434"
    assert cfg.quire.num_ctx == 16384
    assert cfg.quire.reviewers == 3
    assert cfg.quire.people["Ada Lovelace"] == "ada-l"
    assert cfg.quire.people["ada@old-laptop.local"] == "ada-l"


@pytest.mark.parametrize(
    ("bad", "field"),
    [
        ({"num_ctx": "big"}, "quire.num_ctx"),
        ({"num_ctx": 0}, "quire.num_ctx"),
        ({"reviewers": -1}, "quire.reviewers"),
        ({"people": ["x"]}, "quire.people"),
        ({"people": {"Ada": 3}}, "quire.people"),
        ({"provider": "nope"}, "quire.provider"),
        ({"model": 5}, "quire.model"),
        ({"host": 5}, "quire.host"),
    ],
)
def test_quire_block_invalid_raises_config_error(
    tmp_path: Path, bad: dict[str, Any], field: str
) -> None:
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, {"repos": REPOS, "quire": bad})
    assert info.value.field == field


def test_quire_block_must_be_mapping(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, {"repos": REPOS, "quire": ["ollama"]})
    assert info.value.field == "quire"
