"""Safety-guarded live UI crawler and graph enrichment script for LimbudBridge."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC_DIR = _REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from limbud_assist.bridge.client import (  # noqa: E402
    BridgeError,
    DirectBridgeClient,
    DryRunBridgeClient,
    SpeedHackTrippedError,
)
from limbud_assist.nav.graph import NavigationGraph  # noqa: E402
from limbud_assist.nav.ui_graph import resolve_ui_graph  # noqa: E402
from limbud_assist.paths import default_data_dir  # noqa: E402

UNSAFE_BUTTON_KEYWORDS: frozenset[str] = frozenset(
    {
        "btn_purchaselevel",
        "purchase",
        "buy",
        "lunacy",
        "paid",
        "cash",
        "gacha",
        "extract",
        "dispense",
        "uptie",
        "threadspin",
        "forfeit",
        "retire",
        "delete",
        "secede",
        "logout",
        "webview",
        "enter",
        "deploy",
        "claim",
        "sell",
        "fuse",
        "enhance",
        "charge",
        "refill",
        "confirm",
        "unseal",
        "consume",
        "levelup",
        "quit",
    }
)

_SUBSTRING_BLOCKED_PATTERNS: tuple[str, ...] = (
    "btn_purchaselevel",
    "purchaselevel",
    "threadspin",
    "webview",
    "lunacy",
    "gacha",
    "forfeit",
    "secede",
    "logout",
    "dispense",
    "uptie",
    "unseal",
    "[button]quit",
)

_TOKEN_RE = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|\b|\d|_)|[0-9]+")


def _tokenize_identifier(raw: str) -> set[str]:
    tokens: set[str] = set()
    for chunk in re.split(r"[/\\._\-\s]+", raw):
        if not chunk:
            continue
        low_chunk = chunk.lower()
        tokens.add(low_chunk)
        for part in _TOKEN_RE.findall(chunk):
            tokens.add(part.lower())
    return tokens


def is_safe_button(path: str, name: str = "", text: str = "") -> bool:
    """Return True only when a UI button does not match any unsafe/paid/destructive keyword."""
    combined_parts = [part.strip() for part in (path, name, text) if part and part.strip()]
    if not combined_parts:
        return False

    combined_lower = " ".join(combined_parts).lower()
    for pat in _SUBSTRING_BLOCKED_PATTERNS:
        if pat in combined_lower:
            return False

    tokens: set[str] = set()
    for part in combined_parts:
        tokens.update(_tokenize_identifier(part))

    if tokens & UNSAFE_BUTTON_KEYWORDS:
        return False
    return True


def _button_matches_edge(btn: dict[str, Any], edge: dict[str, Any]) -> bool:
    b_path = str(btn.get("path", "") or "").strip().lower()
    b_name = str(btn.get("name", "") or "").strip().lower()
    b_text = str(btn.get("text", "") or "").strip().lower()
    e_path = str(edge.get("button_path", edge.get("buttonPath", "")) or "").strip().lower()
    e_text = str(edge.get("button_text", edge.get("buttonText", "")) or "").strip().lower()

    if e_path and b_path:
        if b_path == e_path or b_path.endswith("/" + e_path) or b_name == e_path:
            return True
    if e_text and b_text and b_text == e_text:
        return True
    return False


def merge_snapshot_into_graph(
    graph_data: dict[str, Any],
    ui_payload: dict[str, Any],
    mirror_payload: dict[str, Any] | None = None,
    *,
    source_node: str | None = None,
    clicked_button: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge live `/ui` button and panel telemetry non-destructively into `graph_data`."""
    merged = deepcopy(graph_data)
    if not isinstance(merged.get("nodes"), dict):
        merged["nodes"] = {}
    if not isinstance(merged.get("edges"), list):
        merged["edges"] = []

    graph = NavigationGraph.from_dict(merged)
    resolved = resolve_ui_graph(ui_payload, mirror_payload, graph=graph)
    if resolved.node in ("Unknown", "Transition"):
        return merged

    nodes_dict: dict[str, Any] = merged["nodes"]
    node_entry = nodes_dict.setdefault(
        resolved.node,
        {
            "kind": "barrier" if resolved.is_active_run_barrier else "screen",
            "description": "",
            "signature_paths": [],
            "panel_types": [],
            "popup_types": [],
            "phase_types": [],
        },
    )

    sig_paths: list[str] = list(node_entry.get("signature_paths", []))
    raw_panels = ui_payload.get("activePanels", ())
    if isinstance(raw_panels, list):
        for panel in raw_panels:
            if not isinstance(panel, dict) or panel.get("isOpened", True) is False:
                continue
            p_path = str(panel.get("path", "") or "").strip()
            if p_path and p_path not in sig_paths:
                sig_paths.append(p_path)
    node_entry["signature_paths"] = sig_paths

    safe_buttons: list[dict[str, Any]] = []
    raw_buttons = ui_payload.get("buttons", ())
    if isinstance(raw_buttons, list):
        for btn in raw_buttons:
            if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                continue
            b_path = str(btn.get("path", "") or "").strip()
            b_name = str(btn.get("name", "") or "").strip()
            b_text = str(btn.get("text", "") or "").strip()
            if not is_safe_button(b_path, b_name, b_text):
                continue
            safe_buttons.append(
                {
                    "path": b_path,
                    "name": b_name,
                    "text": b_text,
                    "centerX": int(btn.get("centerX", 0) or 0),
                    "centerY": int(btn.get("centerY", 0) or 0),
                }
            )

    existing_discovered = {
        str(item.get("path", "")): item
        for item in node_entry.get("discovered_buttons", [])
        if isinstance(item, dict) and item.get("path")
    }
    for sb in safe_buttons:
        if sb["path"]:
            existing_discovered[sb["path"]] = sb
    if existing_discovered:
        node_entry["discovered_buttons"] = list(existing_discovered.values())

    edges_list: list[dict[str, Any]] = merged["edges"]
    for edge in edges_list:
        if not isinstance(edge, dict) or edge.get("src") != resolved.node:
            continue
        for sb in safe_buttons:
            if _button_matches_edge(sb, edge):
                if not edge.get("button_path") and sb["path"]:
                    edge["button_path"] = sb["path"]
                if not edge.get("button_text") and sb["text"]:
                    edge["button_text"] = sb["text"]
                if not edge.get("fallback_x") and sb["centerX"] > 0:
                    edge["fallback_x"] = sb["centerX"]
                if not edge.get("fallback_y") and sb["centerY"] > 0:
                    edge["fallback_y"] = sb["centerY"]
                break

    if (
        source_node
        and source_node not in ("Unknown", "Transition")
        and source_node != resolved.node
        and isinstance(clicked_button, dict)
    ):
        c_path = str(clicked_button.get("path", "") or "").strip()
        c_name = str(clicked_button.get("name", "") or "").strip()
        c_text = str(clicked_button.get("text", "") or "").strip()
        if is_safe_button(c_path, c_name, c_text):
            already_exists = any(
                isinstance(e, dict)
                and e.get("src") == source_node
                and e.get("dst") == resolved.node
                and str(e.get("button_path", "")) == c_path
                for e in edges_list
            )
            if not already_exists:
                edges_list.append(
                    {
                        "src": source_node,
                        "dst": resolved.node,
                        "kind": "navigate",
                        "button_path": c_path,
                        "button_text": c_text,
                        "fallback_x": int(clicked_button.get("centerX", 0) or 0),
                        "fallback_y": int(clicked_button.get("centerY", 0) or 0),
                        "cost": 1.0,
                        "description": "Discovered by live UI crawler.",
                    }
                )

    return merged


