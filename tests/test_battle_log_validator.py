from __future__ import annotations

import base64
from copy import deepcopy
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
from typing import Any

import pytest

from limbud_assist.battle_log import (
    SCHEMA_ANCHORS,
    BattleLogEnvelope,
    BattleLogParseError,
    BattleLogSet,
    ValidationConfig,
    check_schema_anchors,
    live_validation_config,
    parse_battle_log_envelope,
    parse_battle_log_file,
    parse_battle_log_set,
    validate_battle_log,
    validate_packet_sequence,
)


def _make_valid_battle_dict(*, wave_reset: bool = False) -> dict[str, Any]:
    """Build a realistic 2-wave, 4-round Limbus battle fixture.

    Players:
      uid=1001 (pid=10101, level=45, start_hp=210, start_mp=0)
      uid=1002 (pid=10203, level=45, start_hp=195, start_mp=0)
    Wave 1 enemies:
      uid=2001 (id=90011, hp=120) -> takes 70 dmg T1, 80 dmg (overkill) T2, dead at T3
      uid=2002 (id=90012, hp=90)  -> takes 90 dmg T1 (exact kill), dead at T2..T3
    Wave 2 enemy (spawns on T4 / wave 2):
      uid=3001 (id=90021, hp=160) -> takes 160 dmg T4 (battle ends)
    """
    w2_r1 = 1 if wave_reset else 4
    return {
        "v": 2,
        "before": {
            "t": 1,
            "sid": 500101,
            "egi": [
                {"id": 9001, "t": 1, "un": 0, "ul": 0},
            ],
            "egs": [2, 1, 0, 1, 0, 2, 1],
            "un": [
                {
                    "pid": 10101,
                    "l": 45,
                    "sl": 4,
                    "pn": 1,
                    "hp": 210,
                    "mp": 0,
                    "egs": [{"id": 20101, "l": 4}],
                },
                {
                    "pid": 10203,
                    "l": 45,
                    "sl": 4,
                    "pn": 2,
                    "hp": 195,
                    "mp": 0,
                    "egs": [{"id": 20201, "l": 3}],
                },
            ],
            "f": 101,
        },
        "logs": [
            {
                "w": 1,
                "r": 1,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 210, "mp": 0, "bf": []},
                    {"uid": 1002, "id": 10203, "hp": 195, "mp": 0, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 120, "mp": 0, "bf": []},
                    {"uid": 2002, "id": 90012, "hp": 90, "mp": 0, "bf": []},
                ],
                "sk": [
                    {
                        "uid": 1001,
                        "aid": 1,
                        "sid": 1010101,
                        "ty": 1,
                        "ta": 2001,
                        "i": 0,
                        "aw": 0,
                        "tc": 2,
                    },
                    {
                        "uid": 1002,
                        "aid": 2,
                        "sid": 1020302,
                        "ty": 1,
                        "ta": 2002,
                        "i": 0,
                        "aw": 0,
                        "tc": 3,
                    },
                ],
                "egs": [2, 1, 0, 1, 0, 2, 1],
                "dam": [
                    {"id1": 1001, "id2": 2001, "aid": 1, "val": 70, "dst": 0, "bfk": 0},
                    {"id1": 1002, "id2": 2002, "aid": 2, "val": 90, "dst": 0, "bfk": 0},
                    {"id1": 2001, "id2": 1001, "aid": 3, "val": 25, "dst": 0, "bfk": 0},
                ],
            },
            {
                "w": 1,
                "r": 2,
                "ba": [
                    {
                        "uid": 1001,
                        "id": 10101,
                        "hp": 185,
                        "mp": 12,
                        "bf": [{"id": 1001, "va": 2}],
                    },
                    {"uid": 1002, "id": 10203, "hp": 195, "mp": 15, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 50, "mp": -10, "bf": []},
                    {"uid": 2002, "id": 90012, "hp": 0, "mp": -20, "bf": []},
                ],
                "sk": [
                    {
                        "uid": 1001,
                        "aid": 4,
                        "sid": 1010103,
                        "ty": 1,
                        "ta": 2001,
                        "i": 0,
                        "aw": 0,
                        "tc": 3,
                    }
                ],
                "egs": [4, 2, 0, 1, 0, 2, 1],
                "dam": [
                    # Lethal overkill: 80 damage on 50 HP enemy
                    {"id1": 1001, "id2": 2001, "aid": 4, "val": 80, "dst": 0, "bfk": 0},
                ],
            },
            {
                "w": 1,
                "r": 3,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 185, "mp": 18, "bf": []},
                    {"uid": 1002, "id": 10203, "hp": 195, "mp": 15, "bf": []},
                    # Dead enemies remain in ba snapshot at hp=0 for rest of wave
                    {"uid": 2001, "id": 90011, "hp": 0, "mp": -20, "bf": []},
                    {"uid": 2002, "id": 90012, "hp": 0, "mp": -20, "bf": []},
                ],
                "sk": [
                    {
                        "uid": 1002,
                        "aid": 5,
                        "sid": 1020301,
                        "ty": 1,
                        "ta": 2001,
                        "i": 0,
                        "aw": 0,
                        "tc": 1,
                    }
                ],
                "egs": [4, 2, 1, 1, 0, 2, 1],
                "dam": [],
            },
            {
                "w": 2,
                "r": w2_r1,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 185, "mp": 22, "bf": []},
                    {"uid": 1002, "id": 10203, "hp": 195, "mp": 18, "bf": []},
                    {"uid": 3001, "id": 90021, "hp": 160, "mp": 0, "bf": []},
                ],
                "sk": [
                    {
                        "uid": 1001,
                        "aid": 6,
                        "sid": 1010102,
                        "ty": 1,
                        "ta": 3001,
                        "i": 0,
                        "aw": 0,
                        "tc": 3,
                    }
                ],
                "egs": [5, 2, 1, 1, 0, 2, 1],
                "dam": [
                    {"id1": 1001, "id2": 3001, "aid": 6, "val": 160, "dst": 0, "bfk": 0},
                ],
            },
        ],
    }


