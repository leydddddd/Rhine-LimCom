from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
import json
import logging
from pathlib import Path
from typing import Any

import pytest

from limbud_assist.battle_log import (
    CANONICAL_INVARIANTS,
    TRANSFORM_REGISTRY,
    BattleLogEnvelope,
    BattleLogSet,
    FieldContext,
    FieldSelector,
    TransformChain,
    TransformResult,
    TransformSpec,
    TransformStep,
    ValidationConfig,
    build_chain,
    build_transform,
    clamp_field,
    get_transform_spec,
    live_validation_config,
    make_buff_duration_scaling,
    make_damage_amplifier,
    make_defense_modifier,
    make_ego_stock_refill,
    make_mp_economy_tuning,
    make_victory_normalizer,
    parse_battle_log_envelope,
    parse_battle_log_set,
    parse_selector,
    reconcile_end_state,
    redistribute,
    register_transform,
    scale_field,
    shift_field,
    validate_battle_log,
)
from limbud_assist.logging_setup import AssistLogger


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------


def _make_envelope(
    log_set_dict: dict[str, Any],
    *,
    uuid_str: str = "550e8400-e29b-41d4-a716-446655440000",
    packet_id: int = 101,
) -> BattleLogEnvelope:
    n_rounds = max(1, len(log_set_dict["logs"]))
    battle_start_ms = 1_700_000_000_000
    request_date_ms = battle_start_ms + n_rounds * 8_000
    env, _ = parse_battle_log_envelope(
        {
            "type": "ReqPacket_BattleLog",
            "uuid": uuid_str,
            "platform": 1,
            "packetId": packet_id,
            "battleStartMs": battle_start_ms,
            "requestDateMs": request_date_ms,
            "log": json.dumps(log_set_dict),
        }
    )
    return env


def _make_multi_wave_dict(*, wave_reset: bool = False) -> dict[str, Any]:
    w2_r1 = 1 if wave_reset else 4
    return {
        "v": 2,
        "before": {
            "t": 1,
            "sid": 500101,
            "egi": [{"id": 9001, "t": 1, "un": 0, "ul": 0}],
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
                    {"id1": 1001, "id2": 2001, "aid": 4, "val": 80, "dst": 0, "bfk": 0},
                ],
            },
            {
                "w": 1,
                "r": 3,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 185, "mp": 18, "bf": []},
                    {"uid": 1002, "id": 10203, "hp": 195, "mp": 15, "bf": []},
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


def _make_overkill_early_death_dict() -> dict[str, Any]:
    """Enemy uid=2001 originally dies on T2 and gains MP 10->20 on T1->T2;
    under damage amplification or negative hp_delta it dies on T1 instead."""
    return {
        "v": 2,
        "before": {
            "t": 1,
            "sid": 500201,
            "egi": [],
            "egs": [1, 0, 0, 0, 0, 0, 0],
            "un": [
                {
                    "pid": 10101,
                    "l": 40,
                    "sl": 4,
                    "pn": 1,
                    "hp": 250,
                    "mp": 0,
                    "egs": [{"id": 20101, "l": 3}],
                }
            ],
            "f": 100,
        },
        "logs": [
            {
                "w": 1,
                "r": 1,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 250, "mp": 0, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 130, "mp": 0, "bf": []},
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
                    }
                ],
                "egs": [1, 0, 0, 0, 0, 0, 0],
                "dam": [
                    {"id1": 1001, "id2": 2001, "aid": 1, "val": 90, "dst": 0, "bfk": 0},
                    {"id1": 2001, "id2": 1001, "aid": 2, "val": 20, "dst": 0, "bfk": 0},
                ],
            },
            {
                "w": 1,
                "r": 2,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 230, "mp": 10, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 40, "mp": 10, "bf": []},
                ],
                "sk": [
                    {
                        "uid": 1001,
                        "aid": 3,
                        "sid": 1010102,
                        "ty": 1,
                        "ta": 2001,
                        "i": 0,
                        "aw": 0,
                        "tc": 2,
                    }
                ],
                "egs": [2, 0, 0, 0, 0, 0, 0],
                "dam": [
                    {"id1": 1001, "id2": 2001, "aid": 3, "val": 50, "dst": 0, "bfk": 0},
                ],
            },
            {
                "w": 1,
                "r": 3,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 230, "mp": 20, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 0, "mp": 20, "bf": []},
                ],
                "sk": [],
                "egs": [2, 0, 0, 0, 0, 0, 0],
                "dam": [],
            },
        ],
    }


def _make_multi_hit_same_turn_dict() -> dict[str, Any]:
    return {
        "v": 2,
        "before": {
            "t": 1,
            "sid": 500301,
            "egi": [],
            "egs": [0, 0, 0, 0, 0, 0, 0],
            "un": [
                {
                    "pid": 10101,
                    "l": 35,
                    "sl": 4,
                    "pn": 1,
                    "hp": 300,
                    "mp": 0,
                    "egs": [],
                }
            ],
            "f": 100,
        },
        "logs": [
            {
                "w": 1,
                "r": 1,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 300, "mp": 0, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 400, "mp": 0, "bf": []},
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
                        "tc": 3,
                    }
                ],
                "egs": [1, 0, 0, 0, 0, 0, 0],
                "dam": [
                    {"id1": 1001, "id2": 2001, "aid": 1, "val": 15, "dst": 0, "bfk": 0},
                    {"id1": 1001, "id2": 2001, "aid": 1, "val": 35, "dst": 0, "bfk": 0},
                    {"id1": 1001, "id2": 2001, "aid": 1, "val": 50, "dst": 0, "bfk": 0},
                    {"id1": 2001, "id2": 1001, "aid": 2, "val": 12, "dst": 0, "bfk": 0},
                    {"id1": 2001, "id2": 1001, "aid": 2, "val": 28, "dst": 0, "bfk": 0},
                    {"id1": 2001, "id2": 1001, "aid": 2, "val": 40, "dst": 0, "bfk": 0},
                ],
            },
            {
                "w": 1,
                "r": 2,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 220, "mp": 15, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 300, "mp": -10, "bf": []},
                ],
                "sk": [],
                "egs": [1, 0, 0, 0, 0, 0, 0],
                "dam": [
                    {"id1": 1001, "id2": 2001, "aid": 3, "val": 100, "dst": 0, "bfk": 0},
                ],
            },
            {
                "w": 1,
                "r": 3,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 220, "mp": 25, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 200, "mp": -15, "bf": []},
                ],
                "sk": [],
                "egs": [1, 0, 0, 0, 0, 0, 0],
                "dam": [],
            },
        ],
    }


