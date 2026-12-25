"""Zero-BepInEx on-demand native bridge attach/detach via RhinesseLoader."""

from __future__ import annotations

from dataclasses import dataclass
import importlib.util
import json
import math
import os
from pathlib import Path
import sys
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from limbud_assist.config import BattleLogConfig

INJECTOR_DLL_NAME = "RhinesseInjector.dll"
CORE_DLL_NAME = "RhinesseCore.dll"
NATIVE_PLUGIN_DLL_NAME = "LimbudNative.dll"
DEFAULT_BRIDGE_URL = "http://127.0.0.1:8767"
DEFAULT_PROCESS_NAME = "LimbusCompany.exe"
VALID_DELIVERY_MODES = ("manual_map", "standard")
BATTLE_LOG_CONFIG_ROUTE = "/battle/log/config"
BATTLE_LOG_DIAGNOSTICS_ROUTE = "/battle/log/diagnostics"
BATTLE_SKIP_CONFIG_ROUTE = "/battle/skip/config"
BATTLE_SKIP_STATUS_ROUTE = "/battle/skip/status"
BATTLE_SKIP_HARD_MAX_TIMESCALE = 2.0
INSTANT_KILL_CONFIG_ROUTE = "/battle/instant_kill/config"
INSTANT_KILL_STATUS_ROUTE = "/battle/instant_kill/status"
INSTANT_KILL_HARD_MAX_DAMAGE = 10000
INSTANT_KILL_DEFAULT_WARN_DAMAGE = 2500
INSTANT_KILL_DEFAULT_LEVEL_RATIO = 150.0
CLASH_DOMINANCE_CONFIG_ROUTE = "/battle/clash_dominance/config"
CLASH_DOMINANCE_STATUS_ROUTE = "/battle/clash_dominance/status"
CLASH_DOMINANCE_HARD_MAX_POWER = 99
CLASH_DOMINANCE_DEFAULT_MARGIN = 5
CLASH_DOMINANCE_MAX_MARGIN = 20
_UNSUPPORTED_HTTP_CODES = (404, 405, 501)


def _require_strict_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a bool, got {value!r}")
    return value


