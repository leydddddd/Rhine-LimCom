"""Path resolution helpers for RhineLimCom (source and PyInstaller-frozen layouts)."""

from __future__ import annotations

from pathlib import Path
import sys

_COMMON_GAME_DIRS = (
    Path(r"D:\SteamLibrary\steamapps\common\Limbus Company"),
    Path(r"C:\Program Files (x86)\Steam\steamapps\common\Limbus Company"),
    Path(r"C:\SteamLibrary\steamapps\common\Limbus Company"),
    Path(r"E:\SteamLibrary\steamapps\common\Limbus Company"),
)

_LOCALIZE_EN_SUBPATH = Path("LimbusCompany_Data") / "Assets" / "Resources_moved" / "Localize" / "en"


def is_frozen() -> bool:
    """Return True when running inside a frozen executable bundle (e.g. PyInstaller)."""
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path | None:
    """Return PyInstaller's `_MEIPASS` extraction directory when frozen, else `None`."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    return None


def repo_root() -> Path:
    """Return the portable app directory when frozen, else the repository root directory."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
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
    """Return the static data overrides directory (checking bundled `_MEIPASS/data` when frozen)."""
    local_data = repo_root() / "data"
    if is_frozen():
        if local_data.is_dir():
            return local_data
        bundled = bundle_root()
        if bundled is not None and (bundled / "data").is_dir():
            return bundled / "data"
    return local_data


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