def _make_valid_envelope_dict(
    *,
    uuid_str: str = "550e8400-e29b-41d4-a716-446655440000",
    packet_id: int = 101,
    battle_start_ms: int = 1_700_000_000_000,
    request_date_ms: int = 1_700_000_032_000,  # 32s / 4 rounds = 8.0s/round
    log_payload: Any = None,
) -> dict[str, Any]:
    if log_payload is None:
        log_payload = json.dumps(_make_valid_battle_dict())
    return {
        "type": "ReqPacket_BattleLog",
        "uuid": uuid_str,
        "platform": 1,
        "packetId": packet_id,
        "battleStartMs": battle_start_ms,
        "requestDateMs": request_date_ms,
        "log": log_payload,
    }


# ---------------------------------------------------------------------------
# 1. Schema parsing tests
# ---------------------------------------------------------------------------


def test_parse_battle_log_set_valid_and_immutable() -> None:
    raw = _make_valid_battle_dict()
    parsed = parse_battle_log_set(raw)
    assert isinstance(parsed, BattleLogSet)
    assert parsed.v == 2
    assert len(parsed.before.un) == 2
    assert len(parsed.logs) == 4
    assert parsed.logs[1].ba[0].bf[0].id == 1001
    with pytest.raises(FrozenInstanceError):
        parsed.v = 99  # type: ignore[misc]


def test_parse_battle_log_file_utf8_and_bom(tmp_path: Path) -> None:
    raw = _make_valid_battle_dict()
    p_utf8 = tmp_path / "battle.json"
    p_utf8.write_text(json.dumps(raw), encoding="utf-8")
    assert parse_battle_log_file(p_utf8).before.sid == 500101

    p_bom = tmp_path / "battle_bom.json"
    p_bom.write_bytes(b"\xef\xbb\xbf" + json.dumps(raw).encode("utf-8"))
    assert parse_battle_log_file(p_bom).before.sid == 500101


def test_parse_battle_log_envelope_all_log_encodings() -> None:
    raw_log = _make_valid_battle_dict()
    raw_json = json.dumps(raw_log)
    raw_b64 = base64.b64encode(raw_json.encode("utf-8")).decode("ascii")
    raw_bytes = list(raw_json.encode("utf-8"))

    for encoded in (raw_json, raw_b64, raw_bytes, raw_log):
        env, log_set = parse_battle_log_envelope(
            _make_valid_envelope_dict(log_payload=encoded)
        )
        assert isinstance(env, BattleLogEnvelope)
        assert env.packet_id == 101
        assert env.request_date_ms == 1_700_000_032_000
        assert env.battle_start_ms == 1_700_000_000_000
        assert len(log_set.logs) == 4

    # snake_case optional aliases also accepted
    snake_env_dict = {
        "type": "ReqPacket_BattleLog",
        "uuid": "550e8400-e29b-41d4-a716-446655440001",
        "platform": 0,
        "packet_id": 5,
        "request_date_ms": 1_700_000_040_000,
        "battle_start_ms": 1_700_000_010_000,
        "log": raw_log,
    }
    env2, _ = parse_battle_log_envelope(json.dumps(snake_env_dict))
    assert env2.packet_id == 5


def test_schema_strict_vs_lenient_and_type_rejections() -> None:
    # Missing key
    missing = _make_valid_battle_dict()
    del missing["before"]["f"]
    with pytest.raises(BattleLogParseError, match="missing required keys"):
        parse_battle_log_set(missing)

    # Extra key rejected in strict=True, allowed in strict=False
    extra = _make_valid_battle_dict()
    extra["logs"][0]["dam"][0]["unexpected"] = 42
    with pytest.raises(BattleLogParseError, match="unexpected keys"):
        parse_battle_log_set(extra, strict=True)
    lenient = parse_battle_log_set(extra, strict=False)
    assert lenient.logs[0].dam[0].val == 70

    # Bool-as-int rejection across structs and envelope
    bool_trap = _make_valid_battle_dict()
    bool_trap["v"] = True
    with pytest.raises(BattleLogParseError, match="expected int, got bool"):
        parse_battle_log_set(bool_trap)

    bool_egs = _make_valid_battle_dict()
    bool_egs["before"]["egs"][0] = False
    with pytest.raises(BattleLogParseError, match="expected int, got bool"):
        parse_battle_log_set(bool_egs)

    bool_byte_env = _make_valid_envelope_dict(log_payload=[True, False])
    with pytest.raises(BattleLogParseError, match="expected int, got bool"):
        parse_battle_log_envelope(bool_byte_env)

    # Float, str, None rejected as int
    for bad_val in (1.5, "10", None):
        bad = _make_valid_battle_dict()
        bad["logs"][0]["ba"][0]["hp"] = bad_val
        with pytest.raises(BattleLogParseError, match="expected int"):
            parse_battle_log_set(bad)

    # Malformed JSON and out-of-range byte
    with pytest.raises(BattleLogParseError, match="malformed JSON"):
        parse_battle_log_set("{not valid json")

    with pytest.raises(BattleLogParseError, match="out of range"):
        parse_battle_log_envelope(_make_valid_envelope_dict(log_payload=[123, 300]))


