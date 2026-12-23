from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
from typing import Any

import pytest

from limbud_assist.bridge import (
    BridgeBusyError,
    BridgeError,
    DirectBridgeClient,
    DryRunBridgeClient,
    SpeedHackTrippedError,
)
from limbud_assist.logging_setup import AssistLogger


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _start_mock_bridge(
    routes: dict[tuple[str, str], tuple[int, Any]],
) -> tuple[_ReusableThreadingHTTPServer, str, list[tuple[str, str, Any]]]:
    recorded: list[tuple[str, str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _handle(self, method: str) -> None:
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw_body = self.rfile.read(length) if length > 0 else b""
            parsed_body: Any = None
            if raw_body:
                parsed_body = json.loads(raw_body.decode("utf-8"))
            recorded.append((method, self.path, parsed_body))

            entry = routes.get((method, self.path))
            if entry is None:
                status = 404
                payload: Any = {"status": "not_found", "path": self.path}
            else:
                status, payload = entry

            if isinstance(payload, (dict, list)):
                encoded = json.dumps(payload).encode("utf-8")
                content_type = "application/json; charset=utf-8"
            else:
                encoded = str(payload).encode("utf-8")
                content_type = "text/plain; charset=utf-8"

            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self) -> None:  # noqa: N802
            self._handle("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._handle("POST")

    server = _ReusableThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}", recorded


def _free_closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_direct_bridge_read_endpoints() -> None:
    routes = {
        ("GET", "/health"): (
            200,
            {
                "status": "ok",
                "components": {"speedHackDetector": {"isCheatDetected": False}},
            },
        ),
        ("GET", "/account"): (200, {"stamina": 120, "modules": 15}),
        ("GET", "/roster"): (200, {"personalities": [{"id": 10101}], "formations": []}),
        ("GET", "/ui"): (200, {"activePanels": ["MainUIScene"], "buttons": []}),
        ("GET", "/mirror/state"): (200, {"floor": 1, "cost": 250}),
        ("GET", "/battle/state"): (200, {"phase": "WAIT_COMMAND", "round": 1}),
        ("GET", "/static/mirror"): (200, {"egoGifts": [], "themePacks": []}),
    }
    server, base_url, recorded = _start_mock_bridge(routes)
    client = DirectBridgeClient(base_url=base_url, timeout=2.0)
    try:
        assert client.get_health()["status"] == "ok"
        assert client.get_account()["stamina"] == 120
        assert client.get_roster()["personalities"][0]["id"] == 10101
        assert client.get_ui()["activePanels"] == ["MainUIScene"]
        assert client.get_mirror_state()["floor"] == 1
        assert client.get_battle_state()["phase"] == "WAIT_COMMAND"
        assert client.get_static_mirror()["egoGifts"] == []

        assert [(m, p) for m, p, _ in recorded] == [
            ("GET", "/health"),
            ("GET", "/account"),
            ("GET", "/roster"),
            ("GET", "/ui"),
            ("GET", "/mirror/state"),
            ("GET", "/battle/state"),
            ("GET", "/static/mirror"),
        ]
    finally:
        client.close()
        server.shutdown()
        server.server_close()


def test_direct_bridge_write_endpoints_and_payloads() -> None:
    routes = {
        ("POST", "/time/scale"): (200, {"status": "ok", "targetCoefficient": 2.5}),
        ("POST", "/time/reset"): (200, {"status": "ok", "targetCoefficient": 1.0}),
        ("POST", "/ui/click"): (200, {"ok": True, "clicked": True}),
        ("POST", "/ui/click_button"): (200, {"ok": True, "clicked": True}),
        ("POST", "/battle/auto"): (200, {"ok": True, "mode": "win_rate"}),
        ("POST", "/battle/action"): (200, {"ok": True, "action": "defend"}),
    }
    server, base_url, recorded = _start_mock_bridge(routes)
    client = DirectBridgeClient(base_url=base_url, timeout=2.0)
    try:
        assert client.set_speed(2.5)["targetCoefficient"] == 2.5
        assert client.reset_speed()["targetCoefficient"] == 1.0
        assert client.click(120, 340)["clicked"] is True
        assert client.click_button(path="Canvas/Btn", text="Enter", fallback_x=10, fallback_y=20)["clicked"] is True
        assert client.battle_auto("win_rate", start_battle=True)["mode"] == "win_rate"
        assert (
            client.battle_action(
                "defend",
                sinner_id=3,
                slot_index=1,
                target_unit_id=10,
                target_part_id=2,
                ego_id=20301,
            )["action"]
            == "defend"
        )

        assert recorded == [
            ("POST", "/time/scale", {"scale": 2.5}),
            ("POST", "/time/reset", {}),
            ("POST", "/ui/click", {"x": 120, "y": 340}),
            ("POST", "/ui/click_button", {"path": "Canvas/Btn", "text": "Enter", "fallbackX": 10, "fallbackY": 20}),
            ("POST", "/battle/auto", {"mode": "win_rate", "startBattle": True}),
            (
                "POST",
                "/battle/action",
                {
                    "action": "defend",
                    "sinnerId": 3,
                    "slotIndex": 1,
                    "targetUnitId": 10,
                    "targetPartId": 2,
                    "egoId": 20301,
                },
            ),
        ]
    finally:
        client.close()
        server.shutdown()
        server.server_close()


def test_assert_actk_safe_trips_and_resets_speed() -> None:
    routes = {
        ("GET", "/health"): (
            200,
            {
                "status": "ok",
                "components": {"speedHackDetector": {"isCheatDetected": True}},
            },
        ),
        ("POST", "/time/reset"): (200, {"status": "ok", "targetCoefficient": 1.0}),
    }
    logs: list[str] = []
    logger = AssistLogger(on_line=logs.append)
    server, base_url, recorded = _start_mock_bridge(routes)
    client = DirectBridgeClient(base_url=base_url, timeout=2.0, logger=logger)
    try:
        clean = {"components": {"speedHackDetector": {"isCheatDetected": False}}}
        assert client.assert_actk_safe(clean) == clean
        assert recorded == []

        with pytest.raises(SpeedHackTrippedError):
            client.assert_actk_safe()

        assert recorded == [
            ("GET", "/health", None),
            ("POST", "/time/reset", {}),
        ]
        assert any("[Bridge]" in line and "[ERROR]" in line for line in logs)
    finally:
        client.close()
        server.shutdown()
        server.server_close()


def test_bridge_error_on_unreachable_and_http_failure() -> None:
    logs: list[str] = []
    logger = AssistLogger(on_line=logs.append)
    dead_port = _free_closed_port()
    dead_client = DirectBridgeClient(base_url=f"http://127.0.0.1:{dead_port}", timeout=0.5, logger=logger)
    try:
        with pytest.raises(BridgeError):
            dead_client.get_health()
        assert any("[Bridge]" in line and "[ERROR]" in line for line in logs)
    finally:
        dead_client.close()

    server, base_url, _ = _start_mock_bridge({("GET", "/health"): (500, {"status": "error", "detail": "boom"})})
    client = DirectBridgeClient(base_url=base_url, timeout=2.0)
    try:
        with pytest.raises(BridgeError):
            client.get_health()
    finally:
        client.close()
        server.shutdown()
        server.server_close()


def test_bridge_error_on_timeout_and_invalid_json() -> None:
    gate = threading.Event()

    class SlowOrBadHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/slow":
                gate.wait(timeout=2.0)
                body = b"{}"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass
                return
            body = b"not-json"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

    server = _ReusableThreadingHTTPServer(("127.0.0.1", 0), SlowOrBadHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    client = DirectBridgeClient(base_url=f"http://{host}:{port}", timeout=0.1)
    try:
        with pytest.raises(BridgeError):
            client._request("GET", "/slow")
        with pytest.raises(BridgeError):
            client.get_health()
    finally:
        gate.set()
        client.close()
        server.shutdown()
        server.server_close()


def test_dry_run_client_forwards_reads_and_blocks_all_posts() -> None:
    routes = {
        ("GET", "/health"): (
            200,
            {
                "status": "ok",
                "components": {"speedHackDetector": {"isCheatDetected": False}},
            },
        ),
        ("GET", "/mirror/state"): (200, {"floor": 2, "nodes": []}),
    }
    logs: list[str] = []
    logger = AssistLogger(on_line=logs.append)
    server, base_url, recorded = _start_mock_bridge(routes)
    inner = DirectBridgeClient(base_url=base_url, timeout=2.0, logger=logger)
    dry = DryRunBridgeClient(inner=inner, logger=logger)
    try:
        assert dry.get_health()["status"] == "ok"
        assert dry.get_mirror_state()["floor"] == 2
        assert dry.assert_actk_safe()["status"] == "ok"

        res_speed = dry.set_speed(4.0)
        res_reset = dry.reset_speed()
        res_click = dry.click(100, 200)
        res_btn = dry.click_button(path="Canvas/Play", text="Play")
        res_auto = dry.battle_auto("damage", start_battle=True)
        res_action = dry.battle_action("defend", sinner_id=2, slot_index=0)

        for res in (res_speed, res_reset, res_click, res_btn, res_auto, res_action):
            assert res["ok"] is True
            assert res["dry_run"] is True

        assert all(method == "GET" for method, _, _ in recorded)
        assert len([line for line in logs if "[DryRun]" in line]) == 6

        tripped_health = {"components": {"speedHackDetector": {"isCheatDetected": True}}}
        with pytest.raises(SpeedHackTrippedError):
            dry.assert_actk_safe(tripped_health)
        assert all(method == "GET" for method, _, _ in recorded)
    finally:
        dry.close()
        server.shutdown()
        server.server_close()


def test_bridge_busy_503_get_retries_and_select_mirror_theme() -> None:
    attempts = {"ui": 0}
    recorded: list[tuple[str, str, Any]] = []

    class BusyHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send(self, code: int, payload: Any) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            recorded.append(("GET", self.path, None))
            if self.path == "/ui":
                attempts["ui"] += 1
                if attempts["ui"] < 3:
                    self._send(503, {"status": "unavailable", "reason": "timeout"})
                    return
                self._send(200, {"available": True, "scene": "MainUIScene"})
                return
            self._send(503, {"status": "unavailable", "reason": "queue_full"})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0") or "0")
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else None
            recorded.append(("POST", self.path, body))
            if self.path == "/ui/click_button":
                self._send(503, {"status": "unavailable", "reason": "timeout"})
                return
            if self.path == "/mirror/select_theme":
                self._send(200, {"ok": True, "index": body["index"], "themeId": body["themeId"]})
                return
            if self.path == "/mirror/advance_event":
                self._send(200, {"ok": True, "sceneState": "MirrorDungeon", "method": "ChoiceEventController"})
                return
            self._send(200, {"ok": True})

    server = _ReusableThreadingHTTPServer(("127.0.0.1", 0), BusyHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    client = DirectBridgeClient(base_url=f"http://{host}:{port}", timeout=2.0, retry_503_delay_sec=0.0)
    dry = DryRunBridgeClient(inner=client)
    try:
        # GET /ui succeeds on 3rd attempt after two 503 responses
        ui = client.get_ui()
        assert ui["scene"] == "MainUIScene"
        assert attempts["ui"] == 3

        # Persistent 503 on GET raises BridgeBusyError after retries
        with pytest.raises(BridgeBusyError):
            client.get_mirror_state()

        # POST 503 does not retry and raises BridgeBusyError immediately
        post_before = len([r for r in recorded if r[0] == "POST"])
        with pytest.raises(BridgeBusyError):
            client.click_button(path="X", target_x=10, target_y=20)
        post_after = len([r for r in recorded if r[0] == "POST"])
        assert post_after - post_before == 1
        assert recorded[-1][2] == {"path": "X", "text": "", "fallbackX": 0, "fallbackY": 0, "targetX": 10, "targetY": 20}

        # POST /mirror/select_theme works on Direct and logs on DryRun
        res_theme = client.select_mirror_theme(2, 502)
        assert res_theme == {"ok": True, "index": 2, "themeId": 502}
        dry_theme = dry.select_mirror_theme(1, 501)
        assert dry_theme["ok"] is True and dry_theme["dry_run"] is True

        # POST /mirror/advance_event works on Direct and logs on DryRun
        res_adv = client.advance_choice_event()
        assert res_adv["ok"] is True and res_adv["sceneState"] == "MirrorDungeon"
        dry_adv = dry.advance_choice_event()
        assert dry_adv["ok"] is True and dry_adv["dry_run"] is True
    finally:
        dry.close()
        server.shutdown()
        server.server_close()


def test_direct_bridge_get_timeout_retries_and_raises_bridge_busy_error(monkeypatch: Any) -> None:
    import requests as req_lib

    import limbud_assist.bridge.client as client_mod

    slept: list[float] = []
    monkeypatch.setattr(client_mod.time, "sleep", lambda sec: slept.append(float(sec)))

    logs: list[str] = []
    client = DirectBridgeClient(
        base_url="http://127.0.0.1:8767",
        timeout=0.5,
        logger=AssistLogger(on_line=logs.append),
        retry_503_delay_sec=0.25,
    )
    try:
        # 1. GET Timeout retries 3 times with backoff and succeeds on 3rd attempt
        attempts = {"count": 0}

        class FakeResp:
            status_code = 200
            text = '{"status": "ok"}'

            @staticmethod
            def json() -> dict[str, Any]:
                return {"status": "ok"}

        def fake_request_recover(method: str, url: str, **_: Any) -> FakeResp:
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise req_lib.ReadTimeout("Read timed out. (read timeout=3.0)")
            return FakeResp()

        monkeypatch.setattr(client._session, "request", fake_request_recover)
        assert client.get_health() == {"status": "ok"}
        assert attempts["count"] == 3
        assert slept == [0.25, 0.5]

        # 2. Persistent GET Timeout raises BridgeBusyError after 3 attempts
        slept.clear()
        attempts["count"] = 0

        def fake_request_always_timeout(method: str, url: str, **_: Any) -> FakeResp:
            attempts["count"] += 1
            raise req_lib.ReadTimeout("Read timed out. (read timeout=3.0)")

        monkeypatch.setattr(client._session, "request", fake_request_always_timeout)
        with pytest.raises(BridgeBusyError, match="Read timed out"):
            client.get_health()
        assert attempts["count"] == 3
        assert slept == [0.25, 0.5]

        # 3. ConnectionError still raises BridgeError (NOT BridgeBusyError) immediately without retries
        slept.clear()
        attempts["count"] = 0

        def fake_request_conn_err(method: str, url: str, **_: Any) -> FakeResp:
            attempts["count"] += 1
            raise req_lib.ConnectionError("Connection refused")

        monkeypatch.setattr(client._session, "request", fake_request_conn_err)
        with pytest.raises(BridgeError) as exc_info:
            client.get_health()
        assert not isinstance(exc_info.value, BridgeBusyError)
        assert attempts["count"] == 1
        assert slept == []

        # 4. POST Timeout does NOT retry and raises BridgeError (NOT BridgeBusyError)
        slept.clear()
        attempts["count"] = 0
        monkeypatch.setattr(client._session, "request", fake_request_always_timeout)
        with pytest.raises(BridgeError) as post_exc:
            client.click_button(path="X")
        assert not isinstance(post_exc.value, BridgeBusyError)
        assert attempts["count"] == 1
        assert slept == []
    finally:
        client.close()
