"""Contract tests for native bridge instant-kill config push & status pull (B4)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
from typing import Any

import pytest

from limbud_assist.bridge import (
    INSTANT_KILL_CONFIG_ROUTE,
    INSTANT_KILL_DEFAULT_LEVEL_RATIO,
    INSTANT_KILL_DEFAULT_WARN_DAMAGE,
    INSTANT_KILL_HARD_MAX_DAMAGE,
    INSTANT_KILL_STATUS_ROUTE,
    InstantKillConfig,
    InstantKillConfigPushResult,
    InstantKillStatusResult,
    get_instant_kill_status,
    instant_kill_config_to_payload,
    set_instant_kill_config,
)


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _free_closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_stateful_instant_kill_bridge(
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

            if self.path == INSTANT_KILL_STATUS_ROUTE:
                if unsupported_code is not None:
                    self._send_json(unsupported_code, {"status": "not_found", "path": self.path})
                    return
                cfg = state["config"] or instant_kill_config_to_payload(InstantKillConfig())
                enabled = bool(cfg["enabled"])
                last_decision = {
                    "allowed": enabled,
                    "reason": "ok" if enabled else "disabled",
                }
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "config": cfg,
                        "hookInstalled": enabled,
                        "driftDetected": False,
                        "hitsObserved": 5 if enabled else 0,
                        "hitsBoosted": 3 if enabled else 0,
                        "hitsFailClosed": 1 if enabled else 0,
                        "lastDecision": last_decision,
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

            if self.path == INSTANT_KILL_CONFIG_ROUTE:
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


def test_instant_kill_config_defaults_and_valid_boundaries() -> None:
    cfg = InstantKillConfig()
    assert INSTANT_KILL_HARD_MAX_DAMAGE == 10000
    assert INSTANT_KILL_DEFAULT_WARN_DAMAGE == 2500
    assert INSTANT_KILL_DEFAULT_LEVEL_RATIO == 150.0

    assert cfg.enabled is False
    assert cfg.enemies_only is True
    assert cfg.respect_immortal is True
    assert cfg.require_in_battle is True
    assert cfg.fail_closed_on_drift is True
    assert cfg.fail_closed_on_detector is True
    assert cfg.warn_single_hit_damage == 2500
    assert type(cfg.warn_single_hit_damage) is int
    assert cfg.max_single_hit_damage == 10000
    assert type(cfg.max_single_hit_damage) is int
    assert cfg.max_single_hit_to_level_ratio == 150.0
    assert type(cfg.max_single_hit_to_level_ratio) is float

    # Accepts lower/upper int and float boundaries and normalizes int ratio to float
    bounded_min = InstantKillConfig(
        enabled=True,
        enemies_only=False,
        respect_immortal=False,
        require_in_battle=False,
        fail_closed_on_drift=False,
        fail_closed_on_detector=False,
        warn_single_hit_damage=1,
        max_single_hit_damage=1,
        max_single_hit_to_level_ratio=1,
    )
    assert bounded_min.warn_single_hit_damage == 1
    assert bounded_min.max_single_hit_damage == 1
    assert bounded_min.max_single_hit_to_level_ratio == 1.0
    assert type(bounded_min.max_single_hit_to_level_ratio) is float

    bounded_max = InstantKillConfig(
        warn_single_hit_damage=10000,
        max_single_hit_damage=10000,
        max_single_hit_to_level_ratio=500,
    )
    assert bounded_max.warn_single_hit_damage == 10000
    assert bounded_max.max_single_hit_damage == 10000
    assert bounded_max.max_single_hit_to_level_ratio == 500.0
    assert type(bounded_max.max_single_hit_to_level_ratio) is float

    sub_max = InstantKillConfig(warn_single_hit_damage=500, max_single_hit_damage=500)
    assert sub_max.warn_single_hit_damage == 500
    assert sub_max.max_single_hit_damage == 500


@pytest.mark.parametrize(
    "field_name",
    [
        "enabled",
        "enemies_only",
        "respect_immortal",
        "require_in_battle",
        "fail_closed_on_drift",
        "fail_closed_on_detector",
    ],
)
@pytest.mark.parametrize("bad_bool", [0, 1, "true", None, 1.0])
def test_instant_kill_config_rejects_non_bool_flags(field_name: str, bad_bool: Any) -> None:
    with pytest.raises(ValueError):
        InstantKillConfig(**{field_name: bad_bool})


@pytest.mark.parametrize(
    "bad_max",
    [True, False, 100.0, "1000", None, 0, -1, 10001],
)
def test_instant_kill_config_rejects_invalid_max_single_hit_damage(bad_max: Any) -> None:
    with pytest.raises(ValueError):
        InstantKillConfig(warn_single_hit_damage=1, max_single_hit_damage=bad_max)


@pytest.mark.parametrize(
    "bad_warn",
    [True, False, 100.0, "500", None, 0, -1, 10001],
)
def test_instant_kill_config_rejects_invalid_warn_single_hit_damage(bad_warn: Any) -> None:
    with pytest.raises(ValueError):
        InstantKillConfig(warn_single_hit_damage=bad_warn, max_single_hit_damage=10000)


def test_instant_kill_config_rejects_warn_above_max_single_hit_damage() -> None:
    with pytest.raises(ValueError):
        InstantKillConfig(warn_single_hit_damage=501, max_single_hit_damage=500)


@pytest.mark.parametrize(
    "bad_ratio",
    [True, False, "150.0", None, float("nan"), float("inf"), float("-inf"), 0.99, 0.0, -1.0, 500.01, 501.0],
)
def test_instant_kill_config_rejects_invalid_level_ratio(bad_ratio: Any) -> None:
    with pytest.raises(ValueError):
        InstantKillConfig(max_single_hit_to_level_ratio=bad_ratio)


def test_instant_kill_config_to_payload_keys_types_and_copy() -> None:
    cfg = InstantKillConfig(
        enabled=True,
        enemies_only=True,
        respect_immortal=False,
        require_in_battle=True,
        fail_closed_on_drift=False,
        fail_closed_on_detector=True,
        warn_single_hit_damage=1500,
        max_single_hit_damage=8000,
        max_single_hit_to_level_ratio=200,
    )
    payload = instant_kill_config_to_payload(cfg)

    assert set(payload.keys()) == {
        "enabled",
        "enemies_only",
        "respect_immortal",
        "require_in_battle",
        "fail_closed_on_drift",
        "fail_closed_on_detector",
        "warn_single_hit_damage",
        "max_single_hit_damage",
        "max_single_hit_to_level_ratio",
    }
    assert payload == {
        "enabled": True,
        "enemies_only": True,
        "respect_immortal": False,
        "require_in_battle": True,
        "fail_closed_on_drift": False,
        "fail_closed_on_detector": True,
        "warn_single_hit_damage": 1500,
        "max_single_hit_damage": 8000,
        "max_single_hit_to_level_ratio": 200.0,
    }
    assert type(payload["enabled"]) is bool
    assert type(payload["enemies_only"]) is bool
    assert type(payload["respect_immortal"]) is bool
    assert type(payload["require_in_battle"]) is bool
    assert type(payload["fail_closed_on_drift"]) is bool
    assert type(payload["fail_closed_on_detector"]) is bool
    assert type(payload["warn_single_hit_damage"]) is int
    assert type(payload["max_single_hit_damage"]) is int
    assert type(payload["max_single_hit_to_level_ratio"]) is float


def test_set_and_get_instant_kill_roundtrip() -> None:
    server, base_url, state = _start_stateful_instant_kill_bridge()
    try:
        cfg = InstantKillConfig(
            enabled=True,
            warn_single_hit_damage=2000,
            max_single_hit_damage=9000,
            max_single_hit_to_level_ratio=175.5,
        )
        push = set_instant_kill_config(cfg, bridge_url=base_url)
        assert isinstance(push, InstantKillConfigPushResult)
        assert push.ok is True
        assert push.status == "ok"
        assert push.config == instant_kill_config_to_payload(cfg)
        assert push.hook_installed is True
        assert push.drift_detected is False

        status = get_instant_kill_status(bridge_url=base_url)
        assert isinstance(status, InstantKillStatusResult)
        assert status.ok is True
        assert status.status == "ok"
        assert status.config == push.config
        assert status.hook_installed is True
        assert status.drift_detected is False
        assert status.hits_observed == 5
        assert status.hits_boosted == 3
        assert status.hits_fail_closed == 1
        assert status.last_decision == {"allowed": True, "reason": "ok"}

        assert [r[:2] for r in state["requests"]] == [
            ("POST", INSTANT_KILL_CONFIG_ROUTE),
            ("GET", INSTANT_KILL_STATUS_ROUTE),
        ]
    finally:
        server.shutdown()
        server.server_close()


def test_get_instant_kill_status_supports_snake_case_payload_keys() -> None:
    server, base_url, _ = _start_stateful_instant_kill_bridge(
        override_responses={
            ("POST", INSTANT_KILL_CONFIG_ROUTE): (
                200,
                {
                    "ok": True,
                    "config": instant_kill_config_to_payload(InstantKillConfig(enabled=True)),
                    "hook_installed": True,
                    "drift_detected": True,
                },
            ),
            ("GET", INSTANT_KILL_STATUS_ROUTE): (
                200,
                {
                    "ok": True,
                    "config": instant_kill_config_to_payload(InstantKillConfig(enabled=True)),
                    "hook_installed": True,
                    "drift_detected": True,
                    "hits_observed": 9,
                    "hits_boosted": 4,
                    "hits_fail_closed": 2,
                    "last_decision": {"allowed": False, "reason": "drift_detected"},
                },
            ),
        }
    )
    try:
        push = set_instant_kill_config(InstantKillConfig(enabled=True), bridge_url=base_url)
        assert push.ok is True
        assert push.hook_installed is True
        assert push.drift_detected is True

        status = get_instant_kill_status(bridge_url=base_url)
        assert status.ok is True
        assert status.hook_installed is True
        assert status.drift_detected is True
        assert status.hits_observed == 9
        assert status.hits_boosted == 4
        assert status.hits_fail_closed == 2
        assert status.last_decision == {"allowed": False, "reason": "drift_detected"}
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("http_code", [404, 405, 501])
def test_instant_kill_degraded_mode_unsupported_routes(http_code: int) -> None:
    server, base_url, _ = _start_stateful_instant_kill_bridge(unsupported_code=http_code)
    try:
        cfg = InstantKillConfig()
        push = set_instant_kill_config(cfg, bridge_url=base_url)
        assert push.ok is False
        assert push.status == "unsupported"
        assert push.config is None
        assert push.hook_installed is False
        assert push.drift_detected is False
        assert f"HTTP {http_code}" in push.message

        status = get_instant_kill_status(bridge_url=base_url)
        assert status.ok is False
        assert status.status == "unsupported"
        assert status.config is None
        assert status.hook_installed is False
        assert status.drift_detected is False
        assert status.hits_observed == 0
        assert status.hits_boosted == 0
        assert status.hits_fail_closed == 0
        assert status.last_decision is None
        assert f"HTTP {http_code}" in status.message
    finally:
        server.shutdown()
        server.server_close()


def test_instant_kill_error_handling_bad_request_server_error_invalid_json_unreachable_and_type_error() -> None:
    with pytest.raises(TypeError):
        instant_kill_config_to_payload({"enabled": False})  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        set_instant_kill_config("invalid")  # type: ignore[arg-type]

    # HTTP 400 on POST -> bad_request with detail; HTTP 400 on GET -> error
    server_400, url_400, _ = _start_stateful_instant_kill_bridge(
        override_responses={
            ("POST", INSTANT_KILL_CONFIG_ROUTE): (400, {"detail": "max_single_hit_damage out of range"}),
            ("GET", INSTANT_KILL_STATUS_ROUTE): (400, {"detail": "bad status request"}),
        }
    )
    try:
        res_400_push = set_instant_kill_config(InstantKillConfig(), bridge_url=url_400)
        assert res_400_push.ok is False
        assert res_400_push.status == "bad_request"
        assert res_400_push.config is None
        assert res_400_push.hook_installed is False
        assert res_400_push.drift_detected is False
        assert "max_single_hit_damage out of range" in res_400_push.message

        res_400_status = get_instant_kill_status(bridge_url=url_400)
        assert res_400_status.ok is False
        assert res_400_status.status == "error"
        assert res_400_status.config is None
        assert res_400_status.hook_installed is False
        assert res_400_status.drift_detected is False
        assert res_400_status.hits_observed == 0
        assert res_400_status.hits_boosted == 0
        assert res_400_status.hits_fail_closed == 0
        assert res_400_status.last_decision is None
        assert "HTTP 400" in res_400_status.message
    finally:
        server_400.shutdown()
        server_400.server_close()

    # HTTP 500 error
    server_500, url_500, _ = _start_stateful_instant_kill_bridge(
        override_responses={
            ("POST", INSTANT_KILL_CONFIG_ROUTE): (500, {"error": "boom"}),
            ("GET", INSTANT_KILL_STATUS_ROUTE): (500, {"error": "boom"}),
        }
    )
    try:
        res_500_push = set_instant_kill_config(InstantKillConfig(), bridge_url=url_500)
        assert res_500_push.ok is False
        assert res_500_push.status == "error"
        assert "HTTP 500" in res_500_push.message

        res_500_status = get_instant_kill_status(bridge_url=url_500)
        assert res_500_status.ok is False
        assert res_500_status.status == "error"
        assert "HTTP 500" in res_500_status.message
    finally:
        server_500.shutdown()
        server_500.server_close()

    # Invalid JSON & non-object JSON
    server_bad_json, url_bad_json, _ = _start_stateful_instant_kill_bridge(
        override_responses={
            ("POST", INSTANT_KILL_CONFIG_ROUTE): (200, "not-valid-json"),
            ("GET", INSTANT_KILL_STATUS_ROUTE): (200, ["not", "an", "object"]),
        }
    )
    try:
        res_bad_push = set_instant_kill_config(InstantKillConfig(), bridge_url=url_bad_json)
        assert res_bad_push.ok is False
        assert res_bad_push.status == "error"

        res_bad_status = get_instant_kill_status(bridge_url=url_bad_json)
        assert res_bad_status.ok is False
        assert res_bad_status.status == "error"
    finally:
        server_bad_json.shutdown()
        server_bad_json.server_close()

    # Network failure (unreachable closed port)
    dead_port = _free_closed_port()
    dead_url = f"http://127.0.0.1:{dead_port}"
    res_dead_push = set_instant_kill_config(InstantKillConfig(), bridge_url=dead_url, timeout_sec=0.5)
    assert res_dead_push.ok is False
    assert res_dead_push.status == "unreachable"

    res_dead_status = get_instant_kill_status(bridge_url=dead_url, timeout_sec=0.5)
    assert res_dead_status.ok is False
    assert res_dead_status.status == "unreachable"
    assert res_dead_status.hook_installed is False
    assert res_dead_status.drift_detected is False
    assert res_dead_status.hits_observed == 0
    assert res_dead_status.hits_boosted == 0
    assert res_dead_status.hits_fail_closed == 0
    assert res_dead_status.last_decision is None
