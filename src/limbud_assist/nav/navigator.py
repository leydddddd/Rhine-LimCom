"""Stateful screen navigator driven by NavigationGraph and live bridge telemetry."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
import inspect
from typing import Any

from limbud_assist.bridge.client import BridgeBusyError
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.nav.graph import NavEdge, NavigationGraph, ResolvedLocation
from limbud_assist.nav.ui_graph import resolve_ui_graph

_UNWIND_EDGE_KINDS: frozenset[str] = frozenset({"unwind", "close", "back"})


class NavStatus(str, Enum):
    """Outcome of a single ScreenNavigator step."""

    ARRIVED = "ARRIVED"
    STEPPED = "STEPPED"
    WAIT = "WAIT"
    BLOCKED_IN_ACTIVE_RUN = "BLOCKED_IN_ACTIVE_RUN"
    UNREACHABLE = "UNREACHABLE"
    STUCK = "STUCK"


@dataclass(frozen=True)
class NavStepResult:
    """Result record returned by `ScreenNavigator.step_toward`."""

    status: NavStatus
    current_node: str
    target_nodes: tuple[str, ...]
    edge: NavEdge | None = None
    message: str = ""
    location: ResolvedLocation | None = None
    click_result: dict[str, Any] | None = None


class ScreenNavigator:
    """Navigates non-combat Limbus UI screens using shortest-path graph transitions."""

    def __init__(
        self,
        graph: NavigationGraph,
        client: Any,
        logger: AssistLogger | None = None,
        *,
        max_same_edge_retries: int = 6,
    ) -> None:
        self.graph = graph
        self.client = client
        self.logger = logger
        self.max_same_edge_retries = max(1, int(max_same_edge_retries))
        self._last_edge_key: tuple[str, str, str, str] | None = None
        self._same_edge_count: int = 0

    def reset(self) -> None:
        """Reset consecutive same-edge retry state."""
        self._last_edge_key = None
        self._same_edge_count = 0

    def _log(self, level: str, message: str) -> None:
        if self.logger is None:
            return
        fn = getattr(self.logger, level, None)
        if callable(fn):
            fn("Nav", message)

    def resolve_location(self) -> ResolvedLocation:
        """Poll `/ui` (and `/mirror/state` when supported) and resolve to a graph location."""
        ui_payload = self.client.get_ui()
        mirror_payload: dict[str, Any] | None = None
        if hasattr(self.client, "get_mirror_state"):
            raw_mirror = self.client.get_mirror_state()
            if isinstance(raw_mirror, dict):
                mirror_payload = raw_mirror

        match = resolve_ui_graph(ui_payload, mirror_payload, graph=self.graph)
        return ResolvedLocation(
            node=match.node,
            confidence=match.confidence,
            source=match.source,
            in_transition=match.in_transition,
            transition_status=match.transition_status,
            transition_reasons=match.transition_reasons,
            is_active_run_barrier=match.is_active_run_barrier,
            matched_signatures=match.matched_signatures,
            active_panels=match.active_panels,
            active_popups=match.active_popups,
            available_edges=self.graph.outgoing(match.node),
            details={"bound_buttons": match.bound_buttons},
        )

    def _select_edge(
        self,
        current_node: str,
        targets: tuple[str, ...],
    ) -> tuple[NavEdge | None, str]:
        node_obj = self.graph.get_node(current_node)
        is_blocking_popup = node_obj is not None and node_obj.kind == "popup"

        if is_blocking_popup:
            path = self.graph.shortest_path(current_node, targets)
            if path:
                return path[0], "popup_unwind"
            for edge in self.graph.outgoing(current_node):
                if edge.kind in _UNWIND_EDGE_KINDS:
                    return edge, "popup_unwind"
            return None, ""

        path = self.graph.shortest_path(current_node, targets)
        if path:
            return path[0], "shortest_path"

        for edge in self.graph.outgoing(current_node):
            if edge.kind in _UNWIND_EDGE_KINDS:
                return edge, "fallback_unwind"
        return None, ""

    def _dispatch_edge_click(
        self,
        edge: NavEdge,
        location: ResolvedLocation,
    ) -> dict[str, Any] | None:
        bound_map = location.details.get("bound_buttons") if isinstance(location.details, dict) else None
        bound_btn = bound_map.get(edge.dst) if isinstance(bound_map, dict) else None

        btn_path = edge.button_path
        btn_text = edge.button_text
        fx = int(edge.fallback_x or 0)
        fy = int(edge.fallback_y or 0)

        if isinstance(bound_btn, dict):
            if not btn_path:
                btn_path = str(bound_btn.get("path", "") or "")
            if not btn_text:
                btn_text = str(bound_btn.get("text", "") or "")
            if fx <= 0:
                fx = int(bound_btn.get("centerX", 0) or 0)
            if fy <= 0:
                fy = int(bound_btn.get("centerY", 0) or 0)

        if btn_path or btn_text:
            kwargs: dict[str, Any] = {
                "path": btn_path,
                "text": btn_text,
                "fallback_x": fx,
                "fallback_y": fy,
            }
            if fx > 0 or fy > 0:
                try:
                    sig = inspect.signature(self.client.click_button)
                    has_var_kw = any(
                        p.kind == inspect.Parameter.VAR_KEYWORD
                        for p in sig.parameters.values()
                    )
                    if has_var_kw or ("target_x" in sig.parameters and "target_y" in sig.parameters):
                        kwargs["target_x"] = fx
                        kwargs["target_y"] = fy
                except (TypeError, ValueError):
                    pass
            return self.client.click_button(**kwargs)
        if fx > 0 or fy > 0:
            return self.client.click(fx, fy)
        return None

    def step_toward(
        self,
        target_nodes: str | Iterable[str],
        location: ResolvedLocation | None = None,
    ) -> NavStepResult:
        """Advance one navigation step toward any target node in `target_nodes`."""
        targets = (
            (target_nodes,)
            if isinstance(target_nodes, str)
            else tuple(str(t) for t in target_nodes)
        )
        if location is None:
            try:
                loc = self.resolve_location()
            except BridgeBusyError as exc:
                self._log("info", f"Bridge busy (connecting) during navigation poll; waiting ({exc}).")
                return NavStepResult(
                    status=NavStatus.WAIT,
                    current_node="Transition",
                    target_nodes=targets,
                    message="Bridge busy (connecting); waiting for scene/UI load.",
                    location=ResolvedLocation(
                        node="Transition",
                        confidence=1.0,
                        source="bridge_busy",
                        in_transition=True,
                        transition_status="connecting",
                        transition_reasons=("bridge_busy",),
                        is_active_run_barrier=False,
                    ),
                )
        else:
            loc = location

        # 1. Arrival
        if loc.node in targets:
            self.reset()
            return NavStepResult(
                status=NavStatus.ARRIVED,
                current_node=loc.node,
                target_nodes=targets,
                message=f"Arrived at target node {loc.node}.",
                location=loc,
            )

        # 2. Transition wait
        if loc.in_transition:
            status_label = loc.transition_status or "scene_transition"
            return NavStepResult(
                status=NavStatus.WAIT,
                current_node=loc.node,
                target_nodes=targets,
                message=f"UI transition in progress ({status_label}); waiting.",
                location=loc,
            )

        # 3. Active-run barrier guard
        if loc.is_active_run_barrier or self.graph.is_active_run_barrier(loc.node):
            self._log("warning", f"Navigation blocked by active-run barrier node: {loc.node}")
            return NavStepResult(
                status=NavStatus.BLOCKED_IN_ACTIVE_RUN,
                current_node=loc.node,
                target_nodes=targets,
                message=f"Blocked inside active-run barrier: {loc.node}.",
                location=loc,
            )

        # 4. Unexpected popup unwind / 5. Dijkstra edge step / 7. Fallback unwind
        edge, reason = self._select_edge(loc.node, targets)
        if edge is None:
            self._log("warning", f"No navigation path from {loc.node} to {targets}.")
            return NavStepResult(
                status=NavStatus.UNREACHABLE,
                current_node=loc.node,
                target_nodes=targets,
                message=f"Target {targets} unreachable from {loc.node}.",
                location=loc,
            )

        # 6. Retry cap check
        edge_key = (edge.src, edge.dst, edge.button_path, edge.button_text)
        if self._last_edge_key == edge_key:
            self._same_edge_count += 1
        else:
            self._last_edge_key = edge_key
            self._same_edge_count = 1

        effective_max_retries = (
            max(self.max_same_edge_retries, 20)
            if edge.src == "Login" and edge.dst == "Lobby"
            else self.max_same_edge_retries
        )
        if self._same_edge_count > effective_max_retries:
            self._log(
                "error",
                f"Navigation stuck on edge {edge.src} -> {edge.dst} after {effective_max_retries} attempts.",
            )
            return NavStepResult(
                status=NavStatus.STUCK,
                current_node=loc.node,
                target_nodes=targets,
                edge=edge,
                message=(
                    f"Exceeded max_same_edge_retries ({effective_max_retries}) "
                    f"on {edge.src} -> {edge.dst}."
                ),
                location=loc,
            )

        click_res = self._dispatch_edge_click(edge, loc)
        if click_res is None:
            return NavStepResult(
                status=NavStatus.UNREACHABLE,
                current_node=loc.node,
                target_nodes=targets,
                edge=edge,
                message=f"Edge {edge.src} -> {edge.dst} has no button or fallback coordinates.",
                location=loc,
            )

        self._log("info", f"Nav step ({reason}): {edge.src} -> {edge.dst}")
        return NavStepResult(
            status=NavStatus.STEPPED,
            current_node=loc.node,
            target_nodes=targets,
            edge=edge,
            message=f"Stepped {edge.src} -> {edge.dst} ({reason}).",
            location=loc,
            click_result=click_res,
        )
