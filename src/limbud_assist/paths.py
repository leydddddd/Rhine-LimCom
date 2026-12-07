"""Path resolution helpers for LimbudAssist."""

from __future__ import annotations

from pathlib import Path

_COMMON_GAME_DIRS = (
    Path(r"D:\SteamLibrary\steamapps\common\Limbus Company"),
    Path(r"C:\Program Files (x86)\Steam\steamapps\common\Limbus Company"),
    Path(r"C:\SteamLibrary\steamapps\common\Limbus Company"),
    Path(r"E:\SteamLibrary\steamapps\common\Limbus Company"),
)

_LOCALIZE_EN_SUBPATH = Path("LimbusCompany_Data") / "Assets" / "Resources_moved" / "Localize" / "en"


def repo_root() -> Path:
    """Return the repository root directory."""
    return Path(__file__).resolve().parents[2]


def default_config_path() -> Path:
    """Return the default path to config.yaml."""
    return repo_root() / "config.yaml"


def default_cache_dir() -> Path:
    """Return the default runtime cache directory."""
    return repo_root() / "cache"


def default_log_dir() -> Path:
    """Return the default runtime log directory."""
    return repo_root() / "logs"


def default_data_dir() -> Path:
    """Return the static data overrides directory."""
    return repo_root() / "data"


def default_localize_en_dir(game_dir: Path | None = None) -> Path | None:
    """Locate Limbus Company's Localize/en directory if present."""
    candidates = (game_dir,) if game_dir is not None else _COMMON_GAME_DIRS
    for root in candidates:
        if root is None:
            continue
        candidate = Path(root) / _LOCALIZE_EN_SUBPATH
        if candidate.is_dir():
            return candidate
    return None
