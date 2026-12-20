# RE Playbook — Limbus Company PC (`GameAssembly.dll`)

> Workspace: `D:\Games and Apps\Coding\Shenanigaans` · Target imagebase `0x180000000` · Downstream consumer: **LimbudAssist** (BepInEx IL2CPP plugin + Python/PySide6 bridge — see `README.md`).
>
> **Maintenance rules (this file is dynamic):**
> - `HANDOFF.md` = state of the *current task* (what's CLOSED / OPEN). This file = the **Limbus instance** of the cross-task procedure (how we work). Read HANDOFF first, then this.
> - `RE_PLAYBOOK_GLOBAL.md` = universal, game-agnostic methodology (two universal pipelines, techniques T1–T7, offset-stability classes, injection-layer decision). This file is the concrete Limbus instance of it; target-specific facts live here, not in the global one.
> - Proven technique → add/refresh under §3 **with date + evidence anchor**. No speculation in §3.
> - Artifact added/renamed → fix §1 table in the same session.
> - Stale rule → fix in place when new evidence invalidates it (never leave dead text silently).

## 0. Session rules (every agent)
1. **HANDOFF.md first.** Never re-trace a thread marked CLOSED (vtable slot171, timescale groups A–F, `ba` predicate, damage executor §2.3, wire format §2.7e). Re-doing closed work burns session budget.
2. **Dump is truth, IDA is hypothesis.** `sub_*` names and decompiler types are guesses; `il2cpp.cs` field tables (`[SerializeField]` + method VA ranges) are fact. Close a thread only with evidence: VA **and** dump line number (or a unique byte pattern).
3. **Close explicitly.** Answer → HANDOFF §2.x with evidence; mark CLOSED in §3; every OPEN question gets a concrete next action (address to decompile, file to read).
4. **Context budget:** after 4–5 heavy decompiles/reads, checkpoint HANDOFF.md and continue via `/newtask` instead of degrading in-context memory.
5. **One scoped goal per slice.** "Close the wire format" converges in a session; "analyze the battle system" never does.

## 1. Artifact map (reuse — do not re-derive)
| Artifact | Role |
|---|---|
| `HANDOFF.md` | Living task state: §1 objective, §2.1–2.7 verified findings (CLOSED), §3 open, §4 next phase. |
| `RE_PLAYBOOK.md` | This file — Limbus instance: artifacts, VAs, findings, invariants. |
| `RE_PLAYBOOK_GLOBAL.md` | Universal methodology (any game): §3 pipelines (server-verifiability + AC surface), §4 techniques T1–T7, §5 offset stability, §6 BepInEx-vs-manual-injection rule. |
| `LimbusDump\cs\il2cpp.cs` | C# dump: class/struct field tables with `[SerializeField]` + constructor/method **VA ranges**. Source of truth for types, wire fields, exact addresses. |
| `LimbusDump\cs\overlay_symbols.json` | VA → symbol overlay. First stop when decompilation shows `sub_*`/`qword_*`. |
| `six_degrees_*.json` ×16 | Neighborhood graphs rooted at key functions (schema §3.2). Filename = anchor, e.g. `six_degrees_battlesendlog.json` = root `BattleLogger_V2.SendLog`. |
| `timemanager_and_boot_map.md` | CLOSED: timescale call groups A–F, `SpeedHackDetector`, `Application.genuine`. |
| `actk_boundary_map.md` | CLOSED: ACTk detector surface, bootstraps, liveness polls, clock sensors. |
| `find_vtable_slot171.py` | Template: IDA-side verification script (run via `py_exec_file`). |
| IDA local-HTTP MCP | `GameAssembly.dll` IDB, Hex-Rays ready. **Keep it alive on this IDB between sessions**; verify with `server_health`. |

## 2. User-side contract (what makes the agent fast)
- **Keep IDA + MCP alive** on the same IDB; tell the agent before closing/reloading the IDB.
- **One scoped goal per message**, plus explicit DONE/OPEN status for known threads ("wire format closed — don't retrace").
- **Pass anchors, not adjectives:** addresses, string literals, type names, dump lines. "0x181DF8850 boxes the log" beats "the log send function".
- **Drop artifacts in the workspace and point at them** (graph exports, captures, configs) — agents parse JSON faster than prose.
- **Label confirmed vs assumed** in requests ("server rewards from log — packet capture" vs "we think").
- **Ask for a HANDOFF.md checkpoint** before switching context (or let the session end right after one) so `/newtask` inherits clean state.
- **Don't rename/move dump files** without a note — §1 paths go stale.

## 3. Techniques (proven — dated, evidence-anchored)
### 3.1 Dump-first struct / wire verification
Grep `struct X|class X` in `il2cpp.cs` → read ~30-line region → the `[SerializeField]` table **is** the exact wire field set (only `[SerializeField]` fields serialize), plus constructor + method VAs to decompile. Settles plain `int` vs `Obscured*`, field names/order, and gives exact addresses.
*Proof:* all 10 `BattleLogSet` payload types are plain ints → wire is plain JSON, no integrity (HANDOFF §2.7e, 2026-12-10).
### 3.2 `six_degrees_*.json` as navigation (schema `six-degrees-ida/v1`)
Per file: `root` (anchor VA), `max_hops`/`effective_hops`, `summary.node_count/edge_count/confidence`, `summary.top_roles` (ML domain probabilities with **hop-tagged evidence symbols**, e.g. `sym:BattleLogSet.ToString (hop 1)`), `summary.shared_offsets` (struct offsets **co-touched by multiple subgraph functions** → cluster/struct identification), then the node/edge lists.
*Use:* lost in an area → open the bundle with the closest anchor → walk hop-1 neighbors before blind grep; `shared_offsets` shows which struct a function cluster works on. Regenerate for new areas/code updates (same tool, `max_hops=2`, `max_nodes=40–45`), save as `six_degrees_<Anchor>.json` at root.
*Proof:* the battlesendlog bundle (root `0x181DFA130`) surfaced `BattleLogSet.ToString` (hop 1), `IsEnableBLogSync` (hop 1), `JsonUtility.ToJson` (hop 2) in one load (2026-12-10).
### 3.3 Method-table / vtable neighborhood matching
Pick one known virtual-function VA (from the dump) → unique image-wide 8-byte pointer hit = method-table base candidate → verify a neighborhood (±8 slots) before trusting any slot label. **Layout is 16-byte `VirtualInvokeData{methodPtr @+0, invokeData/MethodInfo* @+8}` per slot** — a slot's method lives at an even `+N*16` offset and its `MethodInfo*` at `+N*16+8`; do NOT read a method and its adjacent `MethodInfo` as two separate 8-byte slots. The hit base is typically the static `.rdata` `s_methodPointers` array (e.g. `BattleUnitModel` anchor `0x18988E940`), which the runtime instantiates into the per-instance `Il2CppClass` vtable — it is not the vtable object itself. *Proof:* the `BattleUnitModel` exclusion-predicate call reads method `0x18183BE00` @ `+0x558` and its `MethodInfo*` `0x18183C500` @ `+0x560` = slot 171's two halves (HANDOFF §2.7a–b). Still catches slot mislabels (slot 165 is **not** `GetHp`).

### 3.4 Closed invariants checklist (before calling any mod "safe")
Check the change against the server-visible surface — the **canonical 7-item invariant set in HANDOFF §2.7c (single source of truth)**: ① end-state = start ± deltas + logged heals · ② per-round snapshot monotonicity per uid · ③ uid roster stability across rounds (both factions) · ④ sequential bare `w`/`r` counters vs stage structure (dump L995755-995757) · ⑤ ego-stock ledger · ⑥ damage/MP within formula bands of known stats · ⑦ `uuid`/`PacketId`/`ServerTime` timestamp coherence incl. cross-packet cadence. Touches any → pre-serialization sanitizer pass is mandatory (hook `SendLog` `0x181DFA130` or `ToString` `0x181DF8850`; mutate managed `BattleLogSet` — plain ints, no decryption needed); fail-closed: invariant violation ⇒ send the native unmodified log, never skip the upload (HANDOFF §4 item 4).
### 3.5 Overlay resolution workflow
Decompilation shows `sub_*`/`qword_*` → check `overlay_symbols.json` → if missing: decompile, name via `rename` tool, **add to the overlay file** so future sessions inherit it.
### 3.6 Detector-surface triage via bundles
For "is X detected?" questions, root a bundle at the detector method (e.g. `SpeedHackDetector_Update`): hop-1 = everything it reads/calls (sensors, sinks, liveness); `top_roles` shows wall-clock vs input vs memory-based detection.
*Proof:* timescale detection = client-side wall-clock ratio; `ObscuredInt` keys = per-run `System.Random` (HANDOFF §2.1, §2.5).

## 4. Log
- 2026-12-10: external review round 2. **Accepted:** ×2/×4 risk split (×4 = MEDIUM–HIGH cadence outlier) + `Time.timeScale` write-only-if-below-target guard (HANDOFF §2.7d); `SpeedHackDetector` cross-scene persistence CLOSED-by-design via `KeepAliveBehaviour.keepAlive=true` + "survive scene load" tooltip (dump L444773) → all scenes monitored, 1-line DDOL formal check residual; §4 sanitizer PARKED (re-arm trigger: any log-visible feature). (The round's "8-byte `code_func*` / slot 171 = `RightAfterGetAnyBuff` / `test al,al` non-predicate" conclusions were later corrected — see the 2026-12-12 entry: table base = `s_methodPointers`, slot 171 = `VirtualInvokeData{method, MethodInfo}` = a `bool` exclusion predicate, exact name deferred.) Architecture and feature matrix unchanged.
- 2026-12-10: spec tightened (external review, both nits accepted with refinements): HANDOFF §4.4(a) fail-closed now requires a **native precheck** (validate in-memory log against the 7 invariants BEFORE sanitization — the "by construction" guarantee holds only if the sanitizer is the sole mutation point; native fails → visible operator warning + auto-disable conflicting same-plugin features + best-effort repair; "abort" = feature level, never skip the upload). HANDOFF §2.7d instant-kill row: sanitization = formula-consistent *lethal* value (`V*` = current HP exactly AND within band — one-shot iff `HP ≤ band_max`, else multi-round spread) + snapshot reconciliation for affected rounds (local, not full re-sim). Architecture and matrix unchanged.
- 2026-12-10: §3.4 realigned to the **canonical 7-item invariant set** in HANDOFF §2.7c (round/wave upgraded to direct bare `w`/`r` wire fields, dump L995755-995757; cross-packet cadence added as #7). HANDOFF edits same session: §2.7d time-scale row LOW → **LOW–moderate** (server-side cross-packet cadence residual); §2.4(c) round row PARTIAL → YES (stale "no bare counter field" dropped); §2.5 Consequence: memory-write vs log-layer dominance stated (setter clamp vs raw-write delta leak + background key-rotation race); §4 item 4: fail-closed sanitizer + kill-switch added.
- 2026-12-10: created `RE_PLAYBOOK_GLOBAL.md` (universal methodology generalized from this instance). This file is now the Limbus instance; header + §1 artifact map updated.
- 2026-12-10: created. Wire format CLOSED (plain JSON, no integrity — HANDOFF §2.7e). six_degrees count corrected 8→16 in HANDOFF §2.2. Techniques §3.1–3.6 recorded.