"""Enkephalin-to-Module conversion, guarded Lunacy refills, and optional Enkephalin Box runner."""

from __future__ import annotations

from collections.abc import Callable
import time
from typing import Any

from limbud_assist.bridge.client import BridgeBusyError, BridgeError, SpeedHackTrippedError
from limbud_assist.config import EnkephalinConfig
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.nav.ui_graph import wait_until_not_transitioning

_ENKEPHALIN_PER_MODULE = 20
_HARD_LUNACY_DAILY_CAP = 3


def _extract_int(payload: dict[str, Any], *keys: str, default: int = 0) -> int:
    sources: list[dict[str, Any]] = [payload]
    for nested_key in ("currencies", "userInfo", "user_info", "items", "staminaInfo"):
        nested = payload.get(nested_key)
        if isinstance(nested, dict):
            sources.append(nested)

    for src in sources:
        for key in keys:
            val = src.get(key)
            if val is not None and not isinstance(val, bool):
                try:
                    return int(val)
                except (TypeError, ValueError):
                    continue
    return default


class EnkephalinRunner:
    """Converts Enkephalin to Modules with strict Lunacy and Enkephalin Box guardrails."""

    def __init__(
        self,
        cfg: EnkephalinConfig,
        client: Any,
        logger: AssistLogger,
        poll_interval_sec: float = 0.2,
    ) -> None:
        self.cfg = cfg
        self.client = client
        self.logger = logger
        self.poll_interval_sec = max(0.0, float(poll_interval_sec))

    def _assert_actk_safe_with_wait(self, stop_check: Callable[[], bool] | None = None) -> None:
        for attempt in range(5):
            if stop_check is not None and stop_check():
                return
            try:
                self.client.assert_actk_safe()
                return
            except BridgeBusyError:
                if attempt >= 4:
                    raise
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)

    def _get_account_with_wait(self, stop_check: Callable[[], bool] | None = None) -> dict[str, Any]:
        for attempt in range(5):
            if stop_check is not None and stop_check():
                return {}
            try:
                return self.client.get_account()
            except BridgeBusyError:
                if attempt >= 4:
                    raise
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
        return {}

    def _click_button_after_transition(
        self,
        path: str,
        text: str,
        stop_check: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        wait_until_not_transitioning(
            self.client,
            self.logger,
            max_polls=10,
            poll_interval=self.poll_interval_sec,
            stop_check=stop_check,
        )
        for attempt in range(3):
            try:
                return self.client.click_button(path=path, text=text)
            except BridgeBusyError:
                if attempt >= 2:
                    raise
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
        return {}

    def _convert_stamina(
        self,
        stamina: int,
        already_converted: int,
        stop_check: Callable[[], bool] | None = None,
    ) -> int:
        reserve = max(0, self.cfg.reserve_enkephalin)
        convertible = max(0, (stamina - reserve) // _ENKEPHALIN_PER_MODULE)
        if self.cfg.max_modules_per_run > 0:
            remaining_cap = max(0, self.cfg.max_modules_per_run - already_converted)
            convertible = min(convertible, remaining_cap)
        if convertible <= 0:
            return 0

        open_path = "MainUIScene/EnkephalinBar/_btnModule"
        if hasattr(self.client, "get_ui"):
            try:
                ui = wait_until_not_transitioning(
                    self.client,
                    self.logger,
                    max_polls=10,
                    poll_interval=self.poll_interval_sec,
                    stop_check=stop_check,
                )
            except BridgeError:
                ui = None
            if isinstance(ui, dict):
                for btn in ui.get("buttons") or ():
                    if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                        continue
                    bpath = str(btn.get("path", "") or "")
                    if "[button]stamina" in bpath.lower():
                        open_path = bpath
                        break

        self._click_button_after_transition(
            open_path,
            "PurchaseEnkephalinModulePopup",
            stop_check=stop_check,
        )
        for _ in range(convertible - 1):
            self._click_button_after_transition(
                "PurchaseEnkephalinModulePopup/_btnPlus",
                "+",
                stop_check=stop_check,
            )
        self._click_button_after_transition(
            "PurchaseEnkephalinModulePopup/_btnConfirm",
            "Confirm",
            stop_check=stop_check,
        )
        self.logger.info("Main", f"Converted {convertible * _ENKEPHALIN_PER_MODULE} Enkephalin -> {convertible} module(s).")
        return convertible

    def run(self, stop_check: Callable[[], bool] | None = None) -> dict[str, Any]:
        """Execute Enkephalin conversion, guarded Lunacy refill, and optional box consumption."""
        modules_converted = 0
        lunacy_refills = 0
        boxes_used = 0

        try:
            if stop_check is not None and stop_check():
                return {
                    "ok": True,
                    "modules_converted": 0,
                    "lunacy_refills": 0,
                    "boxes_used": 0,
                    "skipped": True,
                    "reason": "stopped",
                }

            self._assert_actk_safe_with_wait(stop_check)
            account = self._get_account_with_wait(stop_check)
            stamina = _extract_int(account, "stamina", "enkephalin", "currentStamina", "current_stamina", default=0)
            modules = _extract_int(account, "modules", "enkephalinModules", "enkephalin_modules", "moduleCount", default=0)
            boxes = _extract_int(account, "boxes", "enkephalinBoxes", "enkephalin_boxes", "boxCount", default=0)
            used_refills = _extract_int(
                account,
                "lunacyRefillCount",
                "lunacy_refill_count",
                "dailyLunacyRefills",
                "staminaRefillCount",
                default=0,
            )

            # 1. Convert current Enkephalin -> Modules
            if self.cfg.convert_modules:
                converted_now = self._convert_stamina(stamina, modules_converted, stop_check=stop_check)
                modules_converted += converted_now
                modules += converted_now
                post_convert_stamina = stamina - (converted_now * _ENKEPHALIN_PER_MODULE)
            else:
                post_convert_stamina = stamina

            # 2. Optional Lunacy -> Enkephalin refill (strictly gated by lunacy_refill_limit > 0)
            if self.cfg.lunacy_refill_limit > 0:
                cap = min(_HARD_LUNACY_DAILY_CAP, self.cfg.lunacy_refill_limit)
                max_to_do = max(0, cap - used_refills)
                for _ in range(max_to_do):
                    if stop_check is not None and stop_check():
                        break
                    self._assert_actk_safe_with_wait(stop_check)
                    latest_account = self._get_account_with_wait(stop_check)
                    live_refill_count = _extract_int(
                        latest_account,
                        "lunacyRefillCount",
                        "lunacy_refill_count",
                        "dailyLunacyRefills",
                        "staminaRefillCount",
                        default=used_refills,
                    )
                    if live_refill_count >= cap:
                        break
                    self._click_button_after_transition(
                        "MainUIScene/EnkephalinBar/_btnChargeEnkephalin",
                        "ChargeEnkephalinByLunacyPanel",
                        stop_check=stop_check,
                    )
                    self._click_button_after_transition(
                        "ChargeEnkephalinByLunacyPanel/_btnConfirm",
                        "Confirm",
                        stop_check=stop_check,
                    )
                    lunacy_refills += 1
                    used_refills = max(used_refills + 1, live_refill_count + 1)
                    self.logger.info("Main", f"Performed Lunacy -> Enkephalin refill ({lunacy_refills}/{cap}).")

                if lunacy_refills > 0 and self.cfg.convert_modules:
                    self._assert_actk_safe_with_wait(stop_check)
                    refetched = self._get_account_with_wait(stop_check)
                    new_stamina = _extract_int(
                        refetched, "stamina", "enkephalin", "currentStamina", "current_stamina", default=0
                    )
                    if new_stamina > post_convert_stamina:
                        converted_after = self._convert_stamina(new_stamina, modules_converted, stop_check=stop_check)
                        modules_converted += converted_after
                        modules += converted_after

            # 3. Optional Enkephalin Box usage (strictly gated by allow_enkephalin_box is True)
            if self.cfg.allow_enkephalin_box is True and modules < self.cfg.box_min_modules and boxes > 0:
                if stop_check is None or not stop_check():
                    self._assert_actk_safe_with_wait(stop_check)
                    needed = self.cfg.box_min_modules - modules
                    to_use = min(boxes, needed)
                    if to_use > 0:
                        self._click_button_after_transition(
                            "MainUIScene/EnkephalinBar/_btnUseBox",
                            "EnkephalinBoxPopup",
                            stop_check=stop_check,
                        )
                        for _ in range(to_use - 1):
                            self._click_button_after_transition(
                                "EnkephalinBoxPopup/_btnPlus",
                                "+",
                                stop_check=stop_check,
                            )
                        self._click_button_after_transition(
                            "EnkephalinBoxPopup/_btnConfirm",
                            "Confirm",
                            stop_check=stop_check,
                        )
                        boxes_used = to_use
                        self.logger.info("Main", f"Used {boxes_used} Enkephalin Box(es) (modules below {self.cfg.box_min_modules}).")

            skipped = modules_converted == 0 and lunacy_refills == 0 and boxes_used == 0
            if skipped:
                self.logger.info("Main", "Enkephalin Exchange: nothing to convert/refill; skipping.")

            return {
                "ok": True,
                "modules_converted": modules_converted,
                "lunacy_refills": lunacy_refills,
                "boxes_used": boxes_used,
                "skipped": skipped,
            }
        except (SpeedHackTrippedError, BridgeError) as exc:
            self.logger.error("Bridge", f"Enkephalin Exchange aborted due to bridge/ACTk error: {exc}")
            try:
                self.client.reset_speed()
            except BridgeError:
                pass
            return {
                "ok": False,
                "modules_converted": modules_converted,
                "lunacy_refills": lunacy_refills,
                "boxes_used": boxes_used,
                "skipped": False,
                "error": str(exc),
            }
