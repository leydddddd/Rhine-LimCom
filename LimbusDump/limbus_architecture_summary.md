# Limbus Company — Client Architecture & Six Degrees IDA Mapping Summary

> **Scope:** Read-only static software architecture analysis of the Windows PC client (`GameAssembly.dll` + Unity 6 v39 `global-metadata.dat` via streaming `il2cpp.cs` overlay) performed with **Six Degrees IDA** + **IDA Pro 9.0**.

---

## 1. Binary & Runtime Profile

| Property | Observed Value |
|---|---|
| **Engine / Runtime** | Unity 6 (`IL2CPP`, metadata v39.0) |
| **Main Code Binary** | `GameAssembly.dll` — **175.7 MB** (`PE32+`, x86-64, base `0x180000000`) |
| **Metadata File** | `LimbusCompany_Data\il2cpp_data\Metadata\global-metadata.dat` — **52.2 MB** (unencrypted) |
| **Total IDA Functions** | **387,942** (`.text`: 8.9 MB · `il2cpp` game segment: **123.2 MB**) |
| **Total C# Types** | **52,565** across Unity, .NET, and game namespaces |
| **Overlay Loaded** | `il2cpp.cs` (59.6 MB) → **192,350** C# methods mapped in RAM in ~7.0s |
| **Native Plugins** | `CommonLib.dll`, `fmodstudio.dll`, `lib_burst_generated.dll`, `resonanceaudio.dll`, `steam_api64.dll` |
| **Client Integrity** | No kernel anti-cheat driver; embeds **CodeStage Anti-Cheat Toolkit (ACTk)** (`ObscuredCheatingDetector`) in-process, backed by server-authoritative HTTP APIs |

---

## 2. High-Level Client vs. Server Architecture

```mermaid
flowchart LR
    subgraph Client ["Limbus Company PC Client (Unity 6 / IL2CPP)"]
        UI["UI & Presentation<br/>MainUI (2,959) · BattleUI (6,821)<br/>StorySystem (618) · FMOD Audio"]
        Sim["Local Simulation & Game Modes<br/>Battle (614) · Dungeon (760)<br/>RPGSystem (1,965) · Limtochess (1,311)"]
        Data["Static Data Pipeline<br/>StaticDataManager · CustomScriptableObject<br/>Addressables / JSON Static Tables"]
        Log["Telemetry & Integrity<br/>BattleLogSet · BattleStatistics<br/>CodeStage (ACTk)"]
        Net["HTTP API Layer<br/>HttpApiRequester · HttpApiSchema<br/>245 ReqPacket_* / 241 ResPacket_*"]
    end

    subgraph Server ["Authoritative Backend Server (HTTPS / JSON)"]
        Auth["Auth / Steam / Session Sync"]
        Econ["Economy / Gacha / Shop / IAP"]
        Prog["Progression / Dungeon / Rewards"]
        Val["Battle & Reward Validation"]
    end

    UI --> Sim
    Data --> Sim
    Sim --> Log
    Sim --> Net
    Log --> Net
    Net <-->|"HTTPS JSON Packets"| Server
```

### Namespace Distribution (Top Game & Engine Subsystems)
| Top-Level Namespace | Type Count | Role |
|---|---:|---|
| `UnityEngine` / `Unity` | 13,106 | Unity 6 engine, rendering, physics, Burst, Addressables |
| `System` / `Cysharp` / `Newtonsoft` | 8,579 | .NET BCL, UniTask async runtime, JSON serialization |
| `BattleUI` / `Battle` / `BattleStatistics` | 7,436 | Combat UI, `BattleUnitModel` hierarchy, `CoinModel`, damage/log pipelines |
| `MainUI` | 2,959 | Lobby, menus, banners, attendance, roster & store UI |
| `RPGSystem` | 1,965 | Story/chapter RPG mode systems & `RpgStaticDataManager` |
| `Server` | 1,944 | `HttpApiRequester`, `HttpApiSchema`, `ReqPacket_*` / `ResPacket_*` models |
| `LimbusCompany` | 1,501 | Core game controllers, `BattleLibrary`, `DataProvider`, `AddressableLibs` |
| `Limtochess` | 1,311 | Event/minigame board-battler mode |
| `Dungeon` | 760 | Mirror Dungeon, Railway, Encounter maps, Dungeon Shop, EGO Gifts |
| `StorySystem` / `SD` | 1,218 | Visual-novel story playback, SD character animations & camera cues |

---

## 3. Client↔Server Protocol Surface (`245 ReqPacket_*` / `241 ResPacket_*`)

All persistent account state, rewards, purchases, and progression are mediated through structured HTTP request/response pairs (`HttpApiRequester` + async state machines like `_PostWebRequest_d__24`):