def test_check_schema_anchors_drift_detection() -> None:
    assert "BattleLogSet" in SCHEMA_ANCHORS
    valid_raw = _make_valid_battle_dict()
    assert check_schema_anchors(valid_raw) == []
    assert check_schema_anchors(_make_valid_envelope_dict(log_payload=valid_raw)) == []

    drifted = _make_valid_battle_dict()
    drifted["logs"][1]["ba"][0]["extra_field"] = 1
    del drifted["logs"][0]["sk"][0]["tc"]
    msgs = check_schema_anchors(drifted)
    assert len(msgs) == 2
    assert any("unexpected fields ['extra_field']" in m for m in msgs)
    assert any("missing fields ['tc']" in m for m in msgs)


# ---------------------------------------------------------------------------
# 2. Positive validation tests
# ---------------------------------------------------------------------------


def test_valid_battle_with_envelope_passes_all_7_invariants() -> None:
    env, log_set = parse_battle_log_envelope(_make_valid_envelope_dict())
    report = validate_battle_log(log_set, envelope=env)
    assert report.passed is True
    assert report.has_warnings is False
    assert report.status == "PASS"
    assert len(report.results) == 7
    assert all(r.status == "PASS" for r in report.results)
    assert "ValidationReport [PASS]" in report.summary()


def test_standalone_battle_log_without_envelope_warns_only_on_inv7() -> None:
    log_set = parse_battle_log_set(_make_valid_battle_dict())
    report = validate_battle_log(log_set)
    assert report.passed is True
    assert report.has_warnings is True
    assert report.status == "WARN"
    for inv_id in range(1, 7):
        assert report.by_id(inv_id).status == "PASS"
    assert report.by_id(7).status == "WARN"


# ---------------------------------------------------------------------------
# 3. Targeted negative tests per invariant (1..7)
# ---------------------------------------------------------------------------


def test_invariant_1_hp_mp_reconciliation() -> None:
    # (a) Start HP mismatch vs before.un
    raw_start = _make_valid_battle_dict()
    raw_start["before"]["un"][0]["hp"] = 200
    rep = validate_battle_log(parse_battle_log_set(raw_start))
    assert rep.by_id(1).status == "FAIL"

    # (b) Unlogged damage mismatch (hp dropped too much without matching dam)
    raw_dmg = _make_valid_battle_dict()
    raw_dmg["logs"][0]["dam"][2]["val"] = 10  # 210 - 10 != 185
    rep2 = validate_battle_log(parse_battle_log_set(raw_dmg))
    assert rep2.by_id(1).status == "FAIL"

    # (c) Lethal kill without enough damage (hp=50 -> 0 with only 30 damage)
    raw_lethal = _make_valid_battle_dict()
    raw_lethal["logs"][1]["dam"][0]["val"] = 30
    rep3 = validate_battle_log(parse_battle_log_set(raw_lethal))
    assert rep3.by_id(1).status == "FAIL"

    # (d) Overkill kill passes cleanly (already tested by fixture T2: 50 HP takes 80 dmg -> 0)
    assert validate_battle_log(parse_battle_log_set(_make_valid_battle_dict())).by_id(1).status == "PASS"


def test_invariant_2_per_round_monotonicity() -> None:
    # (a) Dead unit resurrecting from HP 0
    raw_res = _make_valid_battle_dict()
    raw_res["logs"][2]["ba"][3]["hp"] = 25
    rep = validate_battle_log(parse_battle_log_set(raw_res))
    assert rep.by_id(2).status == "FAIL"

    # (b) Dead unit gaining MP
    raw_dead_mp = _make_valid_battle_dict()
    raw_dead_mp["logs"][2]["ba"][3]["mp"] = 5
    rep_mp = validate_battle_log(parse_battle_log_set(raw_dead_mp))
    assert rep_mp.by_id(2).status == "FAIL"

    # (c) Unlogged HP increase: FAIL by default, WARN when allow_unlogged_hp_heal=True
    raw_heal = _make_valid_battle_dict()
    raw_heal["logs"][2]["ba"][0]["hp"] = 200  # up from 185
    raw_heal["logs"][3]["ba"][0]["hp"] = 200
    log_heal = parse_battle_log_set(raw_heal)
    rep_fail = validate_battle_log(log_heal)
    assert rep_fail.by_id(1).status == "FAIL"
    assert rep_fail.by_id(2).status == "FAIL"

    rep_warn = validate_battle_log(
        log_heal, config=ValidationConfig(allow_unlogged_hp_heal=True)
    )
    assert rep_warn.by_id(1).status == "WARN"
    assert rep_warn.by_id(2).status == "WARN"
    assert rep_warn.passed is True

    # (d) Excessive MP delta per round (> 45)
    raw_mp_jump = _make_valid_battle_dict()
    raw_mp_jump["logs"][0]["ba"][0]["mp"] = -20
    raw_mp_jump["before"]["un"][0]["mp"] = -20
    raw_mp_jump["logs"][1]["ba"][0]["mp"] = 30  # delta = 50 > 45
    rep_jump = validate_battle_log(parse_battle_log_set(raw_mp_jump))
    assert rep_jump.by_id(2).status == "FAIL"


