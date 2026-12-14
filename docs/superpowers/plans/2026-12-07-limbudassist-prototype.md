# LimbudAssist Prototype v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and push **LimbudAssist Prototype v1** (`https://github.com/leydddddd/LimbudAssist.git`): a Direct Bridge–first Windows desktop assistant for *Limbus Company* with a Yellow/Red/Black PySide6 UI (ported from `MuvLuvAssist`), live `LimbudBridge` BepInEx 6 IL2CPP plugin, MasterDB/Localization cache, `Main` tab automation (`Enkephalin Exchange`, `Daily Routine`, `Auto Claim Reward`), deep DAG-aware `Mirror Dungeon` automation (Floors 3/5, Team Selection & Rotation, Theme Packs, Events, Shop/Fixed-Recipe Fusion, Achievement Claims), `Settings` tab, and 4 wired `Coming Soon` tabs (`Luxcavation`, `Refraction Railway`, `Reflectorial`, `Schemacraft`).

**Architecture:** A single BepInEx 6 IL2CPP loopback HTTP plugin (`bridge_plugin/LimbudBridge`, port `8767`) extends `plugin/LimbusTimeProbe` to expose read-only live state (`/health`, `/account`, `/roster`, `/static/mirror`, `/ui`, `/mirror/state`, `/battle/state`) and background-safe uGUI/`UIButton` dispatch (`/speed`, `/ui/click`, `/ui/click_button`, `/battle/auto`, `/battle/action`). A modular Python 3.14 package (`src/limbud_assist/`) pairs a cached MasterDB + `Localize/en` loader with deterministic Mirror Dungeon DAG pathfinding, recipe-aware shop/fusion planning, Main-tab runners, and a modular 7-tab PySide6 *Crisp Tactical Glass* UI.

**Tech Stack:** Python `3.14+`, `PySide6 6.12+`, `PyYAML`, `requests`, `pytest` (`-W error`), `.NET 6.0` (built with installed .NET SDK against `BepInEx/interop` DLLs), Git.

**Spec:** [2026-12-07-limbudassist-design.md](../specs/2026-12-07-limbudassist-design.md)

## Global Constraints

- **Platform & Runtime:** Windows 10/11 x64, Python `>=3.14`, PySide6, `pytest -W error`, `.NET 6.0` target for `LimbudBridge.dll`.
- **Target Repo & Git Hygiene:** Push cleanly to `https://github.com/leydddddd/LimbudAssist.git` (`main`). Local RE dumps (`actk_boundary_map.md`, `timemanager_and_boot_map.md`, `six_degrees_*.json`), `plugin/LimbusTimeProbe/`, `cache/`, `logs/`, `bridge_plugin/bin/`, and `bridge_plugin/obj/` MUST be `.gitignore`d and never staged or committed.
- **ACTk & Packet Integrity:** Never mutate `CodeStage.AntiCheat.ObscuredTypes` gameplay fields, never forge `Server.ReqPacket_*` payloads, and never tamper with OS/wall clocks. All actions flow through uGUI/`UIButton` or `NewOperationAutoSelectManager` / `TimeManager`.
- **Lunacy Safety:** All paid actions (`lunacy_refill_limit`, `allow_enkephalin_box`, `btn_purchaseLevel`) MUST default to disabled (`0` / `False`) and never execute unless explicitly enabled and within cap (`0..3` for Lunacy refills). Never click `btn_purchaseLevel`.
- **v1 Scope Boundaries:** Mirror Dungeon caps at Floors `3` / `5` (always decline Infinity/Extreme prompts); Clash Safety Guard supports `off`, `pause_on_fatal`, and `defend_hopeless` (base Defense toggle only); Execution Modes are `direct_bridge` (default) and read-only `dry_run` (zero Win32 OCR/SendInput stack).
- **UI Palette:** Yellow (`#F2B705`), Red (`#C81D25`), and Black (`#0E0E11`) *Crisp Tactical Glass* adapted from `MuvLuvAssist`'s `ui/` architecture.
- **Reference Hygiene:** Learn domain concepts from `AALC` without copying any code or proprietary assets.

## Review Focus

1. **Unknown / newly patched Theme Pack, EGO Gift, or Choice Event ID** absent from `cache/masterdb_snapshot.json` or YAML overrides → must fall back cleanly to neutral default weight / safe Sin-check option without raising `KeyError` or stalling (pinned in Tasks 3 & 4).
2. **Bridge offline, HTTP timeout, or ACTk `SpeedHackDetector` tripped (`isCheatDetected == true`)** → client and runners must abort/pause safely, attempt `set_speed(1.0)`, and emit a clear `[Bridge]` error log rather than crashing or blind-clicking (pinned in Tasks 2 & 5).
3. **Mid-run resumed Mirror Dungeon already on Floor 6+ or hitting `SelectConstraint` / `AskEnterInfinityMirrorFloor`** → runner must auto-decline Infinity/Extreme prompts and handle `SelectConstraint` / `RemoveEventBuff` defensively without looping forever (pinned in Tasks 4 & 5).
4. **Partial/corrupt `config.yaml` or out-of-range Lunacy/floor values** (e.g., `lunacy_refill_limit: 99`, negative reserve, invalid execution mode) → `load_config` must clamp/sanitize to safe defaults and never silently enable paid actions (pinned in Tasks 1 & 5).
5. **Conflicting `LimbusTimeProbe.dll` present in `BepInEx/plugins/` during `LimbudBridge.dll` install** → installer must disable/move aside the conflicting `LimbusTimeProbe` plugin so port `8767` does not collide (pinned in Task 2).

---

## File Structure Map