def _make_high_damage_near_cap_dict() -> dict[str, Any]:
    """Player level 10 -> level-scaled cap 2500; enemy attacker near global 10000 cap."""
    return {
        "v": 2,
        "before": {
            "t": 1,
            "sid": 500401,
            "egi": [],
            "egs": [0, 0, 0, 0, 0, 0, 0],
            "un": [
                {
                    "pid": 10101,
                    "l": 10,
                    "sl": 4,
                    "pn": 1,
                    "hp": 12000,
                    "mp": 0,
                    "egs": [],
                }
            ],
            "f": 100,
        },
        "logs": [
            {
                "w": 1,
                "r": 1,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 12000, "mp": 0, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 5000, "mp": 0, "bf": []},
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
                        "tc": 1,
                    }
                ],
                "egs": [1, 0, 0, 0, 0, 0, 0],
                "dam": [
                    {"id1": 1001, "id2": 2001, "aid": 1, "val": 2200, "dst": 0, "bfk": 0},
                    {"id1": 2001, "id2": 1001, "aid": 2, "val": 8000, "dst": 0, "bfk": 0},
                ],
            },
            {
                "w": 1,
                "r": 2,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 4000, "mp": 10, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 2800, "mp": -5, "bf": []},
                ],
                "sk": [],
                "egs": [1, 0, 0, 0, 0, 0, 0],
                "dam": [],
            },
        ],
    }


def _make_single_turn_dict() -> dict[str, Any]:
    return {
        "v": 2,
        "before": {
            "t": 1,
            "sid": 500501,
            "egi": [],
            "egs": [1, 1, 1, 1, 1, 1, 1],
            "un": [
                {
                    "pid": 10101,
                    "l": 30,
                    "sl": 4,
                    "pn": 1,
                    "hp": 180,
                    "mp": 5,
                    "egs": [],
                }
            ],
            "f": 100,
        },
        "logs": [
            {
                "w": 1,
                "r": 1,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 180, "mp": 5, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 100, "mp": 0, "bf": []},
                ],
                "sk": [],
                "egs": [1, 1, 1, 1, 1, 1, 1],
                "dam": [
                    {"id1": 1001, "id2": 2001, "aid": 1, "val": 100, "dst": 0, "bfk": 0},
                ],
            }
        ],
    }


def _make_empty_log_dict() -> dict[str, Any]:
    return {
        "v": 2,
        "before": {
            "t": 1,
            "sid": 500601,
            "egi": [],
            "egs": [0, 0, 0, 0, 0, 0, 0],
            "un": [
                {
                    "pid": 10101,
                    "l": 30,
                    "sl": 4,
                    "pn": 1,
                    "hp": 180,
                    "mp": 0,
                    "egs": [],
                }
            ],
            "f": 100,
        },
        "logs": [],
    }


def _make_deliberate_loss_dict() -> dict[str, Any]:
    """Deliberate loss: uid=1001 (hp=200) dies across T0 (120) + T1 (100) ending hp=0, mp=-20;
    uid=1002 (hp=150) dies on T0 (160); enemy uid=2001 survives at hp > 0."""
    return {
        "v": 2,
        "before": {
            "t": 1,
            "sid": 500701,
            "egi": [],
            "egs": [1, 0, 0, 0, 0, 0, 0],
            "un": [
                {
                    "pid": 10101,
                    "l": 45,
                    "sl": 4,
                    "pn": 1,
                    "hp": 200,
                    "mp": 0,
                    "egs": [{"id": 20101, "l": 4}],
                },
                {
                    "pid": 10203,
                    "l": 45,
                    "sl": 4,
                    "pn": 2,
                    "hp": 150,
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
                    {"uid": 1001, "id": 10101, "hp": 200, "mp": 0, "bf": []},
                    {"uid": 1002, "id": 10203, "hp": 150, "mp": 0, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 300, "mp": 0, "bf": []},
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
                    }
                ],
                "egs": [1, 0, 0, 0, 0, 0, 0],
                "dam": [
                    {"id1": 2001, "id2": 1001, "aid": 2, "val": 120, "dst": 0, "bfk": 0},
                    {"id1": 2001, "id2": 1002, "aid": 3, "val": 160, "dst": 0, "bfk": 0},
                    {"id1": 1001, "id2": 2001, "aid": 1, "val": 50, "dst": 0, "bfk": 0},
                ],
            },
            {
                "w": 1,
                "r": 2,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 80, "mp": -10, "bf": []},
                    {"uid": 1002, "id": 10203, "hp": 0, "mp": -15, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 250, "mp": 10, "bf": []},
                ],
                "sk": [],
                "egs": [1, 0, 0, 0, 0, 0, 0],
                "dam": [
                    {"id1": 2001, "id2": 1001, "aid": 4, "val": 100, "dst": 0, "bfk": 0},
                ],
            },
            {
                "w": 1,
                "r": 3,
                "ba": [
                    {"uid": 1001, "id": 10101, "hp": 0, "mp": -20, "bf": []},
                    {"uid": 1002, "id": 10203, "hp": 0, "mp": -15, "bf": []},
                    {"uid": 2001, "id": 90011, "hp": 250, "mp": 15, "bf": []},
                ],
                "sk": [],
                "egs": [1, 0, 0, 0, 0, 0, 0],
                "dam": [],
            },
        ],
    }


def _assert_strict_ints_everywhere(log_set: BattleLogSet) -> None:
    def _chk(val: Any) -> None:
        assert type(val) is int

    _chk(log_set.v)
    _chk(log_set.before.t)
    _chk(log_set.before.sid)
    _chk(log_set.before.f)
    for x in log_set.before.egs:
        _chk(x)
    for g in log_set.before.egi:
        _chk(g.id)
        _chk(g.t)
        _chk(g.un)
        _chk(g.ul)
    for u in log_set.before.un:
        _chk(u.pid)
        _chk(u.l)
        _chk(u.sl)
        _chk(u.pn)
        _chk(u.hp)
        _chk(u.mp)
        for e in u.egs:
            _chk(e.id)
            _chk(e.l)
    for t in log_set.logs:
        _chk(t.w)
        _chk(t.r)
        for x in t.egs:
            _chk(x)
        for b in t.ba:
            _chk(b.uid)
            _chk(b.id)
            _chk(b.hp)
            _chk(b.mp)
            for bf in b.bf:
                _chk(bf.id)
                _chk(bf.va)
        for s in t.sk:
            _chk(s.uid)
            _chk(s.aid)
            _chk(s.sid)
            _chk(s.ty)
            _chk(s.ta)
            _chk(s.i)
            _chk(s.aw)
            _chk(s.tc)
        for d in t.dam:
            _chk(d.id1)
            _chk(d.id2)
            _chk(d.aid)
            _chk(d.val)
            _chk(d.dst)
            _chk(d.bfk)


def _assert_identity_preserved(
    orig: BattleLogSet,
    transformed: BattleLogSet,
    orig_env: BattleLogEnvelope,
    after_env: BattleLogEnvelope,
) -> None:
    assert transformed.v == orig.v
    assert transformed.before == orig.before
    assert len(transformed.logs) == len(orig.logs)
    for t_orig, t_new in zip(orig.logs, transformed.logs):
        assert (t_new.w, t_new.r) == (t_orig.w, t_orig.r)
        assert t_new.egs == t_orig.egs
        assert t_new.sk == t_orig.sk
        assert len(t_new.ba) == len(t_orig.ba)
        for b_orig, b_new in zip(t_orig.ba, t_new.ba):
            assert (b_new.uid, b_new.id, b_new.bf) == (b_orig.uid, b_orig.id, b_orig.bf)
        assert len(t_new.dam) == len(t_orig.dam)
        for d_orig, d_new in zip(t_orig.dam, t_new.dam):
            assert (d_new.id1, d_new.id2, d_new.aid, d_new.dst, d_new.bfk) == (
                d_orig.id1,
                d_orig.id2,
                d_orig.aid,
                d_orig.dst,
                d_orig.bfk,
            )
    assert after_env == orig_env


