"""One-click BepInEx 6 IL2CPP and LimbudBridge.dll installer helpers."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

from limbud_assist.paths import repo_root

GAME_EXE_NAME = "LimbusCompany.exe"
BRIDGE_DLL_NAME = "LimbudBridge.dll"
CONFLICTING_PLUGINS = ("LimbusTimeProbe",)

BEPINEX_IL2CPP_VERSION = "6.0.0-be.793"
BEPINEX_IL2CPP_URL = (
    "https://builds.bepinex.dev/projects/bepinex_be/793/"
    "BepInEx-Unity.IL2CPP-win-x64-6.0.0-be.793%2Bdbc82f0.zip"
)
BEPINEX_ZIP_NAMES = (
    "BepInEx-Unity.IL2CPP-win-x64.zip",
    "BepInEx-Unity.IL2CPP-win-x64-6.0.0-be.793+dbc82f0.zip",
)

_BRIDGE_REL_RELEASE = Path("bridge_plugin") / "bin" / "Release" / "net6.0" / BRIDGE_DLL_NAME
_BRIDGE_REL_DEBUG = Path("bridge_plugin") / "bin" / "Debug" / "net6.0" / BRIDGE_DLL_NAME
_VDF_PATH_RE = re.compile(r'"path"\s+"([^"]+)"', re.IGNORECASE)


@dataclass(frozen=True)
class BepInExStatus:
    """Inspection result for a game directory's BepInEx 6 and bridge plugin state."""

    game_dir_exists: bool
    game_exe_found: bool
    bepinex_installed: bool
    plugins_dir: Path
    bridge_installed: bool
    bridge_path: Path | None
    conflicting_timeprobe_found: bool
    conflicting_paths: tuple[Path, ...]


@dataclass(frozen=True)
class InstallResult:
    """Result of installing, bootstrapping, or uninstalling LimbudBridge.dll."""

    ok: bool
    message: str
    dest_path: Path | None = None
    disabled_conflicts: tuple[Path, ...] = ()


def find_bundled_bridge_dll(search_roots: list[Path] | None = None) -> Path | None:
    """Locate ``LimbudBridge.dll`` in bundled/release or local build outputs."""
    candidates: list[Path] = []

    if search_roots is not None:
        for root in search_roots:
            base = Path(root)
            candidates.append(base / BRIDGE_DLL_NAME)
            candidates.append(base / "LimbudBridge" / BRIDGE_DLL_NAME)
            candidates.append(base / _BRIDGE_REL_RELEASE)
            candidates.append(base / _BRIDGE_REL_DEBUG)
    else:
        if getattr(sys, "frozen", False):
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                candidates.append(Path(meipass) / BRIDGE_DLL_NAME)
            candidates.append(Path(sys.executable).resolve().parent / BRIDGE_DLL_NAME)

        roots = [repo_root(), Path.cwd()]
        seen_roots: set[Path] = set()
        for root in roots:
            resolved = root.resolve()
            if resolved in seen_roots:
                continue
            seen_roots.add(resolved)
            candidates.append(resolved / _BRIDGE_REL_RELEASE)
            candidates.append(resolved / _BRIDGE_REL_DEBUG)
            candidates.append(resolved / BRIDGE_DLL_NAME)

    seen_paths: set[Path] = set()
    for candidate in candidates:
        if candidate in seen_paths:
            continue
        seen_paths.add(candidate)
        if candidate.is_file():
            return candidate
    return None


def _detect_running_game_dir() -> Path | None:
    """Return the parent directory of a running ``LimbusCompany.exe`` process."""
    if os.name != "nt":
        return None

    TH32CS_SNAPPROCESS = 0x00000002
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    MAX_PATH = 260

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * MAX_PATH),
        ]

    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        kernel32.Process32FirstW.restype = wintypes.BOOL
        kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        kernel32.Process32NextW.restype = wintypes.BOOL
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if not snapshot or snapshot == INVALID_HANDLE_VALUE:
            return None

        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            has_entry = bool(kernel32.Process32FirstW(snapshot, ctypes.byref(entry)))
            target = GAME_EXE_NAME.lower()
            while has_entry:
                if entry.szExeFile.lower() == target:
                    proc = kernel32.OpenProcess(
                        PROCESS_QUERY_LIMITED_INFORMATION,
                        False,
                        entry.th32ProcessID,
                    )
                    if proc:
                        try:
                            buf_len = wintypes.DWORD(32768)
                            buf = ctypes.create_unicode_buffer(buf_len.value)
                            if kernel32.QueryFullProcessImageNameW(
                                proc, 0, buf, ctypes.byref(buf_len)
                            ):
                                exe_path = Path(buf.value)
                                if exe_path.parent.is_dir():
                                    return exe_path.parent
                        finally:
                            kernel32.CloseHandle(proc)
                has_entry = bool(kernel32.Process32NextW(snapshot, ctypes.byref(entry)))
        finally:
            kernel32.CloseHandle(snapshot)
    except Exception:
        return None
    return None