```text
LimbudAssist/                           # Git repo root -> origin https://github.com/leydddddd/LimbudAssist.git
├── .gitignore                          # Excludes local RE docs, six_degrees_*.json, plugin/, cache/, logs/, bin/obj
├── pyproject.toml                      # Package metadata, scripts (limbud-assist, limbud-assist-ui), pytest config
├── README.md                           # Project overview, Yellow/Red/Black UI & Direct Bridge quickstart
├── config.yaml                         # Default safe user config (Lunacy refills=0, Direct Bridge, Floors 3/5)
├── data/
│   ├── md_theme_weights.yaml           # Default Normal/Hard theme pack ID & keyword weight overrides
│   └── md_events.yaml                  # Starter Mirror Dungeon choice-event decision rules + blacklist IDs
├── bridge_plugin/
│   ├── LimbudBridge.csproj             # net6.0 BepInEx 6 IL2CPP plugin referencing Limbus Company interop DLLs
│   ├── Plugin.cs                       # BepInPlugin entry, Application.runInBackground=true, config & lifecycle
│   ├── MainThreadDispatcher.cs         # Unity main-thread work queue (ported from LimbusTimeProbe)
│   ├── SpeedController.cs              # Safe TimeManager._timeCoefficient controller (ported from LimbusTimeProbe)
│   ├── UnityLookup.cs                  # Safe IL2CPP Unity object lookup helpers
│   ├── BridgeDtos.cs                   # JSON response/request records for all 11 HTTP endpoints
│   ├── AccountService.cs               # GET /account & GET /roster from UserDataManager + StaminaManager
│   ├── StaticDataService.cs            # GET /static/mirror from StaticDataManager.Instance
│   ├── MirrorService.cs                # GET /mirror/state from UserMirrorDungeonSaveData + MD managers
│   ├── BattleService.cs                # GET /battle/state, POST /battle/auto, POST /battle/action (base defense)
│   ├── UiDispatchService.cs            # GET /ui, POST /ui/click, POST /ui/click_button (EventSystem + UIButton)
│   └── LocalHttpServer.cs              # 127.0.0.1:8767 HttpListener routing all 11 endpoints
├── src/limbud_assist/
│   ├── __init__.py                     # __version__ = "0.1.0"
│   ├── paths.py                        # Repo/config/cache/log/game-dir path resolution
│   ├── config.py                       # Dataclasses + strict safe sanitization + YAML load/save
│   ├── logging_setup.py                # Source-tagged logger ([Bridge]/[Main]/[MD]/[Shop]/[Event]/[Combat])
│   ├── cli.py                          # CLI entrypoint (limbud-assist --health / --sync-masterdb / --dry-run)
│   ├── bridge/
│   │   ├── __init__.py
│   │   ├── client.py                   # DirectBridgeClient + DryRunBridgeClient + ACTk safety check
│   │   └── installer.py                # Steam game dir detection, BepInEx 6 check/bootstrap, LimbudBridge.dll install
│   ├── masterdb/
│   │   ├── __init__.py
│   │   └── loader.py                   # Joins cache/masterdb_snapshot.json + Localize/en + YAML overrides + recipe graph
│   ├── mirror/
│   │   ├── __init__.py
│   │   ├── pathfinder.py               # Backward-DP DAG floor path solver across 16 ENCOUNTER types
│   │   ├── policies.py                 # Theme pack, reward card, EGO gift, Mounting Trial, event, start-buff scorers
│   │   ├── shop.py                     # Shop planner: Heal -> Buy -> Refresh -> Enhance -> Recipe/Rolling Fuse -> Skill -> Sell
│   │   ├── achievements.py             # MirrorDungeonAchievementUIPopup claimer (forbids btn_purchaseLevel)
│   │   └── runner.py                   # MirrorDungeonRunner FSM (all 14 process types, Floors 3/5 cap, Clash Guard)
│   ├── main_tasks/
│   │   ├── __init__.py
│   │   ├── enkephalin.py               # Enkephalin -> Module conversion + strictly capped Lunacy/Box guards
│   │   ├── claims.py                   # Red-dot gated BP Missions, BP Rewards/EX, Mail, Attendance, MD Achievements
│   │   └── daily.py                    # DailyRoutineRunner sequencer (1. Enkephalin -> 2. Lux [skip] -> 3. MD -> 4. Claim)
│   └── ui/
│       ├── __init__.py
│       ├── theme.py                    # Yellow/Red/Black Crisp Tactical Glass QSS + make_section_card / helpers
│       ├── widgets.py                  # DraggableHeaderBar, PriorityListEditor, NoWheelComboBox, SubTabBar
│       ├── pages_main.py               # Tab 1 [Main]: Daily Routine, Enkephalin Exchange, Auto Claim Reward
│       ├── pages_mirror.py             # Tab 2 [Mirror Dungeon]: Run & Path, Teams, Theme/Start/Shop, Achievements
│       ├── pages_settings.py           # Tab 7 [Settings] + Coming Soon page builder (Tabs 3-6)
│       ├── app.py                      # MainWindow (7 tabs, live status, LogPanel, Worker QThread) + main()
│       ├── check.svg                   # Dark checkmark (#0B0B0D) on gold indicator
│       ├── chevron_down.svg            # Gold chevron (#F2B705)
│       └── chevron_up.svg              # Gold chevron (#F2B705)
└── tests/
    ├── test_config_and_logging.py
    ├── test_bridge_client.py
    ├── test_bridge_installer.py
    ├── test_masterdb.py
    ├── test_mirror_pathfinder.py
    ├── test_mirror_policies.py
    ├── test_mirror_shop.py
    ├── test_main_tasks.py
    ├── test_mirror_runner.py
    └── test_ui.py
```

---

### Task 1: Project Scaffolding, Config Schema, Paths & Logging

**Files:**
- Create: `.gitignore`, `pyproject.toml`, `README.md`, `config.yaml`
- Create: `src/limbud_assist/__init__.py`, `src/limbud_assist/paths.py`, `src/limbud_assist/config.py`, `src/limbud_assist/logging_setup.py`
- Test: `tests/test_config_and_logging.py`

**Interfaces:**
- Produces:
  - `limbud_assist.__version__: str` (`"0.1.0"`)
  - `limbud_assist.paths`: `repo_root() -> Path`, `default_config_path() -> Path`, `default_cache_dir() -> Path`, `default_log_dir() -> Path`, `default_data_dir() -> Path`, `default_localize_en_dir(game_dir: Path | None = None) -> Path | None`
  - `limbud_assist.config`: `AppConfig`, `BridgeConfig`, `EnkephalinConfig`, `AutoClaimConfig`, `DailyRoutineConfig`, `ShopStrategyConfig`, `TeamProfile`, `MirrorConfig`, `VALID_EXECUTION_MODES = ("direct_bridge", "dry_run")`, `VALID_CLASH_GUARDS = ("off", "pause_on_fatal", "defend_hopeless")`, `VALID_FUSE_MODES = ("system_only", "aggressive", "off")`, `VALID_ARCHETYPES`, `load_config(path: Path) -> AppConfig`, `save_config(cfg: AppConfig, path: Path) -> None`
  - `limbud_assist.logging_setup`: `AssistLogger(log_dir: Path | None = None, on_line: Callable[[str], None] | None = None)` with `.info(source: str, msg: str)`, `.warning(source: str, msg: str)`, `.error(source: str, msg: str)`

- [ ] **Step 1: Initialize Git repo, `.gitignore`, and `pyproject.toml`**

Initialize git in the repo root (`git init -b main`, `git remote add origin https://github.com/leydddddd/LimbudAssist.git`).
Create `.gitignore` excluding `__pycache__/`, `*.py[cod]`, `.pytest_cache/`, `logs/`, `cache/`, `*.log`, `*.egg-info/`, `build/`, `dist/`, `.superpowers/`, `.worktrees/`, `actk_boundary_map.md`, `timemanager_and_boot_map.md`, `six_degrees_*.json`, `plugin/`, `bridge_plugin/bin/`, `bridge_plugin/obj/`.
Create `pyproject.toml` with `name = "limbud-assist"`, `version = "0.1.0"`, `requires-python = ">=3.14"`, dependencies (`PyYAML`, `PySide6`, `requests`, `pytest`), scripts (`limbud-assist = "limbud_assist.cli:main"`, `limbud-assist-ui = "limbud_assist.ui.app:main"`), `package-data` for `*.svg`, and `pytest` `pythonpath = ["src"]`.