| Server API Category | Endpoint Count | Representative `ReqPacket_*` Endpoints |
|---|---:|---|
| **Dungeon / Mirror / Railway** | 100 | `AcquireMirrorDungeonBattleReward`, `AcquireMirrorDungeonExitReward`, `AcquireRailwayDungeonReward`, `AcquireRewardEgoGiftsMirrorDungeon` |
| **Mode-Specific / Save / Misc** | 64 | `Chapter10RPGGetSaveData`, `Chapter10RPGGetGameStatus`, `CancelSecession`, etc. |
| **Battle / Stage / BattlePass** | 19 | `BattleLog`, `BattlePassReward`, `BattlePassMissionReward`, `BattlePassExLevelReward` |
| **Gacha / Shop / Steam IAP** | 19 | `InitPurchaseAsSteam`, `FinalizePurchaseAsSteam`, `GetGachaLogAll`, `ClaimClosedGachaRewards` |
| **Rewards / Events / Mail** | 13 | `AcquireAttendanceReward`, `AcquireMissionRewards`, `ClaimEventReward`, `AcquireHellsChickenReward` |
| **Social / Friends / Profile** | 12 | `FindFriend`, `AcceptReceivedFriendRequest`, `GetFriendSupportPersonalities` |
| **Account / Auth / Sync** | 11 | `CheckClientVersion`, `FetchLatestSynchronousData`, `GetDailyLoginState`, `GetSteamWalletCurrency` |
| **Roster / Identity / EGO** | 7 | `PersonalityGacksungWithItems`, `EgoGacksungWithItems`, `UpdateFormation`, `CreatePersonalitySkin` |

**Architectural Takeaway:**
- **Server-owned:** Currency/Lunacy, gacha outcomes, Steam IAP finalization, reward grants, dungeon exits/rewards, roster upgrades, and save synchronization.
- **Client-owned:** Static JSON/Addressable table loading, UI/rendering/audio, turn-by-turn combat & dungeon simulation, and structured `BattleLogSet` reporting back to the server.

---

## 4. Six Degrees IDA Live Hop Traces (Verified in IDA Pro)

### 4.1 Whole-Binary Reverse Six Degrees (Stage 2)
- **Runtime:** **1.94s** across all 387,942 functions (147 seeds → 153 mapped functions, 44 inside `il2cpp`, **30 solved locally at \$0 AI cost**).
- Key auto-mapped runtime anchors:
  - `0x180002470` → `sd_file_DeleteFileW_180002470` (*File I/O*, **HIGH**)
  - `0x1800023F0` → `sd_file_EventWrite_1800023F0` (*File I/O*, **HIGH**)
  - `0x180802780` → `sd_net_freeaddrinfo_180802780` (*Networking*, **HIGH**)
  - `0x180801180` → `Baselib_DynamicLibrary_*` (*Dynamic library loader*, **HIGH**)

### 4.2 Pillar 1 — Static Data & Master Table Loader (`StaticDataManager.LoadStaticData`, `0x181B72580`)
- **Six Degrees Result (1.76s):** **HIGH confidence** (`File / Storage I/O 60.3%`, 22 nodes, 34 edges)
- **Hop-1 Callees:** `StaticDataManager.LoadIStaticDataLoader` (`0x181B725E0`), which feeds `StaticDataManager.LoadStaticDataFromJsonFile` (`0x181B728B0`, 16.9 KB)
- **Confirmed Pseudocode Behavior:** Marks the manager loaded flag at `*(a1 + 0x548) = 1`, instantiates the loader object, and delegates JSON static table deserialization across `CustomScriptableObject` / `*StaticDataList` tables (`AbnormalityStaticData`, `AttendanceRewardStaticData`, `BannerStaticData`, etc.).

### 4.3 Pillar 2 — Battle Unit Damage Pipeline (`BattleUnitModel_Assistant.ChangeTakeDamage`, `0x181898A70`)
- **Six Degrees Result (0.35s):** **HIGH confidence** (`Gameplay / Entity State 100.0%`, 13 nodes, 21 edges)
- **Key Hierarchy Discovered:** `BattleUnitModel` splits into `_Player`, `_Ally`, `_Enemy`, `_Abnormality`, `_Abnormality_Part`, `_Assistant`, and `_Opponent`.
- **Shared Offsets:** `+0x10`, `+0x18`, `+0x1B0`, `+0x3C8`, `+0x3D0`
- **Confirmed Pseudocode Behavior:** Invokes base `ChangeTakeDamage` (`0x18185C410`), then dispatches to an observer/handler pointer at `*(a1 + 0x1A8)` via vtable slot `+0x3C8`.

### 4.4 Pillar 3 — Battle Telemetry & Logging (`BattleLogSet.AddDamageLog`, `0x181DF8640`)
- **Six Degrees Result (1.19s):** **HIGH confidence** (`Gameplay / Entity State 44.1%` · `UI / Logging / Text 29.4%`, 25 nodes, 29 edges)
- **Companion Methods Mapped:** `BattleLogSet.SetBefore` (`0x181DF7D20`), `StartTurn` (`0x181DF82D0`), `SetSkillLog` (`0x181DF8440`), `SetEgoStock` (`0x181DF8540`).
- **Role:** Captures structured per-turn actions, skills, EGO resources, and damage events for battle UI, statistics, and `ReqPacket_BattleLog` reporting.