def test_invariant_3_uid_roster_stability() -> None:
    # (a) Duplicate uid in single turn ba
    raw_dup = _make_valid_battle_dict()
    raw_dup["logs"][0]["ba"].append(deepcopy(raw_dup["logs"][0]["ba"][0]))
    assert validate_battle_log(parse_battle_log_set(raw_dup)).by_id(3).status == "FAIL"

    # (b) uid changing unit id across turns
    raw_swap = _make_valid_battle_dict()
    raw_swap["logs"][1]["ba"][0]["id"] = 10999
    assert validate_battle_log(parse_battle_log_set(raw_swap)).by_id(3).status == "FAIL"

    # (c) Mid-wave vanishing unit
    raw_vanish = _make_valid_battle_dict()
    raw_vanish["logs"][2]["ba"] = raw_vanish["logs"][2]["ba"][:3]  # drop dead uid 2002
    assert validate_battle_log(parse_battle_log_set(raw_vanish)).by_id(3).status == "FAIL"

    # (d) Player unit vanishing on wave 2
    raw_p_vanish = _make_valid_battle_dict()
    raw_p_vanish["logs"][3]["ba"] = [
        b for b in raw_p_vanish["logs"][3]["ba"] if b["uid"] != 1002
    ]
    assert validate_battle_log(parse_battle_log_set(raw_p_vanish)).by_id(3).status == "FAIL"

    # (e) Unknown target id2 in DamageLog
    raw_bad_dam = _make_valid_battle_dict()
    raw_bad_dam["logs"][0]["dam"].append(
        {"id1": 1001, "id2": 99999, "aid": 9, "val": 10, "dst": 0, "bfk": 0}
    )
    assert validate_battle_log(parse_battle_log_set(raw_bad_dam)).by_id(3).status == "FAIL"

    # (f) Unknown uid in SkillLog
    raw_bad_sk = _make_valid_battle_dict()
    raw_bad_sk["logs"][0]["sk"][0]["uid"] = 88888
    assert validate_battle_log(parse_battle_log_set(raw_bad_sk)).by_id(3).status == "FAIL"


def test_invariant_4_sequential_round_wave_counters() -> None:
    # Valid wave-reset numbering passes
    rep_reset = validate_battle_log(
        parse_battle_log_set(_make_valid_battle_dict(wave_reset=True))
    )
    assert rep_reset.by_id(4).status == "PASS"
    assert rep_reset.passed is True

    # Empty logs -> FAIL on #4 only
    raw_empty = _make_valid_battle_dict()
    raw_empty["logs"] = []
    rep_empty = validate_battle_log(parse_battle_log_set(raw_empty))
    assert rep_empty.by_id(4).status == "FAIL"
    assert rep_empty.by_id(1).status == "PASS"

    # Starting at round 2
    raw_r2 = _make_valid_battle_dict()
    raw_r2["logs"][0]["r"] = 2
    assert validate_battle_log(parse_battle_log_set(raw_r2)).by_id(4).status == "FAIL"

    # Skipped round
    raw_skip = _make_valid_battle_dict()
    raw_skip["logs"][2]["r"] = 4
    assert validate_battle_log(parse_battle_log_set(raw_skip)).by_id(4).status == "FAIL"

    # Repeated round
    raw_rep = _make_valid_battle_dict()
    raw_rep["logs"][1]["r"] = 1
    assert validate_battle_log(parse_battle_log_set(raw_rep)).by_id(4).status == "FAIL"

    # Wave skip and wave regression
    raw_wskip = _make_valid_battle_dict()
    raw_wskip["logs"][3]["w"] = 3
    assert validate_battle_log(parse_battle_log_set(raw_wskip)).by_id(4).status == "FAIL"

    raw_wreg = _make_valid_battle_dict()
    raw_wreg["logs"][3]["w"] = 1
    raw_wreg["logs"][2]["w"] = 2
    assert validate_battle_log(parse_battle_log_set(raw_wreg)).by_id(4).status == "FAIL"


def test_invariant_5_ego_stock_consistency() -> None:
    # Wrong length
    raw_len = _make_valid_battle_dict()
    raw_len["before"]["egs"] = [1, 2, 3]
    assert validate_battle_log(parse_battle_log_set(raw_len)).by_id(5).status == "FAIL"

    # Negative stock
    raw_neg = _make_valid_battle_dict()
    raw_neg["logs"][1]["egs"][0] = -1
    assert validate_battle_log(parse_battle_log_set(raw_neg)).by_id(5).status == "FAIL"

    # Extreme turn delta
    raw_delta = _make_valid_battle_dict()
    raw_delta["logs"][1]["egs"][0] = 50
    assert validate_battle_log(parse_battle_log_set(raw_delta)).by_id(5).status == "FAIL"

    # Stock gain with empty skill list
    raw_no_sk = _make_valid_battle_dict()
    raw_no_sk["logs"][1]["sk"] = []
    assert validate_battle_log(parse_battle_log_set(raw_no_sk)).by_id(5).status == "FAIL"


def test_invariant_6_plausibility_boundaries() -> None:
    # Negative damage
    raw_neg = _make_valid_battle_dict()
    raw_neg["logs"][0]["dam"].append(
        {"id1": 1001, "id2": 2001, "aid": 9, "val": -5, "dst": 0, "bfk": 0}
    )
    assert validate_battle_log(parse_battle_log_set(raw_neg)).by_id(6).status == "FAIL"

    # Invalid dst
    raw_dst = _make_valid_battle_dict()
    raw_dst["logs"][0]["dam"][0]["dst"] = 99
    assert validate_battle_log(parse_battle_log_set(raw_dst)).by_id(6).status == "FAIL"

    # Single-hit damage over hard cap (> 10000)
    raw_cap = _make_valid_battle_dict()
    raw_cap["logs"][3]["dam"][0]["val"] = 12000
    assert validate_battle_log(parse_battle_log_set(raw_cap)).by_id(6).status == "FAIL"

    # Single-hit damage in WARN band (2800 for level 45 unit where cap is 6750)
    raw_warn = _make_valid_battle_dict()
    raw_warn["logs"][3]["ba"][2]["hp"] = 2800
    raw_warn["logs"][3]["dam"][0]["val"] = 2800
    env, log_warn = parse_battle_log_envelope(
        _make_valid_envelope_dict(log_payload=raw_warn)
    )
    rep_warn = validate_battle_log(log_warn, envelope=env)
    assert rep_warn.by_id(6).status == "WARN"
    assert rep_warn.passed is True

    # Attacker level ratio breach: level 10 -> cap 2500, val=3000 fails
    raw_lvl = _make_valid_battle_dict()
    raw_lvl["before"]["un"][0]["l"] = 10
    raw_lvl["logs"][3]["ba"][2]["hp"] = 3000
    raw_lvl["logs"][3]["dam"][0]["val"] = 3000
    assert validate_battle_log(parse_battle_log_set(raw_lvl)).by_id(6).status == "FAIL"

    # Out-of-range MP
    raw_mp = _make_valid_battle_dict()
    raw_mp["logs"][2]["ba"][0]["mp"] = 60
    assert validate_battle_log(parse_battle_log_set(raw_mp)).by_id(6).status == "FAIL"


