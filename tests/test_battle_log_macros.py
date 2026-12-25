from __future__ import annotations

import json
from typing import Any

import pytest

from limbud_assist.battle_log import (
    CANONICAL_INVARIANTS,
    TRANSFORM_REGISTRY,
    BattleLogEnvelope,
    BattleLogSet,
    TransformChain,
    TransformStep,
    ValidationConfig,
    build_chain,
    build_masterdb_loadout_params,
    build_transform,
    get_transform_spec,
    live_validation_config,
    make_damage_type_mastery,
    make_effect_injector,
    make_heal_regeneration,
    make_immortal,
    make_infinite_ego,
    make_loadout_optimizer,
    make_mp_unlimited,
    make_revive_fallen,
    parse_battle_log_envelope,
    parse_battle_log_set,
    register_transform,
    shift_field,
    validate_battle_log,
)
from limbud_assist.battle_log.validator import _match_start_units
from limbud_assist.masterdb.loader import CombineRecipe, MasterDB

from test_battle_log_transforms import (
    _NON_EMPTY_FIXTURES,
    _assert_strict_ints_everywhere,
    _make_deliberate_loss_dict,
    _make_empty_log_dict,
    _make_envelope,
    _make_multi_wave_dict,
    _make_single_turn_dict,
)

_NEW_MACRO_NAMES: tuple[str, ...] = (
    "effect_injector",
    "damage_type_mastery",
    "immortal",
    "heal_regeneration",
    "revive_fallen",
    "infinite_ego",
    "mp_unlimited",
    "loadout_optimizer",
)


# ---------------------------------------------------------------------------
# 1. Registry, Defaults & Duplicate Guard Tests
# ---------------------------------------------------------------------------


def test_stage_c_macros_registered_with_immutable_noop_defaults() -> None:
    for name in _NEW_MACRO_NAMES:
        assert name in TRANSFORM_REGISTRY
        spec = get_transform_spec(name)
        assert spec.preserved_invariants == CANONICAL_INVARIANTS
        with pytest.raises(ValueError):
            register_transform(spec)
        with pytest.raises(TypeError):
            spec.default_params["_test_mutation"] = 1  # type: ignore[index]

    assert get_transform_spec("effect_injector").target_fields == (
        "BuffLog.id",
        "BuffLog.va",
    )
    assert get_transform_spec("damage_type_mastery").target_fields == ("DamageLog.dst",)
    assert get_transform_spec("immortal").target_fields == (
        "DamageLog.val",
        "BattlerModelLog.hp",
        "BattlerModelLog.mp",
    )
    assert get_transform_spec("heal_regeneration").target_fields == ("BattlerModelLog.hp",)
    assert get_transform_spec("revive_fallen").target_fields == ("BattlerModelLog.hp",)
    assert get_transform_spec("infinite_ego").target_fields == (
        "BeforeStartLog.egs",
        "TurnLogSet.egs",
    )
    assert get_transform_spec("mp_unlimited").target_fields == (
        "UnitStartData.mp",
        "BattlerModelLog.mp",
    )
    assert get_transform_spec("loadout_optimizer").target_fields == (
        "BuffLog.id",
        "BuffLog.va",
        "DamageLog.dst",
        "DamageLog.val",
        "BattlerModelLog.hp",
        "UnitStartData.mp",
        "BattlerModelLog.mp",
        "BeforeStartLog.egs",
        "TurnLogSet.egs",
    )


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize("macro_name", _NEW_MACRO_NAMES)
def test_stage_c_default_params_are_safe_noops_across_fixtures(
    fixture_name: str,
    raw_dict: dict[str, Any],
    macro_name: str,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)
    res = build_chain([macro_name], name=f"noop_{macro_name}_{fixture_name}").apply(
        log_set, envelope=env
    )
    assert res.applied is True
    assert res.failed_invariants == ()
    if macro_name != "immortal" or fixture_name != "deliberate_loss":
        assert res.log_set == log_set


# ---------------------------------------------------------------------------
# 2. Strict Parameter Validation Tests
# ---------------------------------------------------------------------------


