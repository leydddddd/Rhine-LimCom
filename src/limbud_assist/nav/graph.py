"""Ego-graph UI navigation model, Dijkstra pathfinding, and signature matching."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
import heapq
import json
from pathlib import Path
import re
from typing import Any

from limbud_assist.paths import default_data_dir

ACTIVE_RUN_BARRIER_NODES: frozenset[str] = frozenset(
    {
        "Combat",
        "MD_Map",
        "MD_StageInfo",
        "MD_DungeonFormation",
        "MD_ThemeSelect",
        "MD_Shop",
        "MD_ChoiceEvent",
        "MD_BattleReward",
        "MD_EgoGiftSelect",
        "MD_MountingTrial",
        "MD_Constraint",
        "MD_StartBuff",
        "MD_StartGift",
        "MD_Formation",
        "MD_Observation",
    }
)


def _str_tuple(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, (list, tuple)):
        return ()
    out: list[str] = []
    for item in raw:
        if isinstance(item, str):
            text = item.strip()
            if text:
                out.append(text)
    return tuple(out)


def _safe_int(raw: Any, default: int = 0) -> int:
    if isinstance(raw, bool):
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _safe_float(raw: Any, default: float = 1.0) -> float:
    if isinstance(raw, bool):
        return default
    try:
        val = float(raw)
        return val if val >= 0.0 else default
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class NavNode:
    """A UI screen, popup, or active-run barrier node in the navigation graph."""

    name: str
    kind: str = "screen"
    description: str = ""
    signature_paths: tuple[str, ...] = ()
    panel_types: tuple[str, ...] = ()
    popup_types: tuple[str, ...] = ()
    phase_types: tuple[str, ...] = ()


@dataclass(frozen=True)
class NavEdge:
    """A directed UI transition triggered by clicking a button or fallback coordinate."""

    src: str
    dst: str
    kind: str = "navigate"
    button_path: str = ""
    button_text: str = ""
    fallback_x: int = 0
    fallback_y: int = 0
    cost: float = 1.0
    description: str = ""


@dataclass(frozen=True)
class EgoGraph:
    """Local k-hop neighborhood around a focal UI node."""

    focal_node: str
    radius: int
    nodes: tuple[NavNode, ...]
    edges: tuple[NavEdge, ...]

    @property
    def node_names(self) -> frozenset[str]:
        """Return the set of node names contained in this ego graph."""
        return frozenset(node.name for node in self.nodes)

    def to_mermaid(self) -> str:
        """Render this ego graph as a Mermaid flowchart diagram."""
        lines: list[str] = ["flowchart LR"]
        id_map: dict[str, str] = {}
        used_ids: set[str] = set()
        for node in self.nodes:
            base = re.sub(r"[^A-Za-z0-9_]", "_", node.name) or "node"
            candidate = base
            suffix = 1
            while candidate in used_ids:
                suffix += 1
                candidate = f"{base}_{suffix}"
            used_ids.add(candidate)
            id_map[node.name] = candidate

            safe_label = node.name.replace('"', "'")
            if node.name == self.focal_node:
                lines.append(f'    {candidate}(["{safe_label}"])')
            elif node.kind == "popup":
                lines.append(f'    {candidate}{{"{safe_label}"}}')
            elif node.kind == "barrier" or node.name in ACTIVE_RUN_BARRIER_NODES:
                lines.append(f'    {candidate}[/"{safe_label}"/]')
            else:
                lines.append(f'    {candidate}["{safe_label}"]')

        for edge in self.edges:
            src_id = id_map.get(edge.src)
            dst_id = id_map.get(edge.dst)
            if not src_id or not dst_id:
                continue
            label_parts = [edge.kind]
            if edge.button_text:
                label_parts.append(edge.button_text)
            edge_label = ": ".join(label_parts).replace('"', "'")
            lines.append(f'    {src_id} -->|"{edge_label}"| {dst_id}')

        return "\n".join(lines)


@dataclass(frozen=True)
class ResolvedLocation:
    """Resolved current UI state together with outgoing navigation context."""

    node: str
    confidence: float = 1.0
    source: str = ""
    in_transition: bool = False
    transition_status: str = "none"
    transition_reasons: tuple[str, ...] = ()
    is_active_run_barrier: bool = False
    matched_signatures: tuple[str, ...] = ()
    active_panels: tuple[str, ...] = ()
    active_popups: tuple[str, ...] = ()
    available_edges: tuple[NavEdge, ...] = ()
    details: dict[str, Any] = field(default_factory=dict)


class NavigationGraph:
    """Directed graph of Limbus Company UI screens, popups, and barrier states."""

    def __init__(
        self,
        nodes: Iterable[NavNode] = (),
        edges: Iterable[NavEdge] = (),
        *,
        version: str = "1.0",
        game: str = "LimbusCompany",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.version = version
        self.game = game
        self.metadata: dict[str, Any] = dict(metadata) if metadata else {}
        self.nodes: dict[str, NavNode] = {node.name: node for node in nodes}
        self.edges: list[NavEdge] = list(edges)
        self._outgoing: dict[str, list[NavEdge]] = {name: [] for name in self.nodes}
        self._incoming: dict[str, list[NavEdge]] = {name: [] for name in self.nodes}

        for edge in self.edges:
            self._outgoing.setdefault(edge.src, []).append(edge)
            self._incoming.setdefault(edge.dst, []).append(edge)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NavigationGraph:
        """Build a NavigationGraph from a parsed JSON mapping."""
        if not isinstance(data, dict):
            raise ValueError("Navigation graph payload must be a JSON object")

        parsed_nodes: list[NavNode] = []
        raw_nodes = data.get("nodes", {})
        if isinstance(raw_nodes, dict):
            for name, spec in raw_nodes.items():
                if not isinstance(spec, dict):
                    continue
                node_name = str(spec.get("name", name)).strip()
                if not node_name:
                    continue
                parsed_nodes.append(
                    NavNode(
                        name=node_name,
                        kind=str(spec.get("kind", "screen") or "screen"),
                        description=str(spec.get("description", "") or ""),
                        signature_paths=_str_tuple(
                            spec.get("signature_paths", spec.get("signaturePaths", ()))
                        ),
                        panel_types=_str_tuple(
                            spec.get("panel_types", spec.get("panelTypes", ()))
                        ),
                        popup_types=_str_tuple(
                            spec.get("popup_types", spec.get("popupTypes", ()))
                        ),
                        phase_types=_str_tuple(
                            spec.get("phase_types", spec.get("phaseTypes", ()))
                        ),
                    )
                )
        elif isinstance(raw_nodes, list):
            for spec in raw_nodes:
                if not isinstance(spec, dict):
                    continue
                node_name = str(spec.get("name", "")).strip()
                if not node_name:
                    continue
                parsed_nodes.append(
                    NavNode(
                        name=node_name,
                        kind=str(spec.get("kind", "screen") or "screen"),
                        description=str(spec.get("description", "") or ""),
                        signature_paths=_str_tuple(
                            spec.get("signature_paths", spec.get("signaturePaths", ()))
                        ),
                        panel_types=_str_tuple(
                            spec.get("panel_types", spec.get("panelTypes", ()))
                        ),
                        popup_types=_str_tuple(
                            spec.get("popup_types", spec.get("popupTypes", ()))
                        ),
                        phase_types=_str_tuple(
                            spec.get("phase_types", spec.get("phaseTypes", ()))
                        ),
                    )
                )

        parsed_edges: list[NavEdge] = []
        raw_edges = data.get("edges", ())
        if isinstance(raw_edges, list):
            for spec in raw_edges:
                if not isinstance(spec, dict):
                    continue
                src = str(spec.get("src", spec.get("from", ""))).strip()
                dst = str(spec.get("dst", spec.get("to", ""))).strip()
                if not src or not dst:
                    continue
                parsed_edges.append(
                    NavEdge(
                        src=src,
                        dst=dst,
                        kind=str(spec.get("kind", "navigate") or "navigate"),
                        button_path=str(
                            spec.get("button_path", spec.get("buttonPath", "")) or ""
                        ),
                        button_text=str(
                            spec.get("button_text", spec.get("buttonText", "")) or ""
                        ),
                        fallback_x=_safe_int(
                            spec.get("fallback_x", spec.get("fallbackX", 0)), 0
                        ),
                        fallback_y=_safe_int(
                            spec.get("fallback_y", spec.get("fallbackY", 0)), 0
                        ),
                        cost=_safe_float(spec.get("cost", 1.0), 1.0),
                        description=str(spec.get("description", "") or ""),
                    )
                )

        return cls(
            nodes=parsed_nodes,
            edges=parsed_edges,
            version=str(data.get("version", "1.0") or "1.0"),
            game=str(data.get("game", "LimbusCompany") or "LimbusCompany"),
            metadata=data.get("metadata") if isinstance(data.get("metadata"), dict) else None,
        )

    @classmethod
    def from_file(cls, path: Path | str) -> NavigationGraph:
        """Load a NavigationGraph from a UTF-8 JSON file."""
        target = Path(path)
        payload = json.loads(target.read_text(encoding="utf-8-sig"))
        return cls.from_dict(payload)

    @classmethod
    def load_default(cls) -> NavigationGraph:
        """Load the canonical seed graph at `data/ui_graph_map.json`."""
        return cls.from_file(default_data_dir() / "ui_graph_map.json")

    def to_dict(self) -> dict[str, Any]:
        """Serialize the graph back to a JSON-compatible dictionary."""
        return {
            "version": self.version,
            "game": self.game,
            "metadata": dict(self.metadata),
            "nodes": {
                name: {
                    "kind": node.kind,
                    "description": node.description,
                    "signature_paths": list(node.signature_paths),
                    "panel_types": list(node.panel_types),
                    "popup_types": list(node.popup_types),
                    "phase_types": list(node.phase_types),
                }
                for name, node in self.nodes.items()
            },
            "edges": [
                {
                    "src": edge.src,
                    "dst": edge.dst,
                    "kind": edge.kind,
                    "button_path": edge.button_path,
                    "button_text": edge.button_text,
                    "fallback_x": edge.fallback_x,
                    "fallback_y": edge.fallback_y,
                    "cost": edge.cost,
                    "description": edge.description,
                }
                for edge in self.edges
            ],
        }

    def has_node(self, name: str) -> bool:
        """Return True if `name` exists in the graph."""
        return name in self.nodes

    def get_node(self, name: str) -> NavNode | None:
        """Return the NavNode for `name` if registered."""
        return self.nodes.get(name)

    def outgoing(self, node: str) -> tuple[NavEdge, ...]:
        """Return all outgoing edges from `node`."""
        return tuple(self._outgoing.get(node, ()))

    def incoming(self, node: str) -> tuple[NavEdge, ...]:
        """Return all incoming edges pointing to `node`."""
        return tuple(self._incoming.get(node, ()))

    def is_active_run_barrier(self, node: str | None) -> bool:
        """Return True when `node` represents an active run/combat/MD barrier."""
        if not node:
            return False
        if node in ACTIVE_RUN_BARRIER_NODES:
            return True
        nav_node = self.nodes.get(node)
        return nav_node is not None and nav_node.kind == "barrier"

    def shortest_path(
        self,
        src: str,
        targets: str | Iterable[str],
        *,
        allowed_kinds: Iterable[str] | None = None,
    ) -> list[NavEdge] | None:
        """Compute minimum-cost edge path from `src` to any node in `targets` using Dijkstra.

        Returns `[]` if `src` is already in `targets`, or `None` if `src` is unmapped,
        an active-run barrier (unless already in `targets`), or no valid path exists.
        Never traverses *through* an intermediate active-run barrier node.
        """
        target_set = {targets} if isinstance(targets, str) else {str(t) for t in targets}
        if not target_set or src not in self.nodes:
            return None
        if src in target_set:
            return []
        if self.is_active_run_barrier(src):
            return None

        allowed_set = set(allowed_kinds) if allowed_kinds is not None else None
        heap: list[tuple[float, int, int, str, list[NavEdge]]] = [(0.0, 0, 0, src, [])]
        best_cost: dict[str, float] = {src: 0.0}
        tie = 0

        while heap:
            total_cost, steps, _, current, path_edges = heapq.heappop(heap)
            if current in target_set:
                return path_edges
            if total_cost > best_cost.get(current, float("inf")):
                continue

            for edge in self._outgoing.get(current, ()):
                if allowed_set is not None and edge.kind not in allowed_set:
                    continue
                if edge.dst not in self.nodes:
                    continue
                if self.is_active_run_barrier(edge.dst) and edge.dst not in target_set:
                    continue

                step_cost = max(0.0, float(edge.cost))
                next_cost = total_cost + step_cost
                if next_cost < best_cost.get(edge.dst, float("inf")):
                    best_cost[edge.dst] = next_cost
                    tie += 1
                    heapq.heappush(
                        heap,
                        (next_cost, steps + 1, tie, edge.dst, [*path_edges, edge]),
                    )
        return None

    def ego_graph(self, focal_node: str, *, radius: int = 1) -> EgoGraph:
        """Extract the k-hop neighborhood (forward and reverse edges) around `focal_node`."""
        if radius < 0:
            raise ValueError(f"radius must be >= 0, got {radius}")
        if focal_node not in self.nodes:
            raise KeyError(f"Unknown focal node: {focal_node!r}")

        visited: dict[str, int] = {focal_node: 0}
        queue: deque[tuple[str, int]] = deque([(focal_node, 0)])

        while queue:
            cur, dist = queue.popleft()
            if dist >= radius:
                continue
            neighbors: list[str] = [e.dst for e in self._outgoing.get(cur, ())]
            neighbors.extend(e.src for e in self._incoming.get(cur, ()))
            for nbr in neighbors:
                if nbr in self.nodes and nbr not in visited:
                    visited[nbr] = dist + 1
                    queue.append((nbr, dist + 1))

        ordered_names = [focal_node, *sorted(n for n in visited if n != focal_node)]
        ego_nodes = tuple(self.nodes[name] for name in ordered_names)
        ego_edges = tuple(
            edge for edge in self.edges if edge.src in visited and edge.dst in visited
        )
        return EgoGraph(
            focal_node=focal_node,
            radius=radius,
            nodes=ego_nodes,
            edges=ego_edges,
        )

    def match_by_signature_paths(
        self, ui_payload: dict[str, Any]
    ) -> list[tuple[str, float, tuple[str, ...]]]:
        """Score graph nodes against live `/ui` paths, panels, and canvasOrder."""
        if not isinstance(ui_payload, dict):
            return []

        observed_paths: list[str] = []
        opened_popup_paths: list[str] = []

        raw_panels = ui_payload.get("activePanels", ())
        if isinstance(raw_panels, list):
            for panel in raw_panels:
                if not isinstance(panel, dict):
                    continue
                if panel.get("isOpened", True) is False:
                    continue
                path = str(panel.get("path", "") or "").strip()
                type_name = str(panel.get("typeName", "") or "").strip()
                kind = str(panel.get("kind", "") or "").strip()
                for cand in (path, type_name):
                    if cand:
                        observed_paths.append(cand)
                        if kind == "UIPopup":
                            opened_popup_paths.append(cand.lower())

        raw_buttons = ui_payload.get("buttons", ())
        if isinstance(raw_buttons, list):
            for btn in raw_buttons:
                if not isinstance(btn, dict):
                    continue
                path = str(btn.get("path", "") or "").strip()
                if path:
                    observed_paths.append(path)

        canvas_weights: dict[str, float] = {}
        raw_canvas = ui_payload.get("canvasOrder", ui_payload.get("canvas_order"))
        if isinstance(raw_canvas, list) and raw_canvas:
            total = max(1, len(raw_canvas))
            for idx, entry in enumerate(raw_canvas):
                if isinstance(entry, str) and entry.strip():
                    key = entry.strip().lower()
                    canvas_weights[key] = (idx + 1) / total
                    observed_paths.append(entry.strip())
                elif isinstance(entry, dict):
                    name_or_path = str(
                        entry.get("path") or entry.get("name") or entry.get("typeName") or ""
                    ).strip()
                    if name_or_path:
                        order_val = entry.get("sortingOrder", entry.get("order"))
                        if isinstance(order_val, (int, float)) and not isinstance(order_val, bool):
                            canvas_weights[name_or_path.lower()] = min(
                                1.0, max(0.0, (float(order_val) + 100.0) / 200.0)
                            )
                        else:
                            canvas_weights[name_or_path.lower()] = (idx + 1) / total
                        observed_paths.append(name_or_path)

        if not observed_paths:
            return []

        observed_lower = [p.lower() for p in observed_paths]
        results: list[tuple[str, float, tuple[str, ...]]] = []

        for node in self.nodes.values():
            if not node.signature_paths:
                continue

            matched_sigs: list[str] = []
            sig_scores: list[float] = []
            best_canvas_bonus = 0.0
            matched_popup_ui = False

            for sig in node.signature_paths:
                sig_l = sig.lower()
                best_for_sig = 0.0
                for obs_l in observed_lower:
                    if obs_l == sig_l:
                        best_for_sig = max(best_for_sig, 1.0)
                    elif (
                        obs_l.startswith(sig_l + "/")
                        or obs_l.endswith("/" + sig_l)
                        or sig_l.endswith("/" + obs_l)
                    ):
                        best_for_sig = max(best_for_sig, 0.8)
                    elif sig_l in obs_l:
                        best_for_sig = max(best_for_sig, 0.5)

                if best_for_sig > 0.0:
                    matched_sigs.append(sig)
                    sig_scores.append(best_for_sig)
                    for pop_l in opened_popup_paths:
                        if sig_l == pop_l or sig_l in pop_l or pop_l in sig_l:
                            matched_popup_ui = True
                    for c_key, c_weight in canvas_weights.items():
                        if sig_l == c_key or sig_l in c_key or c_key in sig_l:
                            best_canvas_bonus = max(best_canvas_bonus, 0.08 * c_weight)

            if not matched_sigs:
                continue

            matched_count = len(matched_sigs)
            ratio = matched_count / len(node.signature_paths)
            avg_quality = sum(sig_scores) / len(node.signature_paths)
            popup_bias = 0.15 if (node.kind == "popup" or matched_popup_ui) else 0.0
            count_bonus = 0.02 * min(matched_count, 5)
            total_score = round(
                (0.65 * avg_quality) + (0.35 * ratio) + count_bonus + popup_bias + best_canvas_bonus,
                6,
            )
            results.append((node.name, total_score, tuple(matched_sigs)))

        results.sort(key=lambda item: (-item[1], -len(item[2]), item[0]))
        return results