def test_invariant_7_envelope_and_cross_packet_sequence() -> None:
    log_set = parse_battle_log_set(_make_valid_battle_dict())

    # Malformed UUID
    env_bad_uuid, _ = parse_battle_log_envelope(
        _make_valid_envelope_dict(uuid_str="not-a-uuid")
    )
    assert validate_battle_log(log_set, envelope=env_bad_uuid).by_id(7).status == "FAIL"

    # Invalid platform / packet_id
    env_bad_plat = BattleLogEnvelope(
        type="ReqPacket_BattleLog",
        uuid="550e8400-e29b-41d4-a716-446655440000",
        platform=-1,
        packet_id=0,
    )
    assert validate_battle_log(log_set, envelope=env_bad_plat).by_id(7).status == "FAIL"

    # Negative battle duration
    env_neg_dur, _ = parse_battle_log_envelope(
        _make_valid_envelope_dict(
            battle_start_ms=1_700_000_050_000,
            request_date_ms=1_700_000_040_000,
        )
    )
    assert validate_battle_log(log_set, envelope=env_neg_dur).by_id(7).status == "FAIL"

    # Impossible seconds/round (< 2.0s/round -> FAIL)
    env_fast, _ = parse_battle_log_envelope(
        _make_valid_envelope_dict(
            battle_start_ms=1_700_000_000_000,
            request_date_ms=1_700_000_004_000,  # 4s / 4 rounds = 1.0s/round
        )
    )
    assert validate_battle_log(log_set, envelope=env_fast).by_id(7).status == "FAIL"

    # Compressed cadence (3.0s/round -> WARN, passed=True)
    env_warn, _ = parse_battle_log_envelope(
        _make_valid_envelope_dict(
            battle_start_ms=1_700_000_000_000,
            request_date_ms=1_700_000_012_000,  # 12s / 4 rounds = 3.0s/round
        )
    )
    rep_warn = validate_battle_log(log_set, envelope=env_warn)
    assert rep_warn.by_id(7).status == "WARN"
    assert rep_warn.passed is True

    # Sequence validation: valid monotonic sequence passes
    e1, l1 = parse_battle_log_envelope(
        _make_valid_envelope_dict(
            uuid_str="550e8400-e29b-41d4-a716-446655440001",
            packet_id=1,
            battle_start_ms=1_700_000_000_000,
            request_date_ms=1_700_000_030_000,
        )
    )
    e2, l2 = parse_battle_log_envelope(
        _make_valid_envelope_dict(
            uuid_str="550e8400-e29b-41d4-a716-446655440002",
            packet_id=2,
            battle_start_ms=1_700_000_035_000,
            request_date_ms=1_700_000_065_000,
        )
    )
    reports_ok, seq_ok = validate_packet_sequence([(e1, l1), (e2, l2)])
    assert all(r.status == "PASS" for r in reports_ok)
    assert seq_ok.status == "PASS"

    # Sequence violation: duplicate UUID, non-increasing packet_id, short inter-battle gap
    e_bad, l_bad = parse_battle_log_envelope(
        _make_valid_envelope_dict(
            uuid_str="550e8400-e29b-41d4-a716-446655440001",
            packet_id=1,
            battle_start_ms=1_700_000_030_500,
            request_date_ms=1_700_000_031_500,  # 1.5s after e1
        )
    )
    _, seq_fail = validate_packet_sequence([(e1, l1), (e_bad, l_bad)])
    assert seq_fail.status == "FAIL"
    assert any("duplicate packet UUID" in d for d in seq_fail.details)
    assert any("non-increasing packet_id" in d for d in seq_fail.details)
    assert any("inter-battle interval" in d for d in seq_fail.details)


# ---------------------------------------------------------------------------
# 4. W6 live-capture calibration tests
# ---------------------------------------------------------------------------