def test_stage_c_strict_input_validation() -> None:
    for bad_int in (True, False, 1.5, "5", None):
        with pytest.raises(ValueError):
            make_effect_injector(buff_id=bad_int)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_effect_injector(magnitude=bad_int)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_effect_injector(duration=bad_int)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_effect_injector(max_value=bad_int)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_immortal(min_ally_hp=bad_int)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_heal_regeneration(heal_per_round=bad_int)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_revive_fallen(revive_hp=bad_int)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_revive_fallen(max_revives_per_unit=bad_int)  # type: ignore[arg-type]

    for bad_opt_int in (True, False, 1.5, "3"):
        with pytest.raises(ValueError):
            make_damage_type_mastery(preferred_dst=bad_opt_int)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_infinite_ego(target_stock=bad_opt_int)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_mp_unlimited(target_mp=bad_opt_int)  # type: ignore[arg-type]

    for neg_int in (-1, -10):
        with pytest.raises(ValueError):
            make_effect_injector(buff_id=neg_int)
        with pytest.raises(ValueError):
            make_effect_injector(magnitude=neg_int)
        with pytest.raises(ValueError):
            make_effect_injector(max_value=neg_int)
        with pytest.raises(ValueError):
            make_heal_regeneration(heal_per_round=neg_int)
        with pytest.raises(ValueError):
            make_revive_fallen(revive_hp=neg_int)
        with pytest.raises(ValueError):
            make_revive_fallen(max_revives_per_unit=neg_int)

    with pytest.raises(ValueError):
        make_effect_injector(duration=0)
    with pytest.raises(ValueError):
        make_immortal(min_ally_hp=0)
    with pytest.raises(ValueError):
        make_effect_injector(polarity="neutral")  # type: ignore[arg-type]

    for bad_scope in ("boss_only", "", 123):
        with pytest.raises(ValueError):
            make_effect_injector(target_scope=bad_scope)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_immortal(target_scope=bad_scope)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_heal_regeneration(target_scope=bad_scope)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_revive_fallen(target_scope=bad_scope)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_mp_unlimited(target_scope=bad_scope)  # type: ignore[arg-type]

    for bad_dst in (-1, 11, 99):
        with pytest.raises(ValueError):
            make_damage_type_mastery(preferred_dst=bad_dst)
        with pytest.raises(ValueError):
            make_damage_type_mastery(target_dst_map={2001: bad_dst})

    with pytest.raises(ValueError):
        make_damage_type_mastery(target_dst_map={"2001": 1})  # type: ignore[dict-item]
    with pytest.raises(ValueError):
        make_damage_type_mastery(target_dst_map=[1, 2])  # type: ignore[arg-type]

    for bad_bool in (1, 0, "true", None):
        with pytest.raises(ValueError):
            make_damage_type_mastery(only_player_attackers=bad_bool)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_heal_regeneration(cap_to_start_hp=bad_bool)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_infinite_ego(include_before_egs=bad_bool)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_mp_unlimited(include_start_mp=bad_bool)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            make_loadout_optimizer(enable_immortal=bad_bool)  # type: ignore[arg-type]

    for bad_stock in (-1, 1000):
        with pytest.raises(ValueError):
            make_infinite_ego(target_stock=bad_stock)
    for bad_mp in (-46, 46):
        with pytest.raises(ValueError):
            make_mp_unlimited(target_mp=bad_mp)


