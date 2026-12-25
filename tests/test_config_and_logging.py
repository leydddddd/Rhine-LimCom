from pathlib import Path
import yaml

from limbud_assist import __version__
from limbud_assist.config import AppConfig, TeamProfile, load_config, save_config
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.paths import (
    default_cache_dir,
    default_config_path,
    default_data_dir,
    default_localize_en_dir,
    default_log_dir,
    repo_root,
)


def test_default_config_enforces_lunacy_and_floor_safety() -> None:
    assert __version__ == "0.1.0"
    cfg = AppConfig()
    assert cfg.bridge.execution_mode == "direct_bridge"
    assert cfg.bridge.port == 8767
    assert cfg.bridge.loader_dir == ""
    assert cfg.bridge.delivery_mode == "manual_map"
    assert cfg.bridge.auto_attach is True
    assert cfg.enkephalin.lunacy_refill_limit == 0
    assert cfg.enkephalin.allow_enkephalin_box is False
    assert cfg.mirror.floor_3_exit is False
    assert cfg.mirror.clash_guard == "off"
    assert cfg.mirror.ego_policy == "off"
    assert cfg.mirror.avoid_white_gossypium is True
    assert cfg.mirror.shop.fuse_mode == "system_only"
    assert len(cfg.mirror.teams) == 1
    assert isinstance(cfg.mirror.teams[0], TeamProfile)