def _make_base_live_test_dict(
    *,
    extra_un: list[dict[str, Any]] | None = None,
    ba_turns: list[list[dict[str, Any]]] | None = None,
    dam_turns: list[list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Build a minimal 2-turn single-wave fixture for targeted W6 calibration checks."""
    un = [
        {
            "pid": 10101,
            "l": 45,
            "sl": 4,
            "pn": 1,
            "hp": 200,
            "mp": 0,
            "egs": [{"id": 20101, "l": 4}],
        }
    ]
    if extra_un:
        un.extend(extra_un)
    default_ba = [
        [
            {"uid": 1, "id": 10101, "hp": 200, "mp": 0, "bf": []},
            {"uid": 10, "id": 1092, "hp": 100, "mp": 0, "bf": []},
        ],
        [
            {"uid": 1, "id": 10101, "hp": 200, "mp": 5, "bf": []},
            {"uid": 10, "id": 1092, "hp": 100, "mp": 0, "bf": []},
        ],
    ]
    default_dam: list[list[dict[str, Any]]] = [[], []]
    ba_list = ba_turns if ba_turns is not None else default_ba
    dam_list = dam_turns if dam_turns is not None else default_dam
    logs = []
    for idx, (ba, dam) in enumerate(zip(ba_list, dam_list), start=1):
        logs.append(
            {
                "w": 1,
                "r": idx,
                "ba": ba,
                "sk": [
                    {
                        "uid": 1,
                        "aid": idx,
                        "sid": 1010101,
                        "ty": 1,
                        "ta": 10,
                        "i": 0,
                        "aw": 0,
                        "tc": 1,
                    }
                ],
                "egs": [2, 1, 0, 1, 0, 2, 1],
                "dam": dam,
            }
        )
    return {
        "v": 2,
        "before": {
            "t": 1,
            "sid": 500101,
            "egi": [{"id": 9001, "t": 1, "un": 0, "ul": 0}],
            "egs": [2, 1, 0, 1, 0, 2, 1],
            "un": un,
            "f": 101,
        },
        "logs": logs,
    }


def test_w6_live_calibrated_sample_fixture_strict_fails_and_live_warns() -> None:
    fixture = Path(__file__).parent / "fixtures" / "battle_log" / "live_calibrated_sample.json"
    env, log_set = parse_battle_log_envelope(fixture.read_text(encoding="utf-8"))

    strict_rep = validate_battle_log(log_set, envelope=env)
    assert strict_rep.passed is False
    assert strict_rep.status == "FAIL"
    assert strict_rep.by_id(1).status == "FAIL"
    assert strict_rep.by_id(2).status == "FAIL"
    assert strict_rep.by_id(3).status == "FAIL"

    live_rep = validate_battle_log(log_set, envelope=env, config=live_validation_config())
    assert live_rep.passed is True
    assert live_rep.status == "WARN"
    assert live_rep.by_id(1).status == "WARN"
    assert live_rep.by_id(2).status == "WARN"
    assert live_rep.by_id(3).status == "WARN"
    for inv_id in range(4, 8):
        assert live_rep.by_id(inv_id).status == "PASS"


def test_w6_o1_unmatched_bench_unit_strict_fail_vs_live_warn() -> None:
    raw = _make_base_live_test_dict(
        extra_un=[
            {
                "pid": 11201,
                "l": 45,
                "sl": 4,
                "pn": 2,
                "hp": 180,
                "mp": 0,
                "egs": [{"id": 21201, "l": 2}],
            }
        ]
    )
    log_set = parse_battle_log_set(raw)

    strict_rep = validate_battle_log(log_set)
    assert strict_rep.by_id(1).status == "FAIL"
    assert any("pid=11201" in d for d in strict_rep.by_id(1).details)

    live_rep = validate_battle_log(log_set, config=live_validation_config())
    assert live_rep.by_id(1).status == "WARN"
    assert live_rep.passed is True
    assert any("bench/undeployed" in d for d in live_rep.by_id(1).details)


def test_w6_o2a_body_part_pairing_duplicate_ids_and_multipart_abnormality() -> None:
    # Duplicate enemy IDs: (uid=10/11 id=1092/109201) and (uid=12/13 id=1092/109201)
    # Plus multi-part Abnormality: uid=20 id=8001 with parts uid=21 id=800101 and uid=22 id=800102
    raw = _make_base_live_test_dict(
        ba_turns=[
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 0, "bf": []},
                {"uid": 10, "id": 1092, "hp": 150, "mp": 0, "bf": []},
                {"uid": 11, "id": 109201, "hp": 100, "mp": 0, "bf": []},
                {"uid": 12, "id": 1092, "hp": 120, "mp": 0, "bf": []},
                {"uid": 13, "id": 109201, "hp": 80, "mp": 0, "bf": []},
                {"uid": 20, "id": 8001, "hp": 500, "mp": 0, "bf": []},
                {"uid": 21, "id": 800101, "hp": 200, "mp": 0, "bf": []},
                {"uid": 22, "id": 800102, "hp": 200, "mp": 0, "bf": []},
            ],
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 5, "bf": []},
                {"uid": 10, "id": 1092, "hp": 110, "mp": 0, "bf": []},
                {"uid": 11, "id": 109201, "hp": 60, "mp": 0, "bf": []},
                {"uid": 12, "id": 1092, "hp": 70, "mp": 0, "bf": []},
                {"uid": 13, "id": 109201, "hp": 30, "mp": 0, "bf": []},
                {"uid": 20, "id": 8001, "hp": 380, "mp": 0, "bf": []},
                {"uid": 21, "id": 800101, "hp": 150, "mp": 0, "bf": []},
                {"uid": 22, "id": 800102, "hp": 130, "mp": 0, "bf": []},
            ],
        ],
        dam_turns=[
            [
                {"id1": 1, "id2": 11, "aid": 1, "val": 40, "dst": 0, "bfk": 0},
                {"id1": 1, "id2": 13, "aid": 2, "val": 50, "dst": 0, "bfk": 0},
                {"id1": 1, "id2": 21, "aid": 3, "val": 50, "dst": 0, "bfk": 0},
                {"id1": 1, "id2": 22, "aid": 4, "val": 70, "dst": 0, "bfk": 0},
            ],
            [],
        ],
    )
    log_set = parse_battle_log_set(raw)

    strict_rep = validate_battle_log(log_set)
    assert strict_rep.by_id(1).status == "FAIL"
    assert strict_rep.by_id(2).status == "FAIL"

    live_rep = validate_battle_log(log_set, config=live_validation_config())
    assert live_rep.by_id(1).status == "PASS"
    assert live_rep.by_id(2).status == "PASS"
    assert live_rep.by_id(3).status == "PASS"
    assert live_rep.passed is True


def test_w6_o2b_shield_mitigation_per_turn_and_end_state() -> None:
    # Part uid=11 starts at 100, takes 40 logged dmg, drops only to 75 (15 shielded)
    # Body uid=10 starts at 200, takes 40 effective dmg, drops to 160 (exact)
    raw = _make_base_live_test_dict(
        ba_turns=[
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 0, "bf": []},
                {"uid": 10, "id": 1092, "hp": 200, "mp": 0, "bf": []},
                {"uid": 11, "id": 109201, "hp": 100, "mp": 0, "bf": []},
            ],
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 5, "bf": []},
                {"uid": 10, "id": 1092, "hp": 160, "mp": 0, "bf": []},
                {"uid": 11, "id": 109201, "hp": 75, "mp": 0, "bf": []},
            ],
        ],
        dam_turns=[
            [{"id1": 1, "id2": 11, "aid": 1, "val": 40, "dst": 0, "bfk": 0}],
            [],
        ],
    )
    log_set = parse_battle_log_set(raw)

    strict_rep = validate_battle_log(log_set)
    assert strict_rep.by_id(1).status == "FAIL"

    live_rep = validate_battle_log(log_set, config=live_validation_config())
    inv1 = live_rep.by_id(1)
    assert inv1.status == "WARN"
    assert live_rep.passed is True
    assert any("unlogged HP mitigation/shield" in d and "uid=11" in d for d in inv1.details)
    # End-state for uid=11 must not emit a FAIL detail when mitigation flag covers the surplus
    assert not any("End-state uid=11" in d for d in inv1.details)


def test_w6_o2c_and_small_drift_vs_large_drop() -> None:
    # (a) Unlogged +5 heal
    raw_heal = _make_base_live_test_dict(
        ba_turns=[
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 0, "bf": []},
                {"uid": 10, "id": 1092, "hp": 100, "mp": 0, "bf": []},
            ],
            [
                {"uid": 1, "id": 10101, "hp": 205, "mp": 5, "bf": []},
                {"uid": 10, "id": 1092, "hp": 100, "mp": 0, "bf": []},
            ],
        ]
    )
    log_heal = parse_battle_log_set(raw_heal)
    assert validate_battle_log(log_heal).by_id(1).status == "FAIL"
    assert validate_battle_log(log_heal).by_id(2).status == "FAIL"
    live_heal = validate_battle_log(log_heal, config=live_validation_config())
    assert live_heal.by_id(1).status == "WARN"
    assert live_heal.by_id(2).status == "WARN"
    assert live_heal.passed is True

    # (b) Small unlogged HP drop <= 5 (drift=5): FAIL strict, WARN live
    raw_small_drift = _make_base_live_test_dict(
        ba_turns=[
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 0, "bf": []},
                {"uid": 10, "id": 1092, "hp": 100, "mp": 0, "bf": []},
            ],
            [
                {"uid": 1, "id": 10101, "hp": 195, "mp": 5, "bf": []},
                {"uid": 10, "id": 1092, "hp": 100, "mp": 0, "bf": []},
            ],
        ]
    )
    log_small = parse_battle_log_set(raw_small_drift)
    assert validate_battle_log(log_small).by_id(1).status == "FAIL"
    assert validate_battle_log(log_small).by_id(2).status == "FAIL"
    live_small = validate_battle_log(log_small, config=live_validation_config())
    assert live_small.by_id(1).status == "WARN"
    assert live_small.by_id(2).status == "WARN"
    assert live_small.passed is True

    # (c) Large unlogged HP drop > 5 (e.g. 10 HP on non-body unit): STILL FAIL under live
    raw_large_drop = _make_base_live_test_dict(
        ba_turns=[
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 0, "bf": []},
                {"uid": 10, "id": 1092, "hp": 100, "mp": 0, "bf": []},
            ],
            [
                {"uid": 1, "id": 10101, "hp": 190, "mp": 5, "bf": []},
                {"uid": 10, "id": 1092, "hp": 100, "mp": 0, "bf": []},
            ],
        ]
    )
    log_large = parse_battle_log_set(raw_large_drop)
    live_large = validate_battle_log(log_large, config=live_validation_config())
    assert live_large.passed is False
    assert live_large.by_id(1).status == "FAIL"
    assert live_large.by_id(2).status == "FAIL"


def test_w6_o3_defeated_removal_warns_while_alive_body_or_part_removal_fails() -> None:
    # (a) Defeated body+part removed mid-wave -> FAIL strict, WARN live
    raw_dead_removed = _make_base_live_test_dict(
        ba_turns=[
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 0, "bf": []},
                {"uid": 10, "id": 1092, "hp": 200, "mp": 0, "bf": []},
                {"uid": 11, "id": 109201, "hp": 100, "mp": 0, "bf": []},
                {"uid": 12, "id": 1092, "hp": 120, "mp": 0, "bf": []},
                {"uid": 13, "id": 109201, "hp": 80, "mp": 0, "bf": []},
            ],
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 5, "bf": []},
                {"uid": 10, "id": 1092, "hp": 200, "mp": 0, "bf": []},
                {"uid": 11, "id": 109201, "hp": 100, "mp": 0, "bf": []},
            ],
        ],
        dam_turns=[
            [{"id1": 1, "id2": 13, "aid": 1, "val": 120, "dst": 0, "bfk": 0}],
            [],
        ],
    )
    log_dead = parse_battle_log_set(raw_dead_removed)
    assert validate_battle_log(log_dead).by_id(3).status == "FAIL"
    live_dead = validate_battle_log(log_dead, config=live_validation_config())
    assert live_dead.by_id(3).status == "WARN"
    assert live_dead.passed is True
    assert any("defeated units removed mid-wave [12, 13]" in d for d in live_dead.by_id(3).details)

    # (b) Alive body removal (part took non-lethal 50 dmg, body has 120 - 50 = 70 > 0) -> STILL FAIL
    raw_alive_body = _make_base_live_test_dict(
        ba_turns=[
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 0, "bf": []},
                {"uid": 10, "id": 1092, "hp": 120, "mp": 0, "bf": []},
                {"uid": 11, "id": 109201, "hp": 80, "mp": 0, "bf": []},
            ],
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 5, "bf": []},
                {"uid": 11, "id": 109201, "hp": 30, "mp": 0, "bf": []},
            ],
        ],
        dam_turns=[
            [{"id1": 1, "id2": 11, "aid": 1, "val": 50, "dst": 0, "bfk": 0}],
            [],
        ],
    )
    live_alive_body = validate_battle_log(
        parse_battle_log_set(raw_alive_body), config=live_validation_config()
    )
    assert live_alive_body.by_id(3).status == "FAIL"
    assert any("units vanished mid-wave [10]" in d for d in live_alive_body.by_id(3).details)

    # (c) Alive part removal (part took non-lethal 50 dmg, part has 80 - 50 = 30 > 0) -> STILL FAIL
    raw_alive_part = _make_base_live_test_dict(
        ba_turns=[
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 0, "bf": []},
                {"uid": 10, "id": 1092, "hp": 120, "mp": 0, "bf": []},
                {"uid": 11, "id": 109201, "hp": 80, "mp": 0, "bf": []},
            ],
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 5, "bf": []},
                {"uid": 10, "id": 1092, "hp": 70, "mp": 0, "bf": []},
            ],
        ],
        dam_turns=[
            [{"id1": 1, "id2": 11, "aid": 1, "val": 50, "dst": 0, "bfk": 0}],
            [],
        ],
    )
    live_alive_part = validate_battle_log(
        parse_battle_log_set(raw_alive_part), config=live_validation_config()
    )
    assert live_alive_part.by_id(3).status == "FAIL"
    assert any("units vanished mid-wave [11]" in d for d in live_alive_part.by_id(3).details)


# ---------------------------------------------------------------------------
# 5. D1 runtime one-shot kill & compressed turn recalibration tests
# ---------------------------------------------------------------------------


def test_d1_runtime_oneshot_kill_fixture_strict_fail_vs_live_warn() -> None:
    fixture = Path(__file__).parent / "fixtures" / "battle_log" / "runtime_oneshot_kill.json"
    env, log_set = parse_battle_log_envelope(fixture.read_text(encoding="utf-8"))

    strict_rep = validate_battle_log(log_set, envelope=env)
    assert strict_rep.by_id(3).status == "FAIL"
    assert any("without lethal cumulative damage" in d for d in strict_rep.by_id(3).details)

    live_rep = validate_battle_log(log_set, envelope=env, config=live_validation_config())
    assert live_rep.by_id(3).status == "WARN"
    assert any("runtime under-logged lethal" in d for d in live_rep.by_id(3).details)
    for inv_id in range(4, 8):
        assert live_rep.by_id(inv_id).status == "PASS"


def test_d1_runtime_compressed_turn_fixture_strict_fail_vs_live_warn() -> None:
    fixture = Path(__file__).parent / "fixtures" / "battle_log" / "runtime_compressed_turn.json"
    env, log_set = parse_battle_log_envelope(fixture.read_text(encoding="utf-8"))

    strict_rep = validate_battle_log(log_set, envelope=env)
    assert strict_rep.by_id(3).status == "FAIL"

    live_rep = validate_battle_log(log_set, envelope=env, config=live_validation_config())
    assert live_rep.by_id(3).status == "WARN"
    assert any("runtime under-logged lethal" in d for d in live_rep.by_id(3).details)
    assert any("defeated units removed mid-wave [2001]" in d for d in live_rep.by_id(3).details)
    for inv_id in range(4, 8):
        assert live_rep.by_id(inv_id).status == "PASS"


def test_d1_alive_vanish_duplicate_uid_and_id_change_still_fail() -> None:
    # (a) Alive unit vanishing mid-wave still FAILs even with both flags enabled
    raw_alive_vanish = _make_base_live_test_dict(
        ba_turns=[
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 0, "bf": []},
                {"uid": 10, "id": 1092, "hp": 120, "mp": 0, "bf": []},
            ],
            [
                {"uid": 1, "id": 10101, "hp": 200, "mp": 5, "bf": []},
            ],
        ],
        dam_turns=[
            [{"id1": 1, "id2": 10, "aid": 1, "val": 30, "dst": 0, "bfk": 0}],
            [],
        ],
    )
    cfg_both = ValidationConfig(
        allow_underlogged_lethal=True,
        allow_compressed_turn_removal=True,
    )
    rep_vanish = validate_battle_log(parse_battle_log_set(raw_alive_vanish), config=cfg_both)
    assert rep_vanish.by_id(3).status == "FAIL"
    assert any("units vanished mid-wave [10]" in d for d in rep_vanish.by_id(3).details)

    # (b) Duplicate uid still FAILs under live_validation_config()
    raw_dup = _make_base_live_test_dict()
    raw_dup["logs"][0]["ba"].append(deepcopy(raw_dup["logs"][0]["ba"][1]))
    rep_dup = validate_battle_log(
        parse_battle_log_set(raw_dup), config=live_validation_config()
    )
    assert rep_dup.by_id(3).status == "FAIL"
    assert any("duplicate uid=10" in d for d in rep_dup.by_id(3).details)

    # (c) uid id change still FAILs under live_validation_config()
    raw_id_change = _make_base_live_test_dict()
    raw_id_change["logs"][1]["ba"][1]["id"] = 9999
    rep_id = validate_battle_log(
        parse_battle_log_set(raw_id_change), config=live_validation_config()
    )
    assert rep_id.by_id(3).status == "FAIL"
    assert any("unit id changed 1092->9999" in d for d in rep_id.by_id(3).details)

