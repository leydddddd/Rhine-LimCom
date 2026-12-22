"""Contract tests for native bridge battle-skip config push & status pull (B3)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
from typing import Any

import pytest

from limbud_assist.bridge import (
    BATTLE_SKIP_CONFIG_ROUTE,
    BATTLE_SKIP_HARD_MAX_TIMESCALE,
    BATTLE_SKIP_STATUS_ROUTE,
    BattleSkipConfig,
    BattleSkipConfigPushResult,
    BattleSkipStatusResult,
    battle_skip_config_to_payload,
    get_battle_skip_status,
    set_battle_skip_config,
)


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _free_closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_stateful_battle_skip_bridge(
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

            if self.path == BATTLE_SKIP_STATUS_ROUTE:
                if unsupported_code is not None:
                    self._send_json(unsupported_code, {"status": "not_found", "path": self.path})
                    return
                cfg = state["config"] or battle_skip_config_to_payload(BattleSkipConfig())
                enabled = bool(cfg["enabled"])
                active_ts = float(cfg["target_timescale"]) if enabled else 1.0
                deferred_mode = "active" if enabled else "disabled"
                decision = {
                    "allowed": enabled,
                    "reason": "ok" if enabled else "disabled",
                }
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "config": cfg,
                        "decision": decision,
                        "activeTimescale": active_ts,
                        "deferredMode": deferred_mode,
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

            if self.path == BATTLE_SKIP_CONFIG_ROUTE:
                if unsupported_code is not None:
                    self._send_json(unsupported_code, {"status": "not_found", "path": self.path})
                    return
                state["config"] = dict(parsed_body)
                enabled = bool(parsed_body["enabled"])
                decision = {
                    "allowed": enabled,
                    "reason": "ok" if enabled else "disabled",
                }
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "config": dict(parsed_body),
                        "decision": decision,
                    },
                )
                return

            self._send_json(404, {"status": "not_found", "path": self.path})

    server = _ReusableThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}", state


def test_battle_skip_config_defaults_and_valid_boundaries() -> None:
    cfg = BattleSkipConfig()
    assert BATTLE_SKIP_HARD_MAX_TIMESCALE == 2.0
    assert cfg.enabled is False
    assert cfg.target_timescale == 2.0
    assert type(cfg.target_timescale) is float
    assert cfg.max_timescale == 2.0
    assert type(cfg.max_timescale) is float
    assert cfg.require_in_battle is True
    assert cfg.fail_closed_on_drift is True
    assert cfg.fail_closed_on_detector_flag is True
    assert cfg.respect_pause_and_slowmo is True

    # Accepts int boundaries and normalizes to float
    bounded = BattleSkipConfig(
        enabled=True,
        target_timescale=1,
        max_timescale=2,
        require_in_battle=False,
        fail_closed_on_drift=False,
        fail_closed_on_detector_flag=False,
        respect_pause_and_slowmo=False,
    )
    assert bounded.target_timescale == 1.0
    assert type(bounded.target_timescale) is float
    assert bounded.max_timescale == 2.0
    assert type(bounded.max_timescale) is float

    # Accepts matching sub-max boundary
    sub_max = BattleSkipConfig(target_timescale=1.5, max_timescale=1.5)
    assert sub_max.target_timescale == 1.5
    assert sub_max.max_timescale == 1.5


@pytest.mark.parametrize(
    "field_name",
    [
        "enabled",
        "require_in_battle",
        "fail_closed_on_drift",
        "fail_closed_on_detector_flag",
        "respect_pause_and_slowmo",
    ],
)
@pytest.mark.parametrize("bad_bool", [0, 1, "true", None, 1.0])
def test_battle_skip_config_rejects_non_bool_flags(field_name: str, bad_bool: Any) -> None:
    with pytest.raises(ValueError):
        BattleSkipConfig(**{field_name: bad_bool})


@pytest.mark.parametrize(
    "bad_max",
    [True, False, "2.0", None, float("nan"), float("inf"), float("-inf"), 0.99, 0.0, -1.0, 2.01, 3.0],
)
def test_battle_skip_config_rejects_invalid_max_timescale(bad_max: Any) -> None:
    with pytest.raises(ValueError):
        BattleSkipConfig(target_timescale=1.0, max_timescale=bad_max)


@pytest.mark.parametrize(
    "bad_target",
    [True, False, "1.5", None, float("nan"), float("inf"), float("-inf"), 0.99, 0.0, -1.0, 2.01],
)
def test_battle_skip_config_rejects_invalid_target_timescale(bad_target: Any) -> None:
    with pytest.raises(ValueError):
        BattleSkipConfig(target_timescale=bad_target, max_timescale=2.0)


def test_battle_skip_config_rejects_target_above_max_timescale() -> None:
    with pytest.raises(ValueError):
        BattleSkipConfig(target_timescale=1.6, max_timescale=1.5)


def test_battle_skip_config_to_payload_keys_types_and_copy() -> None:
    cfg = BattleSkipConfig(
        enabled=True,
        target_timescale=1.75,
        max_timescale=2.0,
        require_in_battle=True,
        fail_closed_on_drift=False,
        fail_closed_on_detector_flag=True,
        respect_pause_and_slowmo=False,
    )
    payload = battle_skip_config_to_payload(cfg)

    assert set(payload.keys()) == {
        "enabled",
        "target_timescale",
        "max_timescale",
        "require_in_battle",
        "fail_closed_on_drift",
        "fail_closed_on_detector_flag",
        "respect_pause_and_slowmo",
    }
    assert payload == {
        "enabled": True,
        "target_timescale": 1.75,
        "max_timescale": 2.0,
        "require_in_battle": True,
        "fail_closed_on_drift": False,
        "fail_closed_on_detector_flag": True,
        "respect_pause_and_slowmo": False,
    }
    assert type(payload["enabled"]) is bool
    assert type(payload["target_timescale"]) is float
    assert type(payload["max_timescale"]) is float
    assert type(payload["require_in_battle"]) is bool
    assert type(payload["fail_closed_on_drift"]) is bool
    assert type(payload["fail_closed_on_detector_flag"]) is bool
    assert type(payload["respect_pause_and_slowmo"]) is bool


def test_set_and_get_battle_skip_roundtrip() -> None:
    server, base_url, state = _start_stateful_battle_skip_bridge()
    try:
        cfg = BattleSkipConfig(enabled=True, target_timescale=1.75, max_timescale=2.0)
        push = set_battle_skip_config(cfg, bridge_url=base_url)
        assert isinstance(push, BattleSkipConfigPushResult)
        assert push.ok is True
        assert push.status == "ok"
        assert push.config == battle_skip_config_to_payload(cfg)
        assert push.decision == {"allowed": True, "reason": "ok"}

        status = get_battle_skip_status(bridge_url=base_url)
        assert isinstance(status, BattleSkipStatusResult)
        assert status.ok is True
        assert status.status == "ok"
        assert status.config == push.config
        assert status.decision == {"allowed": True, "reason": "ok"}
        assert status.active_timescale == 1.75
        assert type(status.active_timescale) is float
        assert status.deferred_mode == "active"

        assert [r[:2] for r in state["requests"]] == [
            ("POST", BATTLE_SKIP_CONFIG_ROUTE),
            ("GET", BATTLE_SKIP_STATUS_ROUTE),
        ]
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("http_code", [404, 405, 501])
def test_battle_skip_degraded_mode_unsupported_routes(http_code: int) -> None:
    server, base_url, _ = _start_stateful_battle_skip_bridge(unsupported_code=http_code)
    try:
        cfg = BattleSkipConfig()
        push = set_battle_skip_config(cfg, bridge_url=base_url)
        assert push.ok is False
        assert push.status == "unsupported"
        assert push.config is None
        assert push.decision is None
        assert f"HTTP {http_code}" in push.message

        status = get_battle_skip_status(bridge_url=base_url)
        assert status.ok is False
        assert status.status == "unsupported"
        assert status.config is None
        assert status.decision is None
        assert status.active_timescale is None
        assert status.deferred_mode == ""
        assert f"HTTP {http_code}" in status.message
    finally:
        server.shutdown()
        server.server_close()


def test_battle_skip_error_handling_bad_request_server_error_invalid_json_unreachable_and_type_error() -> None:
    with pytest.raises(TypeError):
        battle_skip_config_to_payload({"enabled": False})  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        set_battle_skip_config("invalid")  # type: ignore[arg-type]

    # HTTP 400 on POST -> bad_request with detail; HTTP 400 on GET -> error
    server_400, url_400, _ = _start_stateful_battle_skip_bridge(
        override_responses={
            ("POST", BATTLE_SKIP_CONFIG_ROUTE): (400, {"detail": "target_timescale out of range"}),
            ("GET", BATTLE_SKIP_STATUS_ROUTE): (400, {"detail": "bad status request"}),
        }
    )
    try:
        res_400_push = set_battle_skip_config(BattleSkipConfig(), bridge_url=url_400)
        assert res_400_push.ok is False
        assert res_400_push.status == "bad_request"
        assert res_400_push.config is None
        assert res_400_push.decision is None
        assert "target_timescale out of range" in res_400_push.message

        res_400_status = get_battle_skip_status(bridge_url=url_400)
        assert res_400_status.ok is False
        assert res_400_status.status == "error"
        assert res_400_status.config is None
        assert res_400_status.decision is None
        assert res_400_status.active_timescale is None
        assert res_400_status.deferred_mode == ""
        assert "HTTP 400" in res_400_status.message
    finally:
        server_400.shutdown()
        server_400.server_close()

    # HTTP 500 error
    server_500, url_500, _ = _start_stateful_battle_skip_bridge(
        override_responses={
            ("POST", BATTLE_SKIP_CONFIG_ROUTE): (500, {"error": "boom"}),
            ("GET", BATTLE_SKIP_STATUS_ROUTE): (500, {"error": "boom"}),
        }
    )
    try:
        res_500_push = set_battle_skip_config(BattleSkipConfig(), bridge_url=url_500)
        assert res_500_push.ok is False
        assert res_500_push.status == "error"
        assert "HTTP 500" in res_500_push.message

        res_500_status = get_battle_skip_status(bridge_url=url_500)
        assert res_500_status.ok is False
        assert res_500_status.status == "error"
        assert "HTTP 500" in res_500_status.message
    finally:
        server_500.shutdown()
        server_500.server_close()

    # Invalid JSON & non-object JSON
    server_bad_json, url_bad_json, _ = _start_stateful_battle_skip_bridge(
        override_responses={
            ("POST", BATTLE_SKIP_CONFIG_ROUTE): (200, "not-valid-json"),
            ("GET", BATTLE_SKIP_STATUS_ROUTE): (200, ["not", "an", "object"]),
        }
    )
    try:
        res_bad_push = set_battle_skip_config(BattleSkipConfig(), bridge_url=url_bad_json)
        assert res_bad_push.ok is False
        assert res_bad_push.status == "error"

        res_bad_status = get_battle_skip_status(bridge_url=url_bad_json)
        assert res_bad_status.ok is False
        assert res_bad_status.status == "error"
    finally:
        server_bad_json.shutdown()
        server_bad_json.server_close()

    # Network failure (unreachable closed port)
    dead_port = _free_closed_port()
    dead_url = f"http://127.0.0.1:{dead_port}"
    res_dead_push = set_battle_skip_config(BattleSkipConfig(), bridge_url=dead_url, timeout_sec=0.5)
    assert res_dead_push.ok is False
    assert res_dead_push.status == "unreachable"

    res_dead_status = get_battle_skip_status(bridge_url=dead_url, timeout_sec=0.5)
    assert res_dead_status.ok is False
    assert res_dead_status.status == "unreachable"
    assert res_dead_status.active_timescale is None
    assert res_dead_status.deferred_mode == ""