- [ ] **Step 2: Write the failing test in `tests/test_config_and_logging.py`**

```python
from pathlib import Path
import yaml
from limbud_assist.config import AppConfig, load_config, save_config
from limbud_assist.logging_setup import AssistLogger

def test_default_config_enforces_lunacy_and_floor_safety():
    cfg = AppConfig()
    assert cfg.bridge.execution_mode == "direct_bridge"
    assert cfg.bridge.port == 8767
    assert cfg.enkephalin.lunacy_refill_limit == 0
    assert cfg.enkephalin.allow_enkephalin_box is False
    assert cfg.mirror.floor_3_exit is False
    assert cfg.mirror.clash_guard == "off"
    assert cfg.mirror.avoid_white_gossypium is True

def test_load_config_sanitizes_corrupt_and_unsafe_values(tmp_path: Path):
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump({
        "bridge": {"execution_mode": "ocr_hack", "time_scale": 99.0, "port": 12},
        "enkephalin": {"lunacy_refill_limit": 99, "reserve_enkephalin": -50, "allow_enkephalin_box": "invalid"},
        "mirror": {"clash_guard": "ego_cheat", "shop": {"fuse_mode": "explode"}},
    }), encoding="utf-8")
    cfg = load_config(p)
    assert cfg.bridge.execution_mode == "direct_bridge"
    assert cfg.bridge.time_scale == 10.0
    assert cfg.bridge.port == 8767
    assert cfg.enkephalin.lunacy_refill_limit == 3
    assert cfg.enkephalin.reserve_enkephalin == 0
    assert cfg.enkephalin.allow_enkephalin_box is False
    assert cfg.mirror.clash_guard == "off"
    assert cfg.mirror.shop.fuse_mode == "system_only"

def test_save_and_reload_roundtrip_and_logger_source_tags(tmp_path: Path):
    cfg = AppConfig()
    cfg.mirror.run_count = 3
    cfg.mirror.difficulty = "hard"
    p = tmp_path / "config.yaml"
    save_config(cfg, p)
    reloaded = load_config(p)
    assert reloaded.mirror.run_count == 3
    assert reloaded.mirror.difficulty == "hard"
    captured: list[str] = []
    logger = AssistLogger(log_dir=tmp_path / "logs", on_line=captured.append)
    logger.info("MD", "Entered Floor 1")
    assert any("[MD]" in line and "Entered Floor 1" in line for line in captured)
```

- [ ] **Step 3: Run test to verify it fails**

Run: `pytest tests/test_config_and_logging.py -v -W error`
Expected: FAIL (`ModuleNotFoundError: No module named 'limbud_assist'`)

- [ ] **Step 4: Implement `paths.py`, `config.py`, `logging_setup.py`, `__init__.py`, `config.yaml`, `README.md`**

Implement `AppConfig` and nested dataclasses in `src/limbud_assist/config.py` with strict sanitization:
- `BridgeConfig(port=8767, execution_mode="direct_bridge", time_scale=2.0, dispatch_timeout_sec=3.0, pause_hotkey="F8", stop_hotkey="F9", game_dir="")` — clamp `time_scale` to `[1.0, 10.0]`, invalid `port` outside `[1024, 65535]` resets to `8767`, invalid `execution_mode` resets to `"direct_bridge"`.
- `EnkephalinConfig(convert_modules=True, reserve_enkephalin=0, max_modules_per_run=0, lunacy_refill_limit=0, allow_enkephalin_box=False, box_min_modules=0)` — clamp `lunacy_refill_limit` to `[0, 3]`, non-bool `allow_enkephalin_box` coerces safely to `False`, negative ints clamp to `0`.
- `AutoClaimConfig(bp_missions=True, bp_rewards=True, mail=True, attendance=True, md_achievements=True)`.
- `DailyRoutineConfig(run_enkephalin=True, run_luxcavation=False, run_mirror=True, run_auto_claim=True)`.
- `ShopStrategyConfig(do_not_heal=False, heal_hp_threshold=0.55, do_not_buy=False, cost_reserve=100, max_normal_refresh=1, max_keyword_refresh=1, do_not_enhance=False, do_not_fuse=False, fuse_mode="system_only", enable_fixed_recipes=True, skill_replacement=True, do_not_sell=True)`.
- `TeamProfile(formation_id=1, name="Team #1", enabled=True, primary_archetype="Burn", secondary_archetype="", deploy_count=6, sinner_order=[], combat_auto_mode="win_rate", round1_defense_for_solo=False, re_formation_each_floor=False)`.
- `MirrorConfig(difficulty="normal", run_count=1, infinite_runs=False, weekly_bonus_mode="auto", floor_3_exit=False, save_without_claiming=False, claim_rewards_after_run=True, auto_claim_achievements=True, combat_auto_mode="win_rate", clash_guard="off", avoid_white_gossypium=True, use_starlight_buffs=True, start_buff_priority=[...], observe_gift_ids=[], theme_preferred_threshold=0, floor5_event_pack_mode="neutral", encounter_weights={...}, reward_card_priority=[...], teams=[TeamProfile()], shop=ShopStrategyConfig())`.
Implement `AssistLogger` in `src/limbud_assist/logging_setup.py` writing timestamped `[SOURCE]` lines to `status.log` and invoking `on_line`. Write default `config.yaml` and concise `README.md`.

- [ ] **Step 5: Run tests and commit**

Run: `pytest tests/test_config_and_logging.py -v -W error`
Expected: PASS (3 passed). Verify `git status` shows ZERO ignored RE files (`actk_boundary_map.md`, `six_degrees_*.json`, `plugin/`).

```powershell
git add .gitignore pyproject.toml README.md config.yaml src/limbud_assist tests/test_config_and_logging.py
git commit -m "feat: scaffold LimbudAssist package, safe config schema, and logger"
```

---

### Task 2: Direct Bridge HTTP Client, Dry-Run Wrapper & One-Click Bridge Installer

**Files:**
- Create: `src/limbud_assist/bridge/__init__.py`, `src/limbud_assist/bridge/client.py`, `src/limbud_assist/bridge/installer.py`
- Test: `tests/test_bridge_client.py`, `tests/test_bridge_installer.py`