# ---------------------------------------------------------------------------
# 1. Selector & Primitive Unit Tests
# ---------------------------------------------------------------------------


def test_parse_selector_valid_and_invalid() -> None:
    for valid_str in (
        "DamageLog.val",
        "BattlerModelLog.hp",
        "BattlerModelLog.mp",
        "BuffLog.va",
        "SkillLog.tc",
        "TurnLogSet.w",
        "TurnLogSet.r",
        "TurnLogSet.egs",
        "UnitStartData.hp",
        "BeforeStartLog.egs",
        "BeforeStartLog.t",
        "EgoGiftLog.id",
        "EgoStartData.id",
        "BattleLogSet.v",
    ):
        sel = parse_selector(valid_str)
        assert isinstance(sel, FieldSelector)

    for bad_sel in (
        "",
        "DamageLog",
        "DamageLog.",
        ".val",
        "DamageLog.val.extra",
        "UnknownStruct.val",
        "DamageLog.unknown",
        "TurnLogSet.ba",
        "TurnLogSet.sk",
        "TurnLogSet.dam",
        "BattleLogSet.logs",
        "BattleLogSet.before",
        "BeforeStartLog.un",
        "BeforeStartLog.egi",
        "UnitStartData.egs",
        "BattlerModelLog.bf",
        "ReqPacket_BattleLog.platform",
        123,
    ):
        with pytest.raises(ValueError):
            parse_selector(bad_sel)  # type: ignore[arg-type]

    # Predicate composition on existing FieldSelector
    base = parse_selector("DamageLog.val", predicate=lambda ctx: ctx.item.id1 == 1001)
    composed = parse_selector(base, predicate=lambda ctx: ctx.turn_index == 0)
    assert composed.predicate is not None
    log_set = parse_battle_log_set(_make_multi_wave_dict())
    only_t0_p1 = scale_field(composed, 2)(log_set)
    assert only_t0_p1.logs[0].dam[0].val == 140
    assert only_t0_p1.logs[0].dam[1].val == 90
    assert only_t0_p1.logs[1].dam[0].val == 80


def test_primitives_scale_shift_clamp_and_immutability() -> None:
    orig = parse_battle_log_set(_make_multi_wave_dict())
    orig_snapshot = parse_battle_log_set(_make_multi_wave_dict())

    # scale_field rounding modes & strict int output
    scaled_round = scale_field("DamageLog.val", 1.15, rounding="round")(orig)
    scaled_floor = scale_field("DamageLog.val", 1.15, rounding="floor")(orig)
    scaled_ceil = scale_field("DamageLog.val", 1.15, rounding="ceil")(orig)
    scaled_trunc = scale_field("DamageLog.val", 1.15, rounding="trunc")(orig)

    # 25 * 1.15 = 28.75 -> round=29, floor=28, ceil=29, trunc=28
    assert scaled_round.logs[0].dam[2].val == 29
    assert scaled_floor.logs[0].dam[2].val == 28
    assert scaled_ceil.logs[0].dam[2].val == 29
    assert scaled_trunc.logs[0].dam[2].val == 28
    _assert_strict_ints_everywhere(scaled_round)

    # Original remains untouched and frozen
    assert orig == orig_snapshot
    with pytest.raises(FrozenInstanceError):
        orig.logs[0].dam[0].val = 999  # type: ignore[misc]

    # shift_field across nested/before/turn structs
    shifted_buff = shift_field("BuffLog.va", 3)(orig)
    assert shifted_buff.logs[1].ba[0].bf[0].va == 5
    shifted_ego = shift_field("EgoGiftLog.ul", 2)(orig)
    assert shifted_ego.before.egi[0].ul == 2
    shifted_ego_start = shift_field("EgoStartData.l", 1)(orig)
    assert shifted_ego_start.before.un[0].egs[0].l == 5
    shifted_v = shift_field("BattleLogSet.v", 1)(orig)
    assert shifted_v.v == 3
    shifted_egs = shift_field("BeforeStartLog.egs", 1, predicate=lambda ctx: ctx.item_index == 0)(orig)
    assert shifted_egs.before.egs == (3, 1, 0, 1, 0, 2, 1)

    # clamp_field
    clamped = clamp_field("DamageLog.val", lo=30, hi=85)(orig)
    assert [d.val for d in clamped.logs[0].dam] == [70, 85, 30]
    _assert_strict_ints_everywhere(clamped)


