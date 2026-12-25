"""Configuration schema, strict sanitization, and YAML persistence."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from pathlib import Path
from typing import Any

import yaml

from limbud_assist.battle_log.registry import (
    DAMAGE_FACTOR_MAX,
    DAMAGE_FACTOR_MIN,
    TRANSFORM_REGISTRY,
)
from limbud_assist.battle_log.validator import ValidationConfig

VALID_EXECUTION_MODES = ("direct_bridge", "dry_run")
VALID_DELIVERY_MODES = ("manual_map", "standard")
VALID_CLASH_GUARDS = ("off", "pause_on_fatal", "defend_hopeless")
VALID_EGO_POLICIES = ("off", "boss_turn1", "clash_rescue", "both")
VALID_FUSE_MODES = ("system_only", "aggressive", "off")
VALID_DIFFICULTIES = ("normal", "hard")
VALID_WEEKLY_BONUS_MODES = ("auto", "single", "none")
VALID_FLOOR5_EVENT_MODES = ("prefer", "neutral", "avoid")
VALID_COMBAT_AUTO_MODES = ("win_rate", "damage")
VALID_BATTLE_STRATEGIES = ("static", "smart")
VALID_BATTLE_WATCH_MODES = ("continuous", "single")
VALID_DEPLOY_MODES = ("auto", "fixed")

DAMAGE_FACTOR_WARN_LOW: float = 0.75
DAMAGE_FACTOR_WARN_HIGH: float = 2.0
VALID_ARCHETYPES = (
    "Burn",
    "Bleed",
    "Tremor",
    "Rupture",
    "Poise",
    "Sinking",
    "Charge",
    "Slash",
    "Pierce",
    "Blunt",
)


def _default_encounter_weights() -> dict[str, float]:
    return {
        "EVENT": 100.0,
        "MIRROR_SELECT_EVENT": 100.0,
        "MIRROR_SHOP": 75.0,
        "SAVE": 65.0,
        "BATTLE": 40.0,
        "EVENT_BATTLE": 35.0,
        "HARD_BATTLE": 20.0,
        "EVENT_HARD_BATTLE": 15.0,
        "AB_BATTLE": 10.0,
        "EVENT_AB_BATTLE": 5.0,
        "HARD_AB_BATTLE": -10.0,
        "HIDDEN_BATTLE": -50.0,
        "BOSS": 100.0,
        "START": 0.0,
        "NONE": 0.0,
    }


def _default_reward_card_priority() -> list[str]:
    return ["EGO_GIFT", "COST_EGOGIFT", "COST", "STARLIGHT", "EGO_STOCK"]


def _default_battle_log_transforms() -> list[str]:
    return ["damage_amplifier", "defense_modifier"]


@dataclass
class BridgeConfig:
    port: int = 8767
    execution_mode: str = "direct_bridge"
    time_scale: float = 2.0
    dispatch_timeout_sec: float = 3.0
    pause_hotkey: str = "F8"
    stop_hotkey: str = "F9"
    game_dir: str = ""
    loader_dir: str = ""
    delivery_mode: str = "manual_map"
    auto_attach: bool = True


@dataclass
class EnkephalinConfig:
    convert_modules: bool = True
    reserve_enkephalin: int = 0
    max_modules_per_run: int = 0
    lunacy_refill_limit: int = 0
    allow_enkephalin_box: bool = False
    box_min_modules: int = 0


@dataclass
class AutoClaimConfig:
    bp_missions: bool = True
    bp_rewards: bool = True
    mail: bool = True
    attendance: bool = True
    md_achievements: bool = True


@dataclass
class DailyRoutineConfig:
    run_enkephalin: bool = True
    run_luxcavation: bool = False
    run_mirror: bool = True
    run_auto_claim: bool = True


@dataclass
class ShopStrategyConfig:
    do_not_heal: bool = False
    heal_hp_threshold: float = 0.55
    do_not_buy: bool = False
    cost_reserve: int = 100
    max_normal_refresh: int = 1
    max_keyword_refresh: int = 1
    do_not_enhance: bool = False
    do_not_fuse: bool = False
    fuse_mode: str = "system_only"
    enable_fixed_recipes: bool = True
    skill_replacement: bool = True
    do_not_sell: bool = True


@dataclass
class TeamProfile:
    formation_id: int = 1
    name: str = "Team #1"
    enabled: bool = True
    primary_archetype: str = "Burn"
    secondary_archetype: str = ""
    deploy_mode: str = "auto"
    deploy_count: int = 6
    sinner_order: list[int] = field(default_factory=list)
    combat_auto_mode: str = "win_rate"
    round1_defense_for_solo: bool = False
    re_formation_each_floor: bool = False


@dataclass
class BattleConfig:
    strategy: str = "smart"
    combat_auto_mode: str = "win_rate"
    clash_guard: str = "off"
    ego_policy: str = "off"
    round1_defense_for_solo: bool = False
    handle_abnormality_events: bool = True
    avoid_white_gossypium: bool = True
    auto_confirm_result: bool = True
    watch_mode: str = "continuous"
    apply_time_scale: bool = True


@dataclass
class BattleRuntimeConfig:
    battle_skip_enabled: bool = False
    battle_skip_time_scale: float = 1.5
    instant_kill_enabled: bool = False
    instant_kill_enemies_only: bool = True
    instant_kill_respect_immortal: bool = True
    clash_dominance_enabled: bool = False
    clash_dominance_min_margin: int = 3
    clash_dominance_max_power: int = 99


@dataclass
class MirrorConfig:
    difficulty: str = "normal"
    run_count: int = 1
    infinite_runs: bool = False
    weekly_bonus_mode: str = "auto"
    floor_3_exit: bool = False
    save_without_claiming: bool = False
    claim_rewards_after_run: bool = True
    auto_claim_achievements: bool = True
    combat_auto_mode: str = "win_rate"
    clash_guard: str = "off"
    ego_policy: str = "off"
    avoid_white_gossypium: bool = True
    use_shared_battle_config: bool = False
    use_starlight_buffs: bool = True
    start_buff_priority: list[str] = field(default_factory=list)
    observe_gift_ids: list[int] = field(default_factory=list)
    theme_preferred_threshold: float = 0.0
    floor5_event_pack_mode: str = "neutral"
    encounter_weights: dict[str, float] = field(default_factory=_default_encounter_weights)
    reward_card_priority: list[str] = field(default_factory=_default_reward_card_priority)
    teams: list[TeamProfile] = field(default_factory=lambda: [TeamProfile()])
    shop: ShopStrategyConfig = field(default_factory=ShopStrategyConfig)


def _validate_finite_float(
    value: Any,
    name: str,
    *,
    min_value: float,
    max_value: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < min_value or (max_value is not None and parsed > max_value):
        upper = max_value if max_value is not None else "inf"
        raise ValueError(f"{name} must be in [{min_value}, {upper}], got {value!r}")
    return parsed


def _validate_strict_int_range(value: Any, name: str, bound: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an int, got {value!r}")
    if not (-bound <= value <= bound):
        raise ValueError(f"{name}={value} outside [{-bound}, {bound}]")
    return value


@dataclass
class BattleLogConfig:
    """Configuration for battle-log transform sanitization."""

    sanitize_enabled: bool = False
    enabled_transforms: list[str] = field(default_factory=_default_battle_log_transforms)
    damage_factor: float = 1.5
    defense_hp_delta: int = 0
    defense_mp_delta: int = 0
    sanitize_max_timescale: float = 2.0

    def __post_init__(self) -> None:
        if not isinstance(self.sanitize_enabled, bool):
            raise ValueError(
                f"sanitize_enabled must be a bool, got {self.sanitize_enabled!r}"
            )

        if not isinstance(self.enabled_transforms, list):
            raise ValueError(
                f"enabled_transforms must be a list of transform names, got {type(self.enabled_transforms).__name__}"
            )
        for item in self.enabled_transforms:
            if not isinstance(item, str) or item not in TRANSFORM_REGISTRY:
                raise ValueError(
                    f"enabled_transforms contains unknown or invalid transform {item!r}"
                )
        self.enabled_transforms = list(self.enabled_transforms)

        self.damage_factor = _validate_finite_float(
            self.damage_factor,
            "damage_factor",
            min_value=DAMAGE_FACTOR_MIN,
            max_value=DAMAGE_FACTOR_MAX,
        )
        vcfg = ValidationConfig()
        _validate_strict_int_range(
            self.defense_hp_delta, "defense_hp_delta", vcfg.max_single_hit_damage
        )
        _validate_strict_int_range(
            self.defense_mp_delta, "defense_mp_delta", vcfg.max_mp_delta_per_round
        )
        self.sanitize_max_timescale = _validate_finite_float(
            self.sanitize_max_timescale, "sanitize_max_timescale", min_value=0.0
        )


def evaluate_battle_log_config_warnings(
    cfg: BattleLogConfig,
    vcfg: ValidationConfig | None = None,
) -> list[str]:
    """Return plain-language WARN messages for accepted but extreme BattleLogConfig values."""
    thresholds = ValidationConfig() if vcfg is None else vcfg
    warnings: list[str] = []

    if cfg.damage_factor < DAMAGE_FACTOR_WARN_LOW:
        warnings.append(
            f"damage_factor={cfg.damage_factor} is below recommended threshold "
            f"{DAMAGE_FACTOR_WARN_LOW} (hard range [{DAMAGE_FACTOR_MIN}, {DAMAGE_FACTOR_MAX}])"
        )
    elif cfg.damage_factor > DAMAGE_FACTOR_WARN_HIGH:
        warnings.append(
            f"damage_factor={cfg.damage_factor} is above recommended threshold "
            f"{DAMAGE_FACTOR_WARN_HIGH} (hard range [{DAMAGE_FACTOR_MIN}, {DAMAGE_FACTOR_MAX}])"
        )

    if abs(cfg.defense_hp_delta) > thresholds.warn_single_hit_damage:
        warnings.append(
            f"defense_hp_delta={cfg.defense_hp_delta} exceeds recommended |delta| <= "
            f"{thresholds.warn_single_hit_damage} (hard limit +/-{thresholds.max_single_hit_damage})"
        )

    if abs(cfg.defense_mp_delta) > thresholds.warn_mp_delta_per_round:
        warnings.append(
            f"defense_mp_delta={cfg.defense_mp_delta} exceeds recommended |delta| <= "
            f"{thresholds.warn_mp_delta_per_round} (hard limit +/-{thresholds.max_mp_delta_per_round})"
        )

    return warnings


@dataclass
class AppConfig:
    bridge: BridgeConfig = field(default_factory=BridgeConfig)
    enkephalin: EnkephalinConfig = field(default_factory=EnkephalinConfig)
    auto_claim: AutoClaimConfig = field(default_factory=AutoClaimConfig)
    daily: DailyRoutineConfig = field(default_factory=DailyRoutineConfig)
    mirror: MirrorConfig = field(default_factory=MirrorConfig)
    battle: BattleConfig = field(default_factory=BattleConfig)
    battle_runtime: BattleRuntimeConfig = field(default_factory=BattleRuntimeConfig)
    battle_log: BattleLogConfig = field(default_factory=BattleLogConfig)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_bool(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _safe_int(
    value: Any,
    default: int,
    *,
    min_value: int | None = None,
    max_value: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    if min_value is not None and value < min_value:
        value = min_value
    if max_value is not None and value > max_value:
        value = max_value
    return value


def _safe_float(
    value: Any,
    default: float,
    *,
    min_value: float | None = None,
    max_value: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    result = float(value)
    if not math.isfinite(result):
        return default
    if min_value is not None and result < min_value:
        result = min_value
    if max_value is not None and result > max_value:
        result = max_value
    return result


def _safe_enum(value: Any, valid: tuple[str, ...], default: str) -> str:
    return value if isinstance(value, str) and value in valid else default


def _safe_str(value: Any, default: str, *, allow_empty: bool = True) -> str:
    if not isinstance(value, str):
        return default
    if not allow_empty and not value.strip():
        return default
    return value


def _safe_str_list(value: Any, default: list[str]) -> list[str]:
    if not isinstance(value, list):
        return list(default)
    items = [item for item in value if isinstance(item, str) and item.strip()]
    return items if items else list(default)


def _safe_int_list(
    value: Any,
    *,
    min_value: int | None = None,
    max_value: int | None = None,
) -> list[int]:
    if not isinstance(value, list):
        return []
    result: list[int] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int):
            continue
        if min_value is not None and item < min_value:
            continue
        if max_value is not None and item > max_value:
            continue
        result.append(item)
    return result


def _sanitize_bridge(raw: dict[str, Any]) -> BridgeConfig:
    defaults = BridgeConfig()
    port_raw = raw.get("port", defaults.port)
    if isinstance(port_raw, bool) or not isinstance(port_raw, int) or not (1024 <= port_raw <= 65535):
        port = defaults.port
    else:
        port = port_raw
    return BridgeConfig(
        port=port,
        execution_mode=_safe_enum(raw.get("execution_mode"), VALID_EXECUTION_MODES, defaults.execution_mode),
        time_scale=_safe_float(raw.get("time_scale"), defaults.time_scale, min_value=1.0, max_value=10.0),
        dispatch_timeout_sec=_safe_float(
            raw.get("dispatch_timeout_sec"), defaults.dispatch_timeout_sec, min_value=0.5, max_value=30.0
        ),
        pause_hotkey=_safe_str(raw.get("pause_hotkey"), defaults.pause_hotkey, allow_empty=False),
        stop_hotkey=_safe_str(raw.get("stop_hotkey"), defaults.stop_hotkey, allow_empty=False),
        game_dir=_safe_str(raw.get("game_dir"), defaults.game_dir),
        loader_dir=_safe_str(raw.get("loader_dir"), defaults.loader_dir),
        delivery_mode=_safe_enum(raw.get("delivery_mode"), VALID_DELIVERY_MODES, defaults.delivery_mode),
        auto_attach=_safe_bool(raw.get("auto_attach"), defaults.auto_attach),
    )


def _sanitize_enkephalin(raw: dict[str, Any]) -> EnkephalinConfig:
    defaults = EnkephalinConfig()
    return EnkephalinConfig(
        convert_modules=_safe_bool(raw.get("convert_modules"), defaults.convert_modules),
        reserve_enkephalin=_safe_int(raw.get("reserve_enkephalin"), defaults.reserve_enkephalin, min_value=0),
        max_modules_per_run=_safe_int(raw.get("max_modules_per_run"), defaults.max_modules_per_run, min_value=0),
        lunacy_refill_limit=_safe_int(
            raw.get("lunacy_refill_limit"), defaults.lunacy_refill_limit, min_value=0, max_value=3
        ),
        allow_enkephalin_box=_safe_bool(raw.get("allow_enkephalin_box"), False),
        box_min_modules=_safe_int(raw.get("box_min_modules"), defaults.box_min_modules, min_value=0),
    )


def _sanitize_auto_claim(raw: dict[str, Any]) -> AutoClaimConfig:
    defaults = AutoClaimConfig()
    return AutoClaimConfig(
        bp_missions=_safe_bool(raw.get("bp_missions"), defaults.bp_missions),
        bp_rewards=_safe_bool(raw.get("bp_rewards"), defaults.bp_rewards),
        mail=_safe_bool(raw.get("mail"), defaults.mail),
        attendance=_safe_bool(raw.get("attendance"), defaults.attendance),
        md_achievements=_safe_bool(raw.get("md_achievements"), defaults.md_achievements),
    )


def _sanitize_daily(raw: dict[str, Any]) -> DailyRoutineConfig:
    defaults = DailyRoutineConfig()
    return DailyRoutineConfig(
        run_enkephalin=_safe_bool(raw.get("run_enkephalin"), defaults.run_enkephalin),
        run_luxcavation=_safe_bool(raw.get("run_luxcavation"), defaults.run_luxcavation),
        run_mirror=_safe_bool(raw.get("run_mirror"), defaults.run_mirror),
        run_auto_claim=_safe_bool(raw.get("run_auto_claim"), defaults.run_auto_claim),
    )


def _sanitize_shop(raw: dict[str, Any]) -> ShopStrategyConfig:
    defaults = ShopStrategyConfig()
    return ShopStrategyConfig(
        do_not_heal=_safe_bool(raw.get("do_not_heal"), defaults.do_not_heal),
        heal_hp_threshold=_safe_float(
            raw.get("heal_hp_threshold"), defaults.heal_hp_threshold, min_value=0.0, max_value=1.0
        ),
        do_not_buy=_safe_bool(raw.get("do_not_buy"), defaults.do_not_buy),
        cost_reserve=_safe_int(raw.get("cost_reserve"), defaults.cost_reserve, min_value=0),
        max_normal_refresh=_safe_int(raw.get("max_normal_refresh"), defaults.max_normal_refresh, min_value=0),
        max_keyword_refresh=_safe_int(raw.get("max_keyword_refresh"), defaults.max_keyword_refresh, min_value=0),
        do_not_enhance=_safe_bool(raw.get("do_not_enhance"), defaults.do_not_enhance),
        do_not_fuse=_safe_bool(raw.get("do_not_fuse"), defaults.do_not_fuse),
        fuse_mode=_safe_enum(raw.get("fuse_mode"), VALID_FUSE_MODES, defaults.fuse_mode),
        enable_fixed_recipes=_safe_bool(raw.get("enable_fixed_recipes"), defaults.enable_fixed_recipes),
        skill_replacement=_safe_bool(raw.get("skill_replacement"), defaults.skill_replacement),
        do_not_sell=_safe_bool(raw.get("do_not_sell"), defaults.do_not_sell),
    )


def _sanitize_team(raw: dict[str, Any], index: int) -> TeamProfile:
    defaults = TeamProfile()
    secondary = raw.get("secondary_archetype")
    if not isinstance(secondary, str) or (secondary != "" and secondary not in VALID_ARCHETYPES):
        secondary = defaults.secondary_archetype
    unique_sinners = list(
        dict.fromkeys(_safe_int_list(raw.get("sinner_order"), min_value=1, max_value=12))
    )
    return TeamProfile(
        formation_id=_safe_int(raw.get("formation_id"), index + 1, min_value=0),
        name=_safe_str(raw.get("name"), f"Team #{index + 1}", allow_empty=False),
        enabled=_safe_bool(raw.get("enabled"), defaults.enabled),
        primary_archetype=_safe_enum(raw.get("primary_archetype"), VALID_ARCHETYPES, defaults.primary_archetype),
        secondary_archetype=secondary,
        deploy_mode=_safe_enum(raw.get("deploy_mode"), VALID_DEPLOY_MODES, defaults.deploy_mode),
        deploy_count=_safe_int(raw.get("deploy_count"), defaults.deploy_count, min_value=1, max_value=12),
        sinner_order=unique_sinners,
        combat_auto_mode=_safe_enum(raw.get("combat_auto_mode"), VALID_COMBAT_AUTO_MODES, defaults.combat_auto_mode),
        round1_defense_for_solo=_safe_bool(raw.get("round1_defense_for_solo"), defaults.round1_defense_for_solo),
        re_formation_each_floor=_safe_bool(raw.get("re_formation_each_floor"), defaults.re_formation_each_floor),
    )


def _sanitize_battle(raw: dict[str, Any]) -> BattleConfig:
    defaults = BattleConfig()
    return BattleConfig(
        strategy=_safe_enum(raw.get("strategy"), VALID_BATTLE_STRATEGIES, defaults.strategy),
        combat_auto_mode=_safe_enum(raw.get("combat_auto_mode"), VALID_COMBAT_AUTO_MODES, defaults.combat_auto_mode),
        clash_guard=_safe_enum(raw.get("clash_guard"), VALID_CLASH_GUARDS, defaults.clash_guard),
        ego_policy=_safe_enum(raw.get("ego_policy"), VALID_EGO_POLICIES, defaults.ego_policy),
        round1_defense_for_solo=_safe_bool(raw.get("round1_defense_for_solo"), defaults.round1_defense_for_solo),
        handle_abnormality_events=_safe_bool(
            raw.get("handle_abnormality_events"), defaults.handle_abnormality_events
        ),
        avoid_white_gossypium=_safe_bool(raw.get("avoid_white_gossypium"), defaults.avoid_white_gossypium),
        auto_confirm_result=_safe_bool(raw.get("auto_confirm_result"), defaults.auto_confirm_result),
        watch_mode=_safe_enum(raw.get("watch_mode"), VALID_BATTLE_WATCH_MODES, defaults.watch_mode),
        apply_time_scale=_safe_bool(raw.get("apply_time_scale"), defaults.apply_time_scale),
    )


def _sanitize_battle_runtime(raw: dict[str, Any]) -> BattleRuntimeConfig:
    defaults = BattleRuntimeConfig()
    return BattleRuntimeConfig(
        battle_skip_enabled=_safe_bool(raw.get("battle_skip_enabled"), defaults.battle_skip_enabled),
        battle_skip_time_scale=_safe_float(
            raw.get("battle_skip_time_scale"), defaults.battle_skip_time_scale, min_value=1.0, max_value=2.0
        ),
        instant_kill_enabled=_safe_bool(raw.get("instant_kill_enabled"), defaults.instant_kill_enabled),
        instant_kill_enemies_only=_safe_bool(
            raw.get("instant_kill_enemies_only"), defaults.instant_kill_enemies_only
        ),
        instant_kill_respect_immortal=_safe_bool(
            raw.get("instant_kill_respect_immortal"), defaults.instant_kill_respect_immortal
        ),
        clash_dominance_enabled=_safe_bool(
            raw.get("clash_dominance_enabled"), defaults.clash_dominance_enabled
        ),
        clash_dominance_min_margin=_safe_int(
            raw.get("clash_dominance_min_margin"), defaults.clash_dominance_min_margin, min_value=1, max_value=20
        ),
        clash_dominance_max_power=_safe_int(
            raw.get("clash_dominance_max_power"), defaults.clash_dominance_max_power, min_value=1, max_value=99
        ),
    )


def _sanitize_encounter_weights(raw: Any, defaults: dict[str, float]) -> dict[str, float]:
    weights = dict(defaults)
    if not isinstance(raw, dict):
        return weights
    for key, val in raw.items():
        if not isinstance(key, str) or not key.strip():
            continue
        parsed = _safe_float(val, float("nan"))
        if math.isfinite(parsed):
            weights[key] = parsed
    return weights


def _sanitize_mirror(raw: dict[str, Any]) -> MirrorConfig:
    defaults = MirrorConfig()
    raw_teams = raw.get("teams")
    teams: list[TeamProfile] = []
    if isinstance(raw_teams, list):
        for idx, item in enumerate(raw_teams):
            if isinstance(item, dict):
                teams.append(_sanitize_team(item, idx))
    if not teams:
        teams = [TeamProfile()]

    start_buff_raw = raw.get("start_buff_priority")
    start_buff_priority = (
        [item for item in start_buff_raw if isinstance(item, str) and item.strip()]
        if isinstance(start_buff_raw, list)
        else list(defaults.start_buff_priority)
    )

    return MirrorConfig(
        difficulty=_safe_enum(raw.get("difficulty"), VALID_DIFFICULTIES, defaults.difficulty),
        run_count=_safe_int(raw.get("run_count"), defaults.run_count, min_value=1),
        infinite_runs=_safe_bool(raw.get("infinite_runs"), defaults.infinite_runs),
        weekly_bonus_mode=_safe_enum(raw.get("weekly_bonus_mode"), VALID_WEEKLY_BONUS_MODES, defaults.weekly_bonus_mode),
        floor_3_exit=_safe_bool(raw.get("floor_3_exit"), defaults.floor_3_exit),
        save_without_claiming=_safe_bool(raw.get("save_without_claiming"), defaults.save_without_claiming),
        claim_rewards_after_run=_safe_bool(raw.get("claim_rewards_after_run"), defaults.claim_rewards_after_run),
        auto_claim_achievements=_safe_bool(raw.get("auto_claim_achievements"), defaults.auto_claim_achievements),
        combat_auto_mode=_safe_enum(raw.get("combat_auto_mode"), VALID_COMBAT_AUTO_MODES, defaults.combat_auto_mode),
        clash_guard=_safe_enum(raw.get("clash_guard"), VALID_CLASH_GUARDS, defaults.clash_guard),
        ego_policy=_safe_enum(raw.get("ego_policy"), VALID_EGO_POLICIES, defaults.ego_policy),
        avoid_white_gossypium=_safe_bool(raw.get("avoid_white_gossypium"), defaults.avoid_white_gossypium),
        use_shared_battle_config=_safe_bool(
            raw.get("use_shared_battle_config"), defaults.use_shared_battle_config
        ),
        use_starlight_buffs=_safe_bool(raw.get("use_starlight_buffs"), defaults.use_starlight_buffs),
        start_buff_priority=start_buff_priority,
        observe_gift_ids=_safe_int_list(raw.get("observe_gift_ids"), min_value=1),
        theme_preferred_threshold=_safe_float(
            raw.get("theme_preferred_threshold"), defaults.theme_preferred_threshold
        ),
        floor5_event_pack_mode=_safe_enum(
            raw.get("floor5_event_pack_mode"), VALID_FLOOR5_EVENT_MODES, defaults.floor5_event_pack_mode
        ),
        encounter_weights=_sanitize_encounter_weights(raw.get("encounter_weights"), defaults.encounter_weights),
        reward_card_priority=_safe_str_list(raw.get("reward_card_priority"), defaults.reward_card_priority),
        teams=teams,
        shop=_sanitize_shop(_as_dict(raw.get("shop"))),
    )


_BATTLE_LOG_KEYS = (
    "sanitize_enabled",
    "enabled_transforms",
    "damage_factor",
    "defense_hp_delta",
    "defense_mp_delta",
    "sanitize_max_timescale",
)


def _parse_battle_log(raw: Any) -> BattleLogConfig:
    if raw is None or not isinstance(raw, dict):
        return BattleLogConfig()
    kwargs = {key: raw[key] for key in _BATTLE_LOG_KEYS if key in raw}
    return BattleLogConfig(**kwargs)


def load_config(path: Path) -> AppConfig:
    """Load config from YAML, returning a strictly sanitized AppConfig."""
    target = Path(path)
    if not target.is_file():
        return AppConfig()
    try:
        loaded = yaml.safe_load(target.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return AppConfig()
    data = _as_dict(loaded)
    if not data:
        return AppConfig()
    return AppConfig(
        bridge=_sanitize_bridge(_as_dict(data.get("bridge"))),
        enkephalin=_sanitize_enkephalin(_as_dict(data.get("enkephalin"))),
        auto_claim=_sanitize_auto_claim(_as_dict(data.get("auto_claim"))),
        daily=_sanitize_daily(_as_dict(data.get("daily"))),
        mirror=_sanitize_mirror(_as_dict(data.get("mirror"))),
        battle=_sanitize_battle(_as_dict(data.get("battle"))),
        battle_runtime=_sanitize_battle_runtime(_as_dict(data.get("battle_runtime"))),
        battle_log=_parse_battle_log(data.get("battle_log")),
    )


def save_config(cfg: AppConfig, path: Path) -> None:
    """Persist an AppConfig instance to YAML safely."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = asdict(cfg)
    target.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