def _steam_library_game_dirs() -> list[Path]:
    """Read Steam registry + libraryfolders.vdf on Windows for Limbus Company."""
    if os.name != "nt":
        return []

    import winreg

    steam_roots: list[Path] = []
    registry_keys = (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    )
    for hive, subkey, value_name in registry_keys:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                raw, _ = winreg.QueryValueEx(key, value_name)
                if isinstance(raw, str) and raw.strip():
                    steam_roots.append(Path(raw.strip()))
        except OSError:
            continue

    libraries: list[Path] = list(steam_roots)
    for root in steam_roots:
        vdf_path = root / "steamapps" / "libraryfolders.vdf"
        if not vdf_path.is_file():
            continue
        try:
            text = vdf_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in _VDF_PATH_RE.finditer(text):
            raw_lib = match.group(1).replace("\\\\", "\\")
            if raw_lib.strip():
                libraries.append(Path(raw_lib))

    return [lib / "steamapps" / "common" / "Limbus Company" for lib in libraries]


def _common_game_dir_candidates() -> list[Path]:
    """Return common Steam install directories for Limbus Company."""
    program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")

    candidates = _steam_library_game_dirs()
    candidates.extend(
        [
            Path(program_files_x86) / "Steam" / "steamapps" / "common" / "Limbus Company",
            Path(program_files) / "Steam" / "steamapps" / "common" / "Limbus Company",
            Path(r"C:\SteamLibrary\steamapps\common\Limbus Company"),
            Path(r"D:\SteamLibrary\steamapps\common\Limbus Company"),
            Path(r"E:\SteamLibrary\steamapps\common\Limbus Company"),
        ]
    )
    return candidates


def detect_game_dir(extra_candidates: list[Path] | None = None) -> Path | None:
    """Detect the Limbus Company install directory."""
    if extra_candidates:
        for candidate in extra_candidates:
            try:
                cand_path = Path(candidate)
                if (cand_path / GAME_EXE_NAME).is_file():
                    return cand_path
            except OSError:
                continue

    running = _detect_running_game_dir()
    if running is not None:
        return running

    for candidate in _common_game_dir_candidates():
        try:
            if (candidate / GAME_EXE_NAME).is_file():
                return candidate
        except OSError:
            continue
    return None


def _find_conflicting_plugins(plugins_dir: Path) -> tuple[Path, ...]:
    if not plugins_dir.is_dir():
        return ()
    conflict_stems = {name.lower() for name in CONFLICTING_PLUGINS}
    found = [
        dll
        for dll in plugins_dir.rglob("*.dll")
        if dll.is_file() and dll.stem.lower() in conflict_stems
    ]
    return tuple(sorted(found))


def inspect_bepinex_status(game_dir: Path) -> BepInExStatus:
    """Inspect BepInEx 6, LimbudBridge.dll, and conflicting LimbusTimeProbe.dll state."""
    game_path = Path(game_dir)
    game_dir_exists = game_path.is_dir()
    game_exe_found = (game_path / GAME_EXE_NAME).is_file() if game_dir_exists else False

    bepinex_dir = game_path / "BepInEx"
    has_doorstop = (
        (game_path / "winhttp.dll").is_file()
        or (game_path / "doorstop_config.ini").is_file()
    )
    has_core = (bepinex_dir / "core" / "BepInEx.Core.dll").is_file()
    bepinex_installed = game_dir_exists and bepinex_dir.is_dir() and has_doorstop and has_core

    plugins_dir = bepinex_dir / "plugins"
    nested_bridge = plugins_dir / "LimbudBridge" / BRIDGE_DLL_NAME
    flat_bridge = plugins_dir / BRIDGE_DLL_NAME
    if nested_bridge.is_file():
        bridge_installed = True
        bridge_path: Path | None = nested_bridge
    elif flat_bridge.is_file():
        bridge_installed = True
        bridge_path = flat_bridge
    else:
        bridge_installed = False
        bridge_path = None

    conflicting_paths = _find_conflicting_plugins(plugins_dir)
    return BepInExStatus(
        game_dir_exists=game_dir_exists,
        game_exe_found=game_exe_found,
        bepinex_installed=bepinex_installed,
        plugins_dir=plugins_dir,
        bridge_installed=bridge_installed,
        bridge_path=bridge_path,
        conflicting_timeprobe_found=bool(conflicting_paths),
        conflicting_paths=conflicting_paths,
    )