def crawl_live_ui(
    client: DirectBridgeClient | DryRunBridgeClient,
    graph_data: dict[str, Any],
    *,
    max_steps: int = 20,
    dry_run: bool = False,
    settle_sec: float = 0.4,
) -> dict[str, Any]:
    """Safely inspect (and optionally click safe non-barrier buttons) to enrich the graph."""
    updated = deepcopy(graph_data)
    visited_buttons: set[tuple[str, str]] = set()
    prev_node: str | None = None
    last_button: dict[str, Any] | None = None

    steps = max(1, int(max_steps))
    for _ in range(steps):
        client.assert_actk_safe()
        ui_payload = client.get_ui()
        mirror_payload = client.get_mirror_state()

        updated = merge_snapshot_into_graph(
            updated,
            ui_payload,
            mirror_payload,
            source_node=prev_node,
            clicked_button=last_button,
        )

        graph = NavigationGraph.from_dict(updated)
        resolved = resolve_ui_graph(ui_payload, mirror_payload, graph=graph)
        if resolved.is_active_run_barrier:
            break
        if dry_run:
            break
        if resolved.in_transition:
            time.sleep(settle_sec)
            continue

        next_btn: dict[str, Any] | None = None
        for btn in ui_payload.get("buttons", ()):
            if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                continue
            b_path = str(btn.get("path", "") or "").strip()
            b_name = str(btn.get("name", "") or "").strip()
            b_text = str(btn.get("text", "") or "").strip()
            if not is_safe_button(b_path, b_name, b_text):
                continue
            key = (resolved.node, b_path or b_text)
            if key in visited_buttons:
                continue
            visited_buttons.add(key)
            next_btn = btn
            break

        if next_btn is None:
            break

        prev_node = resolved.node
        last_button = next_btn
        client.click_button(
            path=str(next_btn.get("path", "") or ""),
            text=str(next_btn.get("text", "") or ""),
            fallback_x=int(next_btn.get("centerX", 0) or 0),
            fallback_y=int(next_btn.get("centerY", 0) or 0),
        )
        time.sleep(settle_sec)

    return updated


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Safety-guarded Limbus Company UI graph discovery crawler.",
    )
    parser.add_argument(
        "--bridge-url",
        default="http://127.0.0.1:8767",
        help="LimbudBridge HTTP base URL (default: http://127.0.0.1:8767).",
    )
    parser.add_argument(
        "--output",
        default=str(default_data_dir() / "ui_graph_map.json"),
        help="Target UI graph JSON path to load and update.",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=20,
        help="Maximum crawl steps before stopping (default: 20).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read-only snapshot merge without issuing any UI clicks.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    output_path = Path(args.output)
    if output_path.is_file():
        graph_data = json.loads(output_path.read_text(encoding="utf-8-sig"))
    else:
        graph_data = NavigationGraph.load_default().to_dict()

    direct = DirectBridgeClient(base_url=args.bridge_url)
    client: DirectBridgeClient | DryRunBridgeClient = (
        DryRunBridgeClient(direct) if args.dry_run else direct
    )

    try:
        with client:
            updated = crawl_live_ui(
                client,
                graph_data,
                max_steps=args.max_steps,
                dry_run=args.dry_run,
            )
    except (SpeedHackTrippedError, BridgeError) as exc:
        print(f"Crawler aborted safely: {exc}", file=sys.stderr)
        return 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(updated, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Updated UI navigation graph written to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
