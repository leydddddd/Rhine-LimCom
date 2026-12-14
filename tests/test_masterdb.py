from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from typing import Any

from limbud_assist.bridge import DirectBridgeClient
from limbud_assist.masterdb import (
    CombineRecipe,
    EgoGiftMeta,
    EventRule,
    MasterDB,
    ThemePackMeta,
)


def _write_utf8_bom_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Encode with UTF-8 BOM (utf-8-sig) to match Limbus Company Localize/en files.
    path.write_bytes(json.dumps(payload, indent=2).encode("utf-8-sig"))


def test_join_snapshot_utf8_bom_localize_and_yaml_overrides(tmp_path: Path) -> None:
    snapshot_path = tmp_path / "cache" / "masterdb_snapshot.json"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(
        json.dumps(
            {
                "egoGifts": [
                    {
                        "giftId": 9403,
                        "name": "Raw_9403",
                        "tier": 2,
                        "keyword": "Rupture",
                        "tags": ["story", "burst"],
                        "combineCost": 150,
                    },
                    {
                        "gift_id": 9020,
                        "name": "Raw_9020",
                        "tier": 2,
                        "keyword": "Bleed",
                        "tags": ["stagger"],
                        "combine_cost": 120,
                    },
                ],
                "combineRecipes": [
                    {
                        "resultGiftId": 2001,
                        "ingredientIds": [1001, 1002],
                        "resultKeyword": "Burn",
                        "resultTier": 4,
                    }
                ],
                "themePacks": [
                    {
                        "themeId": 1001,
                        "name": "Raw_Theme_1001",
                        "isEvent": False,
                        "normalWeight": 0.0,
                        "hardWeight": 0.0,
                    },
                    {
                        "themeId": 1005,
                        "name": "Raw_Theme_1005",
                        "isEvent": True,
                        "normalWeight": 1.0,
                        "hardWeight": 1.0,
                    },
                ],
                "startBuffs": [
                    {"id": "ADDITIONAL_START_COST", "name": "Cost Boost", "description": ""}
                ],
            }
        ),
        encoding="utf-8",
    )

    loc_dir = tmp_path / "Localize" / "en"
    _write_utf8_bom_json(
        loc_dir / "EN_MirrorDungeonTheme-1.json",
        {
            "dataList": [
                {"id": 1001, "name": "The Forgotten"},
                {"id": 1005, "name": "The Unloving"},
                {"id": 1101, "name": "Hell's Chicken"},
            ]
        },
    )
    _write_utf8_bom_json(
        loc_dir / "EN_EGOgift_MirrorDungeon-StoryTheme.json",
        {
            "dataList": [
                {"id": 9403, "name": "Ebony Brooch", "desc": "Inflict Rupture"},
                {"id": 9020, "name": "White Gossypium", "desc": "Un-stagger enemies"},
                {"id": 9555, "name": "White Gossypium Replica", "desc": "Localization-only"},
            ]
        },
    )
    _write_utf8_bom_json(
        loc_dir / "EN_DungeonStartBuffs_MD7.json",
        {
            "dataList": [
                {"id": "ADDITIONAL_START_COST", "description": "Starting Cost +{0}"},
            ]
        },
    )

    weights_path = tmp_path / "md_theme_weights.yaml"
    weights_path.write_text(
        "preferred_threshold: 1.5\n"
        "normal:\n"
        "  1005: -5.0\n"
        "  1101: 3.0\n"
        "hard:\n"
        "  1005: -8.0\n",
        encoding="utf-8",
    )

    events_path = tmp_path / "md_events.yaml"
    events_path.write_text(
        "blacklist_gift_ids:\n"
        "  - 9020\n"
        "events:\n"
        "  90100201:\n"
        "    preferred_choice_index: 1\n"
        "    avoid_gift_ids: [9020]\n"
        "    prefer_sin_check: false\n",
        encoding="utf-8",
    )

    db = MasterDB.load(
        snapshot_path=snapshot_path,
        localize_en_dir=loc_dir,
        theme_weights_path=weights_path,
        events_path=events_path,
    )

    gift = db.get_gift(9403)
    assert isinstance(gift, EgoGiftMeta)
    assert gift.name == "Ebony Brooch"
    assert gift.tier == 2
    assert gift.keyword == "Rupture"
    assert gift.tags == ("story", "burst")
    assert gift.combine_cost == 150

    assert db.preferred_threshold == 1.5
    packs = {p.theme_id: p for p in db.list_theme_packs()}
    assert packs[1001] == ThemePackMeta(1001, "The Forgotten", False, 0.0, 0.0)
    assert packs[1005] == ThemePackMeta(1005, "The Unloving", True, -5.0, -8.0)
    assert packs[1101] == ThemePackMeta(1101, "Hell's Chicken", False, 3.0, 0.0)

    assert db.get_theme_weight(1005, "normal") == -5.0
    assert db.get_theme_weight(1005, "HARD") == -8.0
    assert db.get_theme_weight(1101, "Normal") == 3.0
    assert db.get_theme_weight(1101, "hard") == 0.0

    rule = db.get_event_rule(90100201)
    assert rule == EventRule(
        event_id=90100201,
        preferred_choice_index=1,
        avoid_gift_ids=(9020,),
        prefer_sin_check=False,
    )

    assert db.blacklisted_gift_ids() == {9020}
    assert db.is_blacklisted_gift(9020) is True
    # Localization-only White Gossypium variant matched by name even if not in YAML IDs.
    assert db.is_blacklisted_gift(9555) is True
    assert db.is_blacklisted_gift(9403) is False

    start_buff = db.get_start_buff("ADDITIONAL_START_COST")
    assert start_buff is not None
    assert start_buff["name"] == "Cost Boost"
    assert start_buff["description"] == "Starting Cost +{0}"


