# LimbudAssist — Architecture & Module Index

**Repo Root:** `D:\Games and Apps\Coding\Rhinesse\RhineLimCom` (remote: `https://github.com/leydddddd/LimbudAssist.git`)
**Spec:** `docs/superpowers/specs/2026-12-07-limbudassist-design.md`
**Plan:** `docs/superpowers/plans/2026-12-07-limbudassist-prototype.md`
**Documentation convention:** neutral technical vocabulary per `TERMINOLOGY_MAP.md` — target identifiers (class/method names, RVAs, literal filesystem paths) stay verbatim.

## External Reference & Game Paths (Read-Only Local Assets)
- **Steam Game Dir:** `D:\Games and Apps\Steam\SteamLibrary\steamapps\common\Limbus Company\`
  - IL2CPP Interop DLLs: `BepInEx\interop\` (`Assembly-CSharp.dll`, `ACTk.Runtime.dll`, `UnityEngine.UI.dll`, `Unity.TextMeshPro.dll`, etc.)
  - Localization JSONs (2,406 files, UTF-8-BOM `utf-8-sig`): `LimbusCompany_Data\Assets\Resources_moved\Localize\en\`
- **IL2CPP Type Dump:** `D:\Games and Apps\Cheatosss\Modding\LimbusDump\cs\il2cpp.cs` & `limbus_architecture_summary.md`
- **UI & Ego Graph Reference (`RhineMuvLuv`):** `D:\Games and Apps\Coding\Rhinesse\RhineMuvLuv\src\muvluv_assist\{nav,maze/ui_graph.py,ui/theme.py}`
- **Baseline Speed Plugin (`LimbusTimeProbe`):** `plugin/LimbusTimeProbe/*.cs` (gitignored local reference)

## Python Package (`src/limbud_assist/`)
- `paths.py` — `repo_root`, `default_config_path`, `default_cache_dir`, `default_log_dir`, `default_data_dir`, `default_localize_en_dir`
- `config.py` — `AppConfig`, `BridgeConfig`, `EnkephalinConfig`, `AutoClaimConfig`, `DailyRoutineConfig`, `ShopStrategyConfig`, `TeamProfile`, `MirrorConfig`, `load_config`, `save_config`
- `logging_setup.py` — `AssistLogger` (`[Bridge]`, `[Main]`, `[MD]`, `[Shop]`, `[Event]`, `[Combat]`, `[Nav]`)
- `bridge/client.py` — `DirectBridgeClient`, `DryRunBridgeClient`, `BridgeError`, `BridgeBusyError`, `SpeedHackTrippedError` (GET `503` retry/backoff, `select_mirror_theme`, `advance_choice_event`, `target_x`/`target_y`)
- `bridge/installer.py` — Steam detection, BepInEx 6 bootstrap, `LimbudBridge.dll` install/uninstall, disables conflicting `LimbusTimeProbe.dll`
- `nav/graph.py` — `ACTIVE_RUN_BARRIER_NODES`, `NavNode`, `NavEdge`, `EgoGraph` (`to_mermaid`), `ResolvedLocation`, `NavigationGraph` (Dijkstra `shortest_path`, `ego_graph`, `match_by_signature_paths`, `load_default` → `data/ui_graph_map.json`)
- `nav/ui_graph.py` — `UiNodeMatch`, `resolve_ui_graph` (Limbus `MAINUI_PHASE_TYPE`/`MAINUI_PANEL_TYPE`/`MAINUI_POPUP_TYPE` + Mirror barrier precedence + 1-hop ego-graph button binding)
- `nav/navigator.py` — `NavStatus`, `NavStepResult`, `ScreenNavigator` (arrival, transition wait, active-run barrier guard, popup unwind, Dijkstra edge stepping, retry cap `STUCK`)
- `masterdb/loader.py` — `MasterDB` joining `cache/masterdb_snapshot.json` (`GET /static/mirror`) + `Localize/en/*.json` + `data/{md_theme_weights,md_events}.yaml` + fixed combine recipe graph
- `mirror/pathfinder.py` — Backward-DP DAG floor pathfinder across all 16 `ENCOUNTER` types (`START=0..HIDDEN_BATTLE=15`)
- `mirror/policies.py` — Theme pack, reward card, EGO gift (White Gossypium blacklist), Mounting Trial, choice event, start buff, and Clash Guard evaluators
- `mirror/shop.py` — Shop planner (`Heal → Buy → Refresh → Enhance → Stage A Fixed-Recipe Fusion → Stage B Keyword Rolling → Skill Replace → Sell → Leave`)
- `mirror/achievements.py` — `MirrorAchievementClaimer` (`MirrordungeonAchievementUIPopup`, never clicks `btn_purchaseLevel`)
- `mirror/runner.py` — `MirrorDungeonRunner` (13 `MIRROR_DUNGEON_PROCESS_TYPES`, Floors 3/5 cap, team rotation)
- `main_tasks/{enkephalin,claims,daily}.py` — `EnkephalinRunner`, `AutoClaimRunner`, `DailyRoutineRunner`
- `ui/{theme,widgets,pages_main,pages_mirror,pages_settings,app}.py` — 7-tab Yellow (`#F2B705`) / Red (`#C81D25`) / Black (`#0E0E11`) PySide6 UI; `widgets.py` provides `HelpBadge`, `make_help_badge`, `wrap_with_help`, `CollapsibleSection`, `PriorityListEditor`, `SubTabBar`; `pages_mirror.py` includes `PATH_PRESETS`, `MD_HELP_TEXTS`, and collapsed Advanced sections
- `cli.py` — `limbud-assist` CLI (`--health`, `--sync-masterdb`, `--dry-run`, `--mode`, `--ui`)
- **Data & Scripts:** `data/ui_graph_map.json` (canonical Limbus UI graph seed), `scripts/discover_ui_graph.py` (safety-guarded live crawler with `UNSAFE_BUTTON_KEYWORDS` + `--dry-run`)

## Direct Bridge Plugin (`bridge_plugin/LimbudBridge`, `127.0.0.1:8767`)
- `GET /health` | `POST /time/scale` (`/speed` alias) | `POST /time/reset` — 100% `LimbusTimeProbe` parity (`SpeedController` + ACTk snapshot)
- `GET /account` | `GET /roster` — `UserDataManager.Instance` + `StaminaManager.Instance`
- `GET /static/mirror` — `StaticDataManager.Instance` static export for MasterDB cache
- `GET /ui` | `POST /ui/click` | `POST /ui/click_button` — `UIController` `nav` snapshot (`currentPhase`, `isNetworking` via `HttpApiRequester._isProcessing`/`NetworkingUI._connectingRoot`, `inTransition` via `FadeEffectUI.IsRunningFade || isNetworking` excluding `errorUI`, `openPanels`/`openPopups`), unified `UISlot`/`Button`/`Toggle`/`VirtualToggle`/`PersonalityChoiceButton`/`LoginSceneManager.trigger_gameStart` (`[Trigger]TouchArea`) enumeration (`canvasOrder`, `onScreen`, `isToggle`/`isOn`), `ExecuteEvents.ExecuteHierarchy` dispatch + `(targetX, targetY)` tie-break (`Application.runInBackground = true`)
- `GET /mirror/state` | `POST /mirror/select_theme` | `POST /mirror/advance_event` — `scene`, `inBattle`, `UserMirrorDungeonSaveData`, `MirrorDungeonCurrentInfo`, `map.nodes` (`centerX`/`centerY`/`isReachable`/`isInteractable`), `_Shop` (`slots[].buttonPath`), `themeSelection`, `choiceEvent` (`options`, `personalities`, `confirmButtonInteractable`, `isPersonalitySelectionActive`, `isResultPhase`, `isWaitingMouseInput`), `battleRewardPopup` (`GetRewardType()` + `RewardLevel`), `rewardPopup`, `egoGiftSelect` (incl. `SelectEgoGiftScrollViewItem` CoinLocker), `giftSearchEnabled`; backed by `ChoiceEventInputPatch.cs` (consume-once Harmony Prefix on `ChoiceEventDescriptionInput._WaitMouseInput_d__0.MoveNext`)
- `GET /battle/state` | `POST /battle/auto` | `POST /battle/action` — `StageController`, `BattleObjectManager`, `SinManager`, `NewOperationAutoSelectManager`, per-ally `egos[]` (`canEquipAwaken`/`canEquipOverclock`), `NewOperationController.EquipDefense` & `NewEquipEgo` (`ego`/`overclock`/`unequip_ego`) with Normal & Abnormality `FirstSinSlot` re-chaining + balanced JSON writer

## Build & Test Commands
- Python tests (headless UI): `$env:QT_QPA_PLATFORM='offscreen'; pytest -v -W error`
- Live UI graph snapshot (read-only): `python scripts/discover_ui_graph.py --dry-run`
- Plugin build: `$env:LIMBUS_GAME_DIR='D:\Games and Apps\Steam\SteamLibrary\steamapps\common\Limbus Company'; dotnet build bridge_plugin/LimbudBridge.csproj -c Release`
- Editable install: `python -m pip install --no-deps --no-build-isolation -e .`