def test_primitives_argument_validation() -> None:
    for bad_factor in (True, False, "1.5", float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            scale_field("DamageLog.val", bad_factor)  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        scale_field("DamageLog.val", 1.5, rounding="nearest")  # type: ignore[arg-type]

    for bad_int in (True, False, 1.5, "2"):
        with pytest.raises(ValueError):
            shift_field("DamageLog.val", bad_int)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            clamp_field("DamageLog.val", lo=bad_int)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            clamp_field("DamageLog.val", hi=bad_int)  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        clamp_field("DamageLog.val", lo=100, hi=50)


def test_redistribute_rules_and_scopes() -> None:
    orig = parse_battle_log_set(_make_multi_hit_same_turn_dict())

    # uniform & equal alias per_turn
    uni = redistribute("DamageLog.val", "uniform", scope="per_turn")(orig)
    eq = redistribute("DamageLog.val", "equal", scope="per_turn")(orig)
    assert uni == eq
    # T0 damage sum = 15+35+50+12+28+40 = 180 across 6 hits -> 30 each
    assert [d.val for d in uni.logs[0].dam] == [30, 30, 30, 30, 30, 30]

    # negative sums in uniform rule (e.g., Buff/MP values)
    neg_mp = redistribute("BattlerModelLog.mp", "uniform", scope="global")(orig)
    # Sum of MPs: 0 + 0 + 15 + (-10) + 25 + (-15) = 15 across 6 entries -> [3, 3, 3, 2, 2, 2]
    all_mps = [b.mp for t in neg_mp.logs for b in t.ba]
    assert sum(all_mps) == 15
    assert all_mps == [3, 3, 3, 2, 2, 2]

    # Negative total: [-1, -2] -> sum -3 / 2 -> -2, -1 -> [-1, -2]
    neg_shifted = shift_field("BattlerModelLog.mp", -10)(orig)
    neg_uni = redistribute("BattlerModelLog.mp", "uniform", scope="global")(neg_shifted)
    neg_mps = [b.mp for t in neg_uni.logs for b in t.ba]
    assert sum(neg_mps) == sum(b.mp for t in neg_shifted.logs for b in t.ba)
    assert max(neg_mps) - min(neg_mps) <= 1

    # reverse rule per_turn vs global
    rev_turn = redistribute("DamageLog.val", "reverse", scope="per_turn")(orig)
    assert [d.val for d in rev_turn.logs[0].dam] == [40, 28, 12, 50, 35, 15]
    assert [d.val for d in rev_turn.logs[1].dam] == [100]

    rev_global = redistribute("DamageLog.val", "reverse", scope="global")(orig)
    assert [d.val for d in rev_global.logs[0].dam] == [100, 40, 28, 12, 50, 35]
    assert [d.val for d in rev_global.logs[1].dam] == [15]

    # 1-arg and 2-arg custom callables
    plus_one = redistribute("DamageLog.val", lambda vals: [v + 1 for v in vals])(orig)
    assert [d.val for d in plus_one.logs[0].dam] == [16, 36, 51, 13, 29, 41]

    def _two_arg(vals: list[int], ctxs: list[FieldContext]) -> list[int]:
        return [v + (ctx.turn_index or 0) * 10 for v, ctx in zip(vals, ctxs)]

    by_turn_bonus = redistribute("DamageLog.val", _two_arg, scope="global")(orig)
    assert [d.val for d in by_turn_bonus.logs[0].dam] == [15, 35, 50, 12, 28, 40]
    assert [d.val for d in by_turn_bonus.logs[1].dam] == [110]

    # Global-only struct ignores scope="per_turn" gracefully
    egs_rev = redistribute("BeforeStartLog.egs", "reverse", scope="per_turn")(
        parse_battle_log_set(_make_multi_wave_dict())
    )
    assert egs_rev.before.egs == (1, 2, 0, 1, 0, 1, 2)

    # Validation failures on bad rule / scope / return value
    with pytest.raises(ValueError):
        redistribute("DamageLog.val", "bogus_rule")
    with pytest.raises(ValueError):
        redistribute("DamageLog.val", "uniform", scope="invalid")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        redistribute("DamageLog.val", lambda vals: vals[:-1])(orig)
    with pytest.raises(ValueError):
        redistribute("DamageLog.val", lambda vals: [True] * len(vals))(orig)  # type: ignore[list-item]
    with pytest.raises(ValueError):
        redistribute("DamageLog.val", lambda vals: [1.5] * len(vals))(orig)  # type: ignore[list-item]
    with pytest.raises(ValueError):
        redistribute("DamageLog.val", lambda vals: "not_a_seq")(orig)  # type: ignore[arg-type,return-value]


# ---------------------------------------------------------------------------
# 2. Registry Tests
# ---------------------------------------------------------------------------


def test_registry_lookup_build_and_validation() -> None:
    assert "damage_amplifier" in TRANSFORM_REGISTRY
    assert "defense_modifier" in TRANSFORM_REGISTRY
    assert "victory_normalizer" in TRANSFORM_REGISTRY
    assert "mp_economy_tuning" in TRANSFORM_REGISTRY
    assert "buff_duration_scaling" in TRANSFORM_REGISTRY
    assert "ego_stock_refill" in TRANSFORM_REGISTRY

    spec = get_transform_spec("damage_amplifier")
    assert spec.preserved_invariants == CANONICAL_INVARIANTS
    with pytest.raises(TypeError):
        spec.default_params["factor"] = 2.0  # type: ignore[index]

    vn_spec = get_transform_spec("victory_normalizer")
    assert vn_spec.preserved_invariants == CANONICAL_INVARIANTS
    assert vn_spec.default_params == {"min_ally_hp": 1, "player_damage_shift": 0}
    with pytest.raises(TypeError):
        vn_spec.default_params["min_ally_hp"] = 5  # type: ignore[index]

    mp_spec = get_transform_spec("mp_economy_tuning")
    assert mp_spec.preserved_invariants == CANONICAL_INVARIANTS
    assert mp_spec.target_fields == ("UnitStartData.mp", "BattlerModelLog.mp")
    assert mp_spec.default_params == {"factor": 1.0, "include_start_mp": True}
    with pytest.raises(TypeError):
        mp_spec.default_params["factor"] = 2.0  # type: ignore[index]

    buff_spec = get_transform_spec("buff_duration_scaling")
    assert buff_spec.preserved_invariants == CANONICAL_INVARIANTS
    assert buff_spec.target_fields == ("BuffLog.va",)
    assert buff_spec.default_params == {"factor": 1.0, "min_value": 0, "max_value": 99}
    with pytest.raises(TypeError):
        buff_spec.default_params["factor"] = 2.0  # type: ignore[index]

    ego_spec = get_transform_spec("ego_stock_refill")
    assert ego_spec.preserved_invariants == CANONICAL_INVARIANTS
    assert ego_spec.target_fields == ("BeforeStartLog.egs", "TurnLogSet.egs")
    assert ego_spec.default_params == {"delta": 0, "include_before_egs": False}
    with pytest.raises(TypeError):
        ego_spec.default_params["delta"] = 2  # type: ignore[index]

    # Duplicate registration guard for built-in entries
    for builtin_spec in (mp_spec, buff_spec, ego_spec):
        with pytest.raises(ValueError):
            register_transform(builtin_spec)

    with pytest.raises(KeyError):
        get_transform_spec("does_not_exist")

    # Invalid parameters rejected
    for out_of_range_factor in (0.49, 4.01):
        with pytest.raises(ValueError, match=r"\[0\.5, 4\.0\]"):
            build_transform("damage_amplifier", factor=out_of_range_factor)

    for bad_factor in (True, float("nan"), "1.5"):
        with pytest.raises(ValueError):
            build_transform("damage_amplifier", factor=bad_factor)

    for ok_factor in (0.5, 0.75, 1.0, 2.0, 2.5, 4.0):
        assert callable(build_transform("damage_amplifier", factor=ok_factor))

    for bad_hp in (True, 1.5, "10"):
        with pytest.raises(ValueError):
            build_transform("defense_modifier", hp_delta=bad_hp)

    with pytest.raises(ValueError):
        build_transform("defense_modifier", target_scope="boss_only")

    for bad_min_hp in (0, -1, True, 1.5, "1"):
        with pytest.raises(ValueError):
            build_transform("victory_normalizer", min_ally_hp=bad_min_hp)
        with pytest.raises(ValueError):
            make_victory_normalizer(min_ally_hp=bad_min_hp)  # type: ignore[arg-type]

    for bad_shift in (-1, True, 1.5, "0"):
        with pytest.raises(ValueError):
            build_transform("victory_normalizer", player_damage_shift=bad_shift)
        with pytest.raises(ValueError):
            make_victory_normalizer(player_damage_shift=bad_shift)  # type: ignore[arg-type]

    for bad_b2_factor in (-0.01, 4.01, True, False, float("nan"), float("inf"), float("-inf"), "1.5"):
        with pytest.raises(ValueError):
            build_transform("mp_economy_tuning", factor=bad_b2_factor)
        with pytest.raises(ValueError):
            make_mp_economy_tuning(factor=bad_b2_factor)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            build_transform("buff_duration_scaling", factor=bad_b2_factor)
        with pytest.raises(ValueError):
            make_buff_duration_scaling(factor=bad_b2_factor)  # type: ignore[arg-type]

    for bad_bool in (1, 0, "true", None):
        with pytest.raises(ValueError):
            build_transform("mp_economy_tuning", include_start_mp=bad_bool)
        with pytest.raises(ValueError):
            make_mp_economy_tuning(include_start_mp=bad_bool)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            build_transform("ego_stock_refill", include_before_egs=bad_bool)
        with pytest.raises(ValueError):
            make_ego_stock_refill(include_before_egs=bad_bool)  # type: ignore[arg-type]

    for bad_bound in (-1, True, False, 1.5, "1"):
        with pytest.raises(ValueError):
            build_transform("buff_duration_scaling", min_value=bad_bound)
        with pytest.raises(ValueError):
            make_buff_duration_scaling(min_value=bad_bound)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            build_transform("buff_duration_scaling", max_value=bad_bound)
        with pytest.raises(ValueError):
            make_buff_duration_scaling(max_value=bad_bound)  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        build_transform("buff_duration_scaling", min_value=5, max_value=3)
    with pytest.raises(ValueError):
        make_buff_duration_scaling(min_value=5, max_value=3)

    for bad_delta in (True, False, 1.5, "2"):
        with pytest.raises(ValueError):
            build_transform("ego_stock_refill", delta=bad_delta)
        with pytest.raises(ValueError):
            make_ego_stock_refill(delta=bad_delta)  # type: ignore[arg-type]

    # Registering custom spec & duplicate guard
    custom = TransformSpec(
        name="noop_test_spec",
        description="Test-only noop spec",
        target_fields=(),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params={},
        factory=lambda: (lambda log_set: log_set),
    )
    try:
        register_transform(custom)
        with pytest.raises(ValueError):
            register_transform(custom)
        register_transform(custom, overwrite=True)
        chain = build_chain(["noop_test_spec", ("damage_amplifier", {"factor": 1.25})])
        assert len(chain.steps) == 2
        assert chain.steps[0].name == "noop_test_spec"
        assert chain.steps[1].name == "damage_amplifier"
    finally:
        TRANSFORM_REGISTRY.pop("noop_test_spec", None)


# ---------------------------------------------------------------------------
# 3. Parametrized Property-Style Tests Across All Edge Fixtures
# ---------------------------------------------------------------------------


_NON_EMPTY_FIXTURES: list[tuple[str, dict[str, Any]]] = [
    ("multi_wave_continuous", _make_multi_wave_dict(wave_reset=False)),
    ("multi_wave_reset", _make_multi_wave_dict(wave_reset=True)),
    ("overkill_early_death", _make_overkill_early_death_dict()),
    ("multi_hit_same_turn", _make_multi_hit_same_turn_dict()),
    ("high_damage_near_cap", _make_high_damage_near_cap_dict()),
    ("single_turn", _make_single_turn_dict()),
    ("deliberate_loss", _make_deliberate_loss_dict()),
]


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize("factor", [0.5, 0.75, 1.0, 1.15, 1.5, 1.75, 2.0, 2.5, 4.0])
@pytest.mark.parametrize("only_player_attackers", [False, True])
def test_damage_amplifier_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    factor: float,
    only_player_attackers: bool,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "damage_amplifier",
                {"factor": factor, "only_player_attackers": only_player_attackers},
            )
        ],
        name=f"amp_{fixture_name}",
    )
    result = chain.apply(log_set, envelope=env)
    assert result.applied is True
    assert result.failed_invariants == ()

    report = validate_battle_log(result.log_set, envelope=env)
    assert report.passed is True
    assert all(r.status != "FAIL" for r in report.results)
    _assert_strict_ints_everywhere(result.log_set)
    _assert_identity_preserved(log_set, result.log_set, env, env)


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize(
    "min_ally_hp,player_damage_shift",
    [(1, 0), (50, 10)],
)
def test_victory_normalizer_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    min_ally_hp: int,
    player_damage_shift: int,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "victory_normalizer",
                {"min_ally_hp": min_ally_hp, "player_damage_shift": player_damage_shift},
            )
        ],
        name=f"vn_{fixture_name}",
    )
    result = chain.apply(log_set, envelope=env)
    assert result.applied is True
    assert result.failed_invariants == ()

    report = validate_battle_log(result.log_set, envelope=env)
    assert report.passed is True
    assert all(r.status != "FAIL" for r in report.results)
    _assert_strict_ints_everywhere(result.log_set)
    _assert_identity_preserved(log_set, result.log_set, env, env)

    if factor == 1.0:
        assert result.log_set == log_set


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize(
    "hp_delta,mp_delta",
    [(0, 0), (10, 5), (50, 20), (500, 60), (-15, -10), (-200, -60)],
)
@pytest.mark.parametrize("target_scope", ["players_only", "enemies_only", "all"])
def test_defense_modifier_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    hp_delta: int,
    mp_delta: int,
    target_scope: str,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "defense_modifier",
                {
                    "hp_delta": hp_delta,
                    "mp_delta": mp_delta,
                    "target_scope": target_scope,
                },
            )
        ],
        name=f"def_{fixture_name}",
    )
    result = chain.apply(log_set, envelope=env)
    assert result.applied is True
    assert result.failed_invariants == ()

    report = validate_battle_log(result.log_set, envelope=env)
    assert report.passed is True
    assert all(r.status != "FAIL" for r in report.results)
    _assert_strict_ints_everywhere(result.log_set)
    _assert_identity_preserved(log_set, result.log_set, env, env)

    if hp_delta == 0 and mp_delta == 0:
        assert result.log_set == log_set


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize("order", ["amp_then_def", "def_then_amp"])
def test_composed_chains_preserve_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    order: str,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    amp_spec = ("damage_amplifier", {"factor": 1.5, "only_player_attackers": False})
    def_spec = (
        "defense_modifier",
        {"hp_delta": 20, "mp_delta": 10, "target_scope": "players_only"},
    )
    specs = [amp_spec, def_spec] if order == "amp_then_def" else [def_spec, amp_spec]

    chain = build_chain(specs, name=f"composed_{order}_{fixture_name}")
    result = chain.apply(log_set, envelope=env)
    assert result.applied is True
    assert result.failed_invariants == ()

    report = validate_battle_log(result.log_set, envelope=env)
    assert report.passed is True
    assert all(r.status != "FAIL" for r in report.results)
    _assert_strict_ints_everywhere(result.log_set)
    _assert_identity_preserved(log_set, result.log_set, env, env)


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize(
    "min_ally_hp,player_damage_shift",
    [(1, 0), (50, 10)],
)
def test_victory_normalizer_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    min_ally_hp: int,
    player_damage_shift: int,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "victory_normalizer",
                {"min_ally_hp": min_ally_hp, "player_damage_shift": player_damage_shift},
            )
        ],
        name=f"vn_{fixture_name}",
    )
    result = chain.apply(log_set, envelope=env)
    assert result.applied is True
    assert result.failed_invariants == ()

    report = validate_battle_log(result.log_set, envelope=env)
    assert report.passed is True
    assert all(r.status != "FAIL" for r in report.results)
    _assert_strict_ints_everywhere(result.log_set)
    _assert_identity_preserved(log_set, result.log_set, env, env)

    if fixture_name == "deliberate_loss":
        from limbud_assist.battle_log.validator import _match_start_units

        matched_players, _ = _match_start_units(result.log_set)
        last_turn = result.log_set.logs[-1]
        last_by_uid = {b.uid: b for b in last_turn.ba}
        last_turn_dmg: dict[int, int] = {}
        for dmg in last_turn.dam:
            if dmg.val > 0:
                last_turn_dmg[dmg.id2] = last_turn_dmg.get(dmg.id2, 0) + dmg.val
        for uid, start_unit in matched_players.items():
            expected_floor = min(start_unit.hp, min_ally_hp)
            assert last_by_uid[uid].hp >= expected_floor
            projected_hp = last_by_uid[uid].hp - last_turn_dmg.get(uid, 0)
            assert projected_hp >= expected_floor


