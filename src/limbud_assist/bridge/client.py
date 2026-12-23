"""HTTP client and read-only dry-run wrapper for the LimbudBridge plugin."""

from __future__ import annotations

import time
from typing import Any

import requests

from limbud_assist.logging_setup import AssistLogger


class BridgeError(RuntimeError):
    """Raised when the Direct Bridge HTTP endpoint fails or returns invalid data."""


class BridgeBusyError(BridgeError):
    """Raised when the Direct Bridge returns HTTP 503 (scene load or UI transition)."""


class SpeedHackTrippedError(BridgeError):
    """Raised when ACTk SpeedHackDetector reports isCheatDetected == True."""


def _is_speed_hack_tripped(health: dict[str, Any]) -> bool:
    components = health.get("components")
    if not isinstance(components, dict):
        return False
    detector = components.get("speedHackDetector")
    if not isinstance(detector, dict):
        return False
    return bool(detector.get("isCheatDetected", False))


class DirectBridgeClient:
    """Synchronous HTTP client talking to LimbudBridge on loopback."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8767",
        timeout: float = 3.0,
        logger: AssistLogger | None = None,
        retry_503_delay_sec: float = 0.35,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        self._logger = logger
        self.retry_503_delay_sec = max(0.0, float(retry_503_delay_sec))
        self._session = requests.Session()

    def __enter__(self) -> DirectBridgeClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP session and connection pool."""
        self._session.close()

    def _log_error(self, message: str) -> None:
        if self._logger is not None:
            self._logger.error("Bridge", message)

    def _request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        is_get = method.upper() == "GET"
        max_attempts = 3 if is_get else 1

        response: requests.Response | None = None
        for attempt in range(max_attempts):
            try:
                response = self._session.request(
                    method,
                    url,
                    json=json_body,
                    timeout=self.timeout,
                )
            except requests.Timeout as exc:
                if is_get and attempt + 1 < max_attempts:
                    delay = self.retry_503_delay_sec * (2**attempt)
                    if delay > 0.0:
                        time.sleep(delay)
                    continue
                msg = f"{method} {path} failed: {exc}"
                self._log_error(msg)
                if is_get:
                    raise BridgeBusyError(msg) from exc
                raise BridgeError(msg) from exc
            except requests.RequestException as exc:
                msg = f"{method} {path} failed: {exc}"
                self._log_error(msg)
                raise BridgeError(msg) from exc

            if response.status_code == 503 and attempt + 1 < max_attempts:
                delay = self.retry_503_delay_sec * (2**attempt)
                if delay > 0.0:
                    time.sleep(delay)
                continue
            break

        assert response is not None
        if response.status_code == 503:
            detail = response.text.strip()
            msg = f"{method} {path} returned HTTP 503: {detail}"
            self._log_error(msg)
            raise BridgeBusyError(msg)

        if response.status_code >= 400:
            detail = response.text.strip()
            msg = f"{method} {path} returned HTTP {response.status_code}: {detail}"
            self._log_error(msg)
            raise BridgeError(msg)

        try:
            payload = response.json()
        except ValueError as exc:
            msg = f"{method} {path} returned invalid JSON: {exc}"
            self._log_error(msg)
            raise BridgeError(msg) from exc

        if not isinstance(payload, dict):
            msg = f"{method} {path} returned non-object JSON payload"
            self._log_error(msg)
            raise BridgeError(msg)
        return payload

    def get_health(self) -> dict[str, Any]:
        """Fetch bridge, Unity scene, TimeManager, and ACTk detector health (`GET /health`)."""
        return self._request("GET", "/health")

    def get_account(self) -> dict[str, Any]:
        """Fetch live account currencies, stamina, BP, mail, and MD bonus status (`GET /account`)."""
        return self._request("GET", "/account")

    def get_roster(self) -> dict[str, Any]:
        """Fetch owned Personalities, EGOs, and saved Formations (`GET /roster`)."""
        return self._request("GET", "/roster")

    def get_ui(self) -> dict[str, Any]:
        """Fetch active panels and interactable UI buttons (`GET /ui`)."""
        return self._request("GET", "/ui")

    def get_mirror_state(self) -> dict[str, Any]:
        """Fetch active Mirror Dungeon state, DAG map, shop, and event data (`GET /mirror/state`)."""
        return self._request("GET", "/mirror/state")

    def get_battle_state(self) -> dict[str, Any]:
        """Fetch active battle phase, allies, enemy parts, and clash winrates (`GET /battle/state`)."""
        return self._request("GET", "/battle/state")

    def get_static_mirror(self) -> dict[str, Any]:
        """Export StaticDataManager Mirror Dungeon metadata (`GET /static/mirror`)."""
        return self._request("GET", "/static/mirror")

    def assert_actk_safe(self, health: dict[str, Any] | None = None) -> dict[str, Any]:
        """Verify ACTk SpeedHackDetector has not tripped; reset speed and abort if tripped."""
        snapshot = self.get_health() if health is None else health
        if _is_speed_hack_tripped(snapshot):
            self._log_error(
                "ACTk SpeedHackDetector tripped (isCheatDetected=True); "
                "resetting speed to 1.0x and aborting."
            )
            try:
                self.reset_speed()
            except BridgeError:
                pass
            raise SpeedHackTrippedError(
                "ACTk SpeedHackDetector tripped (isCheatDetected=True)."
            )
        return snapshot

    def set_speed(self, scale: float) -> dict[str, Any]:
        """Set TimeManager speed multiplier (`POST /time/scale`)."""
        return self._request("POST", "/time/scale", {"scale": float(scale)})

    def reset_speed(self) -> dict[str, Any]:
        """Reset TimeManager speed multiplier to 1.0x (`POST /time/reset`)."""
        return self._request("POST", "/time/reset", {})

    def click(self, x: int, y: int) -> dict[str, Any]:
        """Dispatch a background-safe UI click at screen coordinates (`POST /ui/click`)."""
        return self._request("POST", "/ui/click", {"x": int(x), "y": int(y)})

    def click_button(
        self,
        path: str = "",
        text: str = "",
        fallback_x: int = 0,
        fallback_y: int = 0,
        target_x: int | None = None,
        target_y: int | None = None,
    ) -> dict[str, Any]:
        """Dispatch a UI button click by hierarchy path/text with optional fallback coords (`POST /ui/click_button`)."""
        payload: dict[str, Any] = {
            "path": path,
            "text": text,
            "fallbackX": int(fallback_x),
            "fallbackY": int(fallback_y),
        }
        if target_x is not None:
            payload["targetX"] = int(target_x)
        if target_y is not None:
            payload["targetY"] = int(target_y)
        return self._request("POST", "/ui/click_button", payload)

    def select_mirror_theme(self, index: int, theme_id: int) -> dict[str, Any]:
        """Confirm a Mirror Dungeon theme pack by pool/slot index and themeId (`POST /mirror/select_theme`)."""
        return self._request(
            "POST",
            "/mirror/select_theme",
            {"index": int(index), "themeId": int(theme_id)},
        )

    def advance_choice_event(self) -> dict[str, Any]:
        """Advance ChoiceEvent narration/result screen without OS mouse input (`POST /mirror/advance_event`)."""
        return self._request("POST", "/mirror/advance_event", {})

    def battle_auto(self, mode: str, start_battle: bool = False) -> dict[str, Any]:
        """Trigger win-rate or damage auto-select and optionally start the turn (`POST /battle/auto`)."""
        return self._request(
            "POST",
            "/battle/auto",
            {"mode": mode, "startBattle": bool(start_battle)},
        )

    def battle_action(
        self,
        action: str,
        sinner_id: int | None = None,
        slot_index: int = 0,
        target_unit_id: int | None = None,
        target_part_id: int | None = None,
        ego_id: int | None = None,
    ) -> dict[str, Any]:
        """Dispatch a targeted combat dashboard action (`POST /battle/action`)."""
        payload: dict[str, Any] = {
            "action": action,
            "slotIndex": int(slot_index),
        }
        if sinner_id is not None:
            payload["sinnerId"] = int(sinner_id)
        if target_unit_id is not None:
            payload["targetUnitId"] = int(target_unit_id)
        if target_part_id is not None:
            payload["targetPartId"] = int(target_part_id)
        if ego_id is not None:
            payload["egoId"] = int(ego_id)
        return self._request("POST", "/battle/action", payload)