### 4.5 Pillar 4 — Dungeon / EGO Gift Subsystem (`Set.GetEgoGifts`, `0x181F2A8E0`)
- **Six Degrees Result (0.88s):** **MEDIUM confidence** (25 nodes, 36 edges)
- **Overlay Hunt Convergence:** `Set.GetAllyEgoGifts` (`0x181F2A8C0`), `Set.GetEnemyEgoGifts` (`0x181F2A8D0`), `Set.GetEgoGifts` (`0x181F2A8E0`), and hop-1 `__c__DisplayClass52_0.AcquiredEgoGift` (`0x1815E82C0`).
- **Shared Offsets / Globals:** `+0x10`, `+0x18`, `+0x1C`, `+0x20`, `+0x135`; shared runtime globals `dword_189EEB430`, `qword_189F20420`.

### 4.6 Pillar 5 — Async HTTP API State Machine (`_PostWebRequest_d__24`, `0x182B6FBD0`)
- **Six Degrees Result (0.64s):** **MEDIUM confidence** (25 nodes, 30 edges)
- **Role:** Unity/C# compiler-generated `IEnumerator`/async state machine (`state == -3 || state == 1` disposal path) driving `HttpApiRequester` JSON requests to the backend server.

---

## 5. Summary of Tool Performance on a 175.7 MB / 387k-Function Binary

- **Total time to map 5 core subsystems + whole-binary Reverse Six Degrees:** **< 7 seconds** once the streaming `il2cpp.cs` overlay is in memory.
- **AI tokens spent:** **0** (all domain classification, hop maps, shared offsets, and shared globals were resolved locally).
- **Main static boundary:** Virtual/interface dispatch (such as `*(a1 + 0x1A8)` vtable `+0x3C8` in `ChangeTakeDamage`) and server-side business logic remain outside static client call graphs by design.

---

## 6. Deep-Dive Audit: What *Is* Pullable vs. What *Is Not* Pullable

### Directly Pullable (100% Static, Unencrypted, High-Value Data)
1. **Complete Game Taxonomy & Combat Rules (`il2cpp.cs` + `GameAssembly.dll`):**
   - `BUFF_UNIQUE_KEYWORD`: **2,202** buff/debuff/status IDs (`Enhancement`, `Agility`, `Endurance`, `Charge`, `EgoErode`, etc.)
   - `ATTRIBUTE_TYPE` / `ATTRIBUTE_TYPE_FORSERVER`: All Sin affinities (`CRIMSON`/`CR`, `SCARLET`/`SC`, `AMBER`/`AM`, `SHAMROCK`/`SH`, `AZURE`/`AZ`, `INDIGO`/`IN`, `VIOLET`/`VI`, `WHITE`/`WH`)
   - `ATK_BEHAVIOUR`: `SLASH`, `PENETRATE`, `HIT`
   - `ENTER_STAGE_TYPE`: All **21** stage/dungeon modes (`NORMAL_BATTLE`, `MIRROR_DUNGEON`, `EXP_DUNGEON`, `THREAD_DUNGEON`, etc.)
   - Exact client-side combat formulas, skill/coin evaluation, damage modifiers, and `BattleLogSet` structure via IDA decompilation.
2. **Full Localization & Story Text (`LimbusCompany_Data\Assets\Resources_moved\Localize\`):**
   - **2,406 plaintext JSON files** in `Localize\en` alone (plus `jp` and `kr`): Story dialogue, Abnormality logs/events, EGO & Identity voice lines, Announcer lines, BGM lyrics, and RPGSystem text.
3. **Complete Client↔Server API Contract (`Server` namespace):**
   - All **245 `ReqPacket_*`** and **241 `ResPacket_*`** request/response schemas and field layouts.
4. **Packaged Assets & Static Tables (`StreamingAssets\aa\` & `resources.assets`):**
   - Unity Addressables catalog (`catalog.bin`, `settings.json`, `s20261126_*` bundles) and FMOD sound banks (`StreamingAssets\Assets\Sound\FMODBuilds`).

### Not Pullable Statically (Hard Boundaries)
1. **Server-Side Logic & Authoritative State:** Gacha RNG/drop tables, server-side reward calculation, account balances/Lunacy, battle-result verification rules, and unreleased server-gated content never ship inside the client binary.
2. **Dynamic / Remote Catalog Data:** Remote Addressable bundles or live event configs fetched at runtime from the server (`RemoteLocalizeFile...`) only appear once downloaded into cache.
3. **Cold `idautils.Strings()` Scan Limitation Noted:** On a 175.7 MB PE binary where IDA hasn't pre-built its string cache (`strings_cache_ready: false`), invoking `idautils.Strings()` cold stalls IDA's main thread — confirming that keeping `scan_strings=False` when an overlay is loaded is the right design for large binaries.

### Final Judgment
- **For wiki/lore/data-mining, combat-mechanics documentation, or building an assistant/calculator (like a damage/status/team-builder):** **Extremely rich** — virtually all combat mechanics, 2,202 status keywords, 2,406+ localized JSON text files, and static data schemas are cleanly pullable offline.
- **For anything involving server-authoritative economy, gacha, or live progression:** **Hard-stopped at the HTTP API boundary** (`HttpApiRequester` + `ReqPacket_*`), as expected for a properly designed live-service game.