def find_bundled_bepinex_zip(search_roots: list[Path] | None = None) -> Path | None:
    """Locate a bundled BepInEx 6 Unity.IL2CPP x64 zip archive if present locally."""
    roots: list[Path] = []
    if search_roots is not None:
        roots.extend(Path(r) for r in search_roots)
    else:
        if getattr(sys, "frozen", False):
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                roots.append(Path(meipass))
            roots.append(Path(sys.executable).resolve().parent)
        roots.append(repo_root())
        roots.append(Path.cwd())

    seen: set[Path] = set()
    for root in roots:
        resolved = root.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        for name in BEPINEX_ZIP_NAMES:
            candidate = resolved / name
            if candidate.is_file():
                return candidate
    return None


def _safe_extract_zip(archive_path: Path, dest_dir: Path) -> None:
    """Extract zip members into ``dest_dir``, rejecting path-traversal entries."""
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(archive_path, "r") as zf:
        for member in zf.infolist():
            target = (dest_resolved / member.filename).resolve()
            if dest_resolved != target and dest_resolved not in target.parents:
                raise ValueError(f"Unsafe zip entry outside target directory: {member.filename}")
        zf.extractall(dest_resolved)


def install_bepinex(
    game_dir: Path,
    archive_path: Path | None = None,
    download_url: str = BEPINEX_IL2CPP_URL,
    timeout_sec: float = 60.0,
) -> InstallResult:
    """Install BepInEx 6 (Unity.IL2CPP x64) into ``game_dir`` from a local zip or URL."""
    game_path = Path(game_dir)
    if not game_path.is_dir():
        return InstallResult(
            ok=False,
            message=f"Selected game directory does not exist: {game_path}",
            dest_path=None,
        )

    local_zip = Path(archive_path) if archive_path is not None else find_bundled_bepinex_zip()
    tmp_zip: Path | None = None
    try:
        if local_zip is not None:
            if not local_zip.is_file():
                return InstallResult(
                    ok=False,
                    message=f"BepInEx zip archive does not exist: {local_zip}",
                    dest_path=None,
                )
            zip_to_extract = local_zip
        else:
            req = urllib.request.Request(
                download_url,
                headers={"User-Agent": "LimbudAssist-BridgeInstaller"},
            )
            fd, tmp_name = tempfile.mkstemp(prefix="bepinex6_", suffix=".zip")
            os.close(fd)
            tmp_zip = Path(tmp_name)
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp, tmp_zip.open("wb") as out:
                shutil.copyfileobj(resp, out)
            zip_to_extract = tmp_zip

        _safe_extract_zip(zip_to_extract, game_path)
    except (urllib.error.URLError, OSError, zipfile.BadZipFile, ValueError) as exc:
        return InstallResult(
            ok=False,
            message=f"Failed to install BepInEx 6 ({BEPINEX_IL2CPP_VERSION}) into {game_path}: {exc}",
            dest_path=None,
        )
    finally:
        if tmp_zip is not None:
            try:
                tmp_zip.unlink(missing_ok=True)
            except OSError:
                pass

    return InstallResult(
        ok=True,
        message=f"Installed BepInEx 6 ({BEPINEX_IL2CPP_VERSION}) into {game_path}.",
        dest_path=game_path / "BepInEx",
    )


def _disable_conflicting_plugins(paths: tuple[Path, ...]) -> tuple[Path, ...]:
    disabled: list[Path] = []
    for conflict in paths:
        disabled_path = conflict.with_name(f"{conflict.name}.disabled")
        conflict.replace(disabled_path)
        disabled.append(disabled_path)
    return tuple(disabled)