class DryRunBridgeClient:
    """Read-only wrapper that forwards GETs to inner and logs write calls without POSTing."""

    def __init__(
        self,
        inner: DirectBridgeClient,
        logger: AssistLogger | None = None,
    ) -> None:
        self._inner = inner
        self._logger = logger

    def __enter__(self) -> DryRunBridgeClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the wrapped DirectBridgeClient."""
        self._inner.close()

    def _dry_action(self, action: str, summary: str, **details: Any) -> dict[str, Any]:
        if self._logger is not None:
            self._logger.info("Bridge", f"[DryRun] {summary}")
        return {"ok": True, "dry_run": True, "action": action, **details}

    def get_health(self) -> dict[str, Any]:
        return self._inner.get_health()

    def get_account(self) -> dict[str, Any]:
        return self._inner.get_account()

    def get_roster(self) -> dict[str, Any]:
        return self._inner.get_roster()

    def get_ui(self) -> dict[str, Any]:
        return self._inner.get_ui()

    def get_mirror_state(self) -> dict[str, Any]:
        return self._inner.get_mirror_state()

    def get_battle_state(self) -> dict[str, Any]:
        return self._inner.get_battle_state()

    def get_static_mirror(self) -> dict[str, Any]:
        return self._inner.get_static_mirror()

    def assert_actk_safe(self, health: dict[str, Any] | None = None) -> dict[str, Any]:
        """Inspect ACTk status without issuing POST /time/reset on dry-run."""
        snapshot = self._inner.get_health() if health is None else health
        if _is_speed_hack_tripped(snapshot):
            if self._logger is not None:
                self._logger.error(
                    "Bridge",
                    "[DryRun] ACTk SpeedHackDetector tripped (isCheatDetected=True); "
                    "aborting without POST /time/reset.",
                )
            raise SpeedHackTrippedError(
                "ACTk SpeedHackDetector tripped (isCheatDetected=True)."
            )
        return snapshot

    def set_speed(self, scale: float) -> dict[str, Any]:
        return self._dry_action("set_speed", f"POST /time/scale scale={float(scale)}", scale=float(scale))

    def reset_speed(self) -> dict[str, Any]:
        return self._dry_action("reset_speed", "POST /time/reset")

    def click(self, x: int, y: int) -> dict[str, Any]:
        return self._dry_action("click", f"POST /ui/click x={int(x)} y={int(y)}", x=int(x), y=int(y))

    def click_button(
        self,
        path: str = "",
        text: str = "",
        fallback_x: int = 0,
        fallback_y: int = 0,
        target_x: int | None = None,
        target_y: int | None = None,
    ) -> dict[str, Any]:
        extra: dict[str, Any] = {}
        if target_x is not None:
            extra["targetX"] = int(target_x)
        if target_y is not None:
            extra["targetY"] = int(target_y)
        return self._dry_action(
            "click_button",
            f"POST /ui/click_button path={path!r} text={text!r} fallback=({int(fallback_x)}, {int(fallback_y)})",
            path=path,
            text=text,
            fallbackX=int(fallback_x),
            fallbackY=int(fallback_y),
            **extra,
        )

    def select_mirror_theme(self, index: int, theme_id: int) -> dict[str, Any]:
        return self._dry_action(
            "select_mirror_theme",
            f"POST /mirror/select_theme index={int(index)} themeId={int(theme_id)}",
            index=int(index),
            themeId=int(theme_id),
        )

    def advance_choice_event(self) -> dict[str, Any]:
        return self._dry_action(
            "advance_choice_event",
            "POST /mirror/advance_event",
        )

    def battle_auto(self, mode: str, start_battle: bool = False) -> dict[str, Any]:
        return self._dry_action(
            "battle_auto",
            f"POST /battle/auto mode={mode!r} startBattle={bool(start_battle)}",
            mode=mode,
            startBattle=bool(start_battle),
        )

    def battle_action(
        self,
        action: str,
        sinner_id: int | None = None,
        slot_index: int = 0,
        target_unit_id: int | None = None,
        target_part_id: int | None = None,
        ego_id: int | None = None,
    ) -> dict[str, Any]:
        return self._dry_action(
            "battle_action",
            f"POST /battle/action action={action!r} sinnerId={sinner_id} slotIndex={int(slot_index)}",
            action_name=action,
            sinnerId=sinner_id,
            slotIndex=int(slot_index),
            targetUnitId=target_unit_id,
            targetPartId=target_part_id,
            egoId=ego_id,
        )
