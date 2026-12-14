using System;
using System.Collections.Generic;
using System.Text.Json;
using BattleUI.Operation;

namespace LimbudBridge;

internal sealed class BattleService
{
    public byte[] CaptureBattleStateJson()
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var sc = global::StageController._instance;
                if (sc == null || !sc.IsStageRunning)
                {
                    writer.WriteBoolean("available", false);
                    writer.WriteBoolean("inBattle", false);
                    writer.WriteString("phase", "NONE");
                    writer.WriteNumber("phaseId", (int)global::STAGE_PHASE.NONE);
                    writer.WriteEndObject();
                    return;
                }

                var phase = sc.Phase;
                var round = 0;
                try { round = sc.GetCurrentRound(); } catch { }

                writer.WriteBoolean("available", true);
                writer.WriteBoolean("inBattle", true);
                writer.WriteString("phase", phase.ToString());
                writer.WriteNumber("phaseId", (int)phase);
                writer.WriteString("stageType", sc.StageType.ToString());
                writer.WriteNumber("stageId", sc.StageModel?.ClassInfo?.id ?? 0);
                writer.WriteNumber("round", round);
                writer.WriteNumber("wave", sc._waveCount);
                writer.WriteBoolean("isEndStage", sc._isEndStageCalled);

                var bom = UnityLookup.FindAny<global::BattleObjectManager>();
                WriteAllies(writer, bom, round);
                WriteEnemies(writer, bom, round);
                WriteSinStock(writer);