def test_victory_normalizer_idempotence_and_fail_closed() -> None:
    healthy_raw = _make_multi_wave_dict()
    healthy_log = parse_battle_log_set(healthy_raw)
    healthy_env = _make_envelope(healthy_raw)

    noop_res = build_chain(["victory_normalizer"]).apply(
        healthy_log, envelope=healthy_env
    )
    assert noop_res.applied is True
    assert noop_res.log_set == healthy_log

    # Chaining victory_normalizer with an invariant-breaking step fails closed
    loss_raw = _make_deliberate_loss_dict()
    loss_log = parse_battle_log_set(loss_raw)
    loss_env = _make_envelope(loss_raw)

    for breaker, expected_inv in (
        (shift_field("DamageLog.val", 50000), "hp_mp_reconciliation"),
        (shift_field("BattlerModelLog.hp", -500), "hp_mp_reconciliation"),
    ):
        breaking_chain = TransformChain(
            [
                TransformStep(
                    name="victory_normalizer",
                    transform=make_victory_normalizer(),
                ),
                TransformStep(name="break_invariant", transform=breaker),
            ],
            name="VictoryNormalizerThenBreak",
        )
        res = breaking_chain.apply(loss_log, envelope=loss_env)
        assert res.applied is False
        assert res.log_set is loss_log
        assert expected_inv in res.failed_invariants


