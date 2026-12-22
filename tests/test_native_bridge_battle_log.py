"""Contract tests for native bridge battle-log config push & diagnostics pull (W2)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import threading
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from limbud_assist.bridge import (
    BATTLE_LOG_CONFIG_ROUTE,
    BATTLE_LOG_DIAGNOSTICS_ROUTE,
    CORE_DLL_NAME,
    INJECTOR_DLL_NAME,
    NATIVE_PLUGIN_DLL_NAME,
    BattleLogConfigPushResult,
    BattleLogDiagnosticsResult,
    battle_log_config_to_payload,
    ensure_native_bridge_attached,
    get_battle_log_diagnostics,
    set_battle_log_config,
)
from limbud_assist.config import BattleLogConfig


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _free_closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_stateful_battle_log_bridge(
    *,
    unsupported_code: int | None = None,
    override_responses: dict[tuple[str, str], tuple[int, Any]] | None = None,
) -> tuple[_ReusableThreadingHTTPServer, str, dict[str, Any]]:
    state: dict[str, Any] = {
        "config": None,
        "requests": [],
    }
    overrides = override_responses or {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_raw(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, payload: Any) -> None:
            self._send_raw(
                status,
                json.dumps(payload).encode("utf-8"),
                "application/json; charset=utf-8",
            )

        def do_GET(self) -> None:  # noqa: N802
            state["requests"].append(("GET", self.path, None))
            if ("GET", self.path) in overrides:
                status, payload = overrides[("GET", self.path)]
                if isinstance(payload, (dict, list)):
                    self._send_json(status, payload)
                else:
                    self._send_raw(status, str(payload).encode("utf-8"), "text/plain; charset=utf-8")
                return

            if self.path == "/health":
                self._send_json(200, {"status": "ok"})
                return

            if self.path == BATTLE_LOG_DIAGNOSTICS_ROUTE:
                if unsupported_code is not None:
                    self._send_json(unsupported_code, {"status": "not_found", "path": self.path})
                    return
                cfg = state["config"] or battle_log_config_to_payload(BattleLogConfig())
                monitor_only = not bool(cfg["sanitize_enabled"])
                mutation_active = bool(cfg["sanitize_enabled"]) and bool(cfg["enabled_transforms"])
                records = [
                    {
                        "battleNumber": 1,
                        "timestamp": "2026-12-22T07:00:00Z",
                        "uuid": "battle-uuid-001",
                        "status": "monitor_only" if monitor_only else "sanitized",
                        "summary": {"totalDamageDelta": 0 if monitor_only else 120},
                        "appliedTransforms": [] if monitor_only else list(cfg["enabled_transforms"]),
                        "invariants": [
                            {"name": "hp_bounds", "status": "PASS"},
                            {"name": "timescale_cap", "status": "WARN"},
                        ],
                        "failClosed": False,
                        "failClosedReason": "",
                    }
                ]
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "config": cfg,
                        "monitorOnly": monitor_only,
                        "mutationActive": mutation_active,
                        "records": records,
                    },
                )
                return

            self._send_json(404, {"status": "not_found", "path": self.path})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw_body = self.rfile.read(length) if length > 0 else b""
            parsed_body = json.loads(raw_body.decode("utf-8")) if raw_body else None
            state["requests"].append(("POST", self.path, parsed_body))

            if ("POST", self.path) in overrides:
                status, payload = overrides[("POST", self.path)]
                if isinstance(payload, (dict, list)):
                    self._send_json(status, payload)
                else:
                    self._send_raw(status, str(payload).encode("utf-8"), "text/plain; charset=utf-8")
                return

            if self.path == BATTLE_LOG_CONFIG_ROUTE:
                if unsupported_code is not None:
                    self._send_json(unsupported_code, {"status": "not_found", "path": self.path})
                    return
                state["config"] = dict(parsed_body)
                monitor_only = not bool(parsed_body["sanitize_enabled"])
                mutation_active = bool(parsed_body["sanitize_enabled"]) and bool(
                    parsed_body["enabled_transforms"]
                )
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "config": dict(parsed_body),
                        "monitorOnly": monitor_only,
                        "mutationActive": mutation_active,
                    },
                )
                return

            self._send_json(404, {"status": "not_found", "path": self.path})

    server = _ReusableThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}", state


def test_battle_log_config_to_payload_keys_types_and_copy() -> None:
    cfg = BattleLogConfig(
        sanitize_enabled=True,
        enabled_transforms=["damage_amplifier"],
        damage_factor=2.0,
        defense_hp_delta=-500,
        defense_mp_delta=15,
        sanitize_max_timescale=3.5,
    )
    payload = battle_log_config_to_payload(cfg)

    assert set(payload.keys()) == {
        "sanitize_enabled",
        "enabled_transforms",
        "damage_factor",
        "defense_hp_delta",
        "defense_mp_delta",
        "sanitize_max_timescale",
    }
    assert payload == {
        "sanitize_enabled": True,
        "enabled_transforms": ["damage_amplifier"],
        "damage_factor": 2.0,
        "defense_hp_delta": -500,
        "defense_mp_delta": 15,
        "sanitize_max_timescale": 3.5,
    }
    assert type(payload["sanitize_enabled"]) is bool
    assert type(payload["damage_factor"]) is float
    assert type(payload["defense_hp_delta"]) is int
    assert type(payload["defense_mp_delta"]) is int
    assert type(payload["sanitize_max_timescale"]) is float

    # Fresh copy isolation
    assert payload["enabled_transforms"] is not cfg.enabled_transforms
    payload["enabled_transforms"].append("defense_modifier")
    assert cfg.enabled_transforms == ["damage_amplifier"]


def test_set_and_get_roundtrip_default_monitor_only() -> None:
    server, base_url, state = _start_stateful_battle_log_bridge()
    try:
        cfg = BattleLogConfig()
        assert cfg.sanitize_enabled is False

        push = set_battle_log_config(cfg, bridge_url=base_url)
        assert isinstance(push, BattleLogConfigPushResult)
        assert push.ok is True
        assert push.status == "ok"
        assert push.monitor_only is True
        assert push.mutation_active is False
        assert push.config == {
            "sanitize_enabled": False,
            "enabled_transforms": ["damage_amplifier", "defense_modifier"],
            "damage_factor": 1.5,
            "defense_hp_delta": 0,
            "defense_mp_delta": 0,
            "sanitize_max_timescale": 2.0,
        }

        diag = get_battle_log_diagnostics(bridge_url=base_url)
        assert isinstance(diag, BattleLogDiagnosticsResult)
        assert diag.ok is True
        assert diag.status == "ok"
        assert diag.config == push.config
        assert diag.diagnostics is not None
        assert diag.diagnostics["monitorOnly"] is True
        assert diag.diagnostics["mutationActive"] is False
        assert len(diag.records) == 1

        rec = diag.records[0]
        assert rec["battleNumber"] == 1
        assert rec["timestamp"] == "2026-12-22T07:00:00Z"
        assert rec["uuid"] == "battle-uuid-001"
        assert rec["status"] == "monitor_only"
        assert isinstance(rec["summary"], dict)
        assert rec["appliedTransforms"] == []
        assert [inv["status"] for inv in rec["invariants"]] == ["PASS", "WARN"]
        assert rec["failClosed"] is False
        assert rec["failClosedReason"] == ""

        assert [r[:2] for r in state["requests"]] == [
            ("POST", BATTLE_LOG_CONFIG_ROUTE),
            ("GET", BATTLE_LOG_DIAGNOSTICS_ROUTE),
        ]
    finally:
        server.shutdown()
        server.server_close()


def test_set_and_get_roundtrip_custom_boundary_config() -> None:
    server, base_url, _ = _start_stateful_battle_log_bridge()
    try:
        cfg = BattleLogConfig(
            sanitize_enabled=True,
            enabled_transforms=["damage_amplifier"],
            damage_factor=2.0,
            defense_hp_delta=-500,
            defense_mp_delta=15,
            sanitize_max_timescale=3.5,
        )
        push = set_battle_log_config(cfg, bridge_url=base_url)
        assert push.ok is True
        assert push.status == "ok"
        assert push.monitor_only is False
        assert push.mutation_active is True
        assert push.config == {
            "sanitize_enabled": True,
            "enabled_transforms": ["damage_amplifier"],
            "damage_factor": 2.0,
            "defense_hp_delta": -500,
            "defense_mp_delta": 15,
            "sanitize_max_timescale": 3.5,
        }

        diag = get_battle_log_diagnostics(bridge_url=base_url)
        assert diag.ok is True
        assert diag.status == "ok"
        assert diag.config == push.config
        assert diag.records[0]["status"] == "sanitized"
        assert diag.records[0]["appliedTransforms"] == ["damage_amplifier"]
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("http_code", [404, 405, 501])
def test_degraded_mode_unsupported_routes_and_attach_still_succeeds(
    http_code: int, tmp_path: Path
) -> None:
    server, base_url, _ = _start_stateful_battle_log_bridge(unsupported_code=http_code)
    try:
        cfg = BattleLogConfig()
        push = set_battle_log_config(cfg, bridge_url=base_url)
        assert push.ok is False
        assert push.status == "unsupported"
        assert push.config is None
        assert push.monitor_only is True
        assert push.mutation_active is False
        assert f"HTTP {http_code}" in push.message

        diag = get_battle_log_diagnostics(bridge_url=base_url)
        assert diag.ok is False
        assert diag.status == "unsupported"
        assert diag.diagnostics is None
        assert diag.config is None
        assert diag.records == []
        assert f"HTTP {http_code}" in diag.message

        # Already-healthy attach branch still succeeds with unsupported suffix
        attach_res = ensure_native_bridge_attached(
            bridge_url=base_url,
            battle_log_config=cfg,
        )
        assert attach_res.ok is True
        assert attach_res.already_attached is True
        assert "unsupported" in attach_res.message

        # Default battle_log_config=None leaves attach message unchanged
        attach_plain = ensure_native_bridge_attached(bridge_url=base_url)
        assert attach_plain.ok is True
        assert attach_plain.message == "Bridge already active."

        # Freshly-attached branch also succeeds when config push returns unsupported
        loader_root = tmp_path / "RhinesseLoader"
        bin_dir = loader_root / "build" / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        (bin_dir / INJECTOR_DLL_NAME).write_bytes(b"inj")
        (bin_dir / CORE_DLL_NAME).write_bytes(b"core")
        (bin_dir / NATIVE_PLUGIN_DLL_NAME).write_bytes(b"plug")

        port = int(base_url.rsplit(":", 1)[1])
        fake_client = MagicMock()
        fake_client.attach.return_value = SimpleNamespace(
            port=port, pid=9876, already_attached=False
        )
        with patch("limbud_assist.bridge.native_bridge.is_bridge_healthy", side_effect=[False, True]), \
             patch("limbud_assist.bridge.native_bridge._import_rhinesse_client", return_value=fake_client):
            fresh_res = ensure_native_bridge_attached(
                bridge_url=base_url,
                loader_dir=str(loader_root),
                battle_log_config=cfg,
            )
        assert fresh_res.ok is True
        assert fresh_res.pid == 9876
        assert "unsupported" in fresh_res.message
    finally:
        server.shutdown()
        server.server_close()


def test_attach_pushes_config_ok_when_supported() -> None:
    server, base_url, state = _start_stateful_battle_log_bridge()
    try:
        cfg = BattleLogConfig(sanitize_enabled=True, damage_factor=1.75)
        attach_res = ensure_native_bridge_attached(
            bridge_url=base_url,
            battle_log_config=cfg,
        )
        assert attach_res.ok is True
        assert "(battle_log_config: ok)" in attach_res.message
        assert state["config"] is not None
        assert state["config"]["damage_factor"] == 1.75
    finally:
        server.shutdown()
        server.server_close()


def test_error_handling_bad_request_server_error_invalid_json_unreachable_and_type_error() -> None:
    # TypeError for non-BattleLogConfig
    with pytest.raises(TypeError):
        battle_log_config_to_payload({"sanitize_enabled": False})  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        set_battle_log_config("invalid")  # type: ignore[arg-type]

    # HTTP 400 bad_request with detail
    server_400, url_400, _ = _start_stateful_battle_log_bridge(
        override_responses={
            ("POST", BATTLE_LOG_CONFIG_ROUTE): (400, {"detail": "damage_factor out of range"}),
        }
    )
    try:
        res_400 = set_battle_log_config(BattleLogConfig(), bridge_url=url_400)
        assert res_400.ok is False
        assert res_400.status == "bad_request"
        assert "damage_factor out of range" in res_400.message
    finally:
        server_400.shutdown()
        server_400.server_close()

    # HTTP 500 error
    server_500, url_500, _ = _start_stateful_battle_log_bridge(
        override_responses={
            ("POST", BATTLE_LOG_CONFIG_ROUTE): (500, {"error": "boom"}),
            ("GET", BATTLE_LOG_DIAGNOSTICS_ROUTE): (500, {"error": "boom"}),
        }
    )
    try:
        res_push_500 = set_battle_log_config(BattleLogConfig(), bridge_url=url_500)
        assert res_push_500.ok is False
        assert res_push_500.status == "error"
        assert "HTTP 500" in res_push_500.message

        res_diag_500 = get_battle_log_diagnostics(bridge_url=url_500)
        assert res_diag_500.ok is False
        assert res_diag_500.status == "error"
        assert "HTTP 500" in res_diag_500.message
    finally:
        server_500.shutdown()
        server_500.server_close()

    # Invalid JSON & non-object JSON
    server_bad_json, url_bad_json, _ = _start_stateful_battle_log_bridge(
        override_responses={
            ("POST", BATTLE_LOG_CONFIG_ROUTE): (200, "not-valid-json"),
            ("GET", BATTLE_LOG_DIAGNOSTICS_ROUTE): (200, ["not", "an", "object"]),
        }
    )
    try:
        res_bad_push = set_battle_log_config(BattleLogConfig(), bridge_url=url_bad_json)
        assert res_bad_push.ok is False
        assert res_bad_push.status == "error"

        res_bad_diag = get_battle_log_diagnostics(bridge_url=url_bad_json)
        assert res_bad_diag.ok is False
        assert res_bad_diag.status == "error"
    finally:
        server_bad_json.shutdown()
        server_bad_json.server_close()

    # Unreachable closed port
    dead_port = _free_closed_port()
    dead_url = f"http://127.0.0.1:{dead_port}"
    res_dead_push = set_battle_log_config(BattleLogConfig(), bridge_url=dead_url, timeout_sec=0.5)
    assert res_dead_push.ok is False
    assert res_dead_push.status == "unreachable"

    res_dead_diag = get_battle_log_diagnostics(bridge_url=dead_url, timeout_sec=0.5)
    assert res_dead_diag.ok is False
    assert res_dead_diag.status == "unreachable"