**Interfaces:**
- Consumes: `AssistLogger` (`limbud_assist.logging_setup`)
- Produces:
  - `BridgeError(RuntimeError)`, `SpeedHackTrippedError(BridgeError)`
  - `DirectBridgeClient(base_url: str = "http://127.0.0.1:8767", timeout: float = 3.0, logger: AssistLogger | None = None)` with:
    - Read methods: `get_health() -> dict`, `get_account() -> dict`, `get_roster() -> dict`, `get_ui() -> dict`, `get_mirror_state() -> dict`, `get_battle_state() -> dict`, `get_static_mirror() -> dict`, `assert_actk_safe(health: dict | None = None) -> dict`
    - Write methods: `set_speed(scale: float) -> dict`, `reset_speed() -> dict`, `click(x: int, y: int) -> dict`, `click_button(path: str = "", text: str = "", fallback_x: int = 0, fallback_y: int = 0) -> dict`, `battle_auto(mode: str, start_battle: bool = False) -> dict`, `battle_action(action: str, sinner_id: int | None = None, slot_index: int = 0) -> dict`
  - `DryRunBridgeClient(inner: DirectBridgeClient, logger: AssistLogger | None = None)` — passes all read methods through to `inner` (or stub) and intercepts every write method to log `[DryRun]` and return `{"ok": True, "dry_run": True}` without issuing POST requests.
  - `installer.py`: `BepInExStatus`, `InstallResult`, `detect_game_dir(extra_candidates: list[Path] | None = None) -> Path | None`, `inspect_bepinex_status(game_dir: Path) -> BepInExStatus`, `find_bundled_bridge_dll(search_roots: list[Path] | None = None) -> Path | None`, `install_bridge_plugin(game_dir: Path, bridge_dll: Path | None = None, bepinex_zip: Path | None = None) -> InstallResult`, `uninstall_bridge_plugin(game_dir: Path) -> InstallResult`.

- [ ] **Step 1: Write failing tests in `tests/test_bridge_client.py` and `tests/test_bridge_installer.py`**

`tests/test_bridge_client.py` asserts:
- `DirectBridgeClient` hits exact paths (`/health`, `/account`, `/roster`, `/static/mirror`, `/ui`, `/mirror/state`, `/battle/state`, `POST /time/scale`, `POST /time/reset`, `POST /ui/click_button`, `POST /battle/auto`, `POST /battle/action`) against a local `http.server` mock.
- `assert_actk_safe` raises `SpeedHackTrippedError` and issues `POST /time/reset` when `components.speedHackDetector.isCheatDetected` is `True`.
- Connection refused / timeout raises `BridgeError` cleanly.
- `DryRunBridgeClient` executes zero POST requests on `click_button`, `set_speed`, `battle_auto`, `battle_action` while still forwarding `get_health` and `get_mirror_state`.

`tests/test_bridge_installer.py` asserts:
- `inspect_bepinex_status` detects `LimbusCompany.exe`, `BepInEx/core/BepInEx.Core.dll` + `winhttp.dll`, `BepInEx/plugins/LimbudBridge/LimbudBridge.dll`, and flags `conflicting_timeprobe_found=True` if `BepInEx/plugins/LimbusTimeProbe/LimbusTimeProbe.dll` exists.
- `install_bridge_plugin` copies `LimbudBridge.dll` into `BepInEx/plugins/LimbudBridge/LimbudBridge.dll`, disables conflicting `LimbusTimeProbe.dll` (renames to `LimbusTimeProbe.dll.disabled` so port `8767` never collides), and can bootstrap BepInEx 6 from a local zip fixture if missing.
- `uninstall_bridge_plugin` removes `LimbudBridge` cleanly without deleting unrelated plugins.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_bridge_client.py tests/test_bridge_installer.py -v -W error`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `bridge/client.py` and `bridge/installer.py`**

Implement `DirectBridgeClient` using `requests.Session` (explicit `timeout`, structured JSON parsing, `BridgeError` wrapping, `assert_actk_safe` checking `components.speedHackDetector.isCheatDetected` and resetting speed to `1.0` on trip).
Implement `DryRunBridgeClient` mirroring the exact public API.
Implement `bridge/installer.py` modeled on `MuvLuvAssist/src/muvluv_assist/bridge_installer.py` for `GAME_EXE_NAME = "LimbusCompany.exe"`, `BRIDGE_DLL_NAME = "LimbudBridge.dll"`, `CONFLICTING_PLUGINS = ("LimbusTimeProbe",)`, searching common Steam library paths (`D:\SteamLibrary`, `C:\Program Files (x86)\Steam`, registry/VDF) and `bridge_plugin/bin/{Release,Debug}/net6.0/LimbudBridge.dll`.

- [ ] **Step 4: Run tests and commit**

Run: `pytest tests/test_bridge_client.py tests/test_bridge_installer.py -v -W error`
Expected: PASS.

```powershell
git add src/limbud_assist/bridge tests/test_bridge_client.py tests/test_bridge_installer.py
git commit -m "feat: add DirectBridgeClient, DryRun wrapper, and BepInEx plugin installer"
```

---

### Task 3: MasterDB Cache & Localization Loader (`StaticDataManager` + `Localize/en`)

**Files:**
- Create: `src/limbud_assist/masterdb/__init__.py`, `src/limbud_assist/masterdb/loader.py`
- Create: `data/md_theme_weights.yaml`, `data/md_events.yaml`
- Test: `tests/test_masterdb.py`

**Interfaces:**
- Consumes: `DirectBridgeClient.get_static_mirror()`, `paths.default_cache_dir()`, `paths.default_data_dir()`
- Produces:
  - `EgoGiftMeta(gift_id: int, name: str, tier: int, keyword: str, tags: tuple[str, ...], combine_cost: int)`
  - `CombineRecipe(result_gift_id: int, ingredient_ids: tuple[int, ...], result_keyword: str, result_tier: int)`
  - `ThemePackMeta(theme_id: int, name: str, is_event: bool, normal_weight: float, hard_weight: float)`
  - `EventRule(event_id: int, preferred_choice_index: int | None, avoid_gift_ids: tuple[int, ...], prefer_sin_check: bool)`
  - `MasterDB`:
    - `MasterDB.load(snapshot_path: Path | None, localize_en_dir: Path | None, theme_weights_path: Path | None, events_path: Path | None) -> MasterDB`
    - `MasterDB.sync_from_bridge(client: DirectBridgeClient, snapshot_path: Path) -> Path`
    - `.get_gift(gift_id: int) -> EgoGiftMeta` (returns neutral fallback `EgoGiftMeta(gift_id, f"Gift #{gift_id}", 1, "", (), 0)` for unknown IDs)
    - `.get_theme_weight(theme_id: int, difficulty: str) -> float` (returns `0.0` neutral fallback for unknown IDs)
    - `.get_event_rule(event_id: int) -> EventRule | None`
    - `.recipes_for_archetype(archetype: str) -> list[CombineRecipe]`
    - `.reserved_ingredients_for_archetype(archetype: str, owned_gift_ids: set[int]) -> set[int]`
    - `.list_theme_packs() -> list[ThemePackMeta]`

- [ ] **Step 1: Write failing tests in `tests/test_masterdb.py`**

Assert:
- Joining a mock `masterdb_snapshot.json` (gifts, fixed recipes, theme packs, start buffs) with mock `Localize/en` JSON files (`EN_MirrorDungeonTheme-1.json`, `EN_EGOgift_MirrorDungeon-StoryTheme.json`) resolves exact English names, tiers, and keywords.
- `recipes_for_archetype("Burn")` returns matching `CombineRecipe` objects, and `reserved_ingredients_for_archetype("Burn", owned={1001})` reserves `1001` & `1002` when the target Tier-4 gift `2001` is not yet owned, and stops reserving them once `2001` is owned.
- **Review Focus #1:** Querying an unknown/newly patched `gift_id=999999`, `theme_id=888888`, or `event_id=777777` never raises `KeyError`; returns neutral fallback metadata / `0.0` weight / `None` rule cleanly.
- `sync_from_bridge` writes valid JSON to `snapshot_path` and loads back identically.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_masterdb.py -v -W error`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `src/limbud_assist/masterdb/loader.py`, `data/md_theme_weights.yaml`, `data/md_events.yaml`**

