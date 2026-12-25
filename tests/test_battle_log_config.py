"""Tests for BattleLogConfig schema, strict validation, YAML parsing, and defaults."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest
import yaml

from limbud_assist.config import (
    DAMAGE_FACTOR_MAX,
    DAMAGE_FACTOR_MIN,
    DAMAGE_FACTOR_WARN_HIGH,
    DAMAGE_FACTOR_WARN_LOW,
    AppConfig,
    BattleLogConfig,
    evaluate_battle_log_config_warnings,
    load_config,
    save_config,
)
from limbud_assist.paths import default_config_path


def _write_yaml(path: Path, payload: dict[str, Any]) -> Path:
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def test_default_battle_log_config_is_monitor_only_and_isolated() -> None:
    cfg1 = AppConfig()
    cfg2 = AppConfig()
    bl = cfg1.battle_log

    assert isinstance(bl, BattleLogConfig)
    assert bl.sanitize_enabled is False
    assert bl.enabled_transforms == ["damage_amplifier", "defense_modifier"]
    assert bl.damage_factor == 1.5
    assert isinstance(bl.damage_factor, float)
    assert bl.defense_hp_delta == 0
    assert bl.defense_mp_delta == 0
    assert bl.sanitize_max_timescale == 2.0
    assert isinstance(bl.sanitize_max_timescale, float)

    assert bl.enabled_transforms is not cfg2.battle_log.enabled_transforms
    bl.enabled_transforms.append("extra")
    assert cfg2.battle_log.enabled_transforms == [
        "damage_amplifier",
        "defense_modifier",
    ]

    caller_list = ["damage_amplifier"]
    custom = BattleLogConfig(enabled_transforms=caller_list)
    caller_list.append("defense_modifier")
    assert custom.enabled_transforms == ["damage_amplifier"]


@pytest.mark.parametrize("bad_factor", [0.49, 4.01, float("nan"), float("inf"), float("-inf"), True, False, "1.5", None])
def test_damage_factor_rejects_invalid_direct_and_yaml(tmp_path: Path, bad_factor: Any) -> None:
    with pytest.raises(ValueError):
        BattleLogConfig(damage_factor=bad_factor)

    cfg_path = _write_yaml(tmp_path / "bad_factor.yaml", {"battle_log": {"damage_factor": bad_factor}})
    with pytest.raises(ValueError):
        load_config(cfg_path)


@pytest.mark.parametrize("good_factor", [0.5, 0.75, 1.0, 1, 1.5, 2.0, 2, 3.5, 4.0, 4])
def test_damage_factor_accepts_boundaries_and_normalizes_to_float(good_factor: int | float) -> None:
    cfg = BattleLogConfig(damage_factor=good_factor)
    assert cfg.damage_factor == float(good_factor)
    assert type(cfg.damage_factor) is float


@pytest.mark.parametrize("bad_int", [1.5, True, False, "10", None])
def test_defense_deltas_reject_non_int_direct_and_yaml(tmp_path: Path, bad_int: Any) -> None:
    with pytest.raises(ValueError):
        BattleLogConfig(defense_hp_delta=bad_int)
    with pytest.raises(ValueError):
        BattleLogConfig(defense_mp_delta=bad_int)

    hp_path = _write_yaml(tmp_path / "bad_hp_type.yaml", {"battle_log": {"defense_hp_delta": bad_int}})
    with pytest.raises(ValueError):
        load_config(hp_path)

    mp_path = _write_yaml(tmp_path / "bad_mp_type.yaml", {"battle_log": {"defense_mp_delta": bad_int}})
    with pytest.raises(ValueError):
        load_config(mp_path)


@pytest.mark.parametrize("bad_hp", [10001, -10001])
def test_defense_hp_delta_rejects_out_of_bounds_direct_and_yaml(tmp_path: Path, bad_hp: int) -> None:
    with pytest.raises(ValueError):
        BattleLogConfig(defense_hp_delta=bad_hp)

    cfg_path = _write_yaml(tmp_path / "bad_hp_bounds.yaml", {"battle_log": {"defense_hp_delta": bad_hp}})
    with pytest.raises(ValueError):
        load_config(cfg_path)


@pytest.mark.parametrize("good_hp", [-10000, 0, 10000])
def test_defense_hp_delta_accepts_bounds(good_hp: int) -> None:
    cfg = BattleLogConfig(defense_hp_delta=good_hp)
    assert cfg.defense_hp_delta == good_hp


@pytest.mark.parametrize("bad_mp", [46, -46])
def test_defense_mp_delta_rejects_out_of_bounds_direct_and_yaml(tmp_path: Path, bad_mp: int) -> None:
    with pytest.raises(ValueError):
        BattleLogConfig(defense_mp_delta=bad_mp)

    cfg_path = _write_yaml(tmp_path / "bad_mp_bounds.yaml", {"battle_log": {"defense_mp_delta": bad_mp}})
    with pytest.raises(ValueError):
        load_config(cfg_path)


@pytest.mark.parametrize("good_mp", [-45, 0, 45])
def test_defense_mp_delta_accepts_bounds(good_mp: int) -> None:
    cfg = BattleLogConfig(defense_mp_delta=good_mp)
    assert cfg.defense_mp_delta == good_mp


@pytest.mark.parametrize(
    "bad_transforms",
    [
        ["unknown_transform"],
        ["damage_amplifier", "bogus"],
        "damage_amplifier",
        [123],
        None,
    ],
)
def test_enabled_transforms_rejects_invalid_direct_and_yaml(tmp_path: Path, bad_transforms: Any) -> None:
    with pytest.raises(ValueError):
        BattleLogConfig(enabled_transforms=bad_transforms)

    cfg_path = _write_yaml(tmp_path / "bad_transforms.yaml", {"battle_log": {"enabled_transforms": bad_transforms}})
    with pytest.raises(ValueError):
        load_config(cfg_path)


def test_enabled_transforms_rejects_tuple_direct() -> None:
    with pytest.raises(ValueError):
        BattleLogConfig(enabled_transforms=("damage_amplifier",))  # type: ignore[arg-type]


@pytest.mark.parametrize("good_transforms", [[], ["damage_amplifier"], ["damage_amplifier", "defense_modifier"]])
def test_enabled_transforms_accepts_valid_lists(good_transforms: list[str]) -> None:
    cfg = BattleLogConfig(enabled_transforms=good_transforms)
    assert cfg.enabled_transforms == good_transforms


@pytest.mark.parametrize("bad_ts", [-0.1, -2.0, float("nan"), float("inf"), float("-inf"), True, False, "2.0", None])
def test_sanitize_max_timescale_rejects_invalid_direct_and_yaml(tmp_path: Path, bad_ts: Any) -> None:
    with pytest.raises(ValueError):
        BattleLogConfig(sanitize_max_timescale=bad_ts)

    cfg_path = _write_yaml(tmp_path / "bad_ts.yaml", {"battle_log": {"sanitize_max_timescale": bad_ts}})
    with pytest.raises(ValueError):
        load_config(cfg_path)


@pytest.mark.parametrize("good_ts", [0.0, 0, 2, 2.5])
def test_sanitize_max_timescale_accepts_non_negative_and_normalizes(good_ts: int | float) -> None:
    cfg = BattleLogConfig(sanitize_max_timescale=good_ts)
    assert cfg.sanitize_max_timescale == float(good_ts)
    assert type(cfg.sanitize_max_timescale) is float
    assert math.isfinite(cfg.sanitize_max_timescale)


@pytest.mark.parametrize("bad_enabled", [1, 0, "false", "true", None])
def test_sanitize_enabled_rejects_non_bool_direct_and_yaml(tmp_path: Path, bad_enabled: Any) -> None:
    with pytest.raises(ValueError):
        BattleLogConfig(sanitize_enabled=bad_enabled)

    cfg_path = _write_yaml(tmp_path / "bad_enabled.yaml", {"battle_log": {"sanitize_enabled": bad_enabled}})
    with pytest.raises(ValueError):
        load_config(cfg_path)


def test_save_and_load_roundtrip_default_and_custom(tmp_path: Path) -> None:
    default_cfg = AppConfig()
    default_path = tmp_path / "default.yaml"
    save_config(default_cfg, default_path)
    raw_default = yaml.safe_load(default_path.read_text(encoding="utf-8"))
    assert "battle_log" in raw_default
    assert set(raw_default["battle_log"].keys()) == {
        "sanitize_enabled",
        "enabled_transforms",
        "damage_factor",
        "defense_hp_delta",
        "defense_mp_delta",
        "sanitize_max_timescale",
    }
    assert load_config(default_path) == default_cfg

    custom_cfg = AppConfig(
        battle_log=BattleLogConfig(
            sanitize_enabled=True,
            enabled_transforms=["damage_amplifier"],
            damage_factor=1.75,
            defense_hp_delta=250,
            defense_mp_delta=-5,
            sanitize_max_timescale=1.5,
        )
    )
    custom_path = tmp_path / "custom.yaml"
    save_config(custom_cfg, custom_path)
    raw_custom = yaml.safe_load(custom_path.read_text(encoding="utf-8"))
    assert raw_custom["battle_log"] == {
        "sanitize_enabled": True,
        "enabled_transforms": ["damage_amplifier"],
        "damage_factor": 1.75,
        "defense_hp_delta": 250,
        "defense_mp_delta": -5,
        "sanitize_max_timescale": 1.5,
    }
    reloaded = load_config(custom_path)
    assert reloaded == custom_cfg
    assert reloaded.battle_log.sanitize_enabled is True
    assert reloaded.battle_log.enabled_transforms == ["damage_amplifier"]
    assert reloaded.battle_log.damage_factor == 1.75
    assert reloaded.battle_log.defense_hp_delta == 250
    assert reloaded.battle_log.defense_mp_delta == -5
    assert reloaded.battle_log.sanitize_max_timescale == 1.5


def test_missing_or_null_or_empty_battle_log_block_falls_back_to_defaults(tmp_path: Path) -> None:
    no_block = _write_yaml(tmp_path / "no_block.yaml", {"bridge": {"port": 8767}})
    assert load_config(no_block).battle_log == BattleLogConfig()

    null_block = _write_yaml(tmp_path / "null_block.yaml", {"bridge": {"port": 8767}, "battle_log": None})
    assert load_config(null_block).battle_log == BattleLogConfig()

    empty_block = _write_yaml(tmp_path / "empty_block.yaml", {"bridge": {"port": 8767}, "battle_log": {}})
    assert load_config(empty_block).battle_log == BattleLogConfig()

    non_dict_block = _write_yaml(tmp_path / "non_dict.yaml", {"bridge": {"port": 8767}, "battle_log": "invalid"})
    assert load_config(non_dict_block).battle_log == BattleLogConfig()


def test_bundled_config_yaml_loads_and_equals_default_app_config() -> None:
    cfg = load_config(default_config_path())
    assert cfg == AppConfig()
    assert cfg.battle_log == BattleLogConfig()


def test_battle_log_config_bound_constants() -> None:
    assert DAMAGE_FACTOR_MIN == 0.5
    assert DAMAGE_FACTOR_MAX == 4.0
    assert DAMAGE_FACTOR_WARN_LOW == 0.75
    assert DAMAGE_FACTOR_WARN_HIGH == 2.0


def test_evaluate_battle_log_config_warnings_in_range_and_exact_boundaries() -> None:
    assert evaluate_battle_log_config_warnings(BattleLogConfig()) == []

    for factor in (0.75, 1.0, 1.5, 2.0):
        assert evaluate_battle_log_config_warnings(BattleLogConfig(damage_factor=factor)) == []

    for hp_delta in (-2500, 0, 2500):
        assert evaluate_battle_log_config_warnings(BattleLogConfig(defense_hp_delta=hp_delta)) == []

    for mp_delta in (-20, 0, 20):
        assert evaluate_battle_log_config_warnings(BattleLogConfig(defense_mp_delta=mp_delta)) == []


@pytest.mark.parametrize(
    ("kwargs", "expected_field"),
    [
        ({"damage_factor": 0.6}, "damage_factor"),
        ({"damage_factor": 0.5}, "damage_factor"),
        ({"damage_factor": 2.5}, "damage_factor"),
        ({"damage_factor": 4.0}, "damage_factor"),
        ({"defense_hp_delta": 3000}, "defense_hp_delta"),
        ({"defense_hp_delta": -3000}, "defense_hp_delta"),
        ({"defense_mp_delta": 25}, "defense_mp_delta"),
        ({"defense_mp_delta": -25}, "defense_mp_delta"),
    ],
)
def test_evaluate_battle_log_config_warnings_warn_band_accepted(
    kwargs: dict[str, Any], expected_field: str
) -> None:
    cfg = BattleLogConfig(**kwargs)
    warnings = evaluate_battle_log_config_warnings(cfg)
    assert len(warnings) == 1
    assert expected_field in warnings[0]


def test_evaluate_battle_log_config_warnings_multiple_warnings() -> None:
    cfg = BattleLogConfig(damage_factor=3.5, defense_hp_delta=-3000, defense_mp_delta=25)
    warnings = evaluate_battle_log_config_warnings(cfg)
    assert len(warnings) == 3
    assert any("damage_factor" in w for w in warnings)
    assert any("defense_hp_delta" in w for w in warnings)
    assert any("defense_mp_delta" in w for w in warnings)


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"damage_factor": 0.49},
        {"damage_factor": 4.01},
        {"defense_hp_delta": 10001},
        {"defense_hp_delta": -10001},
        {"defense_mp_delta": 46},
        {"defense_mp_delta": -46},
    ],
)
def test_battle_log_config_hard_bounds_still_reject(bad_kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        BattleLogConfig(**bad_kwargs)