# ---------------------------------------------------------------------------
# 3. Property Tests Over All Non-Empty Fixtures
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize("polarity", ["buff", "debuff"])
@pytest.mark.parametrize("target_scope", ["players_only", "enemies_only", "all"])
def test_effect_injector_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    polarity: str,
    target_scope: str,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "effect_injector",
                {
                    "buff_id": 1001,
                    "magnitude": 15,
                    "duration": 2,
                    "polarity": polarity,
                    "target_scope": target_scope,
                    "max_value": 10,
                },
            )
        ],
        name=f"eff_{fixture_name}",
    )
    res = chain.apply(log_set, envelope=env)
    assert res.applied is True
    assert res.failed_invariants == ()
    report = validate_battle_log(res.log_set, envelope=env)
    assert report.passed is True
    _assert_strict_ints_everywhere(res.log_set)

    matched_players, _ = _match_start_units(res.log_set)
    player_uids = set(matched_players.keys())
    for t in res.log_set.logs:
        for b in t.ba:
            is_target = (
                target_scope == "all"
                or (target_scope == "players_only" and b.uid in player_uids)
                or (target_scope == "enemies_only" and b.uid not in player_uids)
            )
            if is_target:
                matching = [bf for bf in b.bf if bf.id == 1001]
                assert len(matching) == 1
                assert matching[0].va == 10  # clamped to max_value=10, non-negative


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize("only_player_attackers", [True, False])
def test_damage_type_mastery_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    only_player_attackers: bool,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "damage_type_mastery",
                {
                    "preferred_dst": 3,
                    "target_dst_map": {2001: 5},
                    "only_player_attackers": only_player_attackers,
                },
            )
        ],
        name=f"dst_{fixture_name}",
    )
    res = chain.apply(log_set, envelope=env)
    assert res.applied is True
    assert res.failed_invariants == ()
    assert validate_battle_log(res.log_set, envelope=env).passed is True
    _assert_strict_ints_everywhere(res.log_set)

    matched_players, _ = _match_start_units(res.log_set)
    player_uids = set(matched_players.keys())
    for t in res.log_set.logs:
        for d in t.dam:
            if not only_player_attackers or d.id1 in player_uids:
                assert d.dst == (5 if d.id2 == 2001 else 3)


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize("target_scope", ["players_only", "enemies_only", "all"])
def test_immortal_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    target_scope: str,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    min_hp = 25
    chain = build_chain(
        [("immortal", {"min_ally_hp": min_hp, "target_scope": target_scope})],
        name=f"immortal_{fixture_name}_{target_scope}",
    )
    res = chain.apply(log_set, envelope=env)
    assert res.applied is True
    assert res.failed_invariants == ()
    assert validate_battle_log(res.log_set, envelope=env).passed is True
    _assert_strict_ints_everywhere(res.log_set)

    matched_players, _ = _match_start_units(res.log_set)
    player_uids = set(matched_players.keys())
    first_hp: dict[int, int] = {}
    for t in res.log_set.logs:
        for b in t.ba:
            if b.uid not in first_hp:
                first_hp[b.uid] = b.hp
            is_target = (
                target_scope == "all"
                or (target_scope == "players_only" and b.uid in player_uids)
                or (target_scope == "enemies_only" and b.uid not in player_uids)
            )
            if is_target:
                assert b.hp >= min(first_hp[b.uid], min_hp)


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize("cap_to_start_hp", [True, False])
def test_heal_regeneration_passes_or_warns_under_live_config(
    fixture_name: str,
    raw_dict: dict[str, Any],
    cap_to_start_hp: bool,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)
    live_cfg = live_validation_config()

    chain = build_chain(
        [
            (
                "heal_regeneration",
                {
                    "heal_per_round": 15,
                    "target_scope": "players_only",
                    "cap_to_start_hp": cap_to_start_hp,
                },
            )
        ],
        name=f"heal_{fixture_name}",
        config=live_cfg,
    )
    res = chain.apply(log_set, envelope=env, config=live_cfg)
    assert res.applied is True
    assert res.failed_invariants == ()
    rep = validate_battle_log(res.log_set, envelope=env, config=live_cfg)
    assert rep.passed is True
    assert rep.status in ("PASS", "WARN")
    _assert_strict_ints_everywhere(res.log_set)

    # Dead units at hp=0 in original are never resurrected
    for orig_turn, new_turn in zip(log_set.logs, res.log_set.logs):
        for orig_b, new_b in zip(orig_turn.ba, new_turn.ba):
            if orig_b.hp == 0:
                assert new_b.hp == 0


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize(
    "target_stock,include_before_egs",
    [(0, False), (50, False), (999, True)],
)
def test_infinite_ego_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    target_stock: int,
    include_before_egs: bool,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "infinite_ego",
                {
                    "target_stock": target_stock,
                    "include_before_egs": include_before_egs,
                },
            )
        ],
        name=f"inf_ego_{fixture_name}",
    )
    res = chain.apply(log_set, envelope=env)
    assert res.applied is True
    assert res.failed_invariants == ()
    assert validate_battle_log(res.log_set, envelope=env).passed is True
    _assert_strict_ints_everywhere(res.log_set)

    if include_before_egs:
        assert all(v == target_stock for v in res.log_set.before.egs)


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
@pytest.mark.parametrize(
    "target_mp,include_start_mp",
    [(45, True), (45, False), (-20, True)],
)
@pytest.mark.parametrize("target_scope", ["players_only", "enemies_only", "all"])
def test_mp_unlimited_preserves_all_7_invariants(
    fixture_name: str,
    raw_dict: dict[str, Any],
    target_mp: int,
    include_start_mp: bool,
    target_scope: str,
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "mp_unlimited",
                {
                    "target_mp": target_mp,
                    "include_start_mp": include_start_mp,
                    "target_scope": target_scope,
                },
            )
        ],
        name=f"mp_unlim_{fixture_name}",
    )
    res = chain.apply(log_set, envelope=env)
    assert res.applied is True
    assert res.failed_invariants == ()
    assert validate_battle_log(res.log_set, envelope=env).passed is True
    _assert_strict_ints_everywhere(res.log_set)