def _require_strict_int(
    value: Any,
    name: str,
    *,
    min_value: int,
    max_value: int,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an int, got {value!r}")
    if value < min_value or value > max_value:
        raise ValueError(
            f"{name} must be in [{min_value}, {max_value}], got {value!r}"
        )
    return value


def _require_finite_timescale(
    value: Any,
    name: str,
    *,
    min_value: float,
    max_value: float,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < min_value or parsed > max_value:
        raise ValueError(
            f"{name} must be in [{min_value}, {max_value}], got {value!r}"
        )
    return parsed


@dataclass
class InstantKillConfig:
    """Configuration for bounded native instant-kill damage amplification."""

    enabled: bool = False
    enemies_only: bool = True
    respect_immortal: bool = True
    require_in_battle: bool = True
    fail_closed_on_drift: bool = True
    fail_closed_on_detector: bool = True
    warn_single_hit_damage: int = INSTANT_KILL_DEFAULT_WARN_DAMAGE
    max_single_hit_damage: int = INSTANT_KILL_HARD_MAX_DAMAGE
    max_single_hit_to_level_ratio: float = INSTANT_KILL_DEFAULT_LEVEL_RATIO

    def __post_init__(self) -> None:
        self.enabled = _require_strict_bool(self.enabled, "enabled")
        self.enemies_only = _require_strict_bool(self.enemies_only, "enemies_only")
        self.respect_immortal = _require_strict_bool(
            self.respect_immortal, "respect_immortal"
        )
        self.require_in_battle = _require_strict_bool(
            self.require_in_battle, "require_in_battle"
        )
        self.fail_closed_on_drift = _require_strict_bool(
            self.fail_closed_on_drift, "fail_closed_on_drift"
        )
        self.fail_closed_on_detector = _require_strict_bool(
            self.fail_closed_on_detector, "fail_closed_on_detector"
        )
        self.max_single_hit_damage = _require_strict_int(
            self.max_single_hit_damage,
            "max_single_hit_damage",
            min_value=1,
            max_value=INSTANT_KILL_HARD_MAX_DAMAGE,
        )
        self.warn_single_hit_damage = _require_strict_int(
            self.warn_single_hit_damage,
            "warn_single_hit_damage",
            min_value=1,
            max_value=self.max_single_hit_damage,
        )
        self.max_single_hit_to_level_ratio = _require_finite_timescale(
            self.max_single_hit_to_level_ratio,
            "max_single_hit_to_level_ratio",
            min_value=1.0,
            max_value=500.0,
        )


@dataclass(frozen=True)
class InstantKillConfigPushResult:
    """Outcome of pushing InstantKillConfig to the native bridge."""

    ok: bool
    status: str
    config: dict[str, Any] | None
    hook_installed: bool
    drift_detected: bool
    message: str


@dataclass(frozen=True)
class InstantKillStatusResult:
    """Outcome of fetching instant-kill status from the native bridge."""

    ok: bool
    status: str
    config: dict[str, Any] | None
    hook_installed: bool
    drift_detected: bool
    hits_observed: int
    hits_boosted: int
    hits_fail_closed: int
    last_decision: dict[str, Any] | None
    message: str


@dataclass
class ClashDominanceConfig:
    """Configuration for bounded native clash-dominance power adjustment."""

    enabled: bool = False
    players_only: bool = True
    require_in_battle: bool = True
    fail_closed_on_drift: bool = True
    fail_closed_on_detector: bool = True
    min_margin: int = CLASH_DOMINANCE_DEFAULT_MARGIN
    max_power_cap: int = CLASH_DOMINANCE_HARD_MAX_POWER

    def __post_init__(self) -> None:
        self.enabled = _require_strict_bool(self.enabled, "enabled")
        self.players_only = _require_strict_bool(self.players_only, "players_only")
        self.require_in_battle = _require_strict_bool(
            self.require_in_battle, "require_in_battle"
        )
        self.fail_closed_on_drift = _require_strict_bool(
            self.fail_closed_on_drift, "fail_closed_on_drift"
        )
        self.fail_closed_on_detector = _require_strict_bool(
            self.fail_closed_on_detector, "fail_closed_on_detector"
        )
        self.min_margin = _require_strict_int(
            self.min_margin,
            "min_margin",
            min_value=1,
            max_value=CLASH_DOMINANCE_MAX_MARGIN,
        )
        self.max_power_cap = _require_strict_int(
            self.max_power_cap,
            "max_power_cap",
            min_value=1,
            max_value=CLASH_DOMINANCE_HARD_MAX_POWER,
        )


@dataclass(frozen=True)
class ClashDominanceConfigPushResult:
    """Outcome of pushing ClashDominanceConfig to the native bridge."""

    ok: bool
    status: str
    config: dict[str, Any] | None
    hook_installed: bool
    drift_detected: bool
    message: str


@dataclass(frozen=True)
class ClashDominanceStatusResult:
    """Outcome of fetching clash-dominance status from the native bridge."""

    ok: bool
    status: str
    config: dict[str, Any] | None
    hook_installed: bool
    drift_detected: bool
    clashes_observed: int
    clashes_overridden: int
    clashes_fail_closed: int
    last_decision: dict[str, Any] | None
    drift_details: str = ""
    message: str = ""


@dataclass
class BattleSkipConfig:
    """Configuration for bounded native battle-skip time acceleration."""

    enabled: bool = False
    target_timescale: float = 2.0
    max_timescale: float = 2.0
    require_in_battle: bool = True
    fail_closed_on_drift: bool = True
    fail_closed_on_detector_flag: bool = True
    respect_pause_and_slowmo: bool = True

    def __post_init__(self) -> None:
        self.enabled = _require_strict_bool(self.enabled, "enabled")
        self.require_in_battle = _require_strict_bool(
            self.require_in_battle, "require_in_battle"
        )
        self.fail_closed_on_drift = _require_strict_bool(
            self.fail_closed_on_drift, "fail_closed_on_drift"
        )
        self.fail_closed_on_detector_flag = _require_strict_bool(
            self.fail_closed_on_detector_flag, "fail_closed_on_detector_flag"
        )
        self.respect_pause_and_slowmo = _require_strict_bool(
            self.respect_pause_and_slowmo, "respect_pause_and_slowmo"
        )
        self.max_timescale = _require_finite_timescale(
            self.max_timescale,
            "max_timescale",
            min_value=1.0,
            max_value=BATTLE_SKIP_HARD_MAX_TIMESCALE,
        )
        self.target_timescale = _require_finite_timescale(
            self.target_timescale,
            "target_timescale",
            min_value=1.0,
            max_value=self.max_timescale,
        )


@dataclass(frozen=True)
class BattleSkipConfigPushResult:
    """Outcome of pushing BattleSkipConfig to the native bridge."""

    ok: bool
    status: str
    config: dict[str, Any] | None
    decision: dict[str, Any] | None
    message: str


@dataclass(frozen=True)
class BattleSkipStatusResult:
    """Outcome of fetching battle-skip status from the native bridge."""

    ok: bool
    status: str
    config: dict[str, Any] | None
    decision: dict[str, Any] | None
    active_timescale: float | None
    deferred_mode: str
    message: str


@dataclass(frozen=True)
class BattleLogConfigPushResult:
    """Outcome of pushing BattleLogConfig to the native bridge."""

    ok: bool
    status: str
    config: dict[str, Any] | None
    monitor_only: bool
    mutation_active: bool
    message: str


@dataclass(frozen=True)
class BattleLogDiagnosticsResult:
    """Outcome of fetching battle-log diagnostics from the native bridge."""

    ok: bool
    status: str
    diagnostics: dict[str, Any] | None
    config: dict[str, Any] | None
    records: list[dict[str, Any]]
    message: str


@dataclass(frozen=True)
class NativeAttachResult:
    """Outcome of an on-demand RhinesseLoader attach or detach call."""

    ok: bool
    port: int
    pid: int
    already_attached: bool
    message: str


@dataclass(frozen=True)
class NativeLoaderStatus:
    """Availability snapshot for RhinesseLoader DLLs and Python client package."""

    injector_dll: Path | None
    core_dll: Path | None
    plugin_dll: Path | None
    python_root: Path | None
    python_package_available: bool

    @property
    def ready(self) -> bool:
        """Return True when all required DLLs and the Python package are available."""
        return (
            self.injector_dll is not None
            and self.core_dll is not None
            and self.plugin_dll is not None
            and self.python_package_available
        )

    @property
    def missing(self) -> list[str]:
        """Return names of any missing loader artifacts or Python package."""
        items: list[str] = []
        if self.injector_dll is None:
            items.append(INJECTOR_DLL_NAME)
        if self.core_dll is None:
            items.append(CORE_DLL_NAME)
        if self.plugin_dll is None:
            items.append(NATIVE_PLUGIN_DLL_NAME)
        if not self.python_package_available:
            items.append("rhinesse_loader")
        return items


def parse_bridge_port(bridge_url: str, default: int = 8767) -> int:
    """Extract the TCP port from a localhost bridge URL, returning ``default`` if absent/invalid."""
    raw = (bridge_url or "").strip()
    if not raw:
        return default
    candidate = raw if "://" in raw else f"http://{raw}"
    try:
        parsed = urllib.parse.urlparse(candidate)
        port = parsed.port
    except ValueError:
        return default
    if port is None or port <= 0:
        return default
    return int(port)


def _dedupe_paths(paths: list[Path]) -> list[Path]:
    seen: set[Path] = set()
    unique: list[Path] = []
    for path in paths:
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        if resolved in seen:
            continue
        seen.add(resolved)
        unique.append(resolved)
    return unique


def _artifact_search_dirs(loader_dir: str = "") -> list[Path]:
    candidates: list[Path] = []

    def _add_base(raw_dir: str) -> None:
        cleaned = raw_dir.strip()
        if not cleaned:
            return
        base = Path(cleaned)
        candidates.append(base)
        candidates.append(base / "build" / "bin")

    # 1. Explicit loader_dir
    if loader_dir:
        _add_base(loader_dir)

    # 2. Environment variable RHINESSE_LOADER_DIR
    env_dir = os.environ.get("RHINESSE_LOADER_DIR", "")
    if env_dir:
        _add_base(env_dir)

    # 3. Frozen bundle (sys._MEIPASS, Path(sys.executable).parent)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent)

    # 4. Sibling repo RhinesseLoader/build/bin relative to repo root, worktree, and cwd.
    #    Normal layout:  <parent>/RhineLimCom/src/limbud_assist/bridge/native_bridge.py (parents[4] = <parent>)
    #    Worktree layout: <parent>/RhineLimCom/.worktrees/<branch>/src/limbud_assist/bridge/native_bridge.py (parents[6] = <parent>)
    resolved_file = Path(__file__).resolve()
    parents = resolved_file.parents
    for idx in (4, 6):
        if len(parents) > idx:
            candidates.append(parents[idx] / "RhinesseLoader" / "build" / "bin")
    cwd = Path.cwd()
    candidates.append(cwd / ".." / "RhinesseLoader" / "build" / "bin")
    candidates.append(cwd / ".." / ".." / ".." / "RhinesseLoader" / "build" / "bin")

    return _dedupe_paths(candidates)


def find_rhinesse_artifacts(loader_dir: str = "") -> tuple[Path | None, Path | None]:
    """Locate ``(RhinesseInjector.dll, LimbudNative.dll)`` across configured/sibling paths."""
    injector_path: Path | None = None
    plugin_path: Path | None = None

    for search_dir in _artifact_search_dirs(loader_dir):
        if not search_dir.is_dir():
            continue
        if injector_path is None:
            cand_inj = search_dir / INJECTOR_DLL_NAME
            if cand_inj.is_file():
                injector_path = cand_inj
        if plugin_path is None:
            cand_plug = search_dir / NATIVE_PLUGIN_DLL_NAME
            if cand_plug.is_file():
                plugin_path = cand_plug
        if injector_path is not None and plugin_path is not None:
            break

    return injector_path, plugin_path


def find_rhinesse_python_root(loader_dir: str = "") -> Path | None:
    """Locate ``RhinesseLoader/python`` containing the ``rhinesse_loader`` package."""
    candidates: list[Path] = []

    def _add_python_base(raw_dir: str) -> None:
        cleaned = raw_dir.strip()
        if not cleaned:
            return
        base = Path(cleaned)
        candidates.append(base / "python")
        candidates.append(base)
        candidates.append(base.parent.parent / "python")

    if loader_dir:
        _add_python_base(loader_dir)

    env_dir = os.environ.get("RHINESSE_LOADER_DIR", "")
    if env_dir:
        _add_python_base(env_dir)

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent)

    resolved_file = Path(__file__).resolve()
    parents = resolved_file.parents
    for idx in (4, 6):
        if len(parents) > idx:
            candidates.append(parents[idx] / "RhinesseLoader" / "python")
    cwd = Path.cwd()
    candidates.append(cwd / ".." / "RhinesseLoader" / "python")
    candidates.append(cwd / ".." / ".." / ".." / "RhinesseLoader" / "python")

    for candidate in _dedupe_paths(candidates):
        if (candidate / "rhinesse_loader" / "__init__.py").is_file():
            return candidate
    return None


def inspect_native_loader_status(loader_dir: str = "") -> NativeLoaderStatus:
    """Inspect whether RhinesseLoader DLLs and Python package are available."""
    injector_dll, plugin_dll = find_rhinesse_artifacts(loader_dir)
    core_dll: Path | None = None
    if injector_dll is not None:
        cand_core = injector_dll.parent / CORE_DLL_NAME
        if cand_core.is_file():
            core_dll = cand_core
    else:
        for search_dir in _artifact_search_dirs(loader_dir):
            cand_core = search_dir / CORE_DLL_NAME
            if cand_core.is_file():
                core_dll = cand_core
                break

    python_root = find_rhinesse_python_root(loader_dir)
    pkg_available = python_root is not None
    if not pkg_available:
        try:
            pkg_available = importlib.util.find_spec("rhinesse_loader") is not None
        except (ImportError, ValueError):
            pkg_available = False

    return NativeLoaderStatus(
        injector_dll=injector_dll,
        core_dll=core_dll,
        plugin_dll=plugin_dll,
        python_root=python_root,
        python_package_available=pkg_available,
    )


def is_bridge_healthy(bridge_url: str, timeout_sec: float = 0.5) -> bool:
    """Return ``True`` when ``GET {bridge_url}/health`` responds OK (status=='ok' or ok==True)."""
    base = (bridge_url or DEFAULT_BRIDGE_URL).rstrip("/")
    req = urllib.request.Request(
        f"{base}/health",
        headers={"Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8")
            payload = json.loads(raw) if raw else {}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False
    return isinstance(payload, dict) and (
        payload.get("status") == "ok" or bool(payload.get("ok"))
    )


def _import_rhinesse_client(loader_dir: str = ""):
    try:
        from rhinesse_loader import RhinesseClient

        return RhinesseClient
    except ImportError:
        py_root = find_rhinesse_python_root(loader_dir)
        if py_root is not None and str(py_root) not in sys.path:
            sys.path.insert(0, str(py_root))
        from rhinesse_loader import RhinesseClient

        return RhinesseClient


def ensure_native_bridge_attached(
    *,
    bridge_url: str = DEFAULT_BRIDGE_URL,
    process_name: str = DEFAULT_PROCESS_NAME,
    delivery_mode: str = "manual_map",
    loader_dir: str = "",
    timeout_sec: float = 15.0,
    battle_log_config: BattleLogConfig | None = None,
) -> NativeAttachResult:
    """Idempotently attach ``LimbudNative.dll`` via ``RhinesseLoader`` if bridge isn't already healthy."""
    port = parse_bridge_port(bridge_url)

    if delivery_mode not in VALID_DELIVERY_MODES:
        return NativeAttachResult(
            ok=False,
            port=port,
            pid=0,
            already_attached=False,
            message=(
                f"Invalid delivery mode {delivery_mode!r}; expected one of "
                f"{', '.join(VALID_DELIVERY_MODES)}."
            ),
        )

    if is_bridge_healthy(bridge_url):
        message = "Bridge already active."
        if battle_log_config is not None:
            push = set_battle_log_config(battle_log_config, bridge_url=bridge_url)
            message = f"{message} (battle_log_config: {push.status})"
        return NativeAttachResult(
            ok=True,
            port=port,
            pid=0,
            already_attached=True,
            message=message,
        )

    injector_dll, plugin_dll = find_rhinesse_artifacts(loader_dir)
    missing: list[str] = []
    if injector_dll is None:
        missing.append(INJECTOR_DLL_NAME)
    elif not (injector_dll.parent / CORE_DLL_NAME).is_file():
        missing.append(CORE_DLL_NAME)
    if plugin_dll is None:
        missing.append(NATIVE_PLUGIN_DLL_NAME)
    if missing:
        return NativeAttachResult(
            ok=False,
            port=port,
            pid=0,
            already_attached=False,
            message=f"Missing RhinesseLoader artifact(s): {', '.join(missing)}.",
        )

    try:
        client_cls = _import_rhinesse_client(loader_dir)
        sess = client_cls.attach(
            process_name,
            mode=delivery_mode,
            port=port,
            plugins=[str(plugin_dll)],
            wipe_headers=(delivery_mode == "manual_map"),
            timeout=timeout_sec,
            injector_dll=str(injector_dll),
        )
    except Exception as exc:  # noqa: BLE001 - never crash callers
        return NativeAttachResult(
            ok=False,
            port=port,
            pid=0,
            already_attached=False,
            message=str(exc),
        )

    deadline = time.monotonic() + 3.0
    healthy = is_bridge_healthy(bridge_url)
    while not healthy and time.monotonic() < deadline:
        time.sleep(0.1)
        healthy = is_bridge_healthy(bridge_url)

    if not healthy:
        return NativeAttachResult(
            ok=False,
            port=sess.port,
            pid=sess.pid,
            already_attached=sess.already_attached,
            message=(
                f"Attached (pid={sess.pid}, port={sess.port}) but bridge /health "
                "did not become ready within 3s."
            ),
        )

    state_label = "already attached" if sess.already_attached else f"attached via {delivery_mode}"
    message = f"Native bridge {state_label} (pid={sess.pid}, port={sess.port})."
    if battle_log_config is not None:
        push = set_battle_log_config(battle_log_config, bridge_url=bridge_url)
        message = f"{message} (battle_log_config: {push.status})"
    return NativeAttachResult(
        ok=True,
        port=sess.port,
        pid=sess.pid,
        already_attached=sess.already_attached,
        message=message,
    )


def detach_native_bridge(
    *,
    bridge_url: str = DEFAULT_BRIDGE_URL,
    timeout_sec: float = 3.0,
) -> NativeAttachResult:
    """Request clean self-unmap/unload via ``POST {bridge_url}/core/detach``."""
    port = parse_bridge_port(bridge_url)
    base = (bridge_url or DEFAULT_BRIDGE_URL).rstrip("/")
    req = urllib.request.Request(
        f"{base}/core/detach",
        data=b"{}",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8")
            payload = json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        return NativeAttachResult(
            ok=False,
            port=port,
            pid=0,
            already_attached=False,
            message=(
                f"Detach failed (HTTP {code}): active bridge may not be a "
                "RhinesseLoader session."
            ),
        )
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return NativeAttachResult(
            ok=False,
            port=port,
            pid=0,
            already_attached=False,
            message=f"Native bridge unreachable at {base}/core/detach: {exc}",
        )

    status = payload.get("status", "detaching") if isinstance(payload, dict) else "detaching"
    return NativeAttachResult(
        ok=True,
        port=port,
        pid=0,
        already_attached=False,
        message=f"Native bridge {status} on port {port}.",
    )


def battle_log_config_to_payload(config: BattleLogConfig) -> dict[str, Any]:
    """Serialize a ``BattleLogConfig`` into a fresh JSON-ready dict with the 6 W1 keys."""
    if not isinstance(config, BattleLogConfig):
        raise TypeError(f"Expected BattleLogConfig, got {type(config).__name__}")
    return {
        "sanitize_enabled": bool(config.sanitize_enabled),
        "enabled_transforms": [str(item) for item in config.enabled_transforms],
        "damage_factor": float(config.damage_factor),
        "defense_hp_delta": int(config.defense_hp_delta),
        "defense_mp_delta": int(config.defense_mp_delta),
        "sanitize_max_timescale": float(config.sanitize_max_timescale),
    }


def _request_json_object(
    url: str,
    *,
    method: str,
    body_bytes: bytes | None,
    headers: dict[str, str],
    timeout_sec: float,
) -> tuple[str, int, dict[str, Any] | None, bytes, str]:
    req = urllib.request.Request(
        url,
        data=body_bytes,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            status_code = getattr(resp, "status", 200) or 200
            raw_bytes = resp.read()
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        try:
            err_bytes = exc.read()
        finally:
            exc.close()
        if code in _UNSUPPORTED_HTTP_CODES:
            return ("unsupported", code, None, err_bytes, f"HTTP {code}")
        return ("http_error", code, None, err_bytes, f"HTTP {code}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return ("unreachable", 0, None, b"", str(exc))

    try:
        raw_text = raw_bytes.decode("utf-8")
        payload = json.loads(raw_text) if raw_text else {}
    except (UnicodeDecodeError, ValueError) as exc:
        return ("invalid_json", status_code, None, b"", f"Invalid JSON response: {exc}")

    if not isinstance(payload, dict):
        return (
            "invalid_json",
            status_code,
            None,
            b"",
            f"Expected JSON object, got {type(payload).__name__}.",
        )
    return ("ok", status_code, payload, b"", "")


def set_battle_log_config(
    config: BattleLogConfig,
    *,
    bridge_url: str = DEFAULT_BRIDGE_URL,
    timeout_sec: float = 3.0,
) -> BattleLogConfigPushResult:
    """Push ``BattleLogConfig`` to ``POST {bridge_url}/battle/log/config``."""
    payload_dict = battle_log_config_to_payload(config)
    base = (bridge_url or DEFAULT_BRIDGE_URL).rstrip("/")
    url = f"{base}{BATTLE_LOG_CONFIG_ROUTE}"
    outcome, code, payload, err_bytes, detail_msg = _request_json_object(
        url,
        method="POST",
        body_bytes=json.dumps(payload_dict).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        timeout_sec=timeout_sec,
    )

    if outcome == "unsupported":
        return BattleLogConfigPushResult(
            ok=False,
            status="unsupported",
            config=None,
            monitor_only=True,
            mutation_active=False,
            message=f"Battle log config route unsupported by attached bridge (HTTP {code}).",
        )
    if outcome == "http_error":
        if code == 400:
            detail = ""
            if err_bytes:
                try:
                    err_payload = json.loads(err_bytes.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    err_payload = None
                if isinstance(err_payload, dict) and err_payload.get("detail") is not None:
                    detail = str(err_payload["detail"])
            msg = (
                f"Invalid battle log config (HTTP 400): {detail}"
                if detail
                else "Invalid battle log config (HTTP 400)."
            )
            return BattleLogConfigPushResult(
                ok=False,
                status="bad_request",
                config=None,
                monitor_only=True,
                mutation_active=False,
                message=msg,
            )
        return BattleLogConfigPushResult(
            ok=False,
            status="error",
            config=None,
            monitor_only=True,
            mutation_active=False,
            message=f"Battle log config push failed (HTTP {code}).",
        )
    if outcome == "unreachable":
        return BattleLogConfigPushResult(
            ok=False,
            status="unreachable",
            config=None,
            monitor_only=True,
            mutation_active=False,
            message=f"Native bridge unreachable at {url}: {detail_msg}",
        )
    if outcome != "ok" or payload is None:
        return BattleLogConfigPushResult(
            ok=False,
            status="error",
            config=None,
            monitor_only=True,
            mutation_active=False,
            message=f"Invalid battle log config response from {url}: {detail_msg}",
        )

    raw_cfg = payload.get("config")
    cfg = raw_cfg if isinstance(raw_cfg, dict) else None
    monitor_only = bool(payload.get("monitorOnly", True))
    mutation_active = bool(payload.get("mutationActive", False))
    return BattleLogConfigPushResult(
        ok=True,
        status="ok",
        config=cfg,
        monitor_only=monitor_only,
        mutation_active=mutation_active,
        message="Battle log config pushed.",
    )


def get_battle_log_diagnostics(
    *,
    bridge_url: str = DEFAULT_BRIDGE_URL,
    timeout_sec: float = 3.0,
) -> BattleLogDiagnosticsResult:
    """Fetch battle-log diagnostics from ``GET {bridge_url}/battle/log/diagnostics``."""
    base = (bridge_url or DEFAULT_BRIDGE_URL).rstrip("/")
    url = f"{base}{BATTLE_LOG_DIAGNOSTICS_ROUTE}"
    outcome, code, payload, _err_bytes, detail_msg = _request_json_object(
        url,
        method="GET",
        body_bytes=None,
        headers={"Accept": "application/json"},
        timeout_sec=timeout_sec,
    )

    if outcome == "unsupported":
        return BattleLogDiagnosticsResult(
            ok=False,
            status="unsupported",
            diagnostics=None,
            config=None,
            records=[],
            message=f"Battle log diagnostics route unsupported by attached bridge (HTTP {code}).",
        )
    if outcome == "http_error":
        return BattleLogDiagnosticsResult(
            ok=False,
            status="error",
            diagnostics=None,
            config=None,
            records=[],
            message=f"Battle log diagnostics fetch failed (HTTP {code}).",
        )
    if outcome == "unreachable":
        return BattleLogDiagnosticsResult(
            ok=False,
            status="unreachable",
            diagnostics=None,
            config=None,
            records=[],
            message=f"Native bridge unreachable at {url}: {detail_msg}",
        )
    if outcome != "ok" or payload is None:
        return BattleLogDiagnosticsResult(
            ok=False,
            status="error",
            diagnostics=None,
            config=None,
            records=[],
            message=f"Invalid battle log diagnostics response from {url}: {detail_msg}",
        )

    raw_cfg = payload.get("config")
    cfg = raw_cfg if isinstance(raw_cfg, dict) else None
    raw_records = payload.get("records")
    records = [r for r in raw_records if isinstance(r, dict)] if isinstance(raw_records, list) else []
    return BattleLogDiagnosticsResult(
        ok=True,
        status="ok",
        diagnostics=payload,
        config=cfg,
        records=records,
        message="Battle log diagnostics fetched.",
    )


def battle_skip_config_to_payload(cfg: BattleSkipConfig) -> dict[str, Any]:
    """Serialize a ``BattleSkipConfig`` into a fresh JSON-ready dict."""
    if not isinstance(cfg, BattleSkipConfig):
        raise TypeError(f"Expected BattleSkipConfig, got {type(cfg).__name__}")
    return {
        "enabled": bool(cfg.enabled),
        "target_timescale": float(cfg.target_timescale),
        "max_timescale": float(cfg.max_timescale),
        "require_in_battle": bool(cfg.require_in_battle),
        "fail_closed_on_drift": bool(cfg.fail_closed_on_drift),
        "fail_closed_on_detector_flag": bool(cfg.fail_closed_on_detector_flag),
        "respect_pause_and_slowmo": bool(cfg.respect_pause_and_slowmo),
    }


def set_battle_skip_config(
    cfg: BattleSkipConfig,
    *,
    bridge_url: str = DEFAULT_BRIDGE_URL,
    timeout_sec: float = 3.0,
) -> BattleSkipConfigPushResult:
    """Push ``BattleSkipConfig`` to ``POST {bridge_url}/battle/skip/config``."""
    payload_dict = battle_skip_config_to_payload(cfg)
    base = (bridge_url or DEFAULT_BRIDGE_URL).rstrip("/")
    url = f"{base}{BATTLE_SKIP_CONFIG_ROUTE}"
    outcome, code, payload, err_bytes, detail_msg = _request_json_object(
        url,
        method="POST",
        body_bytes=json.dumps(payload_dict).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        timeout_sec=timeout_sec,
    )

    if outcome == "unsupported":
        return BattleSkipConfigPushResult(
            ok=False,
            status="unsupported",
            config=None,
            decision=None,
            message=f"Battle skip config route unsupported by attached bridge (HTTP {code}).",
        )
    if outcome == "http_error":
        if code == 400:
            detail = ""
            if err_bytes:
                try:
                    err_payload = json.loads(err_bytes.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    err_payload = None
                if isinstance(err_payload, dict) and err_payload.get("detail") is not None:
                    detail = str(err_payload["detail"])
            msg = (
                f"Invalid battle skip config (HTTP 400): {detail}"
                if detail
                else "Invalid battle skip config (HTTP 400)."
            )
            return BattleSkipConfigPushResult(
                ok=False,
                status="bad_request",
                config=None,
                decision=None,
                message=msg,
            )
        return BattleSkipConfigPushResult(
            ok=False,
            status="error",
            config=None,
            decision=None,
            message=f"Battle skip config push failed (HTTP {code}).",
        )
    if outcome == "unreachable":
        return BattleSkipConfigPushResult(
            ok=False,
            status="unreachable",
            config=None,
            decision=None,
            message=f"Native bridge unreachable at {url}: {detail_msg}",
        )
    if outcome != "ok" or payload is None:
        return BattleSkipConfigPushResult(
            ok=False,
            status="error",
            config=None,
            decision=None,
            message=f"Invalid battle skip config response from {url}: {detail_msg}",
        )

    raw_cfg = payload.get("config")
    resp_cfg = raw_cfg if isinstance(raw_cfg, dict) else None
    raw_decision = payload.get("decision")
    decision = raw_decision if isinstance(raw_decision, dict) else None
    return BattleSkipConfigPushResult(
        ok=True,
        status="ok",
        config=resp_cfg,
        decision=decision,
        message="Battle skip config pushed.",
    )


def get_battle_skip_status(
    *,
    bridge_url: str = DEFAULT_BRIDGE_URL,
    timeout_sec: float = 3.0,
) -> BattleSkipStatusResult:
    """Fetch battle-skip status from ``GET {bridge_url}/battle/skip/status``."""
    base = (bridge_url or DEFAULT_BRIDGE_URL).rstrip("/")
    url = f"{base}{BATTLE_SKIP_STATUS_ROUTE}"
    outcome, code, payload, _err_bytes, detail_msg = _request_json_object(
        url,
        method="GET",
        body_bytes=None,
        headers={"Accept": "application/json"},
        timeout_sec=timeout_sec,
    )

    if outcome == "unsupported":
        return BattleSkipStatusResult(
            ok=False,
            status="unsupported",
            config=None,
            decision=None,
            active_timescale=None,
            deferred_mode="",
            message=f"Battle skip status route unsupported by attached bridge (HTTP {code}).",
        )
    if outcome == "http_error":
        return BattleSkipStatusResult(
            ok=False,
            status="error",
            config=None,
            decision=None,
            active_timescale=None,
            deferred_mode="",
            message=f"Battle skip status fetch failed (HTTP {code}).",
        )
    if outcome == "unreachable":
        return BattleSkipStatusResult(
            ok=False,
            status="unreachable",
            config=None,
            decision=None,
            active_timescale=None,
            deferred_mode="",
            message=f"Native bridge unreachable at {url}: {detail_msg}",
        )
    if outcome != "ok" or payload is None:
        return BattleSkipStatusResult(
            ok=False,
            status="error",
            config=None,
            decision=None,
            active_timescale=None,
            deferred_mode="",
            message=f"Invalid battle skip status response from {url}: {detail_msg}",
        )

    raw_cfg = payload.get("config")
    resp_cfg = raw_cfg if isinstance(raw_cfg, dict) else None
    raw_decision = payload.get("decision")
    decision = raw_decision if isinstance(raw_decision, dict) else None
    raw_active = payload.get("activeTimescale")
    if raw_active is None and "active_timescale" in payload:
        raw_active = payload.get("active_timescale")
    if (
        not isinstance(raw_active, bool)
        and isinstance(raw_active, (int, float))
        and math.isfinite(float(raw_active))
    ):
        active_timescale: float | None = float(raw_active)
    else:
        active_timescale = None

    raw_deferred = payload.get("deferredMode")
    if raw_deferred is None and "deferred_mode" in payload:
        raw_deferred = payload.get("deferred_mode")
    deferred_mode = str(raw_deferred) if isinstance(raw_deferred, str) else ""

    return BattleSkipStatusResult(
        ok=True,
        status="ok",
        config=resp_cfg,
        decision=decision,
        active_timescale=active_timescale,
        deferred_mode=deferred_mode,
        message="Battle skip status fetched.",
    )


def _extract_payload_field(payload: dict[str, Any], camel: str, snake: str) -> Any:
    raw = payload.get(camel)
    if raw is None and snake in payload:
        raw = payload.get(snake)
    return raw


def _extract_bool_field(
    payload: dict[str, Any], camel: str, snake: str, default: bool = False
) -> bool:
    raw = _extract_payload_field(payload, camel, snake)
    if raw is None:
        return default
    return bool(raw)


def _extract_int_field(
    payload: dict[str, Any], camel: str, snake: str, default: int = 0
) -> int:
    raw = _extract_payload_field(payload, camel, snake)
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return default


def _extract_http_error_detail(err_bytes: bytes) -> str:
    if not err_bytes:
        return ""
    try:
        err_payload = json.loads(err_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return ""
    if isinstance(err_payload, dict) and err_payload.get("detail") is not None:
        return str(err_payload["detail"])
    return ""


def instant_kill_config_to_payload(cfg: InstantKillConfig) -> dict[str, Any]:
    """Serialize an ``InstantKillConfig`` into a fresh JSON-ready dict."""
    if not isinstance(cfg, InstantKillConfig):
        raise TypeError(f"Expected InstantKillConfig, got {type(cfg).__name__}")
    return {
        "enabled": bool(cfg.enabled),
        "enemies_only": bool(cfg.enemies_only),
        "respect_immortal": bool(cfg.respect_immortal),
        "require_in_battle": bool(cfg.require_in_battle),
        "fail_closed_on_drift": bool(cfg.fail_closed_on_drift),
        "fail_closed_on_detector": bool(cfg.fail_closed_on_detector),
        "warn_single_hit_damage": int(cfg.warn_single_hit_damage),
        "max_single_hit_damage": int(cfg.max_single_hit_damage),
        "max_single_hit_to_level_ratio": float(cfg.max_single_hit_to_level_ratio),
    }


def set_instant_kill_config(
    cfg: InstantKillConfig,
    *,
    bridge_url: str = DEFAULT_BRIDGE_URL,
    timeout_sec: float = 3.0,
) -> InstantKillConfigPushResult:
    """Push ``InstantKillConfig`` to ``POST {bridge_url}/battle/instant_kill/config``."""
    payload_dict = instant_kill_config_to_payload(cfg)
    base = (bridge_url or DEFAULT_BRIDGE_URL).rstrip("/")
    url = f"{base}{INSTANT_KILL_CONFIG_ROUTE}"
    outcome, code, payload, err_bytes, detail_msg = _request_json_object(
        url,
        method="POST",
        body_bytes=json.dumps(payload_dict).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        timeout_sec=timeout_sec,
    )

    if outcome == "unsupported":
        return InstantKillConfigPushResult(
            ok=False,
            status="unsupported",
            config=None,
            hook_installed=False,
            drift_detected=False,
            message=f"Instant kill config route unsupported by attached bridge (HTTP {code}).",
        )
    if outcome == "http_error":
        if code == 400:
            detail = _extract_http_error_detail(err_bytes)
            msg = (
                f"Invalid instant kill config (HTTP 400): {detail}"
                if detail
                else "Invalid instant kill config (HTTP 400)."
            )
            return InstantKillConfigPushResult(
                ok=False,
                status="bad_request",
                config=None,
                hook_installed=False,
                drift_detected=False,
                message=msg,
            )
        return InstantKillConfigPushResult(
            ok=False,
            status="error",
            config=None,
            hook_installed=False,
            drift_detected=False,
            message=f"Instant kill config push failed (HTTP {code}).",
        )
    if outcome == "unreachable":
        return InstantKillConfigPushResult(
            ok=False,
            status="unreachable",
            config=None,
            hook_installed=False,
            drift_detected=False,
            message=f"Native bridge unreachable at {url}: {detail_msg}",
        )
    if outcome != "ok" or payload is None:
        return InstantKillConfigPushResult(
            ok=False,
            status="error",
            config=None,
            hook_installed=False,
            drift_detected=False,
            message=f"Invalid instant kill config response from {url}: {detail_msg}",
        )

    raw_cfg = payload.get("config")
    resp_cfg = raw_cfg if isinstance(raw_cfg, dict) else None
    hook_installed = _extract_bool_field(payload, "hookInstalled", "hook_installed")
    drift_detected = _extract_bool_field(payload, "driftDetected", "drift_detected")
    return InstantKillConfigPushResult(
        ok=True,
        status="ok",
        config=resp_cfg,
        hook_installed=hook_installed,
        drift_detected=drift_detected,
        message="Instant kill config pushed.",
    )


def get_instant_kill_status(
    *,
    bridge_url: str = DEFAULT_BRIDGE_URL,
    timeout_sec: float = 3.0,
) -> InstantKillStatusResult:
    """Fetch instant-kill status from ``GET {bridge_url}/battle/instant_kill/status``."""
    base = (bridge_url or DEFAULT_BRIDGE_URL).rstrip("/")
    url = f"{base}{INSTANT_KILL_STATUS_ROUTE}"
    outcome, code, payload, _err_bytes, detail_msg = _request_json_object(
        url,
        method="GET",
        body_bytes=None,
        headers={"Accept": "application/json"},
        timeout_sec=timeout_sec,
    )

    if outcome == "unsupported":
        return InstantKillStatusResult(
            ok=False,
            status="unsupported",
            config=None,
            hook_installed=False,
            drift_detected=False,
            hits_observed=0,
            hits_boosted=0,
            hits_fail_closed=0,
            last_decision=None,
            message=f"Instant kill status route unsupported by attached bridge (HTTP {code}).",
        )
    if outcome == "http_error":
        return InstantKillStatusResult(
            ok=False,
            status="error",
            config=None,
            hook_installed=False,
            drift_detected=False,
            hits_observed=0,
            hits_boosted=0,
            hits_fail_closed=0,
            last_decision=None,
            message=f"Instant kill status fetch failed (HTTP {code}).",
        )
    if outcome == "unreachable":
        return InstantKillStatusResult(
            ok=False,
            status="unreachable",
            config=None,
            hook_installed=False,
            drift_detected=False,
            hits_observed=0,
            hits_boosted=0,
            hits_fail_closed=0,
            last_decision=None,
            message=f"Native bridge unreachable at {url}: {detail_msg}",
        )
    if outcome != "ok" or payload is None:
        return InstantKillStatusResult(
            ok=False,
            status="error",
            config=None,
            hook_installed=False,
            drift_detected=False,
            hits_observed=0,
            hits_boosted=0,
            hits_fail_closed=0,
            last_decision=None,
            message=f"Invalid instant kill status response from {url}: {detail_msg}",
        )

    raw_cfg = payload.get("config")
    resp_cfg = raw_cfg if isinstance(raw_cfg, dict) else None
    hook_installed = _extract_bool_field(payload, "hookInstalled", "hook_installed")
    drift_detected = _extract_bool_field(payload, "driftDetected", "drift_detected")
    hits_observed = _extract_int_field(payload, "hitsObserved", "hits_observed")
    hits_boosted = _extract_int_field(payload, "hitsBoosted", "hits_boosted")
    hits_fail_closed = _extract_int_field(payload, "hitsFailClosed", "hits_fail_closed")
    raw_last = _extract_payload_field(payload, "lastDecision", "last_decision")
    last_decision = raw_last if isinstance(raw_last, dict) else None

    return InstantKillStatusResult(
        ok=True,
        status="ok",
        config=resp_cfg,
        hook_installed=hook_installed,
        drift_detected=drift_detected,
        hits_observed=hits_observed,
        hits_boosted=hits_boosted,
        hits_fail_closed=hits_fail_closed,
        last_decision=last_decision,
        message="Instant kill status fetched.",
    )


def clash_dominance_config_to_payload(cfg: ClashDominanceConfig) -> dict[str, Any]:
    """Serialize a ``ClashDominanceConfig`` into a fresh JSON-ready dict."""
    if not isinstance(cfg, ClashDominanceConfig):
        raise TypeError(f"Expected ClashDominanceConfig, got {type(cfg).__name__}")
    return {
        "enabled": bool(cfg.enabled),
        "players_only": bool(cfg.players_only),
        "require_in_battle": bool(cfg.require_in_battle),
        "fail_closed_on_drift": bool(cfg.fail_closed_on_drift),
        "fail_closed_on_detector": bool(cfg.fail_closed_on_detector),
        "min_margin": int(cfg.min_margin),
        "max_power_cap": int(cfg.max_power_cap),
    }


def set_clash_dominance_config(
    cfg: ClashDominanceConfig,
    *,
    bridge_url: str = DEFAULT_BRIDGE_URL,
    timeout_sec: float = 3.0,
) -> ClashDominanceConfigPushResult:
    """Push ``ClashDominanceConfig`` to ``POST {bridge_url}/battle/clash_dominance/config``."""
    payload_dict = clash_dominance_config_to_payload(cfg)
    base = (bridge_url or DEFAULT_BRIDGE_URL).rstrip("/")
    url = f"{base}{CLASH_DOMINANCE_CONFIG_ROUTE}"
    outcome, code, payload, err_bytes, detail_msg = _request_json_object(
        url,
        method="POST",
        body_bytes=json.dumps(payload_dict).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        timeout_sec=timeout_sec,
    )

    if outcome == "unsupported":
        return ClashDominanceConfigPushResult(
            ok=False,
            status="unsupported",
            config=None,
            hook_installed=False,
            drift_detected=False,
            message=f"Clash dominance config route unsupported by attached bridge (HTTP {code}).",
        )
    if outcome == "http_error":
        if code == 400:
            detail = _extract_http_error_detail(err_bytes)
            msg = (
                f"Invalid clash dominance config (HTTP 400): {detail}"
                if detail
                else "Invalid clash dominance config (HTTP 400)."
            )
            return ClashDominanceConfigPushResult(
                ok=False,
                status="bad_request",
                config=None,
                hook_installed=False,
                drift_detected=False,
                message=msg,
            )
        return ClashDominanceConfigPushResult(
            ok=False,
            status="error",
            config=None,
            hook_installed=False,
            drift_detected=False,
            message=f"Clash dominance config push failed (HTTP {code}).",
        )
    if outcome == "unreachable":
        return ClashDominanceConfigPushResult(
            ok=False,
            status="unreachable",
            config=None,
            hook_installed=False,
            drift_detected=False,
            message=f"Native bridge unreachable at {url}: {detail_msg}",
        )
    if outcome != "ok" or payload is None:
        return ClashDominanceConfigPushResult(
            ok=False,
            status="error",
            config=None,
            hook_installed=False,
            drift_detected=False,
            message=f"Invalid clash dominance config response from {url}: {detail_msg}",
        )

    raw_cfg = payload.get("config")
    resp_cfg = raw_cfg if isinstance(raw_cfg, dict) else None
    hook_installed = _extract_bool_field(payload, "hookInstalled", "hook_installed")
    drift_detected = _extract_bool_field(payload, "driftDetected", "drift_detected")
    return ClashDominanceConfigPushResult(
        ok=True,
        status="ok",
        config=resp_cfg,
        hook_installed=hook_installed,
        drift_detected=drift_detected,
        message="Clash dominance config pushed.",
    )


def get_clash_dominance_status(
    *,
    bridge_url: str = DEFAULT_BRIDGE_URL,
    timeout_sec: float = 3.0,
) -> ClashDominanceStatusResult:
    """Fetch clash-dominance status from ``GET {bridge_url}/battle/clash_dominance/status``."""
    base = (bridge_url or DEFAULT_BRIDGE_URL).rstrip("/")
    url = f"{base}{CLASH_DOMINANCE_STATUS_ROUTE}"
    outcome, code, payload, _err_bytes, detail_msg = _request_json_object(
        url,
        method="GET",
        body_bytes=None,
        headers={"Accept": "application/json"},
        timeout_sec=timeout_sec,
    )

    if outcome == "unsupported":
        return ClashDominanceStatusResult(
            ok=False,
            status="unsupported",
            config=None,
            hook_installed=False,
            drift_detected=False,
            clashes_observed=0,
            clashes_overridden=0,
            clashes_fail_closed=0,
            last_decision=None,
            drift_details="",
            message=f"Clash dominance status route unsupported by attached bridge (HTTP {code}).",
        )
    if outcome == "http_error":
        return ClashDominanceStatusResult(
            ok=False,
            status="error",
            config=None,
            hook_installed=False,
            drift_detected=False,
            clashes_observed=0,
            clashes_overridden=0,
            clashes_fail_closed=0,
            last_decision=None,
            drift_details="",
            message=f"Clash dominance status fetch failed (HTTP {code}).",
        )
    if outcome == "unreachable":
        return ClashDominanceStatusResult(
            ok=False,
            status="unreachable",
            config=None,
            hook_installed=False,
            drift_detected=False,
            clashes_observed=0,
            clashes_overridden=0,
            clashes_fail_closed=0,
            last_decision=None,
            drift_details="",
            message=f"Native bridge unreachable at {url}: {detail_msg}",
        )
    if outcome != "ok" or payload is None:
        return ClashDominanceStatusResult(
            ok=False,
            status="error",
            config=None,
            hook_installed=False,
            drift_detected=False,
            clashes_observed=0,
            clashes_overridden=0,
            clashes_fail_closed=0,
            last_decision=None,
            drift_details="",
            message=f"Invalid clash dominance status response from {url}: {detail_msg}",
        )

    raw_cfg = payload.get("config")
    resp_cfg = raw_cfg if isinstance(raw_cfg, dict) else None
    hook_installed = _extract_bool_field(payload, "hookInstalled", "hook_installed")
    drift_detected = _extract_bool_field(payload, "driftDetected", "drift_detected")
    clashes_observed = _extract_int_field(payload, "clashesObserved", "clashes_observed")
    clashes_overridden = _extract_int_field(
        payload, "clashesOverridden", "clashes_overridden"
    )
    clashes_fail_closed = _extract_int_field(
        payload, "clashesFailClosed", "clashes_fail_closed"
    )
    raw_last = _extract_payload_field(payload, "lastDecision", "last_decision")
    last_decision = raw_last if isinstance(raw_last, dict) else None
    raw_drift_details = _extract_payload_field(payload, "driftDetails", "drift_details")
    drift_details = raw_drift_details if isinstance(raw_drift_details, str) else ""

    return ClashDominanceStatusResult(
        ok=True,
        status="ok",
        config=resp_cfg,
        hook_installed=hook_installed,
        drift_detected=drift_detected,
        clashes_observed=clashes_observed,
        clashes_overridden=clashes_overridden,
        clashes_fail_closed=clashes_fail_closed,
        last_decision=last_decision,
        drift_details=drift_details,
        message="Clash dominance status fetched.",
    )
