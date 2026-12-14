# LimbudAssist — Prototype Design Specification

**Date:** 2026-12-07
**Target Repository:** `https://github.com/leydddddd/LimbudAssist.git`
**Target Game:** *Limbus Company* PC Client (Unity 6 IL2CPP, Steam x64)
**Selected Architecture:** Approach 1 — Shared Direct Bridge Core + Two-Tier Brain
**Prototype Scope:** `Main` + `Mirror Dungeon` + `Settings` (active), `Luxcavation` / `Refraction Railway` / `Reflectorial` / `Schemacraft` (wired `Coming Soon` tabs), PySide6 Desktop UI adapted from `MuvLuvAssist` in a Yellow / Red / Black Limbus Company palette.

---

## 1. Intent & The Why

*Limbus Company*'s endgame loop centers on **Mirror Dungeon** (weekly and infinite Battle Pass farming) and **Refraction Railway** (high-difficulty tactical gauntlets). Neither mode can be skipped:

- A single Mirror Dungeon run demands ~50 minutes of repetitive manual attention (selecting teams, start buffs, starting EGO gifts, floor theme packs, map nodes, events, shops/rest stops, reward cards, and Mounting Trials). Even with `LimbusTimeProbe` speeding up playback via `TimeManager`, a player still has to babysit every decision and transition.
- **Refraction Railway** (e.g., *Refracted Yinglong* in Railway 6, with phase-gated shields, immortality parts like *Flower-burying Wedge*, trap parts like *Inverted Scale*, add-kill timers like *Flower-burying Pin* / *Crimson Jade*, clashable guards, and unbreakable coins) proves that generic `WINRATE` / `DAMAGE` auto-select cannot solve the full endgame.