def test_specific_edge_behaviors_proportional_overkill_and_cap() -> None:
    # 1. Early-death MP freeze verified directly on overkill_early_death
    early_raw = _make_overkill_early_death_dict()
    early_log = parse_battle_log_set(early_raw)
    early_env = _make_envelope(early_raw)
    early_res = build_chain([("damage_amplifier", {"factor": 1.5})]).apply(
        early_log, envelope=early_env
    )
    assert early_res.applied is True
    # Enemy uid=2001 took 135 dmg on T0 -> hp=0 on T1, and MP on T2 cannot exceed T1 MP (10)
    assert early_res.log_set.logs[1].ba[1].hp == 0
    assert early_res.log_set.logs[2].ba[1].mp <= early_res.log_set.logs[1].ba[1].mp

    # 2. Proportional multi-hit redistribution on multi_hit_same_turn
    mh_raw = _make_multi_hit_same_turn_dict()
    mh_log = parse_battle_log_set(mh_raw)
    mh_env = _make_envelope(mh_raw)
    # Player uid=1001 took [12, 28, 40] (sum=80) on T0; hp_delta=20 -> target sum=60 -> [9, 21, 30]
    mh_res = build_chain(
        [("defense_modifier", {"hp_delta": 20, "mp_delta": 0, "target_scope": "players_only"})]
    ).apply(mh_log, envelope=mh_env)
    assert mh_res.applied is True
    p_hits = [d.val for d in mh_res.log_set.logs[0].dam if d.id2 == 1001]
    assert p_hits == [9, 21, 30]
    assert mh_res.log_set.logs[1].ba[0].hp == 300 - 60

    # 3. Level-scaled cap clamping on high_damage_near_cap
    cap_raw = _make_high_damage_near_cap_dict()
    cap_log = parse_battle_log_set(cap_raw)
    cap_env = _make_envelope(cap_raw)
    cap_res = build_chain([("damage_amplifier", {"factor": 1.5})]).apply(
        cap_log, envelope=cap_env
    )
    assert cap_res.applied is True
    # Player (level 10 -> cap 2500) hit clamped from 3300 to 2500; enemy hit clamped from 12000 to 10000
    assert cap_res.log_set.logs[0].dam[0].val == 2500
    assert cap_res.log_set.logs[0].dam[1].val == 10000
    assert cap_res.log_set.logs[1].ba[1].hp == 5000 - 2500
    assert cap_res.log_set.logs[1].ba[0].hp == 12000 - 10000


def test_empty_log_pure_and_fail_closed() -> None:
    empty_raw = _make_empty_log_dict()
    empty_log = parse_battle_log_set(empty_raw)
    empty_env = _make_envelope(empty_raw)

    assert make_damage_amplifier(factor=1.5)(empty_log) == empty_log
    assert make_defense_modifier(hp_delta=20, mp_delta=5)(empty_log) == empty_log
    assert make_victory_normalizer()(empty_log) == empty_log
    assert make_mp_economy_tuning(factor=1.5)(empty_log) == empty_log
    assert make_buff_duration_scaling(factor=1.5)(empty_log) == empty_log
    assert make_ego_stock_refill(delta=2)(empty_log) == empty_log
    assert reconcile_end_state(empty_log) == empty_log

    for name in (
        "damage_amplifier",
        "victory_normalizer",
        "mp_economy_tuning",
        "buff_duration_scaling",
        "ego_stock_refill",
    ):
        res = build_chain([name]).apply(empty_log, envelope=empty_env)
        assert res.applied is False
        assert res.log_set is empty_log
        assert "sequential_round_wave_counters" in res.failed_invariants


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize(
    "factor,include_start_mp",
    [(1.0, True), (1.5, True), (1.5, False), (0.5, True), (2.0, True)],
)
def test_mp_economy_tuning_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    factor: float,
    include_start_mp: bool,
) -> None:
    from limbud_assist.battle_log.validator import _match_start_units

    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "mp_economy_tuning",
                {"factor": factor, "include_start_mp": include_start_mp},
            )
        ],
        name=f"mp_{fixture_name}",
    )
    result = chain.apply(log_set, envelope=env)
    assert result.applied is True
    assert result.failed_invariants == ()

    report = validate_battle_log(result.log_set, envelope=env)
    assert report.passed is True
    assert all(r.status != "FAIL" for r in report.results)
    _assert_strict_ints_everywhere(result.log_set)

    for u in result.log_set.before.un:
        assert -45 <= u.mp <= 45
    for t in result.log_set.logs:
        for b in t.ba:
            assert -45 <= b.mp <= 45
    for t_idx in range(1, len(result.log_set.logs)):
        prev_by_uid = {b.uid: b for b in result.log_set.logs[t_idx - 1].ba}
        for b in result.log_set.logs[t_idx].ba:
            if b.uid in prev_by_uid and prev_by_uid[b.uid].hp == 0:
                assert b.mp <= prev_by_uid[b.uid].mp

    matched_players, _ = _match_start_units(result.log_set)
    t0_by_uid = {b.uid: b for b in result.log_set.logs[0].ba}
    for uid, start_unit in matched_players.items():
        assert t0_by_uid[uid].mp == start_unit.mp

    if factor == 1.0 and include_start_mp:
        assert result.log_set == log_set


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize(
    "factor,min_value,max_value",
    [(1.0, 0, 99), (1.5, 0, 99), (2.0, 0, 99), (1.5, 1, 3)],
)
def test_buff_duration_scaling_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    factor: float,
    min_value: int,
    max_value: int,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "buff_duration_scaling",
                {"factor": factor, "min_value": min_value, "max_value": max_value},
            )
        ],
        name=f"buff_{fixture_name}",
    )
    result = chain.apply(log_set, envelope=env)
    assert result.applied is True
    assert result.failed_invariants == ()

    report = validate_battle_log(result.log_set, envelope=env)
    assert report.passed is True
    assert all(r.status != "FAIL" for r in report.results)
    _assert_strict_ints_everywhere(result.log_set)

    for t in result.log_set.logs:
        for b in t.ba:
            for bf in b.bf:
                assert min_value <= bf.va <= max_value

    if factor == 1.0 and min_value == 0 and max_value == 99:
        assert result.log_set == log_set