                var opCtrl = UnityLookup.FindAny<NewOperationController>();
                WriteClashesAndOperation(writer, opCtrl);
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("available", false);
                writer.WriteBoolean("inBattle", false);
                writer.WriteString("error", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 8192, indented: false);
    }

    public byte[] ExecuteBattleAutoJson(BattleAutoRequest request)
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var sc = global::StageController._instance;
                if (sc == null || !sc.IsStageRunning)
                {
                    writer.WriteBoolean("ok", false);
                    writer.WriteString("reason", "No active battle stage");
                    writer.WriteEndObject();
                    return;
                }

                if (sc.Phase != global::STAGE_PHASE.WAIT_COMMAND)
                {
                    writer.WriteBoolean("ok", false);
                    writer.WriteString("phase", sc.Phase.ToString());
                    writer.WriteString("reason", $"Battle phase is {sc.Phase}, expected WAIT_COMMAND");
                    writer.WriteEndObject();
                    return;
                }

                var opCtrl = UnityLookup.FindAny<NewOperationController>();
                var autoMgr = UnityLookup.IsUnityAlive(opCtrl) && UnityLookup.IsUnityAlive(opCtrl!.AutoSelectManager)
                    ? opCtrl.AutoSelectManager
                    : UnityLookup.FindAny<NewOperationAutoSelectManager>();

                var mode = (request.Mode ?? string.Empty).Trim().ToLowerInvariant();
                var toggled = false;
                if (mode is "win_rate" or "winrate")
                {
                    if (!UnityLookup.IsUnityAlive(autoMgr))
                    {
                        writer.WriteBoolean("ok", false);
                        writer.WriteString("reason", "NewOperationAutoSelectManager not found");
                        writer.WriteEndObject();
                        return;
                    }

                    autoMgr!.SetWinRateToggle(true);
                    toggled = true;
                }
                else if (mode == "damage")
                {
                    if (!UnityLookup.IsUnityAlive(autoMgr))
                    {
                        writer.WriteBoolean("ok", false);
                        writer.WriteString("reason", "NewOperationAutoSelectManager not found");
                        writer.WriteEndObject();
                        return;
                    }

                    autoMgr!.SetDamageToggle(true);
                    toggled = true;
                }
                else if (mode != string.Empty && mode != "none")
                {
                    writer.WriteBoolean("ok", false);
                    writer.WriteString("reason", $"Unsupported auto mode: {request.Mode}");
                    writer.WriteEndObject();
                    return;
                }

                var battleStarted = false;
                if (request.StartBattle)
                {
                    if (UnityLookup.IsUnityAlive(opCtrl) && !opCtrl!.IsSelectedEmpty())
                    {
                        opCtrl.CompleteCommand(false);
                        battleStarted = true;
                    }
                }

                writer.WriteBoolean("ok", toggled || battleStarted);
                writer.WriteString("mode", mode);
                writer.WriteBoolean("toggled", toggled);
                writer.WriteBoolean("battleStarted", battleStarted);
                writer.WriteString("phase", sc.Phase.ToString());
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("ok", false);
                writer.WriteString("error", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 512, indented: false);
    }

    public byte[] ExecuteBattleActionJson(BattleActionRequest request)
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var action = (request.Action ?? string.Empty).Trim().ToLowerInvariant();
                writer.WriteString("action", action);

                var sc = global::StageController._instance;
                if (sc == null || !sc.IsStageRunning)
                {
                    writer.WriteBoolean("ok", false);
                    writer.WriteString("reason", "No active battle stage");
                    writer.WriteEndObject();
                    return;
                }

                if (sc.Phase != global::STAGE_PHASE.WAIT_COMMAND)
                {
                    writer.WriteBoolean("ok", false);
                    writer.WriteString("phase", sc.Phase.ToString());
                    writer.WriteString("reason", $"Battle phase is {sc.Phase}, expected WAIT_COMMAND");
                    writer.WriteEndObject();
                    return;
                }

                if (action is "defend" or "defense" or "toggle_defense" or "equip_defense" or "unequip_defense")
                {
                    var opCtrl = UnityLookup.FindAny<NewOperationController>();
                    if (!UnityLookup.IsUnityAlive(opCtrl) || opCtrl!._sinActionSlotList == null)
                    {
                        writer.WriteBoolean("ok", false);
                        writer.WriteString("reason", "NewOperationController or slot list unavailable");
                        writer.WriteEndObject();
                        return;
                    }

                    var targetSlot = FindTargetSinActionSlot(opCtrl._sinActionSlotList, request.SinnerId, request.SlotIndex);
                    if (!UnityLookup.IsUnityAlive(targetSlot) || targetSlot!.SinAction == null)
                    {
                        writer.WriteBoolean("ok", false);
                        writer.WriteString("reason", $"Matching slot not found for sinnerId={request.SinnerId}, slotIndex={request.SlotIndex}");
                        writer.WriteEndObject();
                        return;
                    }

                    var sinAction = targetSlot.SinAction;
                    var wasDefense = sinAction.IsAlreadyEquipedDefense();
                    var wantDefense = action switch
                    {
                        "unequip_defense" => false,
                        "toggle_defense" => !wasDefense,
                        _ => true,
                    };

                    if (wantDefense && !wasDefense)
                    {
                        sinAction.EquipDefenseSin();
                    }
                    else if (!wantDefense && wasDefense)
                    {
                        sinAction.UnEquipDefenseSin(true, false);
                    }

                    try
                    {
                        if (sc.StageType == global::STAGE_BATTLE_TYPE.Abnormality)
                        {
                            targetSlot.UpdateStateForAb();
                        }
                        else
                        {
                            targetSlot.UpdateStateForNormal(false);
                        }
                    }
                    catch
                    {
                        // Visual refresh best-effort; model state already updated.
                    }

                    var isDefenseNow = sinAction.IsAlreadyEquipedDefense();
                    writer.WriteBoolean("ok", true);
                    writer.WriteBoolean("supported", true);
                    writer.WriteNumber("sinnerId", sinAction.UnitModel != null ? sinAction.UnitModel.GetCharacterID() : 0);
                    writer.WriteNumber("slotInstanceId", sinAction.InstanceID);
                    writer.WriteBoolean("wasDefense", wasDefense);
                    writer.WriteBoolean("isDefense", isDefenseNow);
                    writer.WriteEndObject();
                    return;
                }

                // Future v2 Railway actions (e.g. target_part, ego_select) are accepted without HTTP error.
                writer.WriteBoolean("ok", false);
                writer.WriteBoolean("supported", false);
                writer.WriteString("reason", $"Action '{request.Action}' is reserved for v2 Refraction Railway.");
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("ok", false);
                writer.WriteString("error", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 512, indented: false);
    }

    private static NewOperationSinActionSlot? FindTargetSinActionSlot(
        Il2CppSystem.Collections.Generic.List<NewOperationSinActionSlot> slots,
        int? sinnerId,
        int slotIndex)
    {
        var matchCount = 0;
        for (var i = 0; i < slots.Count; i++)
        {
            var slot = slots[i];
            if (!UnityLookup.IsUnityAlive(slot) || slot!.SinAction == null)
            {
                continue;
            }

            var unit = slot.SinAction.UnitModel;
            if (sinnerId.HasValue)
            {
                if (unit == null)
                {
                    continue;
                }

                var charId = 0;
                var unitId = 0;
                try { charId = unit.GetCharacterID(); } catch { }
                try { unitId = unit.GetUnitID(); } catch { }

                if (charId != sinnerId.Value && unitId != sinnerId.Value && unit.InstanceID != sinnerId.Value)
                {
                    continue;
                }
            }

            if (matchCount == Math.Max(0, slotIndex))
            {
                return slot;
            }

            matchCount++;
        }

        return null;
    }

    private static void WriteAllies(Utf8JsonWriter writer, global::BattleObjectManager? bom, int round)
    {
        writer.WriteStartArray("allies");
        try
        {
            var allies = UnityLookup.IsUnityAlive(bom)
                ? bom!.GetModelList(global::UNIT_FACTION.PLAYER, true)
                : null;
            if (allies != null)
            {
                for (var i = 0; i < allies.Count; i++)
                {
                    var u = allies[i];
                    if (u == null) continue;
                    WriteUnitBase(writer, u, round, isEnemy: false);
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
    }

    private static void WriteEnemies(Utf8JsonWriter writer, global::BattleObjectManager? bom, int round)
    {
        writer.WriteStartArray("enemies");
        try
        {
            var enemies = UnityLookup.IsUnityAlive(bom)
                ? bom!.GetModelList(global::UNIT_FACTION.ENEMY, true)
                : null;
            if (enemies != null)
            {
                for (var i = 0; i < enemies.Count; i++)
                {
                    var u = enemies[i];
                    if (u == null) continue;
                    WriteUnitBase(writer, u, round, isEnemy: true);
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
    }

    private static void WriteUnitBase(Utf8JsonWriter writer, global::BattleUnitModel u, int round, bool isEnemy)
    {
        writer.WriteStartObject();
        writer.WriteNumber("instanceId", u.InstanceID);

        var unitId = 0;
        var charId = 0;
        var name = string.Empty;
        var shield = 0;
        var isDead = false;
        var isBreak = false;
        var hpRatio = 0f;
        try { unitId = u.GetUnitID(); } catch { }
        try { charId = u.GetCharacterID(); } catch { }
        try { name = u.GetName() ?? string.Empty; } catch { }
        try { shield = u.GetShield(); } catch { }
        try { isDead = u.IsDead(); } catch { }
        try { isBreak = u.IsBreak(); } catch { }
        try { hpRatio = u.GetHpRatio(); } catch { }

        writer.WriteNumber("unitId", unitId);
        writer.WriteNumber("characterId", charId);
        writer.WriteNumber("sinnerId", charId);
        writer.WriteString("name", name);
        writer.WriteNumber("hp", u.Hp);
        writer.WriteNumber("maxHp", u.MaxHp);
        JsonWriterHelpers.WriteFiniteNumber(writer, "hpRatio", hpRatio);
        writer.WriteNumber("shield", shield);
        writer.WriteNumber("mp", u.Mp);
        writer.WriteBoolean("isDead", isDead);
        writer.WriteBoolean("isBreak", isBreak);

        if (isEnemy)
        {
            var abno = u.TryCast<global::BattleUnitModel_Abnormality>();
            var part = u.TryCast<global::BattleUnitModel_Abnormality_Part>();
            writer.WriteBoolean("isAbnormality", abno != null);
            writer.WriteBoolean("isPart", part != null);
            if (part != null)
            {
                writer.WriteNumber("parentInstanceId", part.Abnormality != null ? part.Abnormality.InstanceID : 0);
                writer.WriteBoolean("isDestroyed", part._isDestroyed);
                writer.WriteBoolean("isVanished", part._isVanished);
            }
            else
            {
                writer.WriteNumber("parentInstanceId", 0);
                writer.WriteBoolean("isDestroyed", false);
                writer.WriteBoolean("isVanished", false);
            }

            writer.WriteStartArray("partInstanceIds");
            if (abno?.PartList != null)
            {
                for (var p = 0; p < abno.PartList.Count; p++)
                {
                    var pModel = abno.PartList[p];
                    if (pModel != null)
                    {
                        writer.WriteNumberValue(pModel.InstanceID);
                    }
                }
            }

            writer.WriteEndArray();
        }

        writer.WriteStartArray("buffs");
        try
        {
            var buffs = u.GetBuffInfos(round);
            if (buffs != null)
            {
                for (var b = 0; b < buffs.Count; b++)
                {
                    var info = buffs[b];
                    if (info == null) continue;
                    writer.WriteStartObject();
                    writer.WriteString("keyword", info.GetKeyword().ToString());
                    writer.WriteNumber("stack", info.GetStack());
                    writer.WriteNumber("turn", info.GetTurn());
                    writer.WriteEndObject();
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();

        writer.WriteStartArray("slots");
        try
        {
            var sinActions = u.GetSinActionList();
            if (sinActions != null)
            {
                for (var s = 0; s < sinActions.Count; s++)
                {
                    var sa = sinActions[s];
                    if (sa == null) continue;
                    var action = sa.CurrentBattleAction;
                    var skill = action?.Skill;
                    var mainTarget = action?.GetMainTarget();
                    var mainTargetSlot = action?.GetMainTargetSinAction();

                    writer.WriteStartObject();
                    writer.WriteNumber("slotIndex", s);
                    writer.WriteNumber("slotInstanceId", sa.InstanceID);
                    writer.WriteNumber("skillId", skill != null ? skill.GetID() : 0);
                    writer.WriteString("skillName", skill != null ? (skill.GetSkillName() ?? string.Empty) : string.Empty);
                    writer.WriteBoolean("isDefense", action != null && action.IsDefense());
                    writer.WriteBoolean("isAlreadyEquippedDefense", sa.IsAlreadyEquipedDefense());
                    writer.WriteNumber("targetUnitId", mainTarget != null ? mainTarget.InstanceID : 0);
                    writer.WriteNumber("targetSlotInstanceId", mainTargetSlot != null ? mainTargetSlot.InstanceID : 0);
                    writer.WriteEndObject();
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
        writer.WriteEndObject();
    }

    private static void WriteSinStock(Utf8JsonWriter writer)
    {
        writer.WriteStartObject("sinStock");
        try
        {
            var sinMgr = global::SinManager._instance;
            var dict = sinMgr?.GetAttributeStock(global::UNIT_FACTION.PLAYER);
            if (dict != null)
            {
                foreach (var kv in dict)
                {
                    writer.WriteNumber(kv.Key.ToString(), kv.Value);
                }
            }
        }
        catch
        {
        }

        writer.WriteEndObject();
    }

    private static void WriteClashesAndOperation(Utf8JsonWriter writer, NewOperationController? opCtrl)
    {
        writer.WriteStartArray("clashes");
        try
        {
            if (UnityLookup.IsUnityAlive(opCtrl) && opCtrl!._sinActionSlotList != null)
            {
                var slots = opCtrl._sinActionSlotList;
                var slotCountPerSinner = new Dictionary<int, int>();

                for (var i = 0; i < slots.Count; i++)
                {
                    var opSlot = slots[i];
                    if (!UnityLookup.IsUnityAlive(opSlot) || opSlot!.SinAction == null)
                    {
                        continue;
                    }

                    var sa = opSlot.SinAction;
                    var unit = sa.UnitModel;
                    var sinnerId = 0;
                    var unitInstanceId = 0;
                    if (unit != null)
                    {
                        try { sinnerId = unit.GetCharacterID(); } catch { }
                        unitInstanceId = unit.InstanceID;
                    }

                    slotCountPerSinner.TryGetValue(sinnerId, out var perSinnerIdx);
                    slotCountPerSinner[sinnerId] = perSinnerIdx + 1;

                    var action = sa.CurrentBattleAction;
                    var winrateText = ExtractWinrateText(opSlot);
                    var normalizedSection = NormalizeWinrateSection(winrateText);
                    var isFatal = string.Equals(normalizedSection, "IMPOSSIBLE", StringComparison.OrdinalIgnoreCase)
                                  || string.Equals(normalizedSection, "VERY_DISADVANTAGE", StringComparison.OrdinalIgnoreCase);

                    var oppAction = action?._oneOnOneDuelOpponentAction;
                    var oppUnit = oppAction?.Model ?? action?.GetMainTarget();

                    writer.WriteStartObject();
                    writer.WriteNumber("globalSlotIndex", i);
                    writer.WriteNumber("slotIndex", perSinnerIdx);
                    writer.WriteNumber("slotInstanceId", sa.InstanceID);
                    writer.WriteNumber("sinnerId", sinnerId);
                    writer.WriteNumber("unitInstanceId", unitInstanceId);
                    writer.WriteBoolean("isDefense", action != null && action.IsDefense());
                    writer.WriteBoolean("isAlreadyEquippedDefense", sa.IsAlreadyEquipedDefense());
                    writer.WriteBoolean("isDuel", action != null && action._isOneOnOneDuelState);
                    writer.WriteNumber("targetUnitId", oppUnit != null ? oppUnit.InstanceID : 0);
                    writer.WriteString("winrateText", winrateText);
                    writer.WriteString("winrate", normalizedSection);
                    writer.WriteString("winrateSection", normalizedSection);
                    writer.WriteBoolean("isFatal", isFatal);
                    writer.WriteEndObject();
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();

        writer.WriteStartObject("operation");
        try
        {
            if (UnityLookup.IsUnityAlive(opCtrl))
            {
                writer.WriteBoolean("available", true);
                writer.WriteBoolean("isSelectedAll", opCtrl!.IsSelectedAll());
                writer.WriteBoolean("isSelectedEmpty", opCtrl.IsSelectedEmpty());
                var autoMgr = opCtrl.AutoSelectManager;
                writer.WriteBoolean("winRateToggleOn", UnityLookup.IsUnityAlive(autoMgr) && autoMgr!.ToggleIsOn(true));
                writer.WriteBoolean("damageToggleOn", UnityLookup.IsUnityAlive(autoMgr) && autoMgr!.ToggleIsOn(false));
            }
            else
            {
                writer.WriteBoolean("available", false);
                writer.WriteBoolean("isSelectedAll", false);
                writer.WriteBoolean("isSelectedEmpty", true);
                writer.WriteBoolean("winRateToggleOn", false);
                writer.WriteBoolean("damageToggleOn", false);
            }
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("available", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static string ExtractWinrateText(NewOperationSinActionSlot opSlot)
    {
        try
        {
            var selected = opSlot.GetSelectedSlot()?.TryCast<NewOperationSinSlot>();
            if (UnityLookup.IsUnityAlive(selected) &&
                UnityLookup.IsUnityAlive(selected!.SkillSlot) &&
                UnityLookup.IsUnityAlive(selected.SkillSlot.tmp_winRate) &&
                UnityLookup.IsUnityAlive(selected.SkillSlot._winRateObj) &&
                selected.SkillSlot._winRateObj.activeInHierarchy)
            {
                return (selected.SkillSlot.tmp_winRate.text ?? string.Empty).Trim();
            }

            foreach (var candidate in new[] { opSlot.FirstSinSlot, opSlot.SecondSinSlot })
            {
                if (UnityLookup.IsUnityAlive(candidate) &&
                    UnityLookup.IsUnityAlive(candidate!.SkillSlot) &&
                    UnityLookup.IsUnityAlive(candidate.SkillSlot.tmp_winRate) &&
                    UnityLookup.IsUnityAlive(candidate.SkillSlot._winRateObj) &&
                    candidate.SkillSlot._winRateObj.activeInHierarchy)
                {
                    var text = (candidate.SkillSlot.tmp_winRate.text ?? string.Empty).Trim();
                    if (!string.IsNullOrEmpty(text))
                    {
                        return text;
                    }
                }
            }
        }
        catch
        {
        }

        return string.Empty;
    }

    private static string NormalizeWinrateSection(string rawText)
    {
        if (string.IsNullOrWhiteSpace(rawText))
        {
            return string.Empty;
        }

        var lower = rawText.Trim().ToLowerInvariant();
        if (lower.Contains("hopeless") || lower.Contains("impossible") || lower.Contains("절망"))
        {
            return "IMPOSSIBLE";
        }

        if (lower.Contains("struggling") || lower.Contains("very_disadvantage") || lower.Contains("불리"))
        {
            return "VERY_DISADVANTAGE";
        }

        if (lower.Contains("unfavored") || lower.Contains("disadvantage"))
        {
            return "DISADVANTAGE";
        }

        if (lower.Contains("neutral") || lower.Contains("balanced") || lower.Contains("균형"))
        {
            return "BALANCED";
        }

        if (lower.Contains("dominating") || lower.Contains("very_advantage") || lower.Contains("압도"))
        {
            return "VERY_ADVANTAGE";
        }

        if (lower.Contains("favored") || lower.Contains("advantage") || lower.Contains("우세"))
        {
            return "ADVANTAGE";
        }

        return rawText.Trim().ToUpperInvariant();
    }
}
