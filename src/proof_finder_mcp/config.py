"""Agent-agnostic configuration and data paths for proof-finder-mcp.

Reads optional TOML configuration from:
  1. $PROOF_FINDER_CONFIG (if set)
  2. ~/.config/proof-finder/config.toml (or $XDG_CONFIG_HOME/proof-finder/config.toml)

Environment variables (PROOF_FINDER_*) always override config file values.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]


def get_config_path() -> Path:
    override = os.environ.get("PROOF_FINDER_CONFIG", "").strip()
    if override:
        return Path(override).expanduser()
    xdg_config = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg_config).expanduser() if xdg_config else (Path.home() / ".config")
    return base / "proof-finder" / "config.toml"


def get_data_dir() -> Path:
    override = os.environ.get("PROOF_FINDER_DATA_DIR", "").strip()
    if override:
        path = Path(override).expanduser()
    else:
        xdg_data = os.environ.get("XDG_DATA_HOME", "").strip()
        base = Path(xdg_data).expanduser() if xdg_data else (Path.home() / ".local" / "share")
        path = base / "proof-finder"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_default_db_path() -> Path:
    override = os.environ.get("PROOF_FINDER_DB_PATH", "").strip()
    if override:
        path = Path(override).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    return get_data_dir() / "data.db"


def load_settings() -> dict[str, Any]:
    """Load settings dict from config.toml if present, else empty dict."""
    cfg_path = get_config_path()
    if not cfg_path.is_file() or tomllib is None:
        return {}
    try:
        with cfg_path.open("rb") as f:
            data = tomllib.load(f)
        if isinstance(data, dict):
            # Support either flat keys or [proof_finder] / [settings] table
            if isinstance(data.get("proof_finder"), dict):
                merged = dict(data)
                merged.update(data["proof_finder"])
                return merged
            return data
    except Exception:
        return {}
    return {}