def test_buff_duration_scaling_half_to_even_and_clamping() -> None:
    raw = _make_multi_wave_dict()
    raw["logs"][1]["ba"][0]["bf"] = [
        {"id": 1001, "va": 1},
        {"id": 1002, "va": 2},
        {"id": 1003, "va": 3},
        {"id": 1004, "va": 0},
    ]
    log_set = parse_battle_log_set(raw)
    env = _make_envelope(raw)

    scaled = build_chain(
        [("buff_duration_scaling", {"factor": 1.5})]
    ).apply(log_set, envelope=env)
    assert scaled.applied is True
    assert [bf.va for bf in scaled.log_set.logs[1].ba[0].bf] == [2, 3, 4, 0]

    clamped = build_chain(
        [("buff_duration_scaling", {"factor": 1.5, "min_value": 1, "max_value": 3})]
    ).apply(log_set, envelope=env)
    assert clamped.applied is True
    assert [bf.va for bf in clamped.log_set.logs[1].ba[0].bf] == [2, 3, 3, 1]


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize(
    "delta,include_before_egs",
    [(0, False), (2, False), (50, False), (-5, False), (5, True)],
)
def test_ego_stock_refill_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    delta: int,
    include_before_egs: bool,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "ego_stock_refill",
                {"delta": delta, "include_before_egs": include_before_egs},
            )
        ],
        name=f"egs_{fixture_name}",
    )
    result = chain.apply(log_set, envelope=env)
    assert result.applied is True
    assert result.failed_invariants == ()

    report = validate_battle_log(result.log_set, envelope=env)
    assert report.passed is True
    assert all(r.status != "FAIL" for r in report.results)
    _assert_strict_ints_everywhere(result.log_set)

    if delta == 0 and not include_before_egs:
        assert result.log_set == log_set

    if fixture_name == "single_turn" and not include_before_egs:
        if delta >= 0:
            assert result.log_set.logs[0].egs == log_set.logs[0].egs
        else:
            assert sum(result.log_set.logs[0].egs) <= sum(log_set.logs[0].egs)

    if fixture_name == "multi_wave_continuous" and delta == 50 and not include_before_egs:
        assert result.log_set.logs[0].egs == (32, 31, 30, 31, 30, 32, 31)

    if delta < 0:
        for t in result.log_set.logs:
            assert all(v >= 0 for v in t.egs)


def test_b2_transforms_fail_closed_when_chained_with_breaker() -> None:
    raw = _make_multi_wave_dict()
    log_set = parse_battle_log_set(raw)
    env = _make_envelope(raw)

    cases: list[tuple[str, Any, str]] = [
        (
            "mp_economy_tuning",
            shift_field("BattlerModelLog.mp", 100),
            "per_round_monotonicity",
        ),
        (
            "buff_duration_scaling",
            shift_field("TurnLogSet.r", 2),
            "sequential_round_wave_counters",
        ),
        (
            "ego_stock_refill",
            shift_field("TurnLogSet.egs", 5000),
            "ego_stock_consistency",
        ),
    ]
    for name, breaker, expected_inv in cases:
        step = TransformStep(name=name, transform=build_transform(name))
        chain = TransformChain(
            [step, TransformStep(name="break_invariant", transform=breaker)],
            name=f"{name}_ThenBreak",
        )
        res = chain.apply(log_set, envelope=env)
        assert res.applied is False
        assert res.log_set is log_set
        assert expected_inv in res.failed_invariants


# ---------------------------------------------------------------------------
# 4. Fail-Closed & Warning Logging Tests
# ---------------------------------------------------------------------------