def install_bridge_plugin(
    game_dir: Path,
    bridge_dll: Path | None = None,
    bepinex_zip: Path | None = None,
    *,
    auto_install_bepinex: bool = True,
) -> InstallResult:
    """Install ``LimbudBridge.dll``, bootstrap BepInEx if needed, and disable LimbusTimeProbe."""
    game_path = Path(game_dir)
    status = inspect_bepinex_status(game_path)

    if not status.game_dir_exists:
        return InstallResult(
            ok=False,
            message=f"Selected game directory does not exist: {game_path}",
            dest_path=None,
        )

    resolved_dll = Path(bridge_dll) if bridge_dll is not None else find_bundled_bridge_dll()
    if resolved_dll is None or not resolved_dll.is_file():
        return InstallResult(
            ok=False,
            message=(
                f"Could not locate {BRIDGE_DLL_NAME}. "
                "Build bridge_plugin/LimbudBridge.csproj (Release) or run from a packaged release."
            ),
            dest_path=None,
        )

    bepinex_installed_now = False
    if not status.bepinex_installed:
        if auto_install_bepinex or bepinex_zip is not None:
            bep_res = install_bepinex(game_path, archive_path=bepinex_zip)
            if not bep_res.ok:
                return bep_res
            bepinex_installed_now = True
            status = inspect_bepinex_status(game_path)
        else:
            return InstallResult(
                ok=False,
                message=(
                    f"BepInEx 6 (Unity.IL2CPP x64) was not detected in {game_path}. "
                    "Please install BepInEx 6 (Unity.IL2CPP x64) first, then try again."
                ),
                dest_path=None,
            )

    try:
        disabled_conflicts = _disable_conflicting_plugins(status.conflicting_paths)
        dest_dir = status.plugins_dir / "LimbudBridge"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = dest_dir / BRIDGE_DLL_NAME
        shutil.copy2(resolved_dll, dest_path)
    except OSError as exc:
        return InstallResult(
            ok=False,
            message=f"Failed to install {BRIDGE_DLL_NAME} into {status.plugins_dir}: {exc}",
            dest_path=None,
        )

    prefix = (
        f"Installed BepInEx 6 ({BEPINEX_IL2CPP_VERSION}) and "
        if bepinex_installed_now
        else "Installed "
    )
    conflict_note = (
        f" Disabled conflicting plugin(s): {', '.join(p.name for p in disabled_conflicts)}."
        if disabled_conflicts
        else ""
    )
    return InstallResult(
        ok=True,
        message=(
            f"{prefix}{BRIDGE_DLL_NAME} to {dest_path}.{conflict_note}\n"
            "Please restart Limbus Company for the bridge plugin to take effect."
        ),
        dest_path=dest_path,
        disabled_conflicts=disabled_conflicts,
    )


def uninstall_bridge_plugin(
    game_dir: Path,
    *,
    remove_bepinex: bool = False,
) -> InstallResult:
    """Remove ``LimbudBridge.dll`` cleanly without deleting unrelated plugins."""
    game_path = Path(game_dir)
    if not game_path.is_dir():
        return InstallResult(
            ok=False,
            message=f"Selected game directory does not exist: {game_path}",
            dest_path=None,
        )

    removed: list[str] = []
    plugins_dir = game_path / "BepInEx" / "plugins"
    try:
        nested_dir = plugins_dir / "LimbudBridge"
        nested_dll = nested_dir / BRIDGE_DLL_NAME
        if nested_dll.is_file():
            nested_dll.unlink()
            removed.append(BRIDGE_DLL_NAME)
        if nested_dir.is_dir() and not any(nested_dir.iterdir()):
            nested_dir.rmdir()

        flat_dll = plugins_dir / BRIDGE_DLL_NAME
        if flat_dll.is_file():
            flat_dll.unlink()
            if BRIDGE_DLL_NAME not in removed:
                removed.append(BRIDGE_DLL_NAME)

        if remove_bepinex:
            for fname in ("winhttp.dll", "doorstop_config.ini", ".doorstop_version"):
                fpath = game_path / fname
                if fpath.is_file():
                    fpath.unlink()
                    removed.append(fname)
            bep_dir = game_path / "BepInEx"
            if bep_dir.is_dir():
                shutil.rmtree(bep_dir)
                removed.append("BepInEx/")
    except OSError as exc:
        return InstallResult(
            ok=False,
            message=f"Failed to uninstall bridge files from {game_path}: {exc}",
            dest_path=None,
        )

    if not removed:
        return InstallResult(
            ok=True,
            message=f"No {BRIDGE_DLL_NAME} files were found in {game_path}.",
            dest_path=None,
        )

    return InstallResult(
        ok=True,
        message=f"Removed {', '.join(removed)} from {game_path}.",
        dest_path=game_path,
    )