Implement `MasterDB` reading UTF-8-BOM-tolerant JSON (`utf-8-sig`) from `Localize/en` files (`EN_MirrorDungeonTheme*.json`, `EN_EGOgift*.json`, `EN_DungeonStartBuffs*.json`), merging with `masterdb_snapshot.json` when present, and overlaying user weights from `data/md_theme_weights.yaml` and `data/md_events.yaml`. Populate `data/md_theme_weights.yaml` with clean default weights (including negative weights for notoriously slow packs and `preferred_threshold: 0`) and `data/md_events.yaml` with starter event rules + blacklisted gift IDs (e.g., *White Gossypium*).

- [ ] **Step 4: Run tests and commit**

Run: `pytest tests/test_masterdb.py -v -W error`
Expected: PASS.

```powershell
git add src/limbud_assist/masterdb data/ tests/test_masterdb.py
git commit -m "feat: add MasterDB snapshot and Localize/en loader with recipe graph"
```

---

### Task 4: Mirror Dungeon Decision Engine (DAG Pathfinding, Policies & Recipe-Aware Shop)

**Files:**
- Create: `src/limbud_assist/mirror/__init__.py`, `src/limbud_assist/mirror/pathfinder.py`, `src/limbud_assist/mirror/policies.py`, `src/limbud_assist/mirror/shop.py`
- Test: `tests/test_mirror_pathfinder.py`, `tests/test_mirror_policies.py`, `tests/test_mirror_shop.py`

**Interfaces:**
- Consumes: `MasterDB`, `MirrorConfig`, `ShopStrategyConfig`, `TeamProfile`
- Produces:
  - `pathfinder.py`: `MapNode(node_id: int, floor: int, sector: int, encounter: int, encounter_id: int, next_nodes: tuple[int, ...], has_ego_gift_icon: bool = False, bonus_cost: int = 0)`, `PathDecision(next_node_id: int, best_path: tuple[int, ...], total_score: float, reason: str)`, `choose_next_node(current_node_id: int, nodes: list[MapNode], encounter_weights: dict[str, float], party_avg_hp_ratio: float, any_dead: bool, cost: int, heal_hp_threshold: float = 0.55, shop_min_cost: int = 150) -> PathDecision | None`
  - `policies.py`:
    - `choose_theme_pack(offered: list[dict], difficulty: str, primary_archetype: str, owned_gifts: set[int], db: MasterDB, preferred_threshold: float, free_refreshes_left: int, floor: int, floor5_event_mode: str) -> dict` (returns `{"action": "refresh" | "select", "theme_id": int | None, "index": int | None, "score": float, "reason": str}`)
    - `choose_battle_reward_card(cards: list[dict], priority: list[str]) -> int`
    - `choose_ego_gift(offered_ids: list[int], primary_archetype: str, owned_ids: set[int], db: MasterDB, avoid_white_gossypium: bool) -> int`
    - `choose_mounting_trial(pairs: list[dict], primary_archetype: str, owned_ids: set[int], db: MasterDB, avoid_white_gossypium: bool) -> int`
    - `choose_event_option(event_id: int, options: list[dict], party_sin_scores: dict[str, float], db: MasterDB, avoid_white_gossypium: bool) -> int`
    - `choose_start_buffs(available: list[dict], priority_ids: list[str], budget: int) -> list[int]`
    - `evaluate_clash_guard(battle_state: dict, mode: str) -> dict` (`{"action": "none" | "pause" | "defend", "sinner_ids": list[int], "reason": str}`)
  - `shop.py`: `ShopAction(kind: str, target_id: int | None = None, ingredient_ids: tuple[int, ...] = (), keyword: str = "", reason: str = "")`, `plan_shop_action(shop_state: dict, owned_gift_ids: list[int], party_units: list[dict], cost: int, floor: int, primary_archetype: str, cfg: ShopStrategyConfig, db: MasterDB) -> ShopAction`

- [ ] **Step 1: Write failing tests in `tests/test_mirror_pathfinder.py`, `tests/test_mirror_policies.py`, `tests/test_mirror_shop.py`**

`tests/test_mirror_pathfinder.py` asserts:
- Backward DP picks the branch whose *full* path to `BOSS(6)` yields higher total score (e.g., choosing a `BATTLE` node that opens two `EVENT` nodes over a dead-end `EVENT` forced into `HARD_AB_BATTLE`).
- When `any_dead=True` or `party_avg_hp_ratio < 0.55`, DP dynamically boosts `MIRROR_SHOP(10)` / `SAVE(4)` so it routes to a Rest Stop before the boss.
- Handles unknown encounter enum integer gracefully without crashing.