Therefore, **LimbudAssist** is designed as a **Direct Bridge–first** Windows desktop companion and automation assistant built on a shared bridge and MasterDB foundation:
1. Deliver immediate, reliable, hands-free relief on **Main daily routines** and **Mirror Dungeon** in Prototype v1.
2. Expose deep live game telemetry (`/roster`, `/account`, `/mirror/state`, `/battle/state`, `/battle/action`, `/ui`) from day one so future tabs — especially **Refraction Railway**'s tactical combat solver — plug straight into the same core without rewrites.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals (Prototype v1)
1. **7-Tab Desktop UI (`PySide6`):** Reuse the latest `MuvLuvAssist` *Crisp Tactical Glass* layout and component architecture (`MainWindow`, frameless glass shell, left nav rail, scrollable `SectionCard` content, right live `LogPanel`, `PriorityListEditor`, sub-tab pills), restyled into a **Yellow, Red, and Black** *Limbus Company* theme.
2. **Direct Bridge Core (extending `LimbusTimeProbe`):** Expand the proven BepInEx 6 IL2CPP loopback HTTP plugin (`127.0.0.1:8767`) with read-only live state endpoints (`UserDataManager`, `StaminaManager`, `MirrorDungeonManager`, `DungeonUIManager`, `StageController`, `BattleObjectManager`, `SinManager`) and background-safe uGUI / `UIButton` action dispatch (`Application.runInBackground = true`, zero mouse/focus hijacking).
3. **MasterDB / Static Metadata & Localization Layer *(Designer Call)*:** Expose a read-only `GET /static/mirror` exporter on `LimbudBridge` that snapshots `StaticDataManager.Instance` (EGO Gift tiers/keywords, `EgoGiftCombine_Fixed` & `EgoGiftCombineTierTable` recipes, Theme Pack floors/pools, Start Buffs, Choice Events, Mounting Trials, Personalities, EGOs) to a local JSON cache (`cache/masterdb_snapshot.json`), joined offline by ID with `LimbusCompany_Data\Assets\Resources_moved\Localize\en\*.json`. User preferences live in lightweight YAML override files (`md_theme_weights.yaml`, `md_events.yaml`) with automatic fallback scoring for newly patched IDs — zero Unity AssetBundle extraction dependencies and zero OCR fragility.
4. **Tab 1 — `Main`:** Implement **Enkephalin Exchange**, **Daily Routine Sequencer**, **Auto Claim Reward**, and a live Account Telemetry panel.
5. **Tab 2 — `Mirror Dungeon`:** Implement deep, graph-aware Mirror Dungeon automation covering **Team Selection & Rotation**, **Start Buffs & Observation**, **ID-Weighted Theme Pack Selection**, **Exact DAG Map Pathfinding**, **Combat & Clash Guard**, **Event Choice Resolution**, **Shop / Rest Stop Strategy (Heal / Buy / Refresh / Enhance / Fuse / Sell / Skill Replace)**, **Reward & Mounting Trial Scoring**, and **Achievement Reward Claim**.
6. **Tabs 3–6 (`Coming Soon`):** Wire clean navigation slots and placeholder pages for **Luxcavation**, **Refraction Railway**, **Reflectorial**, and **Schemacraft** so the skeleton is complete from day one.
7. **Tab 7 — `Settings`:** Configuration Save/Load/Reset, Execution Mode (`Direct Bridge` default + read-only `Dry-Run` inspector mode, *Designer Call*), Speed Control (`LimbusTimeProbe` `TimeManager` integration with ACTk health badge), Hotkeys (`F8` Pause / `F9` Stop), and One-Click Bridge Plugin Install/Update/Uninstall (prebuilt `LimbudBridge.dll` + BepInEx 6 IL2CPP detection/bootstrap + auto-disabling conflicting `LimbusTimeProbe.dll`, matching `MuvLuvAssist`'s `bridge_installer.py`, *Designer Call*).

### Non-Goals (Deferred Beyond Prototype v1)
- Automated runners for **Luxcavation**, **Refraction Railway**, **Reflectorial**, and **Schemacraft** (tabs exist as `Coming Soon` placeholders; their underlying `/roster` and `/battle/state` bridge hooks are specified now, while their runners are built in later milestones).
- Android / Emulator (`ADB` / `minitouch`) support. LimbudAssist targets the Windows Steam PC client only.
- Auto-updater / remote CDN image-sync infrastructure.
- **Mirror Dungeon Infinity (Floors 6–10) & Extreme (Floors 11–15) Progression:** Prototype v1 targets **Normal / Hard Floors 3 and 5** only. Infinity/Extreme floor prompts (`AskEnterInfinityMirrorFloor`, `AskEnterExtremeMirrorFloor`) are automatically declined in v1; `SelectConstraint` / `RemoveEventBuff` are handled only defensively if encountered on a manually resumed run.
- **Full Programmatic EGO Wheel & Focused Slot-to-Part Re-Targeting:** Deferred to Tab 4 (*Refraction Railway*). In Prototype v1, Clash Safety Guard supports `off`, `pause_on_fatal`, and `defend_hopeless` (toggling a threatened Sinner's base Defense skill only).
- **Win32 Foreground / OCR Automation Fallback:** Not implemented in v1. Non-bridge execution is limited to read-only `Dry-Run` mode (zero Win32 `SendInput` / OCR screen-scraping stack).

### Anti-Goals (Hard Failure Conditions)
- **Unauthorized Lunacy Spending:** Never spend Lunacy on Enkephalin refills, Mirror Dungeon Achievement Level purchases (`btn_purchaseLevel`), or Gacha unless the user explicitly opts in and configures a hard cap (all paid actions default to `false` / `0`).
- **Anti-Cheat / Packet Integrity Violations:** Never write to `CodeStage.AntiCheat.ObscuredTypes` gameplay fields (`CharacterState._hp`, `SkillDataModel`, `StageController._currentRound`, etc.), never forge/replay `Server.ReqPacket_*` payloads directly, and never tamper with OS/wall clocks that trip `SpeedHackDetector` (`ReqPacket_ReportSpeedHack`). All actions must flow through legitimate in-game UI/controller transitions.
- **Stealing Desktop Focus:** Direct Bridge mode must operate cleanly in the background without moving the user's cursor or pulling the game window to the foreground.
- **Fragile Blind Navigation:** Never rely on AALC-style blind Up-arrow map spam or truncated English OCR fragments (`nag`, `dev`, `ssed`) when exact node graphs and static IDs are readable directly from RAM.

---

## 3. Constraints & Verified Client Boundaries

Grounded in static & runtime audits already completed in this workspace (`actk_boundary_map.md`, `timemanager_and_boot_map.md`, `limbus_architecture_summary.md`, `il2cpp.cs`, and live `LimbusTimeProbe` health check on `127.0.0.1:8767`):

1. **Engine & UI Runtime:** Unity 6 (`IL2CPP`, metadata v39), `GameAssembly.dll` x64. Uses classic Unity uGUI (`EventSystem`, `PointerEventData`, `UnityEngine.UI.Button`, and Limbus's `UIButton : UISlot` exposing `public UnityClickEvent _onClick`) with **zero** `UnityEngine.InputSystem` dependency.
2. **ACTk Boundary:**
   - `SpeedHackDetector` is **active** (`GlobalGameManager.Awake` → `StartDetectionInternal`, sink `GlobalGameManager.OnSpeedHackDetected` → `ReqPacket_ReportSpeedHack`). It compares `DateTime.UtcNow` / `Environment.TickCount` / `Time.realtimeSinceStartup` / `AudioSettings.dspTime` for wall-clock drift.
   - `TimeManager.SetGlobalTimeScale` / `SetTimeScale` writes `UnityEngine.Time.set_timeScale` cleanly with no upper clamp (`LimbusTimeProbe` already safely drives `TimeManager._timeCoefficient` without tripping `SpeedHackDetector`, verified live: `isRunning: true, isCheatDetected: false`).
   - `ObscuredCheatingDetector` is **not instantiated** in live runtime (`instantiated: false, existsAndIsRunning: false`). Even so, the bridge strictly treats all gameplay models as read-only.
3. **Platform & Tooling:** Windows 10/11 x64, Python `3.14+`, `PySide6`, `PyYAML`, `pytest` (`-W error`), `.NET 6.0` (for the BepInEx 6 IL2CPP plugin), local-only build artifacts (`re_dump/`, `bin/`, `obj/`) excluded from Git.
4. **Reference Hygiene & Local Build Assets:**
   - Domain patterns from community tools (`AALC`) inform feature coverage (weekly bonus toggles, Floor-3 exit, multi-team rotation, Rest Bonus/Starlight, White Gossypium avoidance, shop/fusion/skill-replace options, solo/round-1 defense options), with zero code or proprietary assets copied.
   - Reference assets consulted during architecture design:
     - `MuvLuvAssist` desktop UI & bridge installer layout (`ui/app.py`, `ui/theme.py`, SVGs, `bridge_installer.py`)
     - Baseline Limbus BepInEx 6 speed plugin (`LimbusTimeProbe`)
     - Local IL2CPP metadata type dump (`il2cpp.cs`) and client architecture notes
     - Installed Steam client & generated IL2CPP interop DLLs: `D:\SteamLibrary\steamapps\common\Limbus Company\` (`BepInEx\interop\`, `LimbusCompany_Data\Assets\Resources_moved\Localize\en\`)

---

## 4. Approaches Considered

| Approach | Summary | Trade-Offs | Verdict |
|---|---|---|---|
| **Approach 1: Shared Direct Bridge Core + Two-Tier Brain** | Expand `LimbusTimeProbe` into a structured HTTP bridge exposing account, Mirror Dungeon graph/shop/event, UI, and full battle/part state + actions. Wire `Main` and `Mirror Dungeon` first on top of MasterDB IDs; keep `/battle/state` & `/battle/action` ready for future Railway tactical combat. | Slightly more upfront schema work on the bridge so combat/part state isn't an afterthought; **zero rewrites** when adding Luxcavation, Refraction Railway, Reflectorial, and Schemacraft later. | **Selected** |
| **Approach 2: Tactical Combat Solver First (Railway-First)** | Skip Mirror Dungeon automation initially and build a full turn-by-turn tactical solver/overlay for focused bosses like Refracted Yinglong. | Tackles the hardest combat problem first, but delivers zero relief on the 50-minute weekly Mirror Dungeon grind until a full dungeon/UI runner is built afterward. | Rejected |
| **Approach 3: Fast Mirror Dungeon Clicker First (UI-Only Bridge)** | Port `MuvLuvAssist`'s UI clicker + `WinRate`/`Damage` toggle only, treating focused combat and Railway as out-of-scope. | Fastest to a basic MD farmer, but shallow bridge schemas would require a major rewrite of perception and combat dispatch to support Railway or complex MD Hard bosses. | Rejected |

---

## 5. Deep MasterDB & Client Architecture Research

All class names, fields, enums, and files below were verified directly against `il2cpp.cs` (`52,565` types), `LimbusCompany_Data\Assets\Resources_moved\Localize\en\` (`2,406` JSON files), and the live `LimbusTimeProbe` runtime.

### 5.1 Live Account & Main Tab Surface (`UserDataManager.Instance`)

`UserDataManager : Singleton<UserDataManager>` holds the entire client-side mirror of the player's account in RAM — no Harmony capture hacks needed:

| Subsystem | Live Singleton / Field | Key Data Exposed |
|---|---|---|
| **Player & Enkephalin** | `UserDataManager.Instance.UserInfo` (`UserInfoData`) + `StaminaManager.Instance` | `_uid`, `_level`, `_stamina` (current Enkephalin), `StaminaSec` (next recovery timer), `_lastStaminaRecoverAt` |
| **Inventory / Currencies** | `UserDataManager.Instance.Items` (`UserItemData`) | Enkephalin Modules, Enkephalin Boxes, Lunacy (free/paid), Thread, EXP Tickets, Starlight |
| **Roster (Identities & EGOs)** | `UserDataManager.Instance.Personalities` & `.Egos` | Owned Personality IDs, levels, uptie (`gaksung`), owned EGO IDs, threadspin |
| **Formations (Teams)** | `UserDataManager.Instance.Formations` (`UserFormationListData`) | Exact team slots (`formationID`), team names, selected Sinners, deployment order, equipped EGOs |
| **Battle Pass & Missions** | `UserDataManager.Instance.BattlePass` (`UserBattlePassData`) & `.MissionData` | `Level`, `EXP`, `IsLimbus`, `Daily/Weekly/SeasonMissionUIDataList`, `RedDotData` (exact claimable indicator!) |
| **Mailbox** | `UserDataManager.Instance.Mailbox` (`UserMailboxData`) | `GetAllCollectableMailIds()` (exact count of claimable mail items) |
| **Attendance & Events** | `UserDataManager.Instance.AttendanceRewardData`, `.EventRewardStateData`, `.DailyDungeon` | Claimable daily attendance, event rewards, daily Luxcavation bonus states |
| **Mirror Dungeon Saves** | `UserDataManager.Instance.MirrorDungeonSaveDataManager` | `CurrentRunning` (`UserMirrorDungeonSaveData`), `IsRunningOrigin`, clear infos, history, start buff infos |
| **Railway Saves** | `UserDataManager.Instance.RailwayDungeonSet` | Saved Refraction Railway progress (for future Tab 4) |

#### Main Tab (`Tab 1: [Main]`) Feature Specification

1. **Enkephalin Exchange (`Enkephalin Exchange` card):**
   - **Module Conversion:** Reads live Enkephalin (`UserInfo.Stamina`) and max Enkephalin. Opens `PurchaseEnkephalinModulePopup` and converts Enkephalin into Enkephalin Modules (`20` Enkephalin per module) down to a user-configured **Reserve Enkephalin** floor (default `0`, i.e., convert all possible modules) or up to a configurable max modules per run.
   - **Optional Lunacy → Enkephalin Refill *(Off by Default)*:** Configurable `0..3` daily refills (default `0` / disabled). Explicitly labeled with a **Lunacy Safety** warning banner; inspects today's refill count before opening `ChargeEnkephalinByLunacyPanel` and stops strictly at the user's configured daily cap.
   - **Optional Enkephalin Box Usage *(Off by Default)*:** Disabled by default (`allow_enkephalin_box: false`), only used if user explicitly enables it with a minimum module threshold.

2. **Daily Routine Sequencer (`Daily Routine` card):**
   - Runs enabled stages sequentially with clean stop (`F9`) and pause (`F8`) checks between every step:
     1. **Enkephalin Exchange** (convert Enkephalin → Modules; optional guarded Lunacy refill)
     2. **Luxcavation** *(Coming Soon — greyed/disabled checkbox in v1, ready to light up in Tab 3)*
     3. **Mirror Dungeon** (runs the configured Mirror Dungeon queue/count from Tab 2)
     4. **Auto Claim Reward** (claims all enabled reward categories post-run)
   - Includes a live **Account & Daily Status** card (`Refresh Status` querying `GET /account`) showing: Enkephalin `cur/max`, Modules, Battle Pass Level & Red-Dot flags, Claimable Mail count, MD Weekly Bonuses remaining, and active MD run status (floor/node if mid-run).

3. **Auto Claim Reward (`Auto Claim Reward` card):**
   - Independently toggleable claim targets (only navigates to a screen if its live `UserDataManager` red-dot / count shows claimable items — skipping zero-work screens!):
     - **Battle Pass Missions** (`Daily` / `Weekly` / `Season` → `BattlePassUIPopup` Mission View → Claim All / `BattlePassMissionRewardAll`)
     - **Battle Pass Rewards & EX Levels** (`BattlePassUIPopup` Reward View → Claim All / `BattlePassRewardAll` + `BattlePassExLevelReward`)
     - **Mailbox** (`UserMailboxData.GetAllCollectableMailIds()` > 0 → Claim All / `UnsealMails`)
     - **Daily Attendance / Login Rewards** (`AttendanceRewardData` → Claim)
     - **Mirror Dungeon Achievement Rewards** (delegates to the MD Achievement claimer when `_achievementRedDot` is active)

---

### 5.2 Deep Mirror Dungeon Architecture (`Tab 2: [Mirror Dungeon]`)

Unlike `MuvLuvAssist`'s 10-node linear maze or AALC's screenshot/OCR heuristics, *Limbus Company*'s Mirror Dungeon (currently MD7/MD8 era: `EN_MirrorDungeonUI_8.json`, `EN_MirrorDungeonUI_8_Achievement.json`, `EN_DungeonStartBuffs_MD7.json`) is a rich multi-layer state machine whose entire runtime state is exposed cleanly through `UserMirrorDungeonSaveData` + `MirrorDungeonManager` + `DungeonUIManager`.

#### 5.2.1 End-to-End Lifecycle & `MIRROR_DUNGEON_PROCESS_TYPES`

```mermaid
flowchart TD
    Lobby["MainUIScene / Lobby"] --> Entrance["MirrorDungeonEntranceScrollUIPanel<br/>(Difficulty, Weekly Bonus, Achievements)"]
    Entrance -->|"Claim Achievements?"| Ach["MirrordungeonAchievementUIPopup<br/>(Reward Tab Claim All)"]
    Entrance -->|"Enter New / Resume"| Team["Formation Selection<br/>(UserFormationListData + Rest Bonus)"]
    Team --> StartBuff["Start Buffs / Grace of Stars<br/>(SelectStartBonus)"]
    StartBuff --> StartGift["Start EGO Gift Category + Observation<br/>(SelectStartEgoGiftAsCategory / SelectObservation_EgoGift)"]
    StartGift --> Theme["Theme Pack Selection<br/>(MirrorDungeonSelectThemeUIPanel)"]
    Theme --> Map["Floor DAG Map<br/>(MirrorDungeonManager + RandomDungeonMapInfo)"]

    Map -->|"BATTLE / HARD / AB / BOSS / HIDDEN"| Combat["BattleScene<br/>(StageController + AutoSelect / Clash Guard)"]
    Map -->|"EVENT / MIRROR_SELECT_EVENT"| Event["ChoiceEventController<br/>(Exact eventId lookup + Sin check)"]
    Map -->|"MIRROR_SHOP / SAVE"| Shop["MirrorDungeonShopUIController<br/>(Heal, Buy, Refresh, Enhance, Fuse, Sell, Skill Replace)"]

    Combat --> PostBattle["Post-Battle Processor Queue<br/>(RemainRewardEvents: BattleReward, EgoGift, EgoGiftWithEnemyBuff)"]
    Event --> Map
    Shop --> Map
    PostBattle -->|"Mid-Floor"| Map
    PostBattle -->|"Floor Boss Cleared"| FloorCheck{"Target Floor<br/>Reached?"}
    FloorCheck -->|"No (Next Floor)"| Theme
    FloorCheck -->|"Yes (Exit / Claim)"| Exit["MirrorDungeonClearUI<br/>(Weekly Bonus / Exit Reward / Loop)"]
```

All 14 processor states in `MIRROR_DUNGEON_PROCESS_TYPES` are recognized explicitly by reading `UserMirrorDungeonSaveData.currentInfo._RemainRewardEvents` and active panel visibility:
- **Core v1 Run States:** `SelectStartBonus` (`8`), `SelectStartEgoGiftAsCategory` (`1`), `SelectStartCharacter` (`2`), `SelectObservation_EgoGift` (`10`), `SelectThemeOfFloor` (`3`), `CheckStageReward_BattleReward` (`6`), `CheckStageReward_EgoGift` (`4`), `CheckStageReward_EgoGiftWithEnemyBuff` (`5`), `CheckStageReward_EgoGiftByStartBuff` (`13`).
- **v1 Floor Cap & Defensive Handling (Floors 3 / 5):** `AskEnterInfinityMirrorFloor` (`9`) and `AskEnterExtremeMirrorFloor` (`12`) are **always declined** in Prototype v1 so runs cleanly exit at Floor 3 (when early-exit is enabled) or Floor 5. `SelectConstraint` (`11`) and `RemoveEventBuff` (`7`) are handled defensively (safe lowest-risk fallback / pause) only if the user resumes an already-active Infinity/Extreme run manually.

#### 5.2.2 Team Selection, Rotation & Archetype Config (`[Team Selection]` sub-tab)

- **Direct RAM Sync:** Reads exact player formations from `UserDataManager.Instance.Formations` (`formationID`, name, Sinner IDs, deployment slots, and Rest Bonus / Starlight points per Sinner). No OCR or forced `【TEAM #1】` naming convention.
- **Multi-Team Rotation Queue:** Users can enable 1 or more teams in an ordered rotation queue (matching Limbus's Rest Bonus mechanic so Sinners recover Starlight between runs) or pin a single team.
- **Per-Team Profile:**
  - `formation_id` & deployment count / Sinner priority order (supports standard 6-Sinner, full-bench, or solo runs)
  - `primary_archetype` (`Burn`, `Bleed`, `Tremor`, `Rupture`, `Poise`, `Sinking`, `Charge`, `Slash`, `Pierce`, `Blunt`) + optional `secondary_archetype`
  - `combat_auto_mode`: `win_rate` (default) or `damage`
  - `round1_defense_for_solo`: optional Round-1 / N-turn defense toggle (for solo Evade/Counter setups)
  - `shop_profile`: references the shop/fusion/enhance/skill-replace strategy for this team
  - `re_formation_each_floor`: optional toggle to verify/restore deployment order between floors

#### 5.2.3 Starting Buffs, Starting EGO Gifts & Observation

- **Grace of Stars / Start Buffs (`EN_DungeonStartBuffs_MD7.json` / MD8):** Ordered priority list of start buff IDs (e.g., `ADDITIONAL_START_COST`, `ADDITIONAL_FLOOR_THEME_SLOT`, `ADDITIONAL_SHOP_EGO_GIFT_SLOT`, `FREE_SHOP_REFRESH_EGO_GIFT_ONCE`), spending available Starlight / Rest Bonus points automatically if enabled (`use_starlight_buffs: true/false`).
- **Starting EGO Gift Category:** Automatically selects the category matching `primary_archetype` (or explicit override) and picks the preferred starting gift pair by exact EGO Gift ID.
- **EGO Gift Observation (`DetectMirrorDungeonEgogiftByStarlight`):** Optional list of up to 3 EGO Gift IDs to observe at run start when Starlight allows (off by default).

#### 5.2.4 ID-Based Theme Pack Selection (`MirrorDungeonSelectThemeUIPanel`)

- **Why Direct Bridge Beats OCR:** `MirrorDungeonCurrentInfo._selectThemeData` & `RandomDungeonMapThemeFormat` provide exact integer IDs (`tid` / `tfid`, floor index `f`, previewed EGO gifts `egs` & upgraded gifts `upegs`, clear bonus `ch`) for every offered card pack — resolved to localized English names via `EN_MirrorDungeonTheme-*.json`.
- **Scoring Formula:**
  `pack_score = base_pack_weight(tid, difficulty) + event_pack_modifier + preview_gift_synergy_bonus(egs, primary_archetype, owned_gifts)`
- **Pack Weight Presets & Overrides:** Ships with sensible default weights per difficulty (`Normal` vs. `Hard`) that penalize notoriously slow/dangerous packs (e.g., high-cutscene or anti-Win-Rate bosses) and reward fast/synergistic packs. Fully editable in the UI (`Theme Pack Weights` editor).
- **Refresh Policy:** If the highest-scoring offered pack falls below `preferred_threshold` and free refreshes remain (`btn_refresh`), trigger refresh automatically before picking the best remaining pack. Floor-5 Event Pack mode supports `prefer`, `neutral`, or `avoid`.

#### 5.2.5 Exact DAG Floor Pathfinding (`RandomDungeonMapInfo` & `ENCOUNTER`)

This is where Mirror Dungeon differs fundamentally from `MuvLuvAssist`'s Maze Dive:

- **Live Graph Model:** `UserMirrorDungeonSaveData.dungeonMap.nodes` (`List<MirrorDungeonMapNodeInfo>`) provides the **complete floor graph** in RAM:
  - `floorNumber`, `sectorNumber`, `nodeId`, `RoomIndex`
  - `encounter` (`ENCOUNTER` enum — all 16 types):
    - Non-combat: `EVENT(3)`, `MIRROR_SELECT_EVENT(11)`, `MIRROR_SHOP(10)`, `SAVE(4)`, `STAIRS(12)`, `STORY(13)`
    - Standard combat: `BATTLE(1)`, `EVENT_BATTLE(7)`
    - High-risk combat: `HARD_BATTLE(2)`, `EVENT_HARD_BATTLE(8)`, `AB_BATTLE(5)`, `EVENT_AB_BATTLE(9)`, `HARD_AB_BATTLE(14)`, `HIDDEN_BATTLE(15)`
    - Floor end: `BOSS(6)`
  - `encounterId` (exact stage/event ID!) and `nextNodes` (`List<int>` adjacency edges).
  - Additional per-node UI metadata from `MirrorDungeonManager._nodeDictionary[nodeId]` (`MirrorDungeonNodeUI`): bonus Cost icon, EGO Gift drop rate icon (`_egoGiftIcon`), and clickable `btn_node`.
- **Optimal Path Solver (Backward Dynamic Programming on the DAG):**
  Because every Mirror Dungeon floor is a finite DAG flowing from `CurrentNode` (`sector 0`) to `BOSS` (`last sector`), we compute the exact highest-scoring complete path to the boss on every map decision:
  $$\text{DP}(u) = \text{Score}(u) + \max_{v \in \text{nextNodes}(u)} \text{DP}(v)$$
  where $\text{Score}(u)$ combines:
  1. **User-configurable Encounter Priority Weights** (default fast-farm profile: `EVENT` / `MIRROR_SELECT_EVENT` highest for speed & free gifts → `MIRROR_SHOP` when `Cost >= shop_min_cost` or party HP low → `BATTLE` → `HARD_BATTLE` → `AB_BATTLE` → `HARD_AB_BATTLE` → `HIDDEN_BATTLE` avoided unless opted in).
  2. **Dynamic Party-Health Adjustment:** If any Sinner is dead or average HP drops below `heal_hp_threshold` (e.g., `55%`), boost `MIRROR_SHOP` / `SAVE` node weights so the path naturally routes to a Rest Stop.
  3. **Gift/Cost Node Bonuses:** Small tie-breaker bonus for nodes carrying EGO Gift rate icons or bonus Cost when targeting a fusion/enhance build.
  4. **Clear Execution:** Clicks the exact chosen `MirrorDungeonNodeUI.btn_node` directly over the bridge (even if off-screen in the scroll rect — no camera dragging or blind keyboard Up-arrow needed!).

#### 5.2.6 Combat Execution & Clash Safety Guard (`StageController`)

- **Phase-Driven Loop:** Polls `GET /battle/state` (`StageController.Instance.Phase`):
  - `WAIT_COMMAND`:
    - If `combat_auto_mode == "win_rate"`, invokes `NewOperationAutoSelectManager.SetWinRateToggle(true)`; if `"damage"`, invokes `SetDamageToggle(true)`.
    - Optional **Clash Safety Guard** (configurable: `off` | `pause_on_fatal` | `defend_hopeless`): inspects the generated slot pairings from `/battle/state`; if an enemy attack threatens a lethal `IMPOSSIBLE` / `VERY_DISADVANTAGE` clash on a Hard MD boss, either pauses & notifies the user (`pause_on_fatal`) or toggles that Sinner's base Defense skill on the dashboard (`defend_hopeless`). Full programmatic EGO wheel casting and focused slot-to-enemy-part targeting are deferred to Tab 4 (*Refraction Railway*), which will extend the same `/battle/state` and `/battle/action` contract.
    - Triggers Battle Start cleanly once all actionable slots are chained.
  - `ABNORMALITY_CHOICE`: Delegates directly to the Choice Event Resolver using the live `eventId` and party Sin affinities.
  - `RUN_BATTLE` / `START_BATTLE`: Waits cleanly while `TimeManager` speed multiplier accelerates playback.
  - `END_STAGE`: Transitions cleanly into post-battle reward handling; detects defeat (`Defeat` / retry or retire per config: `retry_node`, `give_up_run`, or `pause_notify`).

#### 5.2.7 Choice Event Resolver (`ChoiceEventController`)

- Reads active `eventId` and option list from `ChoiceEventController` / `DungeonChoiceEventSaveData`.
- Resolves choices in priority order:
  1. **Curated MasterDB Event Rulebook (`data/md_events.yaml`):** Pre-indexed by `eventId` (generated offline from `EN_AbEvents_Mirror*.json` & `EN_ActionEvents_Mirror*.json`) mapping each event to preferred outcome (gain synergy EGO Gift > gain generic EGO Gift > gain Cost/Heal > skip harmful/cursed gifts like *White Gossypium* if `avoid_white_gossypium: true`).
  2. **Sin Check Calculator:** When an event option triggers a Sin advantage check (`ChoiceEventHintHandler`), evaluates the live party's Sin affinities and levels from `_DungeonUnitList` and selects the Sinner with the highest predicted pass rate (`Very High` > `High` > `Normal`).

#### 5.2.8 Rest Stop & Shop Strategy (`MirrorDungeonShopUIController`)

Reads `UserMirrorDungeonShopDataFormat_NEW` directly (`slots[]` with type `"eg"` / `"up"` / `"upt"` & `IsSoldOut`, `fre` free normal refreshes, `fkre` free keyword refreshes, current `_Cost`, and `_DungeonUnitList` HP/death):

Configurable ordered action pipeline inside every shop (per-team toggles):
1. **Heal / Revive (`do_not_heal` = false):** Revive any dead Sinner first; heal if average HP < threshold or any Sinner < critical HP%.
2. **Buy EGO Gifts (`do_not_buy` = false):** Purchase unowned gifts matching `primary_archetype` (or global tier-S staples like Cost/SP/Coin-power gifts) while respecting `cost_reserve` (or spending freely on Floor 5).
3. **Shop Refresh:** Spend `fre` (free normal refresh) and `fkre` (free keyword refresh targeting `primary_archetype`), plus optional paid refreshes capped by `max_normal_refresh` and `max_keyword_refresh`.
4. **Enhance EGO Gifts (`do_not_enhance` = false):** Upgrade owned `primary_archetype` Tier 3/4 gifts (`ReqPacket_UpgradeEgoGiftMirrorDungeon` via UI).
5. **Fuse / Combine EGO Gifts (`do_not_fuse` = false):** Uses live-synced `StaticDataManager` recipes (`EgoGiftCombine_Fixed`) and tier-score math (`EgoGiftCombineTierTable`) in two coordinated stages:
   - **Stage A — Fixed-Recipe Synthesis (Recipe Reservation):** Builds a recipe dependency graph for target `primary_archetype` Tier-4 fusion gifts from the cached MasterDB snapshot. Ingredient Gift IDs needed for an incomplete target recipe are automatically **reserved** across reward picks, shop buys, sells, and fusions; once all ingredients of a recipe are owned, executes the exact fixed combination first.
   - **Stage B — Tier-Score Keyword Rolling:** Combines remaining eligible gifts toward `primary_archetype` using `EgoGiftCombineTierTable`:
     - `system_only`: Protects all reserved recipe ingredients **and** all owned `primary_archetype` gifts; only sacrifices unreserved off-archetype gifts.
     - `aggressive`: Protects reserved recipe ingredients and Tier-4/core `primary_archetype` gifts, but allows sacrificing low-tier (Tier 1–2) non-recipe `primary_archetype` gifts alongside off-archetype gifts to chase Tier 3–4 upgrades.
     - `off`: Disables generic rolling (optionally still allowing fixed-recipe synthesis if enabled).
6. **Skill Replacement (`skill_replacement`):** Optionally swap Sinner Skill 1 → Skill 3 on priority Sinners when affordable (`"up"` slots).
7. **Sell (`do_not_sell` = true by default):** Optionally sell blacklisted or low-tier off-archetype gifts when short on Cost for a high-priority buy/enhance.
8. **Leave Shop** cleanly once no profitable actions remain.

#### 5.2.9 Post-Battle Rewards, EGO Gifts & Mounting Trials

- **Battle Reward Card (`MirrorDungeonBattleRewardPopup`):** Picks card by configurable priority (`EGO_GIFT` > `COST_EGOGIFT` > `COST` > `STARLIGHT` > `EGO_STOCK`).
- **EGO Gift Pick (`SelectEgoGiftPanel`):** Scores offered Gift IDs using offline MasterDB metadata (archetype match, tier 1–4, fusion recipe ingredient value, blacklist penalty for unwanted gifts like *White Gossypium*).
- **Mounting Trials (`SelectEgoGiftWithEnemyBuffPanel`):** Scores each `(EgoGift, EnemyBuff)` pair as `gift_value - enemy_buff_penalty` (penalizing dangerous Mounting Trials such as `+Clash Power`, `+Coin Power`, `+Final Power`, or `+Offense Level` over harmless `+Max HP` / `+Defense Level` trials).

#### 5.2.10 Achievement Reward Claim (`[Achievement Reward Claim]` sub-tab)

- Inspects `MirrorDungeonEntranceScrollUIPanel._achievementRedDot` and `MirrordungeonAchievementUIPopup` (`_currentLevelText`, `_maxLevelText`, `_rewardRedDot`).
- When claimable rewards exist, opens `_achievementBtn` → switches to `_rewardPageBtn` → clicks claimable reward buttons / Claim All → dismisses reward modal → closes popup.
- **Hard Guardrail:** Never interacts with `btn_purchaseLevel` (paid Lunacy achievement level skip).
- Displays live Achievement Level (`cur / max`), progress bar text, and claimable status inside Tab 2 (`Mirror Dungeon → Achievements`).

---

### 5.3 Future Tabs (`Coming Soon` Placeholders)

All four future tabs are wired in the left navigation rail (`NavPlaceholderBtn`) and `QStackedWidget` from Prototype v1 with clear roadmap cards describing what will unlock in each:

- **Tab 3 — `Luxcavation (Coming Soon)`:** EXP (`EXP_DUNGEON`) and Thread (`THREAD_DUNGEON`) Luxcavations with built-in server Skip (`HttpSkipExpDungeonCommand` / `HttpSkipThreadDungeonCommand`) vs. manual combat, day-of-week team routing, and Daily Routine integration.
- **Tab 4 — `Refraction Railway (Coming Soon)`:** Tactical focused-encounter combat solver & boss co-pilot over `/battle/state` and `/battle/action` (slot-to-slot targeting, EGO/Sin economy, clash rescue, and structured boss rulebooks such as *Refracted Yinglong* in Railway 6).
- **Tab 5 — `Reflectorial (Coming Soon)`:** Dedicated slot for Reflectorial mode automation once mapped and scoped.
- **Tab 6 — `Schemacraft (Coming Soon)`:** Automation & choice advisor for Schemacraft (`EN_SchemaCraftChoice.json` / `Limtochess` / Schema system).

---

## 6. Direct Bridge Expansion Contract (`LimbudBridge`)

Extends the existing `plugin/LimbusTimeProbe` BepInEx 6 IL2CPP plugin (`127.0.0.1:8767`) in-place (renamed/packaged as `LimbudBridge`, preserving backwards compatibility with `LimbusTimeProbe`'s `/health` and `/speed` endpoints):

| Endpoint | Method | Backing Game Surface | Purpose |
|---|---|---|---|
| `/health` | `GET` | `SceneManager`, `TimeManager`, `SpeedController`, `SpeedHackDetector`, `EventSystem` | Liveness, active scene, speed state, ACTk safety telemetry |
| `/account` | `GET` | `UserDataManager.Instance`, `StaminaManager.Instance` | Enkephalin, Modules, Boxes, Lunacy, BP level & red dots, claimable mail count, MD weekly bonus & achievement red dot |
| `/roster` | `GET` | `UserDataManager.Instance.Personalities`, `.Egos`, `.Formations` | Full owned Identities, levels, upties, EGOs, threadspins, and saved Formations (teams + order) |
| `/static/mirror` | `GET` | `StaticDataManager.Instance` | *(Designer Call)* Exports structured static tables (EGO Gift tiers/keywords, fixed combine recipes & tier tables, Theme Pack floor pools, Start Buffs, Choice Events, Mounting Trials) to populate/refresh `cache/masterdb_snapshot.json` |
| `/ui` | `GET` | `EventSystem`, active `UIPanel` / `PopupPanel`, `UnityEngine.UI.Button`, `UIButton` | Active screen/panel identifiers, interactable button paths/texts/bounds |
| `/mirror/state` | `GET` | `UserMirrorDungeonSaveData`, `MirrorDungeonManager`, `DungeonUIManager`, `ChoiceEventController`, `MirrorDungeonShopUIController`, `MirrorDungeonSelectThemeUIPanel` | Exact processor state, floor DAG (`nodes`, `nextNodes`, `ENCOUNTER`, `encounterId`), current node, Cost, owned EGO gifts, Sinner HP/SP, active theme packs, shop slots/refreshes, active event options, pending rewards |
| `/battle/state` | `GET` | `StageController.Instance`, `BattleObjectManager.Instance`, `SinManager.Instance`, `NewOperationController` | `STAGE_PHASE`, round/wave, `STAGE_BATTLE_TYPE`, every ally & enemy **part** (ID, HP, Shield, SP, Stagger, buffs/stacks), queued enemy skills/targets, available ally skills/EGOs, current clash winrate predictions (`WINRATE_SECTION`), Sin stock |
| `/speed` | `POST` | `SpeedController` → `TimeManager._timeCoefficient` | Set/reset global timescale (`1.0x–10.0x`), safe against `SpeedHackDetector` |
| `/ui/click` & `/ui/click_button` | `POST` | `EventSystem.current` + `ExecuteEvents` + `UIButton._onClick` | True background clicking by hierarchy path, text, or screen coords without stealing focus |
| `/battle/auto` | `POST` | `NewOperationAutoSelectManager` + Battle Start button | Trigger `SetWinRateToggle(true)` / `SetDamageToggle(true)` and/or Start Battle |
| `/battle/action` | `POST` | `NewOperationController` slot controls | **v1:** Toggle a Sinner's base Defense skill (`defend_hopeless`). **v2 (Tab 4 Railway):** Extended on the same endpoint schema for EGO wheel selection and focused slot-to-enemy-part targeting |

---

## 7. Desktop UI Design & Yellow / Red / Black Limbus Theme

### 7.1 Layout Architecture (Ported from Latest `MuvLuvAssist`)

Preserves the proven 3-column *Crisp Tactical Glass* architecture from `MuvLuvAssist/src/muvluv_assist/ui/app.py` and `theme.py`:
- **Window:** Frameless translucent `GlassContainer` (`DEFAULT_WINDOW_SIZE = (980, 620)`, `MIN_WINDOW_SIZE = (860, 520)` — slightly wider than MuvLuv's `960x600` to comfortably fit 7 tabs + Mirror Dungeon sub-tabs), draggable `HeaderBar` (`30px`) with title `LimbudAssist v0.1.0`, minimize/close buttons, and `QSizeGrip`.
- **Left Navigation Rail (`NAV_WIDTH = 148px`):**
  - Active tabs (`NavButton`): `Main`, `Mirror Dungeon`, `Settings`
  - Placeholder tabs (`NavPlaceholderBtn`, dimmed with subtle tag): `Luxcavation`, `Refraction Railway`, `Reflectorial`, `Schemacraft`
  - Optional mascot/emblem overlay support at bottom-left (same `MASCOT_OPACITY` pattern, gracefully omitted if no image asset is provided).
- **Center Panel (`QStackedWidget` of `QScrollArea` pages):**
  - Compact `SectionCard` boxes (`make_section_card`) with uppercase gold `SectionTitle` headers.
  - Sub-tab pill strips (reusing `MuvLuvAssist`'s `TuneUpTabBtn` / `TuneUpSubTabBtn` pattern) inside **Main** and **Mirror Dungeon** so complex settings stay scannable instead of becoming an endless vertical scroll!
  - Reusable `PriorityListEditor` (checkable, up/down reorderable list) for Theme Pack Weights, Encounter Path Priorities, Start Buffs, and Team Rotation Queue.
- **Right Log Panel (`LOG_WIDTH = 252px`):**
  - Live `PanelStatus` pill (e.g., `IDLE`, `MD F3 N12 · COMBAT`, `PAUSED`, `BRIDGE OFFLINE`).
  - Context-aware primary Start button (`Start Daily Routine` on Main, `Start Mirror Dungeon` on Mirror Dungeon), Pause (`F8`), and crimson Stop (`F9`) controls.
  - Monospace live status `LogText` (`QPlainTextEdit`, source-tagged `[Bridge]`, `[MD]`, `[Shop]`, `[Event]`, `[Combat]`, `[Main]`).

### 7.2 Visual Sketch — Window & Active Tabs

```text
+---------------------------------------------------------------------------------------------------+
| LIMBUDASSIST v0.1.0  ·  [BRIDGE: OK · 2.5x · ACTk SAFE]                                    [_][X] |
+-----------------+-------------------------------------------------------+-------------------------+
| [|] Main        |  [ Overview & Daily ]  [ Enkephalin ]  [ Auto Claim ] | LIVE STATUS             |
|     Mirror Dun. | ----------------------------------------------------- | [ IDLE · MainUIScene  ] |
|   · Luxcavation |  +- ACCOUNT & DAILY STATUS -------------------------+ |                         |
|   · Railway     |  | Enkephalin: 142/148  | Modules: 38  | Lunacy: -- | | [19:14:00] Bridge OK    |
|   · Reflectorial|  | BP Lv.124 [3 Ready]  | Mail: 2      | MD Bonus:3 | | [19:14:01] Account sync |
|   · Schemacraft |  |                          [ Refresh Status ]      | |   Enk 142/148, Mod 38   |
|     Settings    |  +--------------------------------------------------+ |   BP 3 missions ready   |
|                 |  +- DAILY ROUTINE SEQUENCER ------------------------+ |                         |
|                 |  | [x] 1. Enkephalin Exchange (Reserve: 0)          | |                         |
|                 |  | [ ] 2. Luxcavation (Coming Soon)                 | |                         |
|                 |  | [x] 3. Mirror Dungeon (1 run · Normal)           | |                         |
|                 |  | [x] 4. Auto Claim Rewards (BP / Mail / MD Ach.)  | |                         |
|                 |  +--------------------------------------------------+ |                         |
|                 |                                                       | +---------------------+ |
|                 |  (On Mirror Dungeon tab, sub-tabs switch between:     | | START DAILY ROUTINE | |
|                 |   [Run & Path] [Teams] [Theme & Shop] [Achievements]) | +---------------------+ |
|                 |                                                       | [ Pause F8 ] [Stop F9 ] |
+-----------------+-------------------------------------------------------+-------------------------+
```

#### Tab 1 (`Main`) Sub-Tabs
1. **Daily Routine:** Ordered sequencer checkboxes + live Account & Daily Status card (`Refresh Status`).
2. **Enkephalin Exchange:** Auto-convert Modules toggle, Reserve Enkephalin spinbox, Max Modules cap, and Lunacy Safety card (Lunacy Refill `0..3` default `0`, Enkephalin Box default `off`).
3. **Auto Claim Reward:** Checkboxes for Battle Pass Missions, Battle Pass Rewards & EX Levels, Mailbox, Daily Attendance, and MD Achievements + one-click `Claim Enabled Rewards Now` action.

#### Tab 2 (`Mirror Dungeon`) Sub-Tabs
1. **Run & Path:** Difficulty (`Normal` / `Hard`), Run Count (`1..N` or `Infinite`), Weekly Bonus mode (`Auto` / `Single` / `None`), Floor-3 Early Exit toggle, Combat Auto mode (`Win-Rate` / `Damage`), Clash Safety Guard (`Off` / `Pause on Fatal` / `Defend Hopeless`), and `PriorityListEditor` for DAG Encounter Weights (`Event`, `Shop`, `Battle`, `Hard Battle`, `Abnormality`, `Hidden`).
2. **Team Selection:** `Sync Formations from Game` button (populates directly from `/roster`), multi-team rotation `PriorityListEditor`, per-team Archetype selector (`Burn`..`Blunt`), secondary archetype, deployment count/order, solo Round-1 defense toggle.
3. **Theme, Start & Shop:** Start Buff (`Grace of Stars`) priority list, Starting Gift & Observation selector, Theme Pack Weight editor (searchable list populated from MasterDB IDs, Normal/Hard switch, Preferred Threshold, Floor-5 Event Pack policy), Shop strategy checkboxes (Heal HP%, Buy, Refresh caps, Enhance, Fuse mode, Skill Replace, Sell, Cost Reserve), and `Avoid White Gossypium` / Mounting Trial penalty presets.
4. **Achievement Reward Claim:** Live MD Achievement Level & progress bar (from Bridge), Claimable red-dot indicator, `Auto-Claim After Run` toggle, and one-click `Claim MD Achievements Now` button (strictly excluding paid level purchase).

### 7.3 Limbus Company Palette Tokens (Yellow, Red, Black)

Replaces `MuvLuvAssist`'s sky-blue/cyan QSS tokens in `theme.py` while keeping identical structural selectors, font (`"Cascadia Mono", "Consolas", monospace`), spacing, and crisp readability:

| Role | Hex / RGBA | Usage |
|---|---|---|
| **Obsidian Glass (Base)** | `rgba(14, 14, 17, 224)` (`#0E0E11`) | `GlassContainer` background |
| **Deep Void Rail** | `rgba(9, 9, 12, 215)` (`#09090C`) | `HeaderBar`, `NavPanel`, `LogPanel` backdrop |
| **Charcoal Card Surface** | `rgba(24, 24, 29, 205)` (`#18181D`) | `SectionCard`, secondary buttons |
| **Recessed Input Well** | `rgba(17, 17, 21, 240)` (`#111115`) | `QLineEdit`, `QComboBox`, `QSpinBox`, `QListWidget`, `LogText` |
| **Limbus Gold (Primary Accent)** | `#F2B705` (hover `#FFD23F`, muted `rgba(242, 183, 5, 36)`) | Active `NavButton` border & glow, `SectionTitle`, checked checkboxes/radios, focus borders, active sub-tab underline, **`ActionPrimary` button fill (with `#0B0B0D` bold dark text)** |
| **Sin Crimson (Danger / Secondary Accent)** | `#C81D25` (hover `#E02831`, border `#8C141A`, tint `rgba(200, 29, 37, 46)`) | **`ActionDanger` (Stop button)**, window close hover, Hard/Extreme MD indicators, Lunacy/ACTk warning pills |
| **Primary Text** | `#F2EFE9` (warm bone white) | Body labels, active nav text, inputs |
| **Secondary / Muted Text** | `#B5AFA4` / `#7C766D` | Inactive nav items, `MutedHint`, `Coming Soon` tabs |
| **Borders & Hairlines** | `rgba(242, 183, 5, 78)` (container) / `rgba(242, 183, 5, 38)` (cards/hairlines) | Crisp gold-tinted tactical framing on black |
| **SVG Icons** | Re-tinted `check.svg` (`#0B0B0D` on gold), `chevron_down.svg` / `chevron_up.svg` (`#F2B705`) | Crisp contrast inside dark inputs and gold indicators |

---

## 8. What's Left to the Builder

The following implementation details are intentionally left to the planning and build phase (not over-specified here):
- Exact Python package layout under `src/limbud_assist/` (following `MuvLuvAssist`'s clean separation: `config.py`, `logging_setup.py`, `paths.py`, `bridge/`, `masterdb/`, `main_tasks/`, `mirror/`, `ui/`, `bridge_plugin/`).
- YAML schema field naming and schema migration/versioning for `config.yaml`, `md_events.yaml`, and `md_theme_weights.yaml`.
- Exact polling intervals, transition settle timings, HTTP timeouts, and retry/stall watchdog thresholds.
- Unit & integration test suite design (offline JSON/fixture tests for DAG pathfinding, theme/gift/Mounting-Trial scoring, shop strategy, UI widget state round-trips, and mock HTTP bridge tests).
- Exact git repo initialization & push workflow to `https://github.com/leydddddd/LimbudAssist.git` once implementation begins.
