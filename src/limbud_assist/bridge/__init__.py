"""Direct Bridge HTTP client, dry-run wrapper, and BepInEx plugin installer."""

from __future__ import annotations

from limbud_assist.bridge.client import (
    BridgeBusyError,
    BridgeError,
    DirectBridgeClient,
    DryRunBridgeClient,
    SpeedHackTrippedError,
)
from limbud_assist.bridge.installer import (
    BRIDGE_DLL_NAME,
    CONFLICTING_PLUGINS,
    GAME_EXE_NAME,
    BepInExStatus,
    InstallResult,
    detect_game_dir,
    find_bundled_bridge_dll,
    inspect_bepinex_status,
    install_bepinex,
    install_bridge_plugin,
    uninstall_bridge_plugin,
)

__all__ = [
    "BRIDGE_DLL_NAME",
    "BepInExStatus",
    "BridgeBusyError",
    "BridgeError",
    "CONFLICTING_PLUGINS",
    "DirectBridgeClient",
    "DryRunBridgeClient",
    "GAME_EXE_NAME",
    "InstallResult",
    "SpeedHackTrippedError",
    "detect_game_dir",
    "find_bundled_bridge_dll",
    "inspect_bepinex_status",
    "install_bepinex",
    "install_bridge_plugin",
    "uninstall_bridge_plugin",
]