`tests/test_mirror_policies.py` asserts:
- `choose_theme_pack` requests `"refresh"` when best offered pack score `< preferred_threshold` and `free_refreshes_left > 0`, and selects best pack when refreshes are exhausted; honors `floor5_event_pack_mode == "prefer"` vs `"avoid"`.
- `choose_ego_gift` prioritizes matching archetype + recipe ingredients, penalizes already-owned gifts, and avoids *White Gossypium* when enabled; unknown gift IDs never crash.
- `choose_mounting_trial` avoids high-danger enemy buffs (`+Clash Power` / `+Coin Power`) over benign `+Max HP` when gift values are close.
- `choose_event_option` follows `MasterDB` rule when present and falls back to highest Sin pass-rate option when unknown (Review Focus #1).
- `evaluate_clash_guard` returns `"pause"` on `pause_on_fatal` and `"defend"` with affected `sinner_ids` on `defend_hopeless` when an `IMPOSSIBLE` clash targets an ally.

`tests/test_mirror_shop.py` asserts:
- Priority ordering: Revive dead Sinner → Heal low HP → Buy unowned recipe ingredient / archetype gift (respecting `cost_reserve`, waived on Floor 5) → Free Refresh / Free Keyword Refresh → Enhance Tier 3/4 archetype gift → Stage A Fixed-Recipe Synthesis (only when all ingredients owned) → Stage B Keyword Rolling (`system_only` protects owned archetype gifts + reserved ingredients; `aggressive` sacrifices Tier 1–2 non-recipe archetype gifts but STILL protects reserved recipe ingredients) → Skill Replace → Leave.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_mirror_pathfinder.py tests/test_mirror_policies.py tests/test_mirror_shop.py -v -W error`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `pathfinder.py`, `policies.py`, and `shop.py`**

Use exact `ENCOUNTER` enum integer mapping (`0..15`) from `il2cpp.cs` (`START=0`, `BATTLE=1`, `HARD_BATTLE=2`, `EVENT=3`, `SAVE=4`, `AB_BATTLE=5`, `BOSS=6`, `EVENT_BATTLE=7`, `EVENT_HARD_BATTLE=8`, `EVENT_AB_BATTLE=9`, `MIRROR_SHOP=10`, `MIRROR_SELECT_EVENT=11`, `STAIRS=12`, `STORY=13`, `HARD_AB_BATTLE=14`, `HIDDEN_BATTLE=15`). Implement exact memoized backward-DP in `pathfinder.py`, deterministic scoring functions in `policies.py`, and stateless single-step planner `plan_shop_action` in `shop.py`.

- [ ] **Step 4: Run tests and commit**

Run: `pytest tests/test_mirror_pathfinder.py tests/test_mirror_policies.py tests/test_mirror_shop.py -v -W error`
Expected: PASS.

```powershell
git add src/limbud_assist/mirror tests/test_mirror_pathfinder.py tests/test_mirror_policies.py tests/test_mirror_shop.py
git commit -m "feat: add Mirror Dungeon DAG pathfinder, scoring policies, and recipe-aware shop planner"
```

---

### Task 5: Main Tab Runners (`Enkephalin`, `Auto Claim`, `Daily Routine`) & Mirror Dungeon FSM Runner

**Files:**
- Create: `src/limbud_assist/main_tasks/__init__.py`, `src/limbud_assist/main_tasks/enkephalin.py`, `src/limbud_assist/main_tasks/claims.py`, `src/limbud_assist/main_tasks/daily.py`
- Create: `src/limbud_assist/mirror/achievements.py`, `src/limbud_assist/mirror/runner.py`
- Test: `tests/test_main_tasks.py`, `tests/test_mirror_runner.py`

**Interfaces:**
- Consumes: `AppConfig`, `DirectBridgeClient` / `DryRunBridgeClient`, `MasterDB`, `pathfinder`, `policies`, `shop`, `AssistLogger`
- Produces:
  - `EnkephalinRunner(cfg: EnkephalinConfig, client, logger)` → `.run(stop_check=...) -> dict`
  - `MirrorAchievementClaimer(client, logger)` → `.run(stop_check=...) -> dict`
  - `AutoClaimRunner(cfg: AutoClaimConfig, client, logger)` → `.run(stop_check=...) -> dict`
  - `MirrorDungeonRunner(cfg: AppConfig, client, db: MasterDB, logger, on_status=None, pause_check=None, stop_check=None)` → `.run() -> int` (exit code `0` success, `1` error/abort)
  - `DailyRoutineRunner(cfg: AppConfig, client, db: MasterDB, logger, on_status=None, pause_check=None, stop_check=None)` → `.run() -> int`

- [ ] **Step 1: Write failing tests in `tests/test_main_tasks.py` and `tests/test_mirror_runner.py`**

`tests/test_main_tasks.py` asserts:
- `EnkephalinRunner` converts `(stamina - reserve) // 20` modules via `PurchaseEnkephalinModulePopup` UI clicks, NEVER opens Lunacy refill when `lunacy_refill_limit == 0`, stops strictly at cap when `lunacy_refill_limit > 0`, and never touches Enkephalin Boxes when `allow_enkephalin_box is False`.
- `AutoClaimRunner` skips screens whose `/account` red-dot / count is `0`, and claims only enabled categories with pending items.
- `MirrorAchievementClaimer` clicks `_rewardPageBtn` and claim buttons when `achievement_red_dot` is true, and asserts `btn_purchaseLevel` is NEVER clicked.
- `DailyRoutineRunner` executes enabled stages in order `1. Enkephalin -> 2. Luxcavation (skipped) -> 3. Mirror Dungeon -> 4. Auto Claim` and stops cleanly on `stop_check`.

`tests/test_mirror_runner.py` asserts:
- Full mocked Mirror Dungeon state progression: Entrance → Team Rotation (advances queue across runs) → Start Buffs → Start Gift → Theme Pack → DAG Node click → Battle (`WAIT_COMMAND` → `battle_auto` + `defend_hopeless` via `battle_action`) → Choice Event → Shop → Floor Boss → Exit & Reward Claim.
- **Review Focus #2:** If `/health` reports `isCheatDetected == True` or `BridgeError`, runner aborts cleanly, calls `reset_speed()`, and returns exit code `1` without blind-clicking.
- **Review Focus #3:** When `/mirror/state` presents `AskEnterInfinityMirrorFloor` (`9`) or `AskEnterExtremeMirrorFloor` (`12`), runner explicitly declines and exits; when resuming a Floor 6+ run hitting `SelectConstraint` (`11`) or `RemoveEventBuff` (`7`), runner handles it defensively without infinite looping.
- Floor-3 Early Exit (`floor_3_exit=True`) exits cleanly after Floor 3 boss.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_main_tasks.py tests/test_mirror_runner.py -v -W error`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `enkephalin.py`, `claims.py`, `daily.py`, `achievements.py`, and `runner.py`**

Implement clean finite-state loops with explicit ACTk health checks, speed application/reset in `try ... finally`, pause/stop polling, stall watchdog, and structured `[Main]` / `[MD]` / `[Shop]` / `[Event]` / `[Combat]` logging.

- [ ] **Step 4: Run tests and commit**

Run: `pytest tests/test_main_tasks.py tests/test_mirror_runner.py -v -W error`
Expected: PASS.

```powershell
git add src/limbud_assist/main_tasks src/limbud_assist/mirror/achievements.py src/limbud_assist/mirror/runner.py tests/test_main_tasks.py tests/test_mirror_runner.py
git commit -m "feat: add Main tab runners, MD achievement claimer, and Mirror Dungeon FSM runner"
```

---

### Task 6: BepInEx 6 IL2CPP Direct Bridge Plugin (`bridge_plugin/LimbudBridge`)

**Files:**
- Create: `bridge_plugin/LimbudBridge.csproj`, `bridge_plugin/Plugin.cs`, `bridge_plugin/MainThreadDispatcher.cs`, `bridge_plugin/SpeedController.cs`, `bridge_plugin/UnityLookup.cs`, `bridge_plugin/BridgeDtos.cs`, `bridge_plugin/AccountService.cs`, `bridge_plugin/StaticDataService.cs`, `bridge_plugin/MirrorService.cs`, `bridge_plugin/BattleService.cs`, `bridge_plugin/UiDispatchService.cs`, `bridge_plugin/LocalHttpServer.cs`

**Interfaces:**
- Consumes: `D:\SteamLibrary\steamapps\common\Limbus Company\BepInEx\{core,interop}\*.dll` (plus `UnityEngine.UI.dll`, `UnityEngine.UIModule.dll`, `Unity.TextMeshPro.dll`), existing proven patterns from `plugin/LimbusTimeProbe/*.cs`
- Produces:
  - Compiled `bridge_plugin/bin/Release/net6.0/LimbudBridge.dll` exposing on `http://127.0.0.1:8767/`:
    - `GET /health` (compatible with `LimbusTimeProbe` + `hasEventSystem` + `runInBackground`)
    - `GET /account` (`UserDataManager.Instance` + `StaminaManager.Instance`)
    - `GET /roster` (`Personalities`, `Egos`, `Formations`)
    - `GET /static/mirror` (`StaticDataManager.Instance` EGO gifts, fixed combine recipes, tier tables, theme packs, start buffs, choice events)
    - `GET /ui` (active panels + interactable `UnityEngine.UI.Button` & `UIButton` hierarchy paths/texts/rects)
    - `GET /mirror/state` (`UserMirrorDungeonSaveData`, `MirrorDungeonCurrentInfo`, `dungeonMap.nodes`, `_nodeDictionary`, `_selectThemeData`, `_Shop`, `_RemainRewardEvents`, `_ChoiceEventSaveData`, `MirrordungeonAchievementUIPopup` status)
    - `GET /battle/state` (`StageController.Instance.Phase`, round/wave, `BattleObjectManager` allies & enemy **parts** with HP/Shield/SP/Stagger/buffs, `SinManager` stock, queued clash winrates)
    - `POST /time/scale` & `POST /time/reset` (100% drop-in `LimbusTimeProbe` parity, including `SpeedController`'s slow-mo/pause/tug-of-war reconciler → `TimeManager._timeCoefficient`, bounds `[0.1, 10.0]`, ACTk-safe; `POST /speed` aliased to `/time/scale`)
    - `POST /ui/click` & `POST /ui/click_button` (`EventSystem.current` + `ExecuteEvents` + `UIButton._onClick`)
    - `POST /battle/auto` (`NewOperationAutoSelectManager.SetWinRateToggle` / `SetDamageToggle` + Battle Start)
    - `POST /battle/action` (v1: toggle base Defense skill on a Sinner slot; schema accepts `action`, `sinnerId`, `slotIndex`, `targetUnitId`, `targetPartId`, `egoId` for v2 Tab 4 Railway)

- [ ] **Step 1: Verify exact IL2CPP interop assembly references & member names**

Run a quick PowerShell check on `D:\SteamLibrary\steamapps\common\Limbus Company\BepInEx\interop\` to list UI/TMP/Assembly-CSharp DLLs needed by `LimbudBridge.csproj` (e.g., `UnityEngine.UI.dll`, `Unity.TextMeshPro.dll`, `Assembly-CSharp.dll`, `ACTk.Runtime.dll`, `Il2Cppmscorlib.dll`).

- [ ] **Step 2: Author `LimbudBridge.csproj` and core host files (`Plugin.cs`, `MainThreadDispatcher.cs`, `SpeedController.cs`, `UnityLookup.cs`, `BridgeDtos.cs`)**

Port `MainThreadDispatcher`, `SpeedController`, and `UnityLookup` cleanly from `plugin/LimbusTimeProbe` into namespace `LimbudBridge` (`[BepInPlugin("local.limbud.bridge", "LimbudBridge", "0.1.0")]`), and set `Application.runInBackground = true` in `Plugin.Load()`. Ensure every gameplay reader uses try/catch null-safe access and NEVER writes to `Obscured*` gameplay fields.

- [ ] **Step 3: Author service modules (`AccountService.cs`, `StaticDataService.cs`, `MirrorService.cs`, `BattleService.cs`, `UiDispatchService.cs`, `LocalHttpServer.cs`)**

Use reflection/interop safely against `Assembly-CSharp.dll` types verified from `il2cpp.cs` (`UserDataManager`, `StaminaManager`, `StaticDataManager`, `MirrorDungeonManager`, `DungeonUIManager`, `StageController`, `BattleObjectManager`, `SinManager`, `NewOperationAutoSelectManager`, `UIButton`, `UnityEngine.UI.Button`, `EventSystem`). Keep every endpoint resilient to scene changes (returning structured `{ available: false }` snapshots when outside a dungeon/battle instead of HTTP 500).

- [ ] **Step 4: Build Release DLL and verify zero errors**

Run: `dotnet build bridge_plugin/LimbudBridge.csproj -c Release`
Expected: `Build succeeded.` and `bridge_plugin/bin/Release/net6.0/LimbudBridge.dll` produced cleanly.

- [ ] **Step 5: Commit plugin source (with `bin/` and `obj/` gitignored)**

```powershell
git add bridge_plugin/
git commit -m "feat: implement LimbudBridge BepInEx 6 IL2CPP plugin with 11 HTTP endpoints"
```

---

### Task 7: PySide6 Desktop UI (Yellow / Red / Black Limbus Theme, 7 Tabs & CLI)

**Files:**
- Create: `src/limbud_assist/ui/__init__.py`, `src/limbud_assist/ui/theme.py`, `src/limbud_assist/ui/widgets.py`, `src/limbud_assist/ui/pages_main.py`, `src/limbud_assist/ui/pages_mirror.py`, `src/limbud_assist/ui/pages_settings.py`, `src/limbud_assist/ui/app.py`
- Create: `src/limbud_assist/ui/check.svg`, `src/limbud_assist/ui/chevron_down.svg`, `src/limbud_assist/ui/chevron_up.svg`
- Create: `src/limbud_assist/cli.py`
- Test: `tests/test_ui.py`

**Interfaces:**
- Consumes: `AppConfig`, `load_config`, `save_config`, `DirectBridgeClient`, `DryRunBridgeClient`, `bridge.installer`, `MasterDB`, `DailyRoutineRunner`, `MirrorDungeonRunner`, `AutoClaimRunner`, `MirrorAchievementClaimer`
- Produces:
  - `theme.py`: `build_app_qss(check_svg, chevron_down_svg, chevron_up_svg, *, glass_alpha=224) -> str`, `make_section_card(title, parent)`, `make_hairline(orientation, parent)`, `apply_no_focus(widget)`, `apply_app_font(app)` using the exact Yellow (`#F2B705`), Red (`#C81D25`), Black (`#0E0E11`) tokens from Spec Section 7.3.
  - `app.py`: `MainWindow(cfg: AppConfig, config_path: Path)` with 7 nav tabs (`Main`, `Mirror Dungeon`, `Luxcavation`, `Refraction Railway`, `Reflectorial`, `Schemacraft`, `Settings`), sub-tab pill strips inside Main (`Daily Routine`, `Enkephalin Exchange`, `Auto Claim Reward`) and Mirror Dungeon (`Run & Path`, `Team Selection`, `Theme, Start & Shop`, `Achievement Reward Claim`), `load_from_config`, `to_config`, `launch_ui()`, `main()`.
  - `cli.py`: `main(argv=None) -> int` supporting `--health`, `--sync-masterdb`, `--dry-run`, `--mode {daily,mirror,claim,achievements}`.

- [ ] **Step 1: Write failing tests in `tests/test_ui.py`**

Run headless with `QT_QPA_PLATFORM=offscreen`. Assert:
- `build_app_qss(...)` contains Limbus palette tokens `#F2B705` (Gold), `#C81D25` (Crimson), `#0E0E11` / `rgba(14, 14, 17` (Obsidian Black) and zero legacy cyan `#06b6d4` tokens.
- `MainWindow` renders all 7 exact nav tabs in order: `("Main", "Mirror Dungeon", "Luxcavation", "Refraction Railway", "Reflectorial", "Schemacraft", "Settings")`.
- Switching between Main's 3 sub-tabs (`Daily Routine`, `Enkephalin Exchange`, `Auto Claim Reward`) and Mirror Dungeon's 4 sub-tabs (`Run & Path`, `Team Selection`, `Theme, Start & Shop`, `Achievement Reward Claim`) updates visible sub-pages cleanly.
- `load_from_config` → mutate UI widgets → `to_config` round-trips Enkephalin reserve, Lunacy refill cap (`0..3`), Auto Claim flags, MD difficulty/floor-3 exit/clash guard/fuse mode, and Bridge speed (`1.0x–10.0x`) losslessly.
- Clicking `Coming Soon` tabs (`Luxcavation`, `Refraction Railway`, `Reflectorial`, `Schemacraft`) displays their roadmap placeholder card and disables the Start CTA cleanly.

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:QT_QPA_PLATFORM='offscreen'; pytest tests/test_ui.py -v -W error`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `theme.py`, SVGs, `widgets.py`, `pages_main.py`, `pages_mirror.py`, `pages_settings.py`, `app.py`, and `cli.py`**

Adapt `MuvLuvAssist/src/muvluv_assist/ui/theme.py` and `app.py` cleanly into focused modules:
- `theme.py` + 3 re-tinted SVGs (`check.svg` `#0B0B0D`, `chevron_down.svg` / `chevron_up.svg` `#F2B705`).
- `widgets.py`: `_DraggableHeaderBar`, `PriorityListEditor`, `_NoWheelComboBox`, `SubTabBar` (using `TuneUpTabBtn`-style gold-underlined pill toggles).
- `pages_main.py`: 3 sub-tabs matching Spec Section 7.2 + `Account & Daily Status` card (`Refresh Status` async thread).
- `pages_mirror.py`: 4 sub-tabs matching Spec Section 7.2 (`Run & Path` with DAG encounter `PriorityListEditor`, `Team Selection` with `Sync Formations from Game`, `Theme, Start & Shop` with searchable pack weights & shop/fusion controls, `Achievement Reward Claim` with live level/red-dot & `Claim MD Achievements Now`).
- `pages_settings.py`: `Configuration` Save/Load/Reset, Execution Mode (`Direct Bridge` / `Dry-Run`), `Direct Bridge Options` (`1.0x–10.0x` speed modifier, port `8767`, ACTk status indicator, hotkeys `F8`/`F9`, One-Click Install/Update/Uninstall Bridge Plugin), plus `build_coming_soon_page(title, description)`.
- `app.py`: `MainWindow`, `RunnerWorker(QThread)`, right-side `LogPanel` with `PanelStatus` pill, context-aware Start button, Pause/Stop controls, and `limbud-assist-ui` entrypoint.
- `cli.py`: Lightweight CLI entrypoint for health check, MasterDB snapshot sync, and headless/dry-run invocation.

- [ ] **Step 4: Run UI tests and commit**

Run: `$env:QT_QPA_PLATFORM='offscreen'; pytest tests/test_ui.py -v -W error`
Expected: PASS.

```powershell
git add src/limbud_assist/ui src/limbud_assist/cli.py tests/test_ui.py
git commit -m "feat: add 7-tab Yellow/Red/Black PySide6 UI and CLI entrypoint"
```

---

### Task 8: Full Verification, Editable Install Check & Push to GitHub

**Files:**
- Verify all files & `git status` across the repository

- [ ] **Step 1: Run complete Python test suite with strict warnings**

Run: `$env:QT_QPA_PLATFORM='offscreen'; pytest -v -W error`
Expected: 100% PASS across all test modules (`test_config_and_logging`, `test_bridge_client`, `test_bridge_installer`, `test_masterdb`, `test_mirror_pathfinder`, `test_mirror_policies`, `test_mirror_shop`, `test_main_tasks`, `test_mirror_runner`, `test_ui`).

- [ ] **Step 2: Verify `LimbudBridge.dll` Release build and CLI entrypoints**

Run: `dotnet build bridge_plugin/LimbudBridge.csproj -c Release`
Run: `python -m pip install --no-deps --no-build-isolation -e .` and `limbud-assist --help`
Expected: Build succeeds and CLI prints usage cleanly.

- [ ] **Step 3: Audit `git status` / `git log` for hygiene and push to `https://github.com/leydddddd/LimbudAssist.git`**

Verify ZERO local RE artifacts (`actk_boundary_map.md`, `timemanager_and_boot_map.md`, `six_degrees_*.json`, `plugin/`, `bin/`, `obj/`, `cache/`, `logs/`) are tracked.
Stage and commit the spec and plan docs (`docs/superpowers/specs/2026-12-07-limbudassist-design.md`, `docs/superpowers/plans/2026-12-07-limbudassist-prototype.md`) if not yet committed, then push:

```powershell
git add docs/superpowers/
git commit -m "docs: add LimbudAssist prototype design spec and implementation plan"
git push -u origin main
```

Expected: Clean push to `https://github.com/leydddddd/LimbudAssist.git` (`main`).
