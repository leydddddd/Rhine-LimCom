"""Contract tests for native bridge clash-dominance config push & status pull (D2)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
from typing import Any

import pytest

from limbud_assist.bridge import (
    CLASH_DOMINANCE_CONFIG_ROUTE,
    CLASH_DOMINANCE_DEFAULT_MARGIN,
    CLASH_DOMINANCE_HARD_MAX_POWER,
    CLASH_DOMINANCE_MAX_MARGIN,
    CLASH_DOMINANCE_STATUS_ROUTE,
    ClashDominanceConfig,
    ClashDominanceConfigPushResult,
    ClashDominanceStatusResult,
    clash_dominance_config_to_payload,
    get_clash_dominance_status,
    set_clash_dominance_config,
)


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _free_closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_stateful_clash_dominance_bridge(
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

            if self.path == CLASH_DOMINANCE_STATUS_ROUTE:
                if unsupported_code is not None:
                    self._send_json(unsupported_code, {"status": "not_found", "path": self.path})
                    return
                cfg = state["config"] or clash_dominance_config_to_payload(ClashDominanceConfig())
                enabled = bool(cfg["enabled"])
                last_decision = {
                    "active": enabled,
                    "effective_power": 25 if enabled else 10,
                    "applied_cap": int(cfg["max_power_cap"]) if enabled else 0,
                    "margin_used": int(cfg["min_margin"]) if enabled else 0,
                    "state": "active" if enabled else "disabled",
                    "guard_blocked": "" if enabled else "A:flag_disabled",
                    "failed_guards": [] if enabled else ["A:flag_disabled"],
                }
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "config": cfg,
                        "hookInstalled": enabled,
                        "driftDetected": False,
                        "clashesObserved": 7 if enabled else 0,
                        "clashesOverridden": 5 if enabled else 0,
                        "clashesFailClosed": 1 if enabled else 0,
                        "lastDecision": last_decision,
                        "driftDetails": "",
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

            if self.path == CLASH_DOMINANCE_CONFIG_ROUTE:
                if unsupported_code is not None:
                    self._send_json(unsupported_code, {"status": "not_found", "path": self.path})
                    return
                state["config"] = dict(parsed_body)
                enabled = bool(parsed_body["enabled"])
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "config": dict(parsed_body),
                        "hookInstalled": enabled,
                        "driftDetected": False,
                    },
                )
                return

            self._send_json(404, {"status": "not_found", "path": self.path})

    server = _ReusableThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}", state


def test_clash_dominance_config_defaults_and_valid_boundaries() -> None:
    cfg = ClashDominanceConfig()
    assert CLASH_DOMINANCE_HARD_MAX_POWER == 99
    assert CLASH_DOMINANCE_DEFAULT_MARGIN == 5
    assert CLASH_DOMINANCE_MAX_MARGIN == 20

    assert cfg.enabled is False
    assert cfg.players_only is True
    assert cfg.require_in_battle is True
    assert cfg.fail_closed_on_drift is True
    assert cfg.fail_closed_on_detector is True
    assert cfg.min_margin == 5
    assert type(cfg.min_margin) is int
    assert cfg.max_power_cap == 99
    assert type(cfg.max_power_cap) is int

    bounded_min = ClashDominanceConfig(
        enabled=True,
        players_only=False,
        require_in_battle=False,
        fail_closed_on_drift=False,
        fail_closed_on_detector=False,
        min_margin=1,
        max_power_cap=1,
    )
    assert bounded_min.min_margin == 1
    assert type(bounded_min.min_margin) is int
    assert bounded_min.max_power_cap == 1
    assert type(bounded_min.max_power_cap) is int

    bounded_max = ClashDominanceConfig(
        min_margin=20,
        max_power_cap=99,
    )
    assert bounded_max.min_margin == 20
    assert bounded_max.max_power_cap == 99


@pytest.mark.parametrize(
    "field_name",
    [
        "enabled",
        "players_only",
        "require_in_battle",
        "fail_closed_on_drift",
        "fail_closed_on_detector",
    ],
)
@pytest.mark.parametrize("bad_bool", [0, 1, "true", None, 1.0])
def test_clash_dominance_config_rejects_non_bool_flags(field_name: str, bad_bool: Any) -> None:
    with pytest.raises(ValueError):
        ClashDominanceConfig(**{field_name: bad_bool})


@pytest.mark.parametrize(
    "bad_margin",
    [True, False, 5.0, "5", None, 0, -1, 21],
)
def test_clash_dominance_config_rejects_invalid_min_margin(bad_margin: Any) -> None:
    with pytest.raises(ValueError):
        ClashDominanceConfig(min_margin=bad_margin)


@pytest.mark.parametrize(
    "bad_cap",
    [True, False, 50.0, "99", None, 0, -1, 100],
)
def test_clash_dominance_config_rejects_invalid_max_power_cap(bad_cap: Any) -> None:
    with pytest.raises(ValueError):
        ClashDominanceConfig(max_power_cap=bad_cap)


def test_clash_dominance_config_to_payload_keys_types_and_copy() -> None:
    cfg = ClashDominanceConfig(
        enabled=True,
        players_only=False,
        require_in_battle=True,
        fail_closed_on_drift=False,
        fail_closed_on_detector=True,
        min_margin=8,
        max_power_cap=75,
    )
    payload = clash_dominance_config_to_payload(cfg)

    assert set(payload.keys()) == {
        "enabled",
        "players_only",
        "require_in_battle",
        "fail_closed_on_drift",
        "fail_closed_on_detector",
        "min_margin",
        "max_power_cap",
    }
    assert payload == {
        "enabled": True,
        "players_only": False,
        "require_in_battle": True,
        "fail_closed_on_drift": False,
        "fail_closed_on_detector": True,
        "min_margin": 8,
        "max_power_cap": 75,
    }
    assert type(payload["enabled"]) is bool
    assert type(payload["players_only"]) is bool
    assert type(payload["require_in_battle"]) is bool
    assert type(payload["fail_closed_on_drift"]) is bool
    assert type(payload["fail_closed_on_detector"]) is bool
    assert type(payload["min_margin"]) is int
    assert type(payload["max_power_cap"]) is int

    # Fresh copy isolation
    payload["min_margin"] = 19
    assert cfg.min_margin == 8
    assert clash_dominance_config_to_payload(cfg)["min_margin"] == 8


def test_set_and_get_clash_dominance_roundtrip() -> None:
    server, base_url, state = _start_stateful_clash_dominance_bridge()
    try:
        cfg = ClashDominanceConfig(
            enabled=True,
            min_margin=7,
            max_power_cap=85,
        )
        push = set_clash_dominance_config(cfg, bridge_url=base_url)
        assert isinstance(push, ClashDominanceConfigPushResult)
        assert push.ok is True
        assert push.status == "ok"
        assert push.config == clash_dominance_config_to_payload(cfg)
        assert push.hook_installed is True
        assert push.drift_detected is False

        status = get_clash_dominance_status(bridge_url=base_url)
        assert isinstance(status, ClashDominanceStatusResult)
        assert status.ok is True
        assert status.status == "ok"
        assert status.config == push.config
        assert status.hook_installed is True
        assert status.drift_detected is False
        assert status.clashes_observed == 7
        assert status.clashes_overridden == 5
        assert status.clashes_fail_closed == 1
        assert status.last_decision == {
            "active": True,
            "effective_power": 25,
            "applied_cap": 85,
            "margin_used": 7,
            "state": "active",
            "guard_blocked": "",
            "failed_guards": [],
        }
        assert status.drift_details == ""

        assert [r[:2] for r in state["requests"]] == [
            ("POST", CLASH_DOMINANCE_CONFIG_ROUTE),
            ("GET", CLASH_DOMINANCE_STATUS_ROUTE),
        ]
    finally:
        server.shutdown()
        server.server_close()


def test_get_clash_dominance_status_supports_snake_case_payload_keys() -> None:
    server, base_url, _ = _start_stateful_clash_dominance_bridge(
        override_responses={
            ("POST", CLASH_DOMINANCE_CONFIG_ROUTE): (
                200,
                {
                    "ok": True,
                    "config": clash_dominance_config_to_payload(ClashDominanceConfig(enabled=True)),
                    "hook_installed": True,
                    "drift_detected": True,
                },
            ),
            ("GET", CLASH_DOMINANCE_STATUS_ROUTE): (
                200,
                {
                    "ok": True,
                    "config": clash_dominance_config_to_payload(ClashDominanceConfig(enabled=True)),
                    "hook_installed": True,
                    "drift_detected": True,
                    "clashes_observed": 12,
                    "clashes_overridden": 9,
                    "clashes_fail_closed": 3,
                    "last_decision": {"active": False, "state": "fail_closed", "guard_blocked": "C:drift_detected"},
                    "drift_details": "prologue mismatch on ClashHook",
                },
            ),
        }
    )
    try:
        push = set_clash_dominance_config(ClashDominanceConfig(enabled=True), bridge_url=base_url)
        assert push.ok is True
        assert push.hook_installed is True
        assert push.drift_detected is True

        status = get_clash_dominance_status(bridge_url=base_url)
        assert status.ok is True
        assert status.hook_installed is True
        assert status.drift_detected is True
        assert status.clashes_observed == 12
        assert status.clashes_overridden == 9
        assert status.clashes_fail_closed == 3
        assert status.last_decision == {
            "active": False,
            "state": "fail_closed",
            "guard_blocked": "C:drift_detected",
        }
        assert status.drift_details == "prologue mismatch on ClashHook"
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("http_code", [404, 405, 501])
def test_clash_dominance_degraded_mode_unsupported_routes(http_code: int) -> None:
    server, base_url, _ = _start_stateful_clash_dominance_bridge(unsupported_code=http_code)
    try:
        cfg = ClashDominanceConfig()
        push = set_clash_dominance_config(cfg, bridge_url=base_url)
        assert push.ok is False
        assert push.status == "unsupported"
        assert push.config is None
        assert push.hook_installed is False
        assert push.drift_detected is False
        assert f"HTTP {http_code}" in push.message

        status = get_clash_dominance_status(bridge_url=base_url)
        assert status.ok is False
        assert status.status == "unsupported"
        assert status.config is None
        assert status.hook_installed is False
        assert status.drift_detected is False
        assert status.clashes_observed == 0
        assert status.clashes_overridden == 0
        assert status.clashes_fail_closed == 0
        assert status.last_decision is None
        assert status.drift_details == ""
        assert f"HTTP {http_code}" in status.message
    finally:
        server.shutdown()
        server.server_close()


def test_clash_dominance_error_handling_bad_request_server_error_invalid_json_unreachable_and_type_error() -> None:
    with pytest.raises(TypeError):
        clash_dominance_config_to_payload({"enabled": False})  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        set_clash_dominance_config("invalid")  # type: ignore[arg-type]

    # HTTP 400 on POST -> bad_request with detail; HTTP 400 on GET -> error
    server_400, url_400, _ = _start_stateful_clash_dominance_bridge(
        override_responses={
            ("POST", CLASH_DOMINANCE_CONFIG_ROUTE): (400, {"detail": "min_margin out of range"}),
            ("GET", CLASH_DOMINANCE_STATUS_ROUTE): (400, {"detail": "bad status request"}),
        }
    )
    try:
        res_400_push = set_clash_dominance_config(ClashDominanceConfig(), bridge_url=url_400)
        assert res_400_push.ok is False
        assert res_400_push.status == "bad_request"
        assert res_400_push.config is None
        assert res_400_push.hook_installed is False
        assert res_400_push.drift_detected is False
        assert "min_margin out of range" in res_400_push.message

        res_400_status = get_clash_dominance_status(bridge_url=url_400)
        assert res_400_status.ok is False
        assert res_400_status.status == "error"
        assert res_400_status.config is None
        assert res_400_status.hook_installed is False
        assert res_400_status.drift_detected is False
        assert res_400_status.clashes_observed == 0
        assert res_400_status.clashes_overridden == 0
        assert res_400_status.clashes_fail_closed == 0
        assert res_400_status.last_decision is None
        assert res_400_status.drift_details == ""
        assert "HTTP 400" in res_400_status.message
    finally:
        server_400.shutdown()
        server_400.server_close()

    # HTTP 500 error
    server_500, url_500, _ = _start_stateful_clash_dominance_bridge(
        override_responses={
            ("POST", CLASH_DOMINANCE_CONFIG_ROUTE): (500, {"error": "boom"}),
            ("GET", CLASH_DOMINANCE_STATUS_ROUTE): (500, {"error": "boom"}),
        }
    )
    try:
        res_500_push = set_clash_dominance_config(ClashDominanceConfig(), bridge_url=url_500)
        assert res_500_push.ok is False
        assert res_500_push.status == "error"
        assert "HTTP 500" in res_500_push.message

        res_500_status = get_clash_dominance_status(bridge_url=url_500)
        assert res_500_status.ok is False
        assert res_500_status.status == "error"
        assert "HTTP 500" in res_500_status.message
    finally:
        server_500.shutdown()
        server_500.server_close()

    # Invalid JSON & non-object JSON
    server_bad_json, url_bad_json, _ = _start_stateful_clash_dominance_bridge(
        override_responses={
            ("POST", CLASH_DOMINANCE_CONFIG_ROUTE): (200, "not-valid-json"),
            ("GET", CLASH_DOMINANCE_STATUS_ROUTE): (200, ["not", "an", "object"]),
        }
    )
    try:
        res_bad_push = set_clash_dominance_config(ClashDominanceConfig(), bridge_url=url_bad_json)
        assert res_bad_push.ok is False
        assert res_bad_push.status == "error"

        res_bad_status = get_clash_dominance_status(bridge_url=url_bad_json)
        assert res_bad_status.ok is False
        assert res_bad_status.status == "error"
    finally:
        server_bad_json.shutdown()
        server_bad_json.server_close()

    # Network failure (unreachable closed port)
    dead_port = _free_closed_port()
    dead_url = f"http://127.0.0.1:{dead_port}"
    res_dead_push = set_clash_dominance_config(ClashDominanceConfig(), bridge_url=dead_url, timeout_sec=0.5)
    assert res_dead_push.ok is False
    assert res_dead_push.status == "unreachable"

    res_dead_status = get_clash_dominance_status(bridge_url=dead_url, timeout_sec=0.5)
    assert res_dead_status.ok is False
    assert res_dead_status.status == "unreachable"
    assert res_dead_status.hook_installed is False
    assert res_dead_status.drift_detected is False
    assert res_dead_status.clashes_observed == 0
    assert res_dead_status.clashes_overridden == 0
    assert res_dead_status.clashes_fail_closed == 0
    assert res_dead_status.last_decision is None
    assert res_dead_status.drift_details == ""