def test_fail_closed_logs_warn_to_caplog_and_assist_logger(
    caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    orig_raw = _make_multi_wave_dict()
    orig = parse_battle_log_set(orig_raw)
    env = _make_envelope(orig_raw)

    # (a) Raw damage scale without reconciliation -> hp_mp_reconciliation failure
    assist_lines: list[str] = []
    assist_logger = AssistLogger(log_dir=tmp_path, on_line=assist_lines.append)

    breaking_chain_caplog = TransformChain(
        [scale_field("DamageLog.val", 1.5)],
        name="UnreconciledScale",
    )
    with caplog.at_level(logging.WARNING, logger="limbud_assist.battle_log.transforms"):
        res_cap = breaking_chain_caplog.apply(orig, envelope=env)

    assert isinstance(res_cap, TransformResult)
    assert res_cap.applied is False
    assert res_cap.log_set is orig
    assert "hp_mp_reconciliation" in res_cap.failed_invariants
    assert any(
        "UnreconciledScale" in rec.message and "hp_mp_reconciliation" in rec.message
        for rec in caplog.records
    )

    breaking_chain_assist = TransformChain(
        [scale_field("DamageLog.val", 1.5)],
        name="UnreconciledAssist",
        logger=assist_logger,
    )
    res_assist = breaking_chain_assist.apply(orig, envelope=env)
    assert res_assist.applied is False
    assert res_assist.log_set is orig
    assert any(
        "[WARN]" in line
        and "UnreconciledAssist" in line
        and "hp_mp_reconciliation" in line
        for line in assist_lines
    )

    # (b) Raw MP shift -> fails closed on per_round_monotonicity / plausibility_boundaries
    mp_chain = TransformChain(
        [shift_field("BattlerModelLog.mp", 100)],
        name="ExtremeMPShift",
    )
    with caplog.at_level(logging.WARNING, logger="limbud_assist.battle_log.transforms"):
        res_mp = mp_chain.apply(orig, envelope=env)
    assert res_mp.applied is False
    assert res_mp.log_set is orig
    assert "per_round_monotonicity" in res_mp.failed_invariants

    # (c) Raw round counter shift -> fails closed on sequential_round_wave_counters
    round_chain = TransformChain(
        [shift_field("TurnLogSet.r", 2)],
        name="BreakRoundCounters",
    )
    res_round = round_chain.apply(orig, envelope=env)
    assert res_round.applied is False
    assert res_round.log_set is orig
    assert "sequential_round_wave_counters" in res_round.failed_invariants

    # (d) Valid step followed by breaking step -> entire chain fails closed, returns original
    mixed_chain = TransformChain(
        [
            TransformStep(name="valid_amp", transform=make_damage_amplifier(factor=1.5)),
            TransformStep(name="break_rounds", transform=shift_field("TurnLogSet.r", 2)),
        ],
        name="MixedThenBreak",
    )
    res_mixed = mixed_chain.apply(orig, envelope=env)
    assert res_mixed.applied is False
    assert res_mixed.log_set is orig
    assert "sequential_round_wave_counters" in res_mixed.failed_invariants
    assert mixed_chain(orig) is orig


def test_transform_step_and_chain_validation_errors() -> None:
    with pytest.raises(ValueError):
        TransformStep(name="", transform=lambda x: x)
    with pytest.raises(ValueError):
        TransformStep(name="bad_inv", transform=lambda x: x, preserved_invariants=("unknown_inv",))
    with pytest.raises(ValueError):
        TransformChain(["not_callable"])  # type: ignore[list-item]
    with pytest.raises(ValueError):
        TransformChain([], name="  ")


# ---------------------------------------------------------------------------
# 5. Body / Part HP Mirroring in reconcile_end_state (W6)
# ---------------------------------------------------------------------------


def test_reconcile_live_calibrated_sample_body_part_mirroring_and_strict_default() -> None:
    fixture = Path(__file__).parent / "fixtures" / "battle_log" / "live_calibrated_sample.json"
    env, log_set = parse_battle_log_envelope(fixture.read_text(encoding="utf-8"))

    # Live config: make_damage_amplifier updates both part.hp and mirrored body.hp
    cfg = live_validation_config()
    step = make_damage_amplifier(factor=1.5, config=cfg)
    amplified = step(log_set)

    t1_by_uid = {b.uid: b for b in amplified.logs[1].ba}
    t2_by_uid = {b.uid: b for b in amplified.logs[2].ba}
    # Turn 0 part uid=11 damage 40 * 1.5 = 60 -> both body (uid=10) and part (uid=11) lose 60 HP
    assert (200 - t1_by_uid[10].hp) == (100 - t1_by_uid[11].hp) == 60
    assert t1_by_uid[10].hp == 140
    assert t1_by_uid[11].hp == 40
    # Turn 1 part uid=11 damage 160 * 1.5 = 240 -> both clamped to 0 HP on Turn 2
    assert t2_by_uid[10].hp == 0
    assert t2_by_uid[11].hp == 0

    result = TransformChain([step], name="LiveAmpMirror").apply(
        log_set, envelope=env, config=cfg
    )
    assert result.applied is True
    assert result.report.passed is True
    assert result.failed_invariants == ()
    _assert_strict_ints_everywhere(result.log_set)

    # Strict default ValidationConfig (pair_body_part_damage=False): body.hp left untouched by part damage
    strict_reconciled = reconcile_end_state(log_set, config=ValidationConfig())
    strict_t1 = {b.uid: b for b in strict_reconciled.logs[1].ba}
    strict_t2 = {b.uid: b for b in strict_reconciled.logs[2].ba}
    assert strict_t1[10].hp == 200
    assert strict_t2[10].hp == 200
    assert strict_t1[11].hp == 60
    assert strict_t2[11].hp == 0


def test_reconcile_and_defense_modifier_multipart_abnormality() -> None:
    raw: dict[str, Any] = {
        "v": 2,
        "before": {
            "t": 1,
            "sid": 500201,
            "egi": [{"id": 9001, "t": 1, "un": 0, "ul": 0}],
            "egs": [1, 0, 0, 0, 0, 0, 0],
            "un": [
                {"pid": 10101, "l": 45, "sl": 4, "pn": 1, "hp": 200, "mp": 0, "egs": [{"id": 20101, "l": 4}]},
            ],
            "f": 101,
        },
        "logs": [
            {
                "w": 1,
                "r": 1,
                "ba": [
                    {"uid": 1, "id": 10101, "hp": 200, "mp": 0, "bf": []},
                    {"uid": 10, "id": 8001, "hp": 500, "mp": 0, "bf": []},
                    {"uid": 11, "id": 800101, "hp": 200, "mp": 0, "bf": []},
                    {"uid": 12, "id": 800102, "hp": 250, "mp": 0, "bf": []},
                ],
                "sk": [
                    {"uid": 1, "aid": 1, "sid": 1010101, "ty": 1, "ta": 11, "i": 0, "aw": 0, "tc": 2},
                    {"uid": 1, "aid": 2, "sid": 1010102, "ty": 1, "ta": 12, "i": 0, "aw": 0, "tc": 2},
                ],
                "egs": [1, 0, 0, 0, 0, 0, 0],
                "dam": [
                    {"id1": 1, "id2": 11, "aid": 1, "val": 60, "dst": 0, "bfk": 0},
                    {"id1": 1, "id2": 12, "aid": 2, "val": 80, "dst": 0, "bfk": 0},
                ],
            },
            {
                "w": 1,
                "r": 2,
                "ba": [
                    {"uid": 1, "id": 10101, "hp": 200, "mp": 5, "bf": []},
                    # Stale HPs intentionally passed to verify reconcile_end_state re-derives them
                    {"uid": 10, "id": 8001, "hp": 500, "mp": 0, "bf": []},
                    {"uid": 11, "id": 800101, "hp": 200, "mp": 0, "bf": []},
                    {"uid": 12, "id": 800102, "hp": 250, "mp": 0, "bf": []},
                ],
                "sk": [],
                "egs": [1, 0, 0, 0, 0, 0, 0],
                "dam": [],
            },
        ],
    }
    log_set = parse_battle_log_set(raw)
    env = _make_envelope(raw)
    cfg = ValidationConfig(pair_body_part_damage=True)

    # 1. reconcile_end_state subtracts sum(parts) from body and per-part damage from each part
    reconciled = reconcile_end_state(log_set, config=cfg)
    t1_by_uid = {b.uid: b for b in reconciled.logs[1].ba}
    assert t1_by_uid[10].hp == 500 - (60 + 80)  # 360
    assert t1_by_uid[11].hp == 200 - 60          # 140
    assert t1_by_uid[12].hp == 250 - 80          # 170
    assert validate_battle_log(reconciled, envelope=env, config=cfg).passed is True

    # 2. defense_modifier(hp_delta=20, target_scope="enemies_only") keeps body.hp synced with modified parts
    def_step = make_defense_modifier(hp_delta=20, target_scope="enemies_only", config=cfg)
    def_res = TransformChain([def_step], name="MultipartDefense").apply(
        reconciled, envelope=env, config=cfg
    )
    assert def_res.applied is True
    assert def_res.report.passed is True
    def_t1_by_uid = {b.uid: b for b in def_res.log_set.logs[1].ba}
    # Part 11 dmg: 60 -> 40; Part 12 dmg: 80 -> 60; Body 10 dmg: 40 + 60 = 100
    assert def_t1_by_uid[11].hp == 200 - 40      # 160
    assert def_t1_by_uid[12].hp == 250 - 60      # 190
    assert def_t1_by_uid[10].hp == 500 - 100     # 400
    _assert_strict_ints_everywhere(def_res.log_set)


def test_registry_transform_metadata_and_caveats() -> None:
    victory_spec = get_transform_spec("victory_normalizer")
    victory_doc = make_victory_normalizer.__doc__ or ""
    for text in (victory_spec.description, victory_doc):
        assert "ReqPacket_Exit*" in text
        assert "noderesult" in text
        assert "iswin" in text
        assert "does NOT change the effective outcome" in text

    buff_spec = get_transform_spec("buff_duration_scaling")
    assert buff_spec.target_fields == ("BuffLog.va",)
    assert "il2cpp.cs:159174-159184" in buff_spec.description
    assert "no separate duration" in buff_spec.description

    ego_spec = get_transform_spec("ego_stock_refill")
    assert ego_spec.target_fields == ("BeforeStartLog.egs", "TurnLogSet.egs")
    assert "not EgoGiftLog" in ego_spec.description
    assert "il2cpp.cs:327799-327813" in ego_spec.description