def test_load_config_sanitizes_corrupt_and_unsafe_values(tmp_path: Path) -> None:
    p = tmp_path / "config.yaml"
    p.write_text(
        yaml.safe_dump(
            {
                "bridge": {
                    "execution_mode": "ocr_hack",
                    "time_scale": 99.0,
                    "port": 12,
                    "loader_dir": 123,
                    "delivery_mode": "dll_hijack",
                    "auto_attach": "yes",
                },
                "enkephalin": {
                    "lunacy_refill_limit": 99,
                    "reserve_enkephalin": -50,
                    "allow_enkephalin_box": "invalid",
                    "max_modules_per_run": -3,
                    "box_min_modules": -1,
                },
                "mirror": {
                    "clash_guard": "ego_cheat",
                    "ego_policy": "overclock_yolo",
                    "difficulty": "nightmare",
                    "weekly_bonus_mode": "always",
                    "floor5_event_pack_mode": "yolo",
                    "run_count": -2,
                    "teams": [],
                    "shop": {
                        "fuse_mode": "explode",
                        "heal_hp_threshold": 1.8,
                        "cost_reserve": -10,
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(p)
    assert cfg.bridge.execution_mode == "direct_bridge"
    assert cfg.bridge.time_scale == 10.0
    assert cfg.bridge.port == 8767
    assert cfg.bridge.loader_dir == ""
    assert cfg.bridge.delivery_mode == "manual_map"
    assert cfg.bridge.auto_attach is True
    assert cfg.enkephalin.lunacy_refill_limit == 3
    assert cfg.enkephalin.reserve_enkephalin == 0
    assert cfg.enkephalin.allow_enkephalin_box is False
    assert cfg.enkephalin.max_modules_per_run == 0
    assert cfg.enkephalin.box_min_modules == 0
    assert cfg.mirror.clash_guard == "off"
    assert cfg.mirror.ego_policy == "off"
    assert cfg.mirror.difficulty == "normal"
    assert cfg.mirror.weekly_bonus_mode == "auto"
    assert cfg.mirror.floor5_event_pack_mode == "neutral"
    assert cfg.mirror.run_count == 1
    assert len(cfg.mirror.teams) == 1
    assert cfg.mirror.shop.fuse_mode == "system_only"
    assert cfg.mirror.shop.heal_hp_threshold == 1.0
    assert cfg.mirror.shop.cost_reserve == 0

    # Invalid YAML syntax, empty YAML, and missing file must all return safe defaults
    bad = tmp_path / "bad.yaml"
    bad.write_text(":::\n  - [unclosed", encoding="utf-8")
    assert load_config(bad) == AppConfig()

    empty = tmp_path / "empty.yaml"
    empty.write_text("", encoding="utf-8")
    assert load_config(empty) == AppConfig()

    assert load_config(tmp_path / "missing.yaml") == AppConfig()

    # Non-finite floats, bool-as-int, and lower-bound clamps
    edge = tmp_path / "edge.yaml"
    edge.write_text(
        "bridge:\n  time_scale: .nan\n  port: true\nenkephalin:\n  lunacy_refill_limit: -5\n  allow_enkephalin_box: 1\n",
        encoding="utf-8",
    )
    edge_cfg = load_config(edge)
    assert edge_cfg.bridge.time_scale == 2.0
    assert edge_cfg.bridge.port == 8767
    assert edge_cfg.enkephalin.lunacy_refill_limit == 0
    assert edge_cfg.enkephalin.allow_enkephalin_box is False

    # Bundled config.yaml matches default AppConfig
    assert load_config(default_config_path()) == AppConfig()


def test_save_and_reload_roundtrip_and_logger_source_tags(tmp_path: Path) -> None:
    cfg = AppConfig()
    cfg.bridge.loader_dir = "C:/RhinesseLoader"
    cfg.bridge.delivery_mode = "standard"
    cfg.bridge.auto_attach = False
    cfg.mirror.run_count = 3
    cfg.mirror.difficulty = "hard"
    cfg.mirror.ego_policy = "both"
    cfg.mirror.teams[0].primary_archetype = "Bleed"
    cfg.mirror.teams[0].sinner_order = [1, 2, 3, 4, 5, 6]
    p = tmp_path / "config.yaml"
    save_config(cfg, p)
    reloaded = load_config(p)
    assert reloaded.bridge.loader_dir == "C:/RhinesseLoader"
    assert reloaded.bridge.delivery_mode == "standard"
    assert reloaded.bridge.auto_attach is False
    assert reloaded.mirror.run_count == 3
    assert reloaded.mirror.difficulty == "hard"
    assert reloaded.mirror.ego_policy == "both"
    assert reloaded.mirror.teams[0].primary_archetype == "Bleed"
    assert reloaded.mirror.teams[0].sinner_order == [1, 2, 3, 4, 5, 6]

    captured: list[str] = []
    log_dir = tmp_path / "logs"
    logger = AssistLogger(log_dir=log_dir, on_line=captured.append)
    logger.info("MD", "Entered Floor 1")
    logger.warning("Shop", "Low cost reserve")
    logger.error("Bridge", "Connection timeout")

    assert any("[MD]" in line and "Entered Floor 1" in line for line in captured)
    assert any("[Shop]" in line and "Low cost reserve" in line for line in captured)
    assert any("[Bridge]" in line and "Connection timeout" in line for line in captured)

    status_log = log_dir / "status.log"
    assert status_log.is_file()
    contents = status_log.read_text(encoding="utf-8")
    assert "[MD] Entered Floor 1" in contents
    assert "Low cost reserve" in contents
    assert "Connection timeout" in contents


def test_paths_resolution(tmp_path: Path) -> None:
    root = repo_root()
    assert (root / "pyproject.toml").is_file()
    assert default_config_path() == root / "config.yaml"
    assert default_cache_dir() == root / "cache"
    assert default_log_dir() == root / "logs"
    assert default_data_dir() == root / "data"

    fake_game = tmp_path / "Limbus Company"
    assert default_localize_en_dir(fake_game) is None
    en_dir = fake_game / "LimbusCompany_Data" / "Assets" / "Resources_moved" / "Localize" / "en"
    en_dir.mkdir(parents=True)
    assert default_localize_en_dir(fake_game) == en_dir


def test_battle_config_runtime_and_team_deploy_sanitization_roundtrip(tmp_path: Path) -> None:
    defaults = AppConfig()
    assert defaults.battle.strategy == "smart"
    assert defaults.battle.watch_mode == "continuous"
    assert defaults.battle.apply_time_scale is True
    assert defaults.battle_runtime.battle_skip_enabled is False
    assert defaults.battle_runtime.battle_skip_time_scale == 1.5
    assert defaults.battle_runtime.instant_kill_enabled is False
    assert defaults.battle_runtime.instant_kill_enemies_only is True
    assert defaults.battle_runtime.instant_kill_respect_immortal is True
    assert defaults.battle_runtime.clash_dominance_enabled is False
    assert defaults.battle_runtime.clash_dominance_min_margin == 3
    assert defaults.battle_runtime.clash_dominance_max_power == 99
    assert defaults.mirror.use_shared_battle_config is False
    assert defaults.mirror.teams[0].deploy_mode == "auto"

    corrupt_path = tmp_path / "corrupt_battle.yaml"
    corrupt_path.write_text(
        yaml.safe_dump(
            {
                "battle": {
                    "strategy": "invalid",
                    "combat_auto_mode": "yolo",
                    "clash_guard": "bad",
                    "ego_policy": "bad",
                    "watch_mode": "forever",
                    "round1_defense_for_solo": "yes",
                },
                "battle_runtime": {
                    "battle_skip_enabled": "yes",
                    "battle_skip_time_scale": 9.0,
                    "clash_dominance_min_margin": 999,
                    "clash_dominance_max_power": 5000,
                },
                "mirror": {
                    "use_shared_battle_config": "nope",
                    "teams": [
                        {
                            "deploy_mode": "random",
                            "sinner_order": [3, 1, 3, 0, 15, True, 2],
                            "re_formation_each_floor": True,
                            "secondary_archetype": "Poise",
                        }
                    ],
                },
            }
        ),
        encoding="utf-8",
    )
    loaded = load_config(corrupt_path)
    assert loaded.battle.strategy == "smart"
    assert loaded.battle.combat_auto_mode == "win_rate"
    assert loaded.battle.clash_guard == "off"
    assert loaded.battle.ego_policy == "off"
    assert loaded.battle.watch_mode == "continuous"
    assert loaded.battle.round1_defense_for_solo is False
    assert loaded.battle_runtime.battle_skip_enabled is False
    assert loaded.battle_runtime.battle_skip_time_scale == 2.0
    assert loaded.battle_runtime.clash_dominance_min_margin == 20
    assert loaded.battle_runtime.clash_dominance_max_power == 99
    assert loaded.mirror.use_shared_battle_config is False
    assert loaded.mirror.teams[0].deploy_mode == "auto"
    assert loaded.mirror.teams[0].sinner_order == [3, 1, 2]
    assert loaded.mirror.teams[0].re_formation_each_floor is True
    assert loaded.mirror.teams[0].secondary_archetype == "Poise"

    # Roundtrip save & load
    loaded.battle.strategy = "static"
    loaded.battle.watch_mode = "single"
    loaded.battle.auto_confirm_result = False
    loaded.battle_runtime.battle_skip_enabled = True
    loaded.battle_runtime.battle_skip_time_scale = 1.75
    loaded.battle_runtime.instant_kill_enabled = True
    loaded.battle_runtime.clash_dominance_enabled = True
    loaded.battle_runtime.clash_dominance_min_margin = 5
    loaded.battle_runtime.clash_dominance_max_power = 50
    loaded.mirror.use_shared_battle_config = True
    loaded.mirror.teams[0].deploy_mode = "fixed"

    rt_path = tmp_path / "roundtrip.yaml"
    save_config(loaded, rt_path)
    reloaded = load_config(rt_path)
    assert reloaded == loaded