def test_recipes_and_reserved_ingredients_release_when_owned(tmp_path: Path) -> None:
    snapshot_path = tmp_path / "masterdb_snapshot.json"
    snapshot_path.write_text(
        json.dumps(
            {
                "ego_gifts": [
                    {"id": 1001, "name": "Hellterfly's Dream", "tier": 1, "keyword": "Burn"},
                    {"id": 1002, "name": "Perversion", "tier": 2, "keyword": "Burn"},
                    {"id": 1003, "name": "Fiery Down", "tier": 3, "keyword": "Burn"},
                    {"id": 2001, "name": "Soothe the Dead", "tier": 4, "keyword": "Burn"},
                    {"id": 2002, "name": "Glimpse of Flames", "tier": 4, "keyword": "Combustion"},
                    {"id": 3001, "name": "Bleed Gift", "tier": 4, "keyword": "Bleed"},
                ],
                "combine_recipes": [
                    {
                        "result_gift_id": 2001,
                        "ingredient_ids": [1001, 1002],
                        "result_keyword": "Burn",
                        "result_tier": 4,
                    },
                    {
                        "result_gift_id": 2002,
                        "ingredient_ids": [1002, 1003],
                    },
                    {
                        "result_gift_id": 3001,
                        "ingredient_ids": [4001, 4002],
                        "result_keyword": "Bleed",
                        "result_tier": 4,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    db = MasterDB.load(
        snapshot_path=snapshot_path,
        localize_en_dir=tmp_path / "missing_loc",
        theme_weights_path=tmp_path / "missing_weights.yaml",
        events_path=tmp_path / "missing_events.yaml",
    )

    burn_recipes = db.recipes_for_archetype("burn")
    assert len(burn_recipes) == 2
    assert CombineRecipe(2001, (1001, 1002), "Burn", 4) in burn_recipes
    assert CombineRecipe(2002, (1002, 1003), "Combustion", 4) in burn_recipes
    assert db.recipes_for_archetype("BLEED") == [
        CombineRecipe(3001, (4001, 4002), "Bleed", 4)
    ]

    # Before owning 2001 or 2002: all ingredients for both Burn recipes are reserved.
    assert db.reserved_ingredients_for_archetype("Burn", owned_gift_ids={1001}) == {
        1001,
        1002,
        1003,
    }
    # Once 2002 is owned, 1003 is released, while 1002 stays reserved for 2001.
    assert db.reserved_ingredients_for_archetype("Burn", owned_gift_ids={2002}) == {
        1001,
        1002,
    }
    # Once both 2001 and 2002 are owned, no Burn ingredients remain reserved.
    assert db.reserved_ingredients_for_archetype("Burn", owned_gift_ids={2001, 2002}) == set()


def test_unknown_ids_return_neutral_fallbacks(tmp_path: Path) -> None:
    db = MasterDB.load(
        snapshot_path=tmp_path / "missing_snapshot.json",
        localize_en_dir=tmp_path / "missing_localize",
        theme_weights_path=tmp_path / "missing_weights.yaml",
        events_path=tmp_path / "missing_events.yaml",
    )

    unknown_gift = db.get_gift(999999)
    assert unknown_gift == EgoGiftMeta(999999, "Gift #999999", 1, "", (), 0)
    assert db.get_theme_weight(888888, "normal") == 0.0
    assert db.get_theme_weight(888888, "hard") == 0.0
    assert db.get_event_rule(777777) is None
    assert db.is_blacklisted_gift(999999) is False
    assert db.recipes_for_archetype("Burn") == []
    assert db.reserved_ingredients_for_archetype("Burn", {1, 2}) == set()
    assert db.list_theme_packs() == []


def test_sync_from_bridge_roundtrips_identically(tmp_path: Path) -> None:
    payload = {
        "egoGifts": [
            {
                "giftId": 9001,
                "name": "Hellterfly's Dream",
                "tier": 1,
                "keyword": "Burn",
                "tags": ["starter"],
                "combineCost": 100,
            }
        ],
        "combineRecipes": [
            {
                "resultGiftId": 9901,
                "ingredientIds": [9001, 9002],
                "resultKeyword": "Burn",
                "resultTier": 4,
            }
        ],
        "themePacks": [
            {
                "themeId": 1001,
                "name": "The Forgotten",
                "isEvent": False,
                "normalWeight": 0.5,
                "hardWeight": -1.0,
            }
        ],
        "startBuffs": [{"id": "EXTRA_COST", "name": "Extra Cost", "description": "+100 Cost"}],
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            body = json.dumps(payload).encode("utf-8") if self.path == "/static/mirror" else b"{}"
            status = 200 if self.path == "/static/mirror" else 404
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    client = DirectBridgeClient(base_url=f"http://{host}:{port}", timeout=2.0)

    try:
        target = tmp_path / "nested" / "cache" / "masterdb_snapshot.json"
        written = MasterDB.sync_from_bridge(client, target)
        assert written == target
        assert target.is_file()
        assert json.loads(target.read_text(encoding="utf-8")) == payload

        reloaded = MasterDB.load(
            snapshot_path=target,
            localize_en_dir=tmp_path / "missing_loc",
            theme_weights_path=tmp_path / "missing_weights.yaml",
            events_path=tmp_path / "missing_events.yaml",
        )
        assert reloaded.get_gift(9001) == EgoGiftMeta(
            9001, "Hellterfly's Dream", 1, "Burn", ("starter",), 100
        )
        assert reloaded.recipes_for_archetype("Burn") == [
            CombineRecipe(9901, (9001, 9002), "Burn", 4)
        ]
        assert reloaded.get_theme_weight(1001, "normal") == 0.5
        assert reloaded.get_theme_weight(1001, "hard") == -1.0
        assert reloaded.get_start_buff("EXTRA_COST") == {
            "id": "EXTRA_COST",
            "name": "Extra Cost",
            "description": "+100 Cost",
        }
    finally:
        client.close()
        server.shutdown()
        server.server_close()


def test_load_with_default_data_files_and_missing_snapshot_or_localize(tmp_path: Path) -> None:
    # Default call with no arguments must not raise even when cache/snapshot is absent.
    default_db = MasterDB.load()
    assert 9020 in default_db.blacklisted_gift_ids()
    assert default_db.is_blacklisted_gift(9020) is True
    assert default_db.is_blacklisted_gift(19020) is True
    assert default_db.is_blacklisted_gift(29020) is True
    assert default_db.get_theme_weight(1005, "normal") == -5.0
    assert default_db.get_theme_weight(1005, "hard") == -5.0
    assert default_db.get_theme_weight(1101, "normal") == 2.0
    assert default_db.get_event_rule(90100201) is not None

    # Explicit missing snapshot & localize dirs while using real default data/ YAML files.
    fallback_db = MasterDB.load(
        snapshot_path=tmp_path / "no_snapshot.json",
        localize_en_dir=tmp_path / "no_localize",
    )
    assert fallback_db.get_gift(999999).name == "Gift #999999"
    assert fallback_db.get_theme_weight(1005, "normal") == -5.0
    assert {9020, 19020, 29020}.issubset(fallback_db.blacklisted_gift_ids())