@pytest.mark.parametrize("fixture_name,raw_dict", _NON_EMPTY_FIXTURES)
def test_loadout_optimizer_without_heal_preserves_all_7_invariants_strict(
    fixture_name: str,
    raw_dict: dict[str, Any],
) -> None:
    log_set = parse_battle_log_set(raw_dict)
    env = _make_envelope(raw_dict)

    chain = build_chain(
        [
            (
                "loadout_optimizer",
                {
                    "buff_id": 501,
                    "buff_magnitude": 6,
                    "buff_duration": 2,
                    "buff_polarity": "buff",
                    "preferred_dst": 1,
                    "min_ally_hp": 20,
                    "enable_immortal": True,
                    "heal_per_round": 0,
                    "target_ego_stock": 25,
                    "target_mp": 45,
                    "only_player_attackers": True,
                    "target_scope": "players_only",
                },
            )
        ],
        name=f"loadout_{fixture_name}",
    )
    res = chain.apply(log_set, envelope=env)
    assert res.applied is True
    assert res.failed_invariants == ()
    assert validate_battle_log(res.log_set, envelope=env).passed is True
    _assert_strict_ints_everywhere(res.log_set)


# ---------------------------------------------------------------------------
# 4. Fail-Closed Proofs & Revive / Heal Specific Semantics
# ---------------------------------------------------------------------------


def test_heal_regeneration_fails_closed_under_strict_config() -> None:
    raw = _make_multi_wave_dict()
    log_set = parse_battle_log_set(raw)
    env = _make_envelope(raw)

    chain = build_chain(
        [("heal_regeneration", {"heal_per_round": 10})],
        name="heal_strict_fail_closed",
    )
    res = chain.apply(log_set, envelope=env, config=ValidationConfig())
    assert res.applied is False
    assert res.log_set is log_set
    assert "hp_mp_reconciliation" in res.failed_invariants
    assert "per_round_monotonicity" in res.failed_invariants


def test_revive_fallen_reconciles_inv3_and_fails_closed_on_inv2_strict() -> None:
    loss_raw = _make_deliberate_loss_dict()
    loss_log = parse_battle_log_set(loss_raw)
    loss_env = _make_envelope(loss_raw)

    revive_fn = make_revive_fallen(
        revive_hp=60,
        max_revives_per_unit=1,
        target_scope="players_only",
    )
    candidate = revive_fn(loss_log)
    _assert_strict_ints_everywhere(candidate)

    # uid=1002 was 150 -> 0 (T1) -> 0 (T2); revived on T2 to hp=60 with exact uid/id & frozen MP
    revived_b = candidate.logs[2].ba[1]
    assert (revived_b.uid, revived_b.id) == (1002, 10203)
    assert revived_b.hp == 60
    assert revived_b.mp <= candidate.logs[1].ba[1].mp

    rep = validate_battle_log(candidate, envelope=loss_env, config=ValidationConfig())
    assert rep.by_id(3).status == "PASS"
    assert rep.by_id(2).status == "FAIL"
    assert any("unlogged resurrection" in d for d in rep.by_id(2).details)

    chain = build_chain(
        [("revive_fallen", {"revive_hp": 60, "max_revives_per_unit": 1})],
        name="revive_strict_fail_closed",
    )
    res = chain.apply(loss_log, envelope=loss_env, config=ValidationConfig())
    assert res.applied is False
    assert res.log_set is loss_log
    assert "per_round_monotonicity" in res.failed_invariants


def test_every_stage_c_macro_fails_closed_on_invariant_break() -> None:
    raw = _make_multi_wave_dict()
    log_set = parse_battle_log_set(raw)
    env = _make_envelope(raw)

    breakers: list[tuple[str, dict[str, Any], Any, str]] = [
        (
            "effect_injector",
            {"buff_id": 1001, "magnitude": 5},
            shift_field("DamageLog.val", 50000),
            "hp_mp_reconciliation",
        ),
        (
            "damage_type_mastery",
            {"preferred_dst": 2},
            shift_field("DamageLog.dst", 99),
            "plausibility_boundaries",
        ),
        (
            "immortal",
            {"min_ally_hp": 10},
            shift_field("BattlerModelLog.hp", -500),
            "hp_mp_reconciliation",
        ),
        (
            "heal_regeneration",
            {"heal_per_round": 10},
            shift_field("TurnLogSet.r", 5),
            "sequential_round_wave_counters",
        ),
        (
            "revive_fallen",
            {"revive_hp": 50, "target_scope": "enemies_only"},
            shift_field("BattlerModelLog.mp", 100),
            "per_round_monotonicity",
        ),
        (
            "infinite_ego",
            {"target_stock": 20},
            shift_field("TurnLogSet.egs", 5000),
            "ego_stock_consistency",
        ),
        (
            "mp_unlimited",
            {"target_mp": 45},
            shift_field("BattlerModelLog.mp", 100),
            "per_round_monotonicity",
        ),
        (
            "loadout_optimizer",
            {"buff_id": 1001, "buff_magnitude": 4, "preferred_dst": 1},
            shift_field("TurnLogSet.egs", 5000),
            "ego_stock_consistency",
        ),
    ]

    for macro_name, params, breaker, expected_inv in breakers:
        chain = TransformChain(
            [
                TransformStep(
                    name=macro_name,
                    transform=build_transform(macro_name, **params),
                ),
                TransformStep(name="break_invariant", transform=breaker),
            ],
            name=f"{macro_name}_FailClosed",
        )
        res = chain.apply(log_set, envelope=env)
        assert res.applied is False
        assert res.log_set is log_set
        assert expected_inv in res.failed_invariants

    # Empty log fails closed on sequential_round_wave_counters for every macro
    empty_raw = _make_empty_log_dict()
    empty_log = parse_battle_log_set(empty_raw)
    empty_env = _make_envelope(empty_raw)
    for macro_name in _NEW_MACRO_NAMES:
        res = build_chain([macro_name]).apply(empty_log, envelope=empty_env)
        assert res.applied is False
        assert res.log_set is empty_log
        assert "sequential_round_wave_counters" in res.failed_invariants


