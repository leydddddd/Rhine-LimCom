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
                var stageType = sc.StageType.ToString();
                var stageId = sc.StageModel?.ClassInfo?.id ?? 0;
                var wave = sc._waveCount;
                var isEndStage = sc._isEndStageCalled;
                try { round = sc.GetCurrentRound(); } catch { }

                writer.WriteBoolean("available", true);
                writer.WriteBoolean("inBattle", true);
                writer.WriteString("phase", phase.ToString());
                writer.WriteNumber("phaseId", (int)phase);
                writer.WriteString("stageType", stageType);
                writer.WriteNumber("stageId", stageId);
                writer.WriteNumber("round", round);
                writer.WriteNumber("wave", wave);
                writer.WriteBoolean("isEndStage", isEndStage);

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

                    var isAb = GetIsAbnormalityBattle(opCtrl, sc);
                    global::BattleUnitModel? prevTarget = null;
                    global::SinActionModel? prevTargetSlot = null;
                    try
                    {
                        var beforeAction = sinAction.CurrentBattleAction;
                        prevTarget = beforeAction?.GetMainTarget();
                        prevTargetSlot = beforeAction?.GetMainTargetSinAction();
                    }
                    catch
                    {
                    }

                    var usedEquipDefense = false;
                    try
                    {
                        opCtrl.EquipDefense(wantDefense, sinAction);
                        usedEquipDefense = sinAction.IsAlreadyEquipedDefense() == wantDefense;
                    }
                    catch
                    {
                        usedEquipDefense = false;
                    }

                    if (!usedEquipDefense)
                    {
                        if (wantDefense && !sinAction.IsAlreadyEquipedDefense())
                        {
                            sinAction.EquipDefenseSin();
                        }
                        else if (!wantDefense && sinAction.IsAlreadyEquipedDefense())
                        {
                            sinAction.UnEquipDefenseSin(true, false);
                        }
                    }

                    if (wantDefense)
                    {
                        EnsureFirstSlotSelected(
                            opCtrl,
                            targetSlot,
                            sinAction,
                            isAb,
                            prevTarget,
                            prevTargetSlot,
                            static act => act != null && act.IsDefense());
                    }

                    RefreshOperationSlots(opCtrl, targetSlot, isAb);

                    var isDefenseNow = sinAction.IsAlreadyEquipedDefense();
                    var curAction = sinAction.CurrentBattleAction;
                    var currentSkillId = 0;
                    var currentActionIsDefense = false;
                    try { currentSkillId = curAction?.Skill != null ? curAction.Skill.GetID() : 0; } catch { }
                    try { currentActionIsDefense = curAction != null && curAction.IsDefense(); } catch { }

                    writer.WriteBoolean("ok", true);
                    writer.WriteBoolean("supported", true);
                    writer.WriteBoolean("usedEquipDefense", usedEquipDefense);
                    writer.WriteNumber("sinnerId", sinAction.UnitModel != null ? sinAction.UnitModel.GetCharacterID() : 0);
                    writer.WriteNumber("slotInstanceId", sinAction.InstanceID);
                    writer.WriteBoolean("wasDefense", wasDefense);
                    writer.WriteBoolean("isDefense", isDefenseNow);
                    writer.WriteNumber("currentSkillId", currentSkillId);
                    writer.WriteBoolean("currentActionIsDefense", currentActionIsDefense);
                    writer.WriteEndObject();
                    return;
                }

                if (action is "ego" or "equip_ego" or "awaken_ego" or "overclock" or "overclock_ego" or "unequip_ego")
                {
                    ExecuteEgoBattleAction(writer, request, action, sc);
                    writer.WriteEndObject();
                    return;
                }

                // Future v2 Railway actions (e.g. target_part) are accepted without HTTP error.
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

    private static bool GetIsAbnormalityBattle(NewOperationController opCtrl, global::StageController sc)
    {
        try { return opCtrl.IsAbnormalityBattle(); } catch { return sc.StageType == global::STAGE_BATTLE_TYPE.Abnormality; }
    }

    private static void EnsureFirstSlotSelected(
        NewOperationController opCtrl,
        NewOperationSinActionSlot targetSlot,
        global::SinActionModel sinAction,
        bool isAb,
        global::BattleUnitModel? prevTarget,
        global::SinActionModel? prevTargetSlot,
        Func<global::BattleActionModel?, bool> isDesiredAction)
    {
        bool CheckDesired()
        {
            try
            {
                return isDesiredAction(sinAction.CurrentBattleAction);
            }
            catch
            {
                return false;
            }
        }

        if (CheckDesired())
        {
            return;
        }

        var firstSlot = targetSlot.FirstSinSlot;
        if (!UnityLookup.IsUnityAlive(firstSlot))
        {
            return;
        }

        try { opCtrl.ChangeSlotSameSinAction(firstSlot); } catch { }
        if (!CheckDesired())
        {
            try { opCtrl.DrawSlot(firstSlot); } catch { }
        }

        if (!CheckDesired())
        {
            try { opCtrl.RedrawSlot(firstSlot); } catch { }
        }

        if (isAb && prevTarget != null && prevTargetSlot != null)
        {
            try
            {
                var afterAction = sinAction.CurrentBattleAction;
                if (afterAction != null && !afterAction.HasMainTarget())
                {
                    afterAction.AddTarget(prevTargetSlot);
                }
            }
            catch
            {
            }
        }
    }

    private static void RefreshOperationSlots(
        NewOperationController opCtrl,
        NewOperationSinActionSlot targetSlot,
        bool isAb)
    {
        try
        {
            if (isAb)
            {
                targetSlot.UpdateStateForAb();
                try
                {
                    var activeSinActions = opCtrl.GetActiveSinActionModelList();
                    if (activeSinActions != null)
                    {
                        opCtrl.UpdateAllSlotForAb(activeSinActions);
                    }
                }
                catch
                {
                }
            }
            else
            {
                targetSlot.UpdateStateForNormal(false);
                try { opCtrl.UpdateAllSlotForNormal(false); } catch { }
            }
        }
        catch
        {
            // Visual refresh best-effort; model state already updated.
        }
    }

    private static void ExecuteEgoBattleAction(
        Utf8JsonWriter writer,
        BattleActionRequest request,
        string action,
        global::StageController sc)
    {
        var opCtrl = UnityLookup.FindAny<NewOperationController>();
        if (!UnityLookup.IsUnityAlive(opCtrl) || opCtrl!._sinActionSlotList == null)
        {
            writer.WriteBoolean("ok", false);
            writer.WriteBoolean("supported", true);
            writer.WriteString("reason", "NewOperationController or slot list unavailable");
            return;
        }

        var targetSlot = FindTargetSinActionSlot(opCtrl._sinActionSlotList, request.SinnerId, request.SlotIndex);
        if (!UnityLookup.IsUnityAlive(targetSlot) || targetSlot!.SinAction == null)
        {
            writer.WriteBoolean("ok", false);
            writer.WriteBoolean("supported", true);
            writer.WriteString("reason", $"Matching slot not found for sinnerId={request.SinnerId}, slotIndex={request.SlotIndex}");
            return;
        }

        var sinAction = targetSlot.SinAction;
        var unit = sinAction.UnitModel;
        if (unit == null)
        {
            writer.WriteBoolean("ok", false);
            writer.WriteBoolean("supported", true);
            writer.WriteString("reason", "Target slot has no UnitModel");
            return;
        }

        var isOverclock = action is "overclock" or "overclock_ego";
        var isUnequip = action == "unequip_ego";
        var egoList = unit.GetEgoModelList();

        global::BattleEgoModel? targetEgo = null;
        if (request.EgoId.HasValue && request.EgoId.Value > 0)
        {
            var reqId = request.EgoId.Value;
            if (egoList != null)
            {
                for (var i = 0; i < egoList.Count; i++)
                {
                    var cand = egoList[i];
                    if (cand == null) continue;
                    var candId = 0;
                    var awakenId = 0;
                    var corrosionId = 0;
                    try { candId = cand.ID; } catch { }
                    try { awakenId = cand.AwakeningSkillModel != null ? cand.AwakeningSkillModel.GetID() : 0; } catch { }
                    try { corrosionId = cand.CorrosionSkillModel != null ? cand.CorrosionSkillModel.GetID() : 0; } catch { }
                    if (candId == reqId || awakenId == reqId || corrosionId == reqId)
                    {
                        targetEgo = cand;
                        break;
                    }
                }
            }

            if (targetEgo == null)
            {
                writer.WriteBoolean("ok", false);
                writer.WriteBoolean("supported", true);
                writer.WriteString("reason", $"EGO {reqId} not found on sinner");
                return;
            }
        }
        else if (!isUnequip)
        {
            if (egoList != null)
            {
                for (var i = 0; i < egoList.Count; i++)
                {
                    var cand = egoList[i];
                    if (cand == null) continue;
                    if (isOverclock)
                    {
                        var candCorrosionId = 0;
                        try { candCorrosionId = cand.CorrosionSkillModel != null ? cand.CorrosionSkillModel.GetID() : 0; } catch { }
                        if (candCorrosionId <= 0) continue;
                    }

                    var can = false;
                    try { can = sinAction.CanEquipEgo(cand, isOverclock, isOverclock); } catch { }
                    if (can)
                    {
                        targetEgo = cand;
                        break;
                    }
                }
            }

            if (targetEgo == null)
            {
                writer.WriteBoolean("ok", false);
                writer.WriteBoolean("supported", true);
                writer.WriteString("reason", $"No equippable EGO available (overclock={isOverclock}): insufficient sin resources or invalid state");
                return;
            }
        }
        else if (egoList != null && egoList.Count > 0)
        {
            for (var i = 0; i < egoList.Count; i++)
            {
                if (egoList[i] != null)
                {
                    targetEgo = egoList[i];
                    break;
                }
            }
        }

        var isAb = GetIsAbnormalityBattle(opCtrl, sc);
        var egoId = 0;
        var egoName = string.Empty;
        if (targetEgo != null)
        {
            try { egoId = targetEgo.ID; } catch { }
            try { egoName = targetEgo.ClassInfo != null ? (targetEgo.ClassInfo.GetEgoName() ?? string.Empty) : string.Empty; } catch { }
        }

        if (!isUnequip)
        {
            if (isOverclock)
            {
                var corrosionSkillId = 0;
                try { corrosionSkillId = targetEgo!.CorrosionSkillModel != null ? targetEgo.CorrosionSkillModel.GetID() : 0; } catch { }
                if (corrosionSkillId <= 0)
                {
                    writer.WriteBoolean("ok", false);
                    writer.WriteBoolean("supported", true);
                    writer.WriteString("reason", $"EGO {egoId} has no overclock/corrosion skill");
                    return;
                }
            }

            var canEquip = false;
            try { canEquip = sinAction.CanEquipEgo(targetEgo!, isOverclock, isOverclock); } catch { }
            if (!canEquip)
            {
                writer.WriteBoolean("ok", false);
                writer.WriteBoolean("supported", true);
                writer.WriteString("reason", $"Cannot equip EGO {egoId} (overclock={isOverclock}): insufficient sin resources or invalid state");
                return;
            }

            global::BattleUnitModel? prevTarget = null;
            global::SinActionModel? prevTargetSlot = null;
            try
            {
                var beforeAction = sinAction.CurrentBattleAction;
                prevTarget = beforeAction?.GetMainTarget();
                prevTargetSlot = beforeAction?.GetMainTargetSinAction();
            }
            catch
            {
            }

            var equippedViaOp = false;
            try
            {
                opCtrl.NewEquipEgo(true, targetEgo!, sinAction, !isOverclock);
                equippedViaOp = true;
            }
            catch
            {
                equippedViaOp = false;
            }

            if (!equippedViaOp)
            {
                sinAction.EquipEgoSin(targetEgo!, isOverclock, isOverclock);
            }

            var expectedSkillId = 0;
            try
            {
                var expectedSkill = isOverclock ? targetEgo!.CorrosionSkillModel : targetEgo!.AwakeningSkillModel;
                expectedSkillId = expectedSkill != null ? expectedSkill.GetID() : 0;
            }
            catch
            {
            }

            if (expectedSkillId > 0)
            {
                EnsureFirstSlotSelected(
                    opCtrl,
                    targetSlot,
                    sinAction,
                    isAb,
                    prevTarget,
                    prevTargetSlot,
                    act => act?.Skill != null && act.Skill.GetID() == expectedSkillId);
            }
        }
        else
        {
            var unequippedViaOp = false;
            if (targetEgo != null)
            {
                try
                {
                    opCtrl.NewEquipEgo(false, targetEgo, sinAction, true);
                    unequippedViaOp = true;
                }
                catch
                {
                    unequippedViaOp = false;
                }
            }

            if (!unequippedViaOp)
            {
                sinAction.UnEquipEgoSlot();
            }
        }

        RefreshOperationSlots(opCtrl, targetSlot, isAb);

        var curAction = sinAction.CurrentBattleAction;
        var currentSkillId = 0;
        var currentSkillName = string.Empty;
        var currentActionIsDefense = false;
        try { currentSkillId = curAction?.Skill != null ? curAction.Skill.GetID() : 0; } catch { }
        try { currentSkillName = curAction?.Skill != null ? (curAction.Skill.GetSkillName() ?? string.Empty) : string.Empty; } catch { }
        try { currentActionIsDefense = curAction != null && curAction.IsDefense(); } catch { }

        writer.WriteBoolean("ok", true);
        writer.WriteBoolean("supported", true);
        writer.WriteNumber("sinnerId", unit.GetCharacterID());
        writer.WriteNumber("slotInstanceId", sinAction.InstanceID);
        writer.WriteNumber("egoId", egoId);
        writer.WriteString("egoName", egoName);
        writer.WriteBoolean("isOverclock", isOverclock);
        writer.WriteNumber("currentSkillId", currentSkillId);
        writer.WriteString("currentSkillName", currentSkillName);
        writer.WriteBoolean("currentActionIsDefense", currentActionIsDefense);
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
        finally
        {
            writer.WriteEndArray();
        }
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
        finally
        {
            writer.WriteEndArray();
        }
    }

    private static void WriteUnitBase(Utf8JsonWriter writer, global::BattleUnitModel u, int round, bool isEnemy)
    {
        var instanceId = 0;
        var unitId = 0;
        var charId = 0;
        var name = string.Empty;
        var hp = 0;
        var maxHp = 0;
        var shield = 0;
        var mp = 0;
        var isDead = false;
        var isBreak = false;
        var hpRatio = 0f;

        try { instanceId = u.InstanceID; } catch { return; }
        try { unitId = u.GetUnitID(); } catch { }
        try { charId = u.GetCharacterID(); } catch { }
        try { name = u.GetName() ?? string.Empty; } catch { }
        try { hp = u.Hp; } catch { }
        try { maxHp = u.MaxHp; } catch { }
        try { shield = u.GetShield(); } catch { }
        try { mp = u.Mp; } catch { }
        try { isDead = u.IsDead(); } catch { }
        try { isBreak = u.IsBreak(); } catch { }
        try { hpRatio = u.GetHpRatio(); } catch { }

        var isAbno = false;
        var isPart = false;
        var parentInstanceId = 0;
        var isDestroyed = false;
        var isVanished = false;
        List<int>? partInstanceIds = null;
        if (isEnemy)
        {
            try
            {
                var abno = u.TryCast<global::BattleUnitModel_Abnormality>();
                var part = u.TryCast<global::BattleUnitModel_Abnormality_Part>();
                isAbno = abno != null;
                isPart = part != null;
                if (part != null)
                {
                    try { parentInstanceId = part.Abnormality != null ? part.Abnormality.InstanceID : 0; } catch { }
                    try { isDestroyed = part._isDestroyed; } catch { }
                    try { isVanished = part._isVanished; } catch { }
                }

                if (abno?.PartList != null)
                {
                    partInstanceIds = new List<int>(abno.PartList.Count);
                    for (var p = 0; p < abno.PartList.Count; p++)
                    {
                        var pModel = abno.PartList[p];
                        if (pModel != null)
                        {
                            partInstanceIds.Add(pModel.InstanceID);
                        }
                    }
                }
            }
            catch
            {
            }
        }

        var buffSnapshots = new List<(string Keyword, int Stack, int Turn)>();
        try
        {
            var buffs = u.GetBuffInfos(round);
            if (buffs != null)
            {
                for (var b = 0; b < buffs.Count; b++)
                {
                    var info = buffs[b];
                    if (info == null) continue;
                    try
                    {
                        buffSnapshots.Add((info.GetKeyword().ToString(), info.GetStack(), info.GetTurn()));
                    }
                    catch
                    {
                    }
                }
            }
        }
        catch
        {
        }

        var slotSnapshots = new List<(int SlotIndex, int SlotInstanceId, int SkillId, string SkillName, bool IsDefense, bool IsAlreadyEquippedDefense, int TargetUnitId, int TargetSlotInstanceId)>();
        try
        {
            var sinActions = u.GetSinActionList();
            if (sinActions != null)
            {
                for (var s = 0; s < sinActions.Count; s++)
                {
                    var sa = sinActions[s];
                    if (sa == null) continue;
                    try
                    {
                        var slotInstId = sa.InstanceID;
                        var action = sa.CurrentBattleAction;
                        var skill = action?.Skill;
                        var mainTarget = action?.GetMainTarget();
                        var mainTargetSlot = action?.GetMainTargetSinAction();
                        slotSnapshots.Add((
                            s,
                            slotInstId,
                            skill != null ? skill.GetID() : 0,
                            skill != null ? (skill.GetSkillName() ?? string.Empty) : string.Empty,
                            action != null && action.IsDefense(),
                            sa.IsAlreadyEquipedDefense(),
                            mainTarget != null ? mainTarget.InstanceID : 0,
                            mainTargetSlot != null ? mainTargetSlot.InstanceID : 0));
                    }
                    catch
                    {
                    }
                }
            }
        }
        catch
        {
        }

        var egoSnapshots = new List<(int EgoId, string EgoType, string Name, int AwakeningSkillId, int CorrosionSkillId, bool IsDefault, bool CanEquipAwaken, bool CanEquipOverclock)>();
        if (!isEnemy)
        {
            try
            {
                global::SinActionModel? firstSinAction = null;
                try
                {
                    var saList = u.GetSinActionList();
                    if (saList != null && saList.Count > 0)
                    {
                        firstSinAction = saList[0];
                    }
                }
                catch
                {
                }

                var egoList = u.GetEgoModelList();
                if (egoList != null)
                {
                    for (var e = 0; e < egoList.Count; e++)
                    {
                        var ego = egoList[e];
                        if (ego == null) continue;
                        try
                        {
                            var egoId = 0;
                            var egoType = string.Empty;
                            var egoName = string.Empty;
                            var awakenId = 0;
                            var corrosionId = 0;
                            var isDefault = false;
                            var canAwaken = false;
                            var canOverclock = false;

                            try { egoId = ego.ID; } catch { }
                            try { egoType = ego.GetEgoType().ToString(); } catch { }
                            try { egoName = ego.ClassInfo != null ? (ego.ClassInfo.GetEgoName() ?? string.Empty) : string.Empty; } catch { }
                            try { awakenId = ego.AwakeningSkillModel != null ? ego.AwakeningSkillModel.GetID() : 0; } catch { }
                            try { corrosionId = ego.CorrosionSkillModel != null ? ego.CorrosionSkillModel.GetID() : 0; } catch { }
                            try { isDefault = ego.IsDefaultEgo(); } catch { }
                            if (firstSinAction != null)
                            {
                                try { canAwaken = firstSinAction.CanEquipEgo(ego, false, false); } catch { }
                                if (corrosionId > 0)
                                {
                                    try { canOverclock = firstSinAction.CanEquipEgo(ego, true, true); } catch { }
                                }
                            }

                            egoSnapshots.Add((egoId, egoType, egoName, awakenId, corrosionId, isDefault, canAwaken, canOverclock));
                        }
                        catch
                        {
                        }
                    }
                }
            }
            catch
            {
            }
        }

        writer.WriteStartObject();
        try
        {
            writer.WriteNumber("instanceId", instanceId);
            writer.WriteNumber("unitId", unitId);
            writer.WriteNumber("characterId", charId);
            writer.WriteNumber("sinnerId", charId);
            writer.WriteString("name", name);
            writer.WriteNumber("hp", hp);
            writer.WriteNumber("maxHp", maxHp);
            JsonWriterHelpers.WriteFiniteNumber(writer, "hpRatio", hpRatio);
            writer.WriteNumber("shield", shield);
            writer.WriteNumber("mp", mp);
            writer.WriteBoolean("isDead", isDead);
            writer.WriteBoolean("isBreak", isBreak);

            if (isEnemy)
            {
                writer.WriteBoolean("isAbnormality", isAbno);
                writer.WriteBoolean("isPart", isPart);
                writer.WriteNumber("parentInstanceId", parentInstanceId);
                writer.WriteBoolean("isDestroyed", isDestroyed);
                writer.WriteBoolean("isVanished", isVanished);

                writer.WriteStartArray("partInstanceIds");
                if (partInstanceIds != null)
                {
                    for (var p = 0; p < partInstanceIds.Count; p++)
                    {
                        writer.WriteNumberValue(partInstanceIds[p]);
                    }
                }

                writer.WriteEndArray();
            }

            writer.WriteStartArray("buffs");
            for (var b = 0; b < buffSnapshots.Count; b++)
            {
                var buff = buffSnapshots[b];
                writer.WriteStartObject();
                writer.WriteString("keyword", buff.Keyword);
                writer.WriteNumber("stack", buff.Stack);
                writer.WriteNumber("turn", buff.Turn);
                writer.WriteEndObject();
            }

            writer.WriteEndArray();

            writer.WriteStartArray("slots");
            for (var s = 0; s < slotSnapshots.Count; s++)
            {
                var slot = slotSnapshots[s];
                writer.WriteStartObject();
                writer.WriteNumber("slotIndex", slot.SlotIndex);
                writer.WriteNumber("slotInstanceId", slot.SlotInstanceId);
                writer.WriteNumber("skillId", slot.SkillId);
                writer.WriteString("skillName", slot.SkillName);
                writer.WriteBoolean("isDefense", slot.IsDefense);
                writer.WriteBoolean("isAlreadyEquippedDefense", slot.IsAlreadyEquippedDefense);
                writer.WriteNumber("targetUnitId", slot.TargetUnitId);
                writer.WriteNumber("targetSlotInstanceId", slot.TargetSlotInstanceId);
                writer.WriteEndObject();
            }

            writer.WriteEndArray();

            if (!isEnemy)
            {
                writer.WriteStartArray("egos");
                for (var e = 0; e < egoSnapshots.Count; e++)
                {
                    var ego = egoSnapshots[e];
                    writer.WriteStartObject();
                    writer.WriteNumber("egoId", ego.EgoId);
                    writer.WriteString("egoType", ego.EgoType);
                    writer.WriteString("name", ego.Name);
                    writer.WriteNumber("awakeningSkillId", ego.AwakeningSkillId);
                    writer.WriteNumber("corrosionSkillId", ego.CorrosionSkillId);
                    writer.WriteBoolean("isDefault", ego.IsDefault);
                    writer.WriteBoolean("canEquipAwaken", ego.CanEquipAwaken);
                    writer.WriteBoolean("canEquipOverclock", ego.CanEquipOverclock);
                    writer.WriteEndObject();
                }

                writer.WriteEndArray();
            }
        }
        finally
        {
            writer.WriteEndObject();
        }
    }

    private static void WriteSinStock(Utf8JsonWriter writer)
    {
        var entries = new List<(string Key, int Value)>();
        try
        {
            var sinMgr = global::SinManager._instance;
            var dict = sinMgr?.GetAttributeStock(global::UNIT_FACTION.PLAYER);
            if (dict != null)
            {
                foreach (var kv in dict)
                {
                    entries.Add((kv.Key.ToString(), kv.Value));
                }
            }
        }
        catch
        {
        }

        writer.WriteStartObject("sinStock");
        try
        {
            for (var i = 0; i < entries.Count; i++)
            {
                writer.WriteNumber(entries[i].Key, entries[i].Value);
            }
        }
        finally
        {
            writer.WriteEndObject();
        }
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
                    var slotInstanceId = 0;
                    var sinnerId = 0;
                    var unitInstanceId = 0;
                    var isDefense = false;
                    var isAlreadyEquippedDefense = false;
                    var isDuel = false;
                    var targetUnitId = 0;
                    var winrateText = string.Empty;
                    var normalizedSection = string.Empty;
                    var isFatal = false;

                    try
                    {
                        slotInstanceId = sa.InstanceID;
                        var unit = sa.UnitModel;
                        if (unit != null)
                        {
                            try { sinnerId = unit.GetCharacterID(); } catch { }
                            unitInstanceId = unit.InstanceID;
                        }

                        var action = sa.CurrentBattleAction;
                        isDefense = action != null && action.IsDefense();
                        isAlreadyEquippedDefense = sa.IsAlreadyEquipedDefense();
                        isDuel = action != null && action._isOneOnOneDuelState;
                        var oppAction = action?._oneOnOneDuelOpponentAction;
                        var oppUnit = oppAction?.Model ?? action?.GetMainTarget();
                        targetUnitId = oppUnit != null ? oppUnit.InstanceID : 0;

                        winrateText = ExtractWinrateText(opSlot);
                        normalizedSection = NormalizeWinrateSection(winrateText);
                        isFatal = string.Equals(normalizedSection, "IMPOSSIBLE", StringComparison.OrdinalIgnoreCase)
                                  || string.Equals(normalizedSection, "VERY_DISADVANTAGE", StringComparison.OrdinalIgnoreCase);
                    }
                    catch
                    {
                        continue;
                    }

                    slotCountPerSinner.TryGetValue(sinnerId, out var perSinnerIdx);
                    slotCountPerSinner[sinnerId] = perSinnerIdx + 1;

                    writer.WriteStartObject();
                    writer.WriteNumber("globalSlotIndex", i);
                    writer.WriteNumber("slotIndex", perSinnerIdx);
                    writer.WriteNumber("slotInstanceId", slotInstanceId);
                    writer.WriteNumber("sinnerId", sinnerId);
                    writer.WriteNumber("unitInstanceId", unitInstanceId);
                    writer.WriteBoolean("isDefense", isDefense);
                    writer.WriteBoolean("isAlreadyEquippedDefense", isAlreadyEquippedDefense);
                    writer.WriteBoolean("isDuel", isDuel);
                    writer.WriteNumber("targetUnitId", targetUnitId);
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
        finally
        {
            writer.WriteEndArray();
        }

        writer.WriteStartObject("operation");
        try
        {
            if (UnityLookup.IsUnityAlive(opCtrl))
            {
                var isSelectedAll = false;
                var isSelectedEmpty = true;
                var winRateToggleOn = false;
                var damageToggleOn = false;
                try { isSelectedAll = opCtrl!.IsSelectedAll(); } catch { }
                try { isSelectedEmpty = opCtrl!.IsSelectedEmpty(); } catch { }
                try
                {
                    var autoMgr = opCtrl!.AutoSelectManager;
                    winRateToggleOn = UnityLookup.IsUnityAlive(autoMgr) && autoMgr!.ToggleIsOn(true);
                    damageToggleOn = UnityLookup.IsUnityAlive(autoMgr) && autoMgr!.ToggleIsOn(false);
                }
                catch
                {
                }

                writer.WriteBoolean("available", true);
                writer.WriteBoolean("isSelectedAll", isSelectedAll);
                writer.WriteBoolean("isSelectedEmpty", isSelectedEmpty);
                writer.WriteBoolean("winRateToggleOn", winRateToggleOn);
                writer.WriteBoolean("damageToggleOn", damageToggleOn);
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
        finally
        {
            writer.WriteEndObject();
        }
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
