
> Convention: RVAs are `VA - 0x180000000`. "Dump" = `LimbusDump\cs\il2cpp.cs` (line refs are into that file).
> Terminology: author framing vocabulary follows `TERMINOLOGY_MAP.md`; target identifiers (class/method/packet names, RVAs, dump line refs) stay verbatim.

## 1. Objective & Constraints

- **Objective:** 
(A) Inspect & summary of the Limbus Company Windows PC client — **DONE (see §2.1)**. 
(B) Feasibility of battle logs + feature selection — **DONE:** damage pipeline + HP write path + ObscuredInt closed (§2.3–2.5), server-verifiability closed (§2.4), per-round `ba` snapshot invariant + `BattleUnitModel` vtable closed (§2.7). **Final verdict (§2.7d): time-scale-only (≈×2) is the minimal feature; HP/MP/damage/round mutations require full log sanitization.**
- **Target:** Unity 6 / IL2CPP, `GameAssembly.dll` (PE32+, x86-64, imagebase `0x180000000`, 175.7 MB, 387,942 functions, 52,565 C# types) + `global-metadata.dat` (v39, unencrypted).
- **Constraints:**
  - Strictly **read-only** static analysis. No patching/hooks.
  - Ignore "SixDegrees" / "six-degrees" naming as a *methodology*; it is not the subject.
  - Six Degrees IDA (IDA Pro 9.0) for hop maps / xref audits; **IDA MCP live at `http://127.0.0.1:13337/`** — must be registered in the agent session's toolset before use (loopback fetches blocked from plain web tools).
  - Prior verified artifacts (reuse, do NOT re-trace): `actk_boundary_map.md`, `timemanager_and_boot_map.md`, `LimbusDump\limbus_architecture_summary.md`, 8 `six_degrees_*.json` bundles in repo root.
  
## 2. Verified Findings

### 2.1 TASK 1 (double-anchored: prior IDA xref/decompilation + direct dump re-verification)

**Stack:** In-process only, **no kernel driver**. Two layers:
- **CodeStage Integrated v2023.2.2** (dump L13617; 113 types under `CodeStage.AntiCheat.*`).
- **Custom game layer:** `Security` + `SecurityLibrary` namespaces.

**(a) Boot integrity gate** — `GlobalGameManager.Awake()` (RVA `0x169F460`, dump L379049; class at L378607):
```csharp
if (!Application.genuine && !Application.genuineCheckAvailable) Application.Quit();

```
Quits only when **both** false (disassembly-verified, `timemanager_and_boot_map.md` §2.1; `Application.Quit` RVA `0x776D640`). Only hard kill (Unity/Steam genuine check).


**(b) `SpeedHackDetector` (ACTk) — the ONE ACTIVE DETECTOR.**
- Dump: L886125-886174. Tunables at `+0x58..+0x64` (`interval`, `threshold`, `maxFalsePositives`, `coolDown`), `UseDsp` at `+0x68`, per-clock `previous*Ticks` at `+0x70..+0x88`.
- **Scene-hosted:** MonoBehaviour on GameObject `EncryptManager` in **LoginScene (`level1`)** and **StoryDungeon (`level5`)**; serialized `detectionEvent → GlobalGameManager.OnSpeedHackDetected`, `interval=1.0f`, `threshold=0.2f`, `maxFalsePositives=3`, `coolDown=30` (asset-audited, `timemanager_and_boot_map.md` §3).
- **Bootstrap:** inlined `StartDetectionInternal` (RVA `0x8EC2B0`) called from `Awake` (`actk_boundary_map.md` §2.1).
- **Cross-scene lifetime (CLOSED-by-design, 2026-12-10):** detector base `KeepAliveBehaviour<T>` (dump L444773-444802) carries `[Tooltip("Detector will survive new level (scene) load if checked.")] public bool keepAlive;` plus `originalScene`/`instancesInScene`/`selfDestroying` and `OnSceneLoaded`/`OnSceneUnloaded` lifecycle hooks — the canonical DDOL pattern — and `SpeedHackDetector` boots with `keepAlive=true` (`+0x20`). ⇒ **The detector persists across scene loads: Mirror Dungeon, Railway, and Luxcavation are monitored too — there are no unmonitored scenes.** Residual formality (1-line IDA check, non-blocking): confirm the `Object.DontDestroyOnLoad` call inside `KeepAliveBehaviour.Awake`/`Init` (dump L444795/L444800; name-anchor `get_GetOrCreateInstance` `0x184B07FC0`).
- **Sensors (4 unscaled clocks):** `CodeStage.AntiCheat.Utils.TimeUtils.GetReliableTicks` (RVA `0x8A69B0` → `DateTime.UtcNow` → `GetSystemTimeAsFileTime`), `Environment.TickCount` (RVA `0x82F2C0`, QPC-backed), `GetRealtimeTicks` (`0x8A6A60` → `Time.realtimeSinceStartup`), optional `GetDspTicks` (`0x8A6AC0` → `AudioSettings.dspTime`, gated by `UseDsp` + `SystemInfo.SupportsAudio`).
- **Decision:** `IsTicksCheated` (RVA `0x8EC4E0`): `|1 − sampledDelta/reliableDelta| > threshold(0.2)`; fires only after `currentFalsePositives > 3`, then 30-shot cooldown. Catches clock/loop acceleration, not slow-motion.
- **RhineLimCom relevance:** all sensors unscaled/wall-clock; `TimeManager.SetGlobalTimeScale` (RVA `0x1BB5B70`) only writes `Time.timeScale` → **a 2.0× timescale is invisible to the detector.**


**(c) Detection sink — `GlobalGameManager.OnSpeedHackDetected` (RVA `0x16A06B0`, dump L379058).**
1. Activates custom **`Security.SpeedHackHandler`** (dump L886180-886253; stored at `GlobalGameManager.+0xF0`, field L378654): records `DateTime.UtcNow` + `SCENE_STATE`; its `FixedUpdate` (RVA `0x1DACB10`) rotates keys, **forces `TimeManager.SetGlobalTimeScale` back**, resets `VideoPlayer` speeds (`_videoPlayerArray` at `+0x80`).
2. **`StaminaManager.OnSpeedHackDetected`** (RVA `0x1ACE410`, dump L919090): `_isHackDetected = 1` (`+0x2D`, L919072), resyncs `staminaSec` vs `UserInfoData`/`ServerTime`.
3. **Telemetry:** `HttpReportSpeedHackCommand` (RVA `0x2B5A990`, dump L395733; `[ObfuscateLiterals] GetAPIPath` `0x2B5A950`) → **`ReqPacket_ReportSpeedHack {detectedDate, scene}`** (RVA `0x2B5A6F0`, dump L719994-720007) — **ONLY live exit packet** (of 245 ReqPackets; `ReqPacket_ReportModifiedHashCatalog` / `HttpIUCommand` unused). Retry: `SpeedHackHandler.SendReportIfNotReported` (RVA `0x1DACEB0`), `isReported` at `+0x50`.
4. **UI:** blocking `OpenGlobalPopup` (RVA `0x16A1790`); lambdas `_OnSpeedHackDetected_b__0/1/2` (RVA `0x16ACA80/0x16ACB80/0x16ACBD0`, dump L378908-378910).


**(d) Obscured* obfuscation layer — ACTIVE (anti-memory-scan).**
- `ObscuredInt` (dump L562916): `hiddenValue` = **XOR + byte-shuffle** with per-value 32-bit `currentCryptoKey`; `ObscuredInt.Encrypt/Decrypt` (RVA `0x8CE830`), `ObscuredFloat.Encrypt/Decrypt` (RVA `0x8CD700/0x8CD730`), `Shuffle/UnShuffle` (`0x8CDED0/0x8CDEF0`), `GenerateKey` (RVA `0x8A5470`). Honeypot `fakeValue`/`fakeValueActive` on every Obscured type.
- **Live state stored obscured** (56 non-CodeStage types; `actk_boundary_map.md` §1.3): `CharacterState._hp/_mp/...`, `BattleUnitModel.Level`, `DungeonUnitModel._hp/_mp`, `SkillDataModel`, `StageBuffModel`, `StageController._currentRound`, `SinManager._egoStockDic`, `TimeManager._globalTimeScale`/`_prevGlobalTimeScale` (dump L988495-988522), `StaminaManager`, RPGSystem currency/HP. `Server.*` packets use plain types.
- **Key rotation:** `SecurityLibrary.EncryptVariablesManager` (dump L332684-332715, RVA `0x1DAB780`), started by `GlobalGameManager.CheckRemainTutorialOrProgress` (RVA `0x16A1C80`); async `_RandomizeCryptoKey_d__4.MoveNext` (RVA `0x1DABB70`) rotates keys across `IEncryptData` singletons (`BattleUnitBuffManager`, `SinManager`, `StageController`, `UserDataManager`, `StaticDataManager`, `TimeManager.RandomizeCryptoKey` RVA `0x1BB5AE0`). `IEncryptData`/`IEncryptVariablesMediator` at L402755-402765; `Security.SecurityUtil` (L805368), `Security.TimeUtils` (L989098-989112).
**(e) `ObscuredCheatingDetector` — compiled but DORMANT.**
- Dump L562017-562053. `ExistsAndIsRunning` (RVA `0x8EB1B0`) has **401 call sites** (inlined `InternalDecrypt` gates: `ObscuredInt.InternalDecrypt` `0x8CEA50`, `ObscuredFloat.InternalDecrypt` `0x8CDB30`); `OnCheatingDetected` (RVA `0x8EB470`) has 48 callers, all inside `CodeStage.AntiCheat.ObscuredTypes.*`.
- But: **no scene/prefab host, 0 C# bootstrap callers** (asset-audited `timemanager_and_boot_map.md` §3; xref-audited `actk_boundary_map.md` §2.3) → never instantiated in this build.


**(f) Dormant ACTk components (compiled, NO_GAME_CALLERS):** `TimeCheatingDetector` (dump L987975; HTTP `Date`-header clock check), `WallHackDetector` (L1076994), `InjectionDetector` (L420012, IL2CPP stub), `CodeHashGenerator` (L196705), `SpeedHackProofTime` (L886260).

**(g) Server backstop:** all economy/progression via 245 `ReqPacket_*` (HTTPS JSON, `uuid` + `packetId` + `ServerTime`-based `_requestDate`); battles reported via `ReqPacket_BattleLog`/`BattleLogSet` (no integrity flags inside). **Net: lightweight in-process integrity subsystem tuned for simulation-rate / time-scale deviation and memory-scan resistance; enforcement delegated to the server via one report packet.**



### 2.2 Pre-existing verified artifacts (reuse, do not re-trace)
- `LimbusDump\limbus_architecture_summary.md` — engine profile, namespace distribution, protocol surface (245/241 packets), 5 IDA pillar traces.
- `actk_boundary_map.md` — full ACTk xref audit tables + 8 exported bundle index.
- `timemanager_and_boot_map.md` — `TimeManager` anatomy, all 19 `set_timeScale` call-site groups, genuine-check disassembly, scene asset audit.
- Root `six_degrees_*.json` (**16 bundles**, schema `six-degrees-ida/v1` — see `RE_PLAYBOOK.md` §3.2). Detector (9): `SpeedHackDetector_Update/_StartDetectionInternal`, `GlobalGameManager_Awake/_OnSpeedHackDetected`, `SpeedHackHandler_FixedUpdate`, `ObscuredCheatingDetector_ExistsAndIsRunning/_OnCheatingDetected`, `ObscuredInt_InternalDecrypt`, `TimeManager_SetGlobalTimeScale`. Battle/log (7): `battlesendlog` (root `0x181DFA130`), `beforestartlog`, `setbefore`, `changetakedamage`, `takehpdamage`, `getmaxhp`, `turnlogset_adddamagelog`.
- `RE_PLAYBOOK.md` — Limbus-instance RE procedure (dump-first struct checks, six_degrees navigation schema, vtable matching, invariants checklist). `RE_PLAYBOOK_GLOBAL.md` — universal game-agnostic methodology (two universal pipelines, techniques T1–T7, offset-stability classes, injection-layer decision rule).

### 2.3 Battle damage pipeline (`ChangeTakeDamage` → HP write → `BattleLogger_V2`) — FULLY VERIFIED, **EXECUTOR = `BattleUnitModel.TakeHpDamage` (`0x18185BA20`)**

> All VAs below are absolute (imagebase `0x180000000`). Decomp artifacts: `.mcp_session\a_decomp_base.json` (base CTD), `a_decomp_logger.json` (AddAttackDamageRecord), `base_decomp.txt`, `six_degrees_changetakedamage.json` (21 nodes, role `gameplay_state`).



**(a) `BattleUnitModel.ChangeTakeDamage` (VA `0x18185C410`) is a PURE DAMAGE MODIFIER — it does NOT write HP.**
- Signature: `int ChangeTakeDamage(BattleUnitModel owner, BattleActionModel action, CoinModel coinOrNull, int resultDmg, DAMAGE_SOURCE_TYPE dmgSrcType, BUFF_UNIQUE_KEYWORD keyword)` — also on `BattleUnitModel_Assistant` (VA `0x181898A70`) + 2 other unit subclasses; dump grep shows 4 `public int ChangeTakeDamage` + 1 lambda `_IsChangeTakeDamage_b__46_0` (`0x1809B6390`).
- Body (decompiled, observer pattern): pre-checks (null action / zero dmg early-outs) → per-`BuffDetail` damage adjustments from `BattleUnitBuffManager` → post-damage observer hooks → **returns final damage value**. HP subtraction happens in a *separate executor method* (the caller of CTD).
- `BattleUnitModel_Assistant` dispatches observers via field at `+0x1A8`, vtable slot `0x3C8` (byte offset 968 = vtable slot 121).

**(b) `BattleLogger_V2` class. Field layout (decomp-verified):**
- `+0x10` `uuid` (string) · `+0x18` `_logSet` (`BattleLogSet`) · `+0x50` `_factory` · `+0x58` `_isSaveLog` (bool gate — logging conditionally disabled).
- `BattleLogger_V2..ctor` VA `0x181DFA950` (`0x181DFA950-0x181DFAA40`).
- `AddAttackDamageRecord` (VA `0x181DFA860`, decomp-verified): gate on `_isSaveLog` → gather attacker unit id + getter unit id + action id → build 6-field `DamageLog` → `BattleLogSet.AddDamageLog`.
- **No class holds a `BattleLogger_V2` field** (dump field-owner scan + `map_owners.py` → only matches are `BuffLog/DamageLog/EgoGiftLog/SkillLog/UnitStartData` + the class itself) → it is a **local object inside the battle executor method**; executor must be found via code scan, not field owner.
- `BattleLogSet` class VA `0x181DF8640` family (verified earlier); `TurnLogSet`, `BattlerModelLog`, `ReqPacket_BattleLog` surfaces mapped.



**(c) `DamageLog` struct layout (dump-verified via `map_owners.py`):** `+0x00 attackerId` · `+0x04 getterId` · `+0x08 actionId` · `+0x0C value` (final damage) · `+0x10 DAMAGE_SOURCE_TYPE source` · `+0x14 BUFF_UNIQUE_KEYWORD keyword`. Sibling payload types shipped to server in `ReqPacket_BattleLog`: `BuffLog{id,v}`, `EgoGiftLog{id,t,un,ul}`, `SkillLog{uid,aid,sid,ty,ta,i,aw,tc}`, `UnitStartData{pid,l,sl,pn,hp,mp,egs}`.

**(d) IL2CPP method-table decoding (`0x1898BC1B0` region) — key to finding callers.** Raw qwords (16-byte `Method{ptr, vcallStub}` cadence):
```
0x1898BC1B0: 0x181DF9660  0x1898BC1C0: 0x181DF98F0  0x1898BC1D0: 0x181DF9A60  0x1898BC1E0: 0x181DF9D90
0x1898BC1F0: 0x181DFA130  0x1898BC1F8: 0x181DFA860 (AddAttackDamageRecord)  0x1898BC200: 0x18088C160 (stub; earlier decoded as PrintLog slot)  0x1898BC208: 0x181DFA950 (ctor)

```
NOTE: exact entry alignment (16B table base at `0x1898BC1D0` vs slot-at-`0x1898BC1F8`) still to be sanity-checked next session, but the anchor **method-ptr slot `0x1898BC1F8` → `0x181DFA860`** is confirmed by prior decoding.

**(e) Why no xrefs (all verified 0 hits):** `xrefs_to 0x181DFA860`; `find type=data_ref target=0x1898BC1F8`; `find_bytes F8 BC 98 18 00 00 00 00` (no global qword stores the table ptr); `find_bytes 9C AC 2F 09 ...`. IL2CPP emits `lea reg,[rip+slot]; call [reg]` — RIP-relative, invisible to all of the above.

**(f) EXECUTOR CONFIRMED — `BattleUnitModel.TakeHpDamage` (VA `0x18185BA20`, size 0x5a2).** Identified by **overlay-naming** the 5 large `AddTakeAttackDamageRecord` callers via `LimbusDump\cs\overlay_symbols.json` (192,350 addr→name syms): `TakeHpDamage` (`0x18185BA20`), `TakeHpDamageAppliedAttributeResist` (`0x181864DE0`), `TakeHpDamageAppliedAtkResist` (`0x181865600`), `TakeHpDamageAppliedAttributeAndAtkResist` (`0x181865D00`), `TakeAbsHpDamage` (`0x181866930`). **`TakeHpDamage` is the primary**; the resist/Abs ones are sibling overloads (same body shape). Give-side partners: `OnGiveHpDamage` (`0x18185BFD0`) + `GiveHpDamage*`/`GiveAbsHpDamage`. Verified 3-step sequence (decompile):


- **(i) CTD:** virtual `[*vtable +0x1120]` (decompiler `v19 + 4376`) → `BattleUnitModel.ChangeTakeDamage` (`0x18185C410`) → returns `finalDamage` (reg `v27`). **CORRECTED: true CTD vtable offset is `0x1120`, NOT `0x238`** — the earlier back-walk (`mk_vtbase.py`) stopped at a mid-array null slot and under-reported the base. Real unit-vtable base ≈ `0x18988E940` (confirmed: slot `+0x1120` → `0x18185C410`; `+0x13F8`→`GetMaxHpMultiplier`, `+0x1708`→`Retreat` all sane).
- **(ii) HP write:** direct call to **`BattleUnitModel.ChangeHp` (`0x181867BD0`)** with the clamped-damage/new-HP value (ObscuredInt-backed HP); current HP read via helper `0x1817FC6F0` (not in overlay — ObscuredInt getter). Also calls `OnTryTakeHpDamage` (`0x181866F00`) + `CheckImmortalOtherUnit` (`0x18186B7E0`). **Full write-path closure in §2.5.**
- **(iii) Records:** direct `AddTakeAttackDamageRecord` (`0x18189E640`, `@0x18185bb52`) [getter] **+** `attacker.BeforeGiveAttackDamage [*a4->vtable +0x10E8]` → `OnGiveHpDamage` (`0x18185BFD0`) → `AddAttackDamageRecord` (`0x18189E350`, `@0x18185c1e8`) → `BattleLogger_V2.AddAttackDamageRecord` (`0x181DFA860`) [attacker]. `OnGiveHpDamage` also fans out to `BuffDetail`/`PassiveDetail`/`DungeonAbilityDetail.OnGiveHpDamage` + `SystemAbilityDetail.CheckDestroyedAbilities`.
- **Server surface:** both records build `DamageLog{attackerId, getterId, actionId, value=finalDamage, source, keyword}` → `BattleLogSet.AddDamageLog` → `ReqPacket_BattleLog`; gated by `BattleLogger_V2._isSaveLog` (`+0x58`). All values (`finalDamage`, new HP) are **client-computed** → see §3.1 for what the server re-derives vs trusts.


### 2.4 Extent of manipulability + server-verifiability (TASK 2 item 1) — CLOSED via SixDegrees pass

> SixDegrees k-hop bundles (max_hops=2) saved to repo root: `six_degrees_takehpdamage.json` (35 nodes, HIGH), `six_degrees_battlesendlog.json`, `six_degrees_beforestartlog.json`, `six_degrees_turnlogset_adddamagelog.json`. Overlay `LimbusDump\cs\overlay_symbols.json` (192,350 syms) injected via `six_degrees_ida.load_symbol_overlay`; extraction ~2.7 s/root.

**(a) Full damage flow (`TakeHpDamage` `0x18185BA20`, 35-node k-hop, 100% Gameplay/Entity State).** root → direct callees `OnTryTakeHpDamage` (`0x181866F00`), `ChangeHp` (`0x181867BD0`), `CheckImmortalOtherUnit` (`0x18186B7E0`), `PassiveDetail.OnBeforeActivateImmortality`, getter-record `BattleUnitModel_Player.AddTakeAttackDamageRecord` (`0x18189E640`), current-HP read `0x1817FC6F0` (ObscuredInt getter); sibling overloads (lateral) `TakeHpDamageApplied{Attribute,Atk,AttributeAndAtk}Resist`, `TakeAbsHpDamage` (`0x181866930`), `InstantDeath`, `BattleUnitModel_Abnormality.LoseHp_ByPart`; hop-2 observer fan-out `PassiveDetail.OnTryTakeHpDamage` + `DungeonAbilityDetail.OnTryTakeHpDamage` + `BattleObjectManager.GetAliveList/GetAliveUnitIncludeFakeDead`. **HP register (CORRECTED this session): `*(BattleUnitModel+0x168)+0x148`** — the HP ObscuredInt lives inside the `CharacterState` object (held at `unit+0x168`), field `_hp` at `CharacterState+0x148`; max HP at `CharacterState+0x11C` (see §2.5). The earlier `+0x528` was the **vtable slot offset** of the HP getter (`vtable+0x528`=slot 165=`GetHp`), not a data field. Confirms §2.3f 3-step sequence.

**(b) Server-build surface (what the client ships per battle).** `BattleLogger_V2.SendLog` (`0x181dfa130`) k-hop: gate `ServerSelectProcessor.IsEnableBLogSync` → serialize `BattleLogSet.ToString` (`0x181df8850`) / `JsonUtility.ToJson` → build per-mode `HttpBattleLog{Normal,RailwayDungeon,MirrorDungeon,StoryDungeon,BossRaid}Command` → POST to `ServerSelectProcessor.GetServerURL`. **One full JSON `BattleLogSet` per battle is uploaded.** `BeforeStartLog` (`0x181dfaf00`, built by `BattleLogSet.SetBefore` `0x181df7d20`) captures each unit's **starting `hp`/`mp`/`egs`** via `UnitStartData{pid,l,sl,pn,hp,mp,egs}` (`0x181dfb1b0`) + ego-gift HP multiplier (`EGOGiftAbility_992052.CalcultaeHpMul`) + stage type. `TurnLogSet.AddDamageLog` (`0x181dfb470`) rolls each hit's `DamageLog` into the per-turn set then `BattleLogSet.AddDamageLog` (`0x181df8640`). So the log carries **start-state + every delta**, not just end-state.


**(c) Extent of manipulability — client-owned state writers and their server-visibility:**

| Mechanism | Client executor (VA) | In uploaded `BattleLogSet`? |
|---|---|---|
| HP | `TakeHpDamage` `0x18185BA20` → `ChangeTakeDamage` `0x18185C410` (modifier) → `ChangeHp` `0x181867BD0` → `ChangeStat.SetHp` `0x1817FB7E0` → `CharacterState.SetHp` `0x181803AE0` (ObscuredInt @ `*(unit+0x168)+0x148`) | YES: start `hp` (`UnitStartData`) + per-hit `DamageLog.value` |
| **MP (the "something else")** | `TakeMpDamage` `0x181868a60` → `ChangeMpDamage` `0x1818686e0` → `ChangeMp`; siblings `GiveMpDamage` `0x181868a20`, `TakeAbsMpDamage` `0x181869680`, `OnTakeMpDamage` `0x1818690e0`, `TakeSinBuffMpDamage` `0x181869980` | YES: start `mp` + MP `DamageLog` |
| EGO / Lunacy stock | `SinManager` (`SaveEgoStockLog` `0x1836938d0`, `OnSinChanged` `0x183692470`), `EgoStockManager`, `EvilStockController` | YES: `BattleLogSet.SetEgoStock` `0x181df8540` + start `egs` |
| Buffs / Abnormalities | `BuffDetail` / `BuffModel` / `PassiveDetail` / `AbnormalityAppearanceUB` | YES: `BattleLogSet.SetSkillLog` `0x181df8440` + buff logs + `AddForceGiveBuffOnRoundEnd` |
| Ego gifts / loot | `Set.GetEgoGifts` `0x181F2A8E0`, `AbilityLogManager.SetEgoGiftAbilityLog` | YES: `EgoGiftLog` in `BattleLogSet` |
| Round / turn | `StageController` (`StartRound` `0x1839b8760`, `OnEndRound` `0x1839bccf0`, `GetCurrentRound` `0x1839bf3e0`), `AbilityLogManager.OnRoundStart/End` | **YES: bare `int w`/`int r` on every `TurnLogSet`** (`[SerializeField]`, dump L995755-995757; ctor `TurnLogSet(int wave, int round, List<BattlerModelLog>)`) + per-round `ba` snapshot — server reads counters directly, no reconstruction (supersedes the earlier "PARTIAL / no bare counter field") |
| Speed (turn order) | `BattleUnitModel.ChangeIntegerPartOfSpeed` | PARTIAL: not a direct log field (derived from action order / unit start data) |
| Stamina | `StaminaManager` (`Update` `0x1ACE5E0`) | NO: separate `ReqPacket_*` + server-resync (§3.4), not in battle log |
| Timescale | `TimeManager.SetGlobalTimeScale` `0x1BB5B70` | NO: only `ReqPacket_ReportSpeedHack` (§2.1c) |

**`BattleUnitModel.Change*` per-unit writer roster:** `ChangeHp`, `ChangeMp`, `ChangeMpDamage`, `ChangeTakeDamage`, `ChangeAttackDamage`, `ChangeCanTeamKillOnErosion`, `ChangeIntegerPartOfSpeed`, `ChangeResistOnBreak(_Part)`.

**(d) Server-verifiability CONCLUSION.** Per battle the client uploads a **complete, client-authored `BattleLogSet`** (JSON) = `BeforeStartLog` (start hp/mp/egs) + per-turn `DamageLog{attackerId,getterId,actionId,value,source,keyword}` + `SkillLog` + `EgoGiftLog` + `SetEgoStock` deltas + `UnitStartData`. The server **receives start-state + every delta and can re-derive/reconcile end-state** (end HP = start HP − sum(damage); end EGO = start + delta). A memory-edit to a final HP/MP/EGO/damage value is only safe if it still **reconciles with the logged start+deltas**; a fabricated end-state that does not balance is detectable. State that never reaches a `*Log` (live `Time.timeScale`, ObscuredInt register values between flushes) stays **client-trusted** (timescale caught only by the separate `SpeedHackDetector` → `ReqPacket_ReportSpeedHack`). **Residual (server-side, not in the client binary):** whether the server *actively re-simulates/validates* the uploaded log vs merely archives it — the client can ship any self-consistent log, and static RE cannot observe server-side enforcement.


### 2.5 In-battle HP write path — FULLY CLOSED (every link decompiled) + ObscuredInt internals

> Resolves the §2.4(a) `+0x528` ambiguity. All VAs absolute. This session decompiled `ChangeHp`, `ChangeStat.SetHp`, `CharacterState.SetHp`, `ObscuredInt.InternalDecrypt`, `ObscuredInt.GenerateKey` (core), and the HP-sum getter `0x1817FC6F0`.

**Chain (executor → HP store), all decompiled:**
1. `BattleUnitModel.TakeHpDamage` (`0x18185BA20`) — executor (§2.3f).
2. → `BattleUnitModel.ChangeTakeDamage` (`0x18185C410`) — pure modifier → `finalDamage`.
3. → `BattleUnitModel.ChangeHp` (`0x181867BD0`) — thin dispatcher: reads current HP via `unit->vtable+0x528` (slot 165=`GetHp`); state obj = **`unit+0x180`** (`ChangeStat`); dispatches `ChangeStat->vtable+0x188` (slot 49)=`ChangeHp`; notifies `unit->vtable+0x1408` (slot 641) when `notify`.
4. → `ChangeStat.ChangeHp` (abstract) → `ChangeStatPlayer.ChangeHp` (`0x1817FC1A0`).
5. → `ChangeStat.SetHp(int newHp, out int delta)` (`0x1817FB7E0`) — `delta = GetHp() − newHp` (out); clamps `newHp ← min(newHp, vtable+0x1B8=GetMaxHp)` then `max(0,…)`; state obj = **`unit+0x168`** (`CharacterState`, reached via `ChangeStat+0x10`→unit).
6. → `CharacterState.SetHp(int hp)` (`0x181803AE0`) — writes HP **ObscuredInt** to **`CharacterState+0x148` (328)**; reads max HP ObscuredInt at **`CharacterState+0x11C` (284)**; internally re-clamps to `[0, maxHp]` (3 stores, fresh key each).

**Definitive in-battle HP register = `*(BattleUnitModel+0x168) + 0x148`** (HP ObscuredInt inside `CharacterState`); **max HP = `CharacterState+0x11C`**.
- `BattleUnitModel+0x180` = `ChangeStat` (change-strategy obj; `ChangeStat+0x10` = back-ref to unit).
- `BattleUnitModel+0x168` = `CharacterState` (holds the ObscuredInt fields).
- The earlier SixDegrees "unit `+0x528`/`+0x530` ObscuredInt pair" was a **misattribution**: `+0x528` is the `vtable+0x528` (slot 165) **HP-getter slot**, not a data field. Canonical data register = `CharacterState+0x148`.

**ObscuredInt (dump L562916-562928) — layout + mechanics, decompiled:**
- Layout (16B): `+0x00 currentCryptoKey` · `+0x04 hiddenValue` · `+0x08 fakeValue` · `+0x0C fakeValueActive` · `+0x0D inited`.
- `InternalDecrypt` (`0x1808CEA50`): `return currentCryptoKey ^ hiddenValue` (gated on `inited`). Honeypot: `if (ExistsAndIsRunning && fakeValueActive && decrypted != fakeValue) OnCheatingDetected(...)`.
- `GenerateKey` (`0x1808A5470` → core `0x1808A5A60(min,max)`): **`System.Random.Shared.Next(min,max)`** from a **per-thread TLS-cached** `Random` (created once, .NET-default **time/run-seeded**). `CharacterState.SetHp` uses `Next(1000000000, 0x7FFFFFFF)`.
- **Consequence:** key is **non-deterministic across runs**; a memory reader must read `currentCryptoKey` (`+0x00`) at runtime and XOR with `hiddenValue` (`+0x04`). Key rotates on **every write** (per-store `GenerateKey`). `fakeValueActive = ExistsAndIsRunning() = 0` (dormant), so `fakeValue` is stored as 0.


- **Consequence for feature design — memory writes are dominated by log-layer mutation:** (a) *Setter-mediated* (`ChangeStat.SetHp`/`CharacterState.SetHp`): `newHp` is clamped to `[0, maxHp]` before the store, fresh key per store → cannot exceed maxHp at all. (b) *Raw memory write* (runtime-read key, XOR into `hiddenValue` @ `CharacterState+0x148`): no clamp at write time, but the value is only transient — the next legitimate `SetHp` re-derives `delta = GetHp() − newHp` from the inflated read, leaking a phantom delta into the damage pipeline / per-round `ba` snapshot before normalizing. (c) `CharacterState` is `IEncryptData` (§2.6a), so `EncryptVariablesManager` background rotation (§2.1d) rotates keys on a timer in addition to per-write rotation → even the *reader* has a small key/value pair race window. **Log-layer mutation (pre-`ToString` chokepoint, §2.7e) is the only chokepoint that reconciles by construction.**
- HP getter `0x1817FC6F0` = **summation** of decrypted ObscuredInts across a `unit+0x108` container (split by a flag byte at entry `+0x20`) — an aggregate total, not a single-unit read.

### 2.6 Damage & attack-state mapping — CLOSED (dump field tables + per-part executor decompiled)

> **Cross-validation invariant established:** dump-declared field offsets == decompiled access offsets (`CharacterState._hp` dump `0x148` == `SetHp` write `328`; `_maxHp` dump `0x11C` == read `284`). Dump field tables are now trustworthy as offset ground truth (still spot-check writes via decompile).

**(a) `CharacterState` full field table (dump L182658-182695, `: IEncryptData`, TypeDefIndex 21725):**
- ObscuredBool flags: `_isDead` +0x10, `_isFakeDead` +0x1C, `_isRetreated` +0x28, `_isDisappered` +0x34, `_isReleaseStandBy` +0x40, `_isActivated` +0x4C, `_isBreak` +0x58, `_isPanic` +0x64, `_isLowMorale` +0x70, `_isNextTurnBreak` +0x7C, `_isPrevTurnBreak` +0x88, `_isEvade` +0x110, `_isForcelyBreak` +0x12C, `_hasFakeDead` +0x168, `_isImmortal` +0x174.
- **Damage accumulators (ObscuredInt, each with `_Old` twin for key rotation):** `_hitAttackDamageThisRound` **+0xA8**, `_hitRealHpDamageThisRound` **+0xB8**, `_hitAttackDamagePrevRound` **+0xD8**, `_totalTakeDamageInThisBattle` **+0xF8** (`_Old` twin +0xE8); `RoundAllDmgInfo` structs +0x98/+0xA0/+0xC8/+0xD0; `RoundDamageInfo` +0x190/+0x198.
- Core: `_maxHp` +0x11C, `_forcedBreakedAdder` +0x138, **`_hp` +0x148**, `_mp` +0x158; plain: `_tempShields` (List) +0x108, `_breakSections` +0x180, consts `_maxMp=45`/`_minMp=-45`.
- Attack damage is **tracked as ObscuredInt accumulators**; the final damage itself flows as plain `int` (call params, `DamageLog.value`) — no persistent plaintext damage register.
- `HitAttackDamageThisRound` getter = `0x1817FC6C0` (dump L182711); `Hp` getter = `0x1817FD050`; `MaxHp` getter = `0x1817FCF20` (dump property table).

**(b) `SkillDataModel` field table (dump L876431-876477, `: IEncryptData`, TypeDefIndex 13393) — attack/skill params all Obscured:**
- ObscuredInt: `id` +0x10, `level` +0x20, `gaksungLevel` +0x30, `skillTier` +0x40, `informationID` +0x50, `targetNum` +0x60, **`defaultSkillPower` +0x70** (base attack power), `skillLevelCorrection` +0x80, `_attributeType` +0xB8, **`_atkType` +0xC8**, `_defenseType` +0xD8, `_skillEgoType` +0xE8, `_targetType` +0xF8, `_skillMotion` +0x108, `mpUsage` +0x124, `specialDuelIndex` +0x17C, `coinNum` +0x1B8, `coinScale` +0x1CC. ObscuredFloat: `range` +0x90, `arearange` +0xA4. ObscuredBool: `canDuel` +0x134, `canBeChangedTarget` +0x140, `canTeamKill` +0x14C, `isAreaSkill` +0x158, `isRandomAreaAttack` +0x164, `isManyCoinSkill` +0x170, `isReusable` +0x18C, `isSupportSkill` +0x198.
- Plain (structural only): enums `roundEndReserveMotion` +0x118 / `viewType` +0x11C / `parryingCloseType` +0x120 / `coinOperatorType` +0x1C8, `importanceLevel` +0x218, strings +0x1E0..+0x200, lists +0x1A8/+0x1B0/+0x208/+0x220.
- Grep-verified: the ONLY `Obscured*attack*` fields in the whole dump are `SkillDataModel` above, `CharacterState._hitAttackDamage*` (a), and `_attackerInstanceId` (action/part classes, L34257/L253037). **No plaintext ATK stat register exists** — attack power is derived per-attack (skill power × multipliers × buffs).


**(c) Per-part damage executor — `BattleUnitModel_Abnormality_Part.TakeHpDamage` (VA `0x18188C3C0`, size 0x530; overlay-named; VIRTUAL — method-table data xref `0x189890CE0`, 0 code xrefs).** Decomp-verified body:
1. Calls main `BattleUnitModel.TakeHpDamage` (`0x18185BA20`) with full param list (`a1` = part object, `a1+0x10` = owner unit, `a1+0x190` = battle object).
2. Out-param clamp: `if (*a6 <= 0) *a6 = 0` (`a6` = int* applied-damage out).
3. Shield query: `a2+0x20` lazily built from `a2+0x10` via `sub_1818F7DB0` (`0x1818F7DB0`) + `sub_1807BF830`; then `[shieldObj->vtable+0x1E8]` (slot 61); default `12` when absent.
4. **Two part-damage records** (`sub_1816C9420` / `sub_1816C95A0`), each arg-set = (singleton via `sub_185382AF0(qword_189B89730)`, round via `[battle->vtable+0x238]` slot 71, **unit ID = `InternalDecrypt` of ObscuredInt at `+0x10` of the object returned by `[unit->vtable+0x188]` (slot 49)** — same container-then-decrypt idiom as `0x1817FC6F0`), 4th arg = shield result / `sub_1818170C0(a2,0)`.
5. Gated event fan-out: compare vs global at `0x189A8FE08` (init-gated with `0x189B89730` under flag `byte_189EF22EA`) → notify 5 battle sub-objects at `battle+0x100` (`sub_181106240`), `+0x88` (`sub_180A22D30`), `+0x90` (`[vtable+0x1B8]` slot 55), `+0x48` (`sub_1834378C0`), `+0x1B0` (`[vtable+0x848]` slot 265) with (part, action, damage) args.


**(d) Misattribution ROOT CAUSE (why unit `+0x528`/`+0x530` looked like an HP "value+key" pair):**
- Static offset scanning collects constant displacements from *any* base register in HP-path functions. IL2CPP virtual calls compile to `mov rax,[obj]; call [rax+0x528]` — that displacement is from the **vtable pointer**, not the object.
- `0x528`/`0x530` = **adjacent vtable slots** 165 (`GetHp`) / 166 (sibling accessor); 8-byte entry spacing mimicked an ObscuredInt value/key pair, and both offsets appeared inside HP functions → context filter passed.
- **Detection rules:** (1) register provenance — distinguish object bases (from `this`/saved `rcx`/`rdi`) from vtables (loaded via `mov reg,[obj+0]`); (2) decompiler idiom — vtable dispatch renders as `(*a1 + 1320)` (double-deref), data fields as `a1[48]`/`*(a1+328)`; (3) dump field table is final arbiter (no `CharacterState`/unit field at +0x528 fits HP; slot 165 = `GetHp` fits exactly).

### 2.7 Per-round `ba` snapshot invariant + `BattleUnitModel` vtable — CLOSED (this session)

> Resolves the §3-1 residual ("which units enter `TurnLogSet.ba`") and the §2.4(a) slot-165 ambiguity. All VAs absolute.

**(a) `BattleUnitModel` method table — the anchor table at `0x18988E940` is the static `.rdata` method-pointer table (`s_methodPointers`), NOT `BattleUnitModel`'s runtime `Il2CppClass` vtable.**
- Located by image-wide qword scan for `0x18185C410` (`ChangeTakeDamage`, known virtual member): **exactly 1 hit** at `0x18988FA60` = table+`0x1120` (16-byte entry index 437) → table base = `0x18988E940`. `0x18988E940` sits in `.rdata` and is the emitted `s_methodPointers` static array the runtime instantiates into the class vtable at boot; it is not the per-instance `Il2CppClass` vtable itself.
- Anchor slot confirmed against overlay symbols: table+`0x1120` = `0x18185C410` `ChangeTakeDamage` ✓ (`0x18185C410` is the `ChangeTakeDamage` base; `0x181888780` is a subclass override that *calls* it (code xref `0x1818887cf`), NOT the base).
- **Correction to the earlier (2026-12-10) slot labeling:** the `+0x500..+0x5E0` neighborhood is **NOT** 16 distinct 8-byte code entries. Slot 171 is a 16-byte `VirtualInvokeData{methodPtr, invokeData}` entry: **methodPtr @ `+0x558` (`0x18988EE98`) = `0x18183BE00`** and **its `invokeData`/`MethodInfo*` @ `+0x560` (`0x18988EEA0`) = `0x18183C500`**. The prior labels "slot 171 = `RightAfterGetAnyBuff` / slot 172 = `RightAfterFailingGetAnyBuff`" and the "16 distinct 8-byte methods" + "offset ≡8 mod 16 ⇒ 8-byte `code_func*`" arguments are therefore superseded — `+0x558`/`+0x560` are the two halves of ONE slot, and slot 171's method is the `bool` exclusion predicate resolved in (b), not `RightAfterGetAnyBuff`. The §2.4(a) `+0x528` = HP-getter claim is likewise corrected (slot 165 is not `GetHp`; `GetHp` `0x1817FD050` is non-virtual / reached directly). The HP **data** register conclusion (`CharacterState+0x148`) is unaffected.


**(b) The `ba` filter predicate — VERIFIED virtual `bool` exclusion predicate, byte-verified in `GetBattlerModelLog` (`0x180ED2368`):**
```asm
mov  rcx,[model+10h]      ; model = BattleUnit+0x10
test rcx,rcx / jz skip    ; model == null  -> EXCLUDE
mov  rax,[rcx]            ; rax = model's vtable (s_methodPointers-backed)
mov  rdx,[rax+560h]       ; rdx = [vtable+0x560] = slot 171 invokeData (MethodInfo*) = 0x18183C500
call [rax+558h]           ; rax = model->*virtual bool*(MethodInfo*)  = [vtable+0x558] = 0x18183BE00
test al,al   / jnz skip   ; bit0 of return != 0 -> EXCLUDE this unit from the round snapshot
... BattleUnit.GetModelLog(&out)
test rdi,rdi / jz skip    ; log == null -> EXCLUDE
... List<BattlerModelLog>.Add(out)

```
- `GetBattlerModelLog` invokes a **0-argument virtual `bool` exclusion predicate** at `*(model) + 0x558` (`0x18988EE98` = `0x18183BE00`), passing the slot's `MethodInfo*`/`invokeData` at `+0x560` (`0x18988EEA0` = `0x18183C500`) — i.e., `+0x558` (method) and `+0x560` (MethodInfo) are the two halves of slot 171, NOT two distinct methods. Units are **skipped when `al != 0`**; the model-null and log-null checks are the other two exclusions.
- **Exact method name is OPEN / deferred:** the predicate is a `bool` virtual returning non-zero for "exclude" — the `IsRetreated`/`IsDisappeared`/`IsFakeDead` method class (`CharacterState` holds the matching ObscuredBool flags `_isRetreated`/`_isDisappered`/`_isFakeDead`, §2.6a). It is NOT `RightAfterGetAnyBuff` (the prior void-signature read of slot 171 was the mislabeled 8-byte-stride interpretation now corrected in (a)). Resolving the exact name requires reading `global-metadata.dat` (v39) vtable indices / the `MethodInfo` at `0x18183C500` — **deferred** unless the §4.4 sanitizer is un-parked (no log-visible feature needs it for the ×2 time-scale verdict).


**(c) FINAL PER-ROUND INVARIANT.** At each round end, under the `BattleLogger_V2._isSaveLog` gate, `StageController.OnCompleteCommand` (`0x181DF9E30`) emits `StartTurn(wave = _waveCount @+0xA8, round = InternalDecrypt(_currentRound) @+0x88, battlers = GetBattlerModelLog())`. `battlers` (`TurnLogSet.ba`) contains **one `BattlerModelLog` (uid, id, live HP, live MP, buff list — all `ObscuredInt`) per still-registered unit of BOTH factions** (PLAYER 8 + all spawned, not-retreated enemies; dead units keep a non-null model → still listed with HP 0). Source = `BattleObjectManager._unitList` @+0x78 (per-faction `Dictionary<_, List<BattleUnit>>`).

**Server-side reconcilability checks this enables (the CANONICAL 7-item invariant set — single source of truth; `RE_PLAYBOOK.md` §3.4 points here):**
1. End HP/MP = start (`BeforeStartLog`/`UnitStartData`) ± Σ(per-hit `DamageLog`) + logged heals — across `BeforeStartLog`, per-round `ba` snapshots, and end state.
2. Per-round HP/MP snapshot monotonicity per uid (decreases only by logged damage; increases only by logged heals).
3. uid roster stability across rounds (both factions); a unit appearing at HP 0 in round N must have taken lethal damage in ≤ round N.
4. Sequential round/wave counters — **bare `int w`/`int r` on every `TurnLogSet`** (dump L995755-995757; client source = decrypted `ObscuredInt _currentRound` + `_waveCount`): server reads the counters directly, a missing/jumped round is trivially visible.
5. Ego-stock consistency (`SetEgoStock` deltas vs start `egs`).
6. `DamageLog.value` plausibility vs formula / damage & MP within formula bands (server knows stats from `UnitStartData`).
7. **`uuid`/`PacketId`/`ServerTime`-based `_requestDate` coherence ACROSS packets (incl. cross-packet cadence: battle duration per round count, session/inter-battle intervals)** — the channel that makes time-scale-only LOW–moderate rather than LOW (§2.7d).


**(d) FINAL SAFETY ASSESSMENT + FEATURE MATRIX (feasibility):**

| Feature | Visible in uploaded log? | Server-detectable | Risk | Sanitization needed |
|---|---|---|---|---|
| **Global time scale (×2; ×4 flagged)** | NO — timing is not logged; only client `SpeedHackDetector` (wall-clock sensors, 0.2 threshold, 4 strikes) → `ReqPacket_ReportSpeedHack` — silent at ×2–4 (all sensors unscaled, ratio ≈ 1, no report packet sent) | **LOW–moderate:** client detector does not fire, but the server sees `uuid`/`packetId`/`ServerTime`-based `_requestDate` on all 245 `ReqPackets` → cross-packet cadence inference (battle duration per round count, session/inter-battle intervals) possible server-side with zero in-log footprint; enforcement policy unobservable (invariant #7) | **×2: LOW–moderate** (cadence overlaps fast human Win-Rate play — still the minimal-safe pick) · **×4: MEDIUM–HIGH** (compressed multi-wave Mirror clears = per-account cadence outlier under invariant #7) | None — implementation rule: write `Time.timeScale` **only when current < target** (never overwrite game-owned transitions — hit-stops, EGO cutscenes, native speed toggle; interaction set = closed groups A–F §3-2, returns via `SetGlobalTimeScaleBack` `0x1BB5C00`). Runtime spot-check of EGO cutscene timeScale behavior = cheap pre-flight |
| Immutable (HP floor) | YES — per-round snapshots + per-hit damage; damage>HP but unit survives | HIGH (end-HP re-derivation fails on lethal hits) | HIGH | Rewrite `DamageLog` values + HP snapshots (full sanitize) |
| One shot | YES — single `DamageLog.value` far from formula range | MEDIUM-HIGH (repeated top-of-band values are a per-account statistical signal, same class as cadence) | MEDIUM-HIGH | Formula-consistent **lethal** value + **snapshot reconciliation for the affected rounds**: `V*` must equal the target's current HP exactly (to close the kill-round arithmetic) AND sit inside the band — one-shot feasible iff `HP(N−1) ≤ band_max(chosen attack)`, else spread the kill over multiple rounds with per-round closure; kill-round `ba` level closes to 0 and the unit stays listed at 0 in all subsequent rounds per §2.7c. Local (structure/counters/roster intact) — its own row, not full re-simulation |
| battle skip | YES — missing per-round `TurnLogSet`s, wave/round jumps, clock ratio | HIGH | HIGH | Re-simulate whole battle (infeasible cheaply) |
| HP/MP over-heal | YES — snapshot deltas w/o matching heal/buff log entries | MEDIUM | MEDIUM | Append matching heal/buff log entries |
| Ego/stock mutative | YES — `SetEgoStock` deltas vs start `egs` | MEDIUM | MEDIUM | Keep deltas balanced |


**Recommendation: ship time-scale-only (≈×2; ×4 only where cadence exposure is acceptable — see split row above).** It is the only feature with zero footprint in the uploaded `BattleLogSet` and no `ObscuredInt`/snapshot reconciliation risk (residual: server-side cross-packet cadence only — LOW–moderate, see matrix). Note that most feature categories (immortality, instant win, round mutation, over-heal) collapse into the same "re-simulate whole battle (infeasible cheaply)" bucket — that is why no partial sanitize is shippable for them. Any HP/MP/damage/round mutation requires full log sanitization because start-state + every delta + per-round both-faction snapshots all reconcile on the server.

**(e) WIRE FORMAT — PLAIN JSON, NO INTEGRITY (verified this session): the client-authored payload surface is architecturally OPEN.**
- Full payload struct field tables (dump, all `[SerializeField]`, **all plain `int` — zero `Obscured*` types**):
  - `BattleLogSet` (struct L78058): `int v` · `BeforeStartLog before` · `List<TurnLogSet> logs`; `ToString()` @ `0x181DF8850`.
  - `BeforeStartLog` (L118078): `int t` (stage type) · `int sid` · `EgoGiftLog[] egi` · `int[] egs` (ego stock) · `UnitStartData[] un` · `int f`.
  - `TurnLogSet` (L995751): `int w` · `int r` · `List<BattlerModelLog> ba` · `SkillLog[] sk` · `int[] egs` · `List<DamageLog> dam`.
  - `BattlerModelLog` (struct L117956): `int uid,id,hp,mp` · `List<BuffLog> bf` — **HP/MP are plain ints on the wire**.
  - `UnitStartData` (L1039865): `int pid,l,sl,pn,hp,mp` · `List<EgoStartData> egs`.
  - `DamageLog` (L253059): `int id1,id2,aid,val,dst,bfk`. `SkillLog` (L877512): `int uid,aid,sid,ty,ta,i,aw,tc`. `BuffLog` (L159174): `int id,va`. `EgoStartData` (L329819): `int id,l`. `EgoGiftLog` (L327799): `int id,t,un,ul`.
- Serialization: `SendLog` (`0x181DFA130`) → `BattleLogSet.ToString` (`0x181DF8850`) boxes the struct → `sub_1878F4BF0` (type-dispatch JSON serializer; `[SerializeField]` fields ⇒ Unity `JsonUtility`-style plain JSON) → UTF-8 `byte[]`.
- Envelope: `ReqPacket_BattleLog` (L717162) = `{string type, string uuid, int platform, byte[] log}` + `PacketId` property. **No hash, no HMAC, no signature, no checksum field — nothing cryptographically binds the values.**
- **Implication:** the `ObscuredInt` layer is client-memory-only (anti local-scan); it does NOT reach the wire. The server receives plain JSON and can only do *semantic* reconciliation (roster/stats vs its own account data, stage wave/round expectations, HP/MP start±deltas = snapshots, damage formula plausibility, ego-stock ledger, uuid/timestamp coherence). **Pre-serialization log remapping = rewrite the JSON (or, simpler, mutate the managed `BattleLogSet` structs in one hook before `ToString`): fully feasible. Chokepoints: `SendLog` `0x181DFA130`, `ToString` `0x181DF8850`, or `ReqPacket_BattleLog..ctor` `0x182B3F0B0`.** Residual unknown: server-side reconciliation strictness (unobservable from client) — design conservatively (keep real uuid/roster/egs/timestamps; only clamp HP/damage to a consistent re-derived trajectory).


## 3. Open Questions / Remaining Trace Scope (TASK 2 — needs IDA + SixDegrees MCP)

1. **Battle damage pipeline → server-verifiable surface — CLOSED** (executor §2.3f; server surface §2.4d; **per-round `ba` predicate + vtable resolved §2.7**). Residual: server-side enforcement policy only (not observable from client binary).
2. **Full timescale state machine — CLOSED** (19 `set_timeScale` call-site groups A–F mapped; `TimeManager` ownership + `SetGlobalTimeScaleBack` (`0x1BB5C00`) verified; timescale detection = pure unscaled wall-clock ratio per §2.1b; no per-mode conflict with a bot-fixed modest scale).
3. **`ObscuredInt.GenerateKey` (RVA `0x8A5470`) seed source** — **RESOLVED (§2.5):** `Random.Shared.Next(1e9,0x7FFFFFFF)` from a per-thread TLS-cached, .NET-default **time/run-seeded** `System.Random` → keys are non-deterministic across runs; a memory reader must read `currentCryptoKey` at runtime and XOR. No pre-computation possible.
4. **Stamina economy:** `StaminaManager.Update` (RVA `0x1ACE5E0`), `ReserveFullStaminaPush` (`0x1ACEA90`), server-resync rules — authoritative constraint on farm loops.
5. **Dungeon/encounter & shop settlement:** `Set.GetEgoGifts` (VA `0x181F2A8E0`), dungeon shop/fuse transaction packets — which decisions are client-validated vs server-settled (relevant to LimbudAssist shop/fuse modes).



## 4. Next Phase Instructions

1. **Wire format / remapped-log feasibility — CLOSED (§2.7e):** plain JSON (`[SerializeField]` structs, all plain ints), envelope `ReqPacket_BattleLog {type, uuid, platform, byte[] log}`, no hash/HMAC/signature. Remapping = re-derive the narrative in one pre-serialization hook; invariants §2.7c.
2. **Stamina economy (OPEN, §3.4):** `StaminaManager.Update` (RVA `0x1ACE5E0`), `ReserveFullStaminaPush` (`0x1ACEA90`), server-resync rules — run a SixDegrees bundle from these VAs before implementing any farm loop.
3. **Dungeon/shop settlement (OPEN, §3.5):** `Set.GetEgoGifts` (VA `0x181F2A8E0`) + shop/fuse packets — client-validated vs server-settled audit for LimbudAssist shop/fuse modes.
4. **Optional (LimbudAssist) — PARKED as "architecturally feasible, intentionally unbuilt" (external review, 2026-12-10):** re-arming trigger = any §2.7d feature with "Visible in uploaded log? = YES" (HP/damage/round/immortality class) becomes planned; time-scale-only has zero `BattleLogSet` footprint, so the sanitizer + fail-closed native precheck (§4.4(a)) stay spec-only until then. **Pre-serialization log-sanitizer prototype** — hook `BattleLogger_V2.SendLog` (`0x181DFA130`), mutate the managed `BattleLogSet` (all plain ints), re-derive per-unit HP/MP trajectories so §2.7c holds; keep real uuid/roster/egs/timestamps. **Implementation constraints (update-robustness, `RE_PLAYBOOK_GLOBAL.md` §5–6):** BepInEx 6 IL2CPP (proven loader — LimbudAssist plugin already runs on it); resolve `SendLog`/`ToString` by class+method name and every struct field by name at plugin startup (zero hardcoded VAs/offsets — function VAs move on every update; struct field offsets move only on source-level structural change); `[SerializeField]` JSON field names are the most durable anchors (server-parsed wire keys); fail-safe startup check diffs the resolved name set against the pinned build and disables the sanitizer with a log line on drift; pin tested game version + `GameAssembly` hash in this file. **Runtime safety (the highest-risk implementation item in this doc — the only code that ships):** (a) *Fail-closed invariant checker with native precheck:* the "native log is consistent" guarantee holds **only if the sanitizer is the sole mutation point**, so **step 0: validate the in-memory `BattleLogSet` against the 7 invariants (§2.7c) BEFORE any sanitization is applied** (cheap read-only pass over plain ints; turns "by construction" into a runtime-tested fact and catches concurrent mutation points — other plugins, external memory writers, multi-feature crosstalk). Native passes → proceed, and the sanitized output must pass all 7; on failure, **abort sanitization and send the verified-clean native log**. Native precheck fails → emit a **visible operator warning naming the failed invariants**, auto-disable conflicting same-plugin features for subsequent battles (external writers are unreachable — the warning is the only signal), then attempt best-effort repair of the current log (send the repaired version if it passes all 7; otherwise send the least-deviant one with the warning). "Abort" is at the *feature* level (stop sanitizing, warn, degrade visibly) — never at the *upload* level: a missing `ReqPacket_BattleLog` for a completed battle is a more conspicuous anomaly than a sanitized-but-plausible one; (b) *Kill-switch:* runtime toggle (config/console) to disable sanitization per-session, auto-engaged by the startup drift check; (c) *Shadow-flagging assumption (unobservable, design for it):* server-side strictness is unknown — assume statistical/per-account scoring accumulates across sessions, so prefer the native log over a borderline-sanitized one.
5. After each slice: move answers into §2 with RVAs/dump lines, mark §3 items CLOSED, and register new artifacts in both this file and `RE_PLAYBOOK.md` (§1/§4).