def test_infinite_ego_respects_empty_skill_turn_invariant() -> None:
    single_raw = _make_single_turn_dict()
    single_log = parse_battle_log_set(single_raw)
    single_env = _make_envelope(single_raw)
    assert single_log.logs[0].sk == ()

    res = build_chain(
        [("infinite_ego", {"target_stock": 100, "include_before_egs": False})]
    ).apply(single_log, envelope=single_env)
    assert res.applied is True
    assert res.log_set.logs[0].egs == single_log.logs[0].egs


# ---------------------------------------------------------------------------
# 5. Loadout Optimizer Composition & MasterDB Integration Tests
# ---------------------------------------------------------------------------


def test_loadout_optimizer_composition_and_masterdb_params() -> None:
    db = MasterDB(
        start_buffs={
            "1005": {
                "id": "1005",
                "name": "Fiery Ember",
                "description": "Applies Burn potency at battle start.",
            }
        },
        recipes=[
            CombineRecipe(
                result_gift_id=9501,
                ingredient_ids=(9001, 9002),
                result_keyword="Burn",
                result_tier=4,
            )
        ],
    )

    params = build_masterdb_loadout_params(db, archetype="Burn")
    assert params["buff_id"] == 1005
    assert params["buff_magnitude"] == 2
    assert params["preferred_dst"] == 1

    # Explicit target_dst override respected and validated
    override_params = build_masterdb_loadout_params(db, archetype="Burn", target_dst=3)
    assert override_params["preferred_dst"] == 3
    with pytest.raises(ValueError):
        build_masterdb_loadout_params(db, archetype="Burn", target_dst=99)

    # Sparse/empty MasterDB or None never crashes
    empty_params = build_masterdb_loadout_params(MasterDB(), archetype="Poise")
    assert empty_params["buff_id"] == 0
    assert empty_params["preferred_dst"] == 3
    none_params = build_masterdb_loadout_params(None)
    assert none_params["buff_id"] == 0
    assert none_params["preferred_dst"] is None

    # Apply extracted params + sustain/resource knobs via loadout_optimizer
    loss_raw = _make_deliberate_loss_dict()
    loss_log = parse_battle_log_set(loss_raw)
    loss_env = _make_envelope(loss_raw)

    full_params = dict(params)
    full_params.update(
        {
            "min_ally_hp": 30,
            "enable_immortal": True,
            "target_ego_stock": 20,
            "target_mp": 45,
        }
    )
    res = build_chain([("loadout_optimizer", full_params)]).apply(
        loss_log, envelope=loss_env
    )
    assert res.applied is True
    assert res.failed_invariants == ()
    assert validate_battle_log(res.log_set, envelope=loss_env).passed is True
    _assert_strict_ints_everywhere(res.log_set)

    # Verify all composed effects landed
    t0 = res.log_set.logs[0]
    assert any(bf.id == 1005 and bf.va == 2 for bf in t0.ba[0].bf)
    assert all(d.dst == 1 for d in t0.dam if d.id1 in {1001, 1002})
    assert all(b.hp >= 30 for t in res.log_set.logs for b in t.ba if b.uid in {1001, 1002})
    assert all(b.mp == 45 for t in res.log_set.logs for b in t.ba if b.uid in {1001, 1002})
    assert t0.egs == (20, 20, 20, 20, 20, 20, 20)
