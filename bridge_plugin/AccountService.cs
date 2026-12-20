using System;
using System.Collections.Generic;
using System.Text.Json;
using MainUI;
using UnityEngine;

namespace LimbudBridge;

internal sealed class AccountService
{
    public byte[] CaptureAccountJson()
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var udm = global::UserDataManager._instance;
                if (udm == null)
                {
                    writer.WriteBoolean("available", false);
                    writer.WriteString("reason", "UserDataManager not initialized");
                    writer.WriteEndObject();
                    return;
                }

                writer.WriteBoolean("available", true);
                WriteUserInfo(writer, udm);
                WriteCurrencies(writer, udm);
                WriteBattlePass(writer, udm);
                WriteMailbox(writer, udm);
                WriteAttendance(writer, udm);
                WriteMirrorSummary(writer, udm);
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("available", false);
                writer.WriteString("error", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 2048, indented: true);
    }

    public byte[] CaptureRosterJson()
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var udm = global::UserDataManager._instance;
                if (udm == null)
                {
                    writer.WriteBoolean("available", false);
                    writer.WriteString("reason", "UserDataManager not initialized");
                    writer.WriteEndObject();
                    return;
                }

                writer.WriteBoolean("available", true);
                WritePersonalities(writer, udm);
                WriteEgos(writer, udm);
                WriteFormations(writer, udm);
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("available", false);
                writer.WriteString("error", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 8192, indented: false);
    }

    private static void WriteUserInfo(Utf8JsonWriter writer, global::UserDataManager udm)
    {
        writer.WriteStartObject("userInfo");
        try
        {
            var info = udm._userInfo;
            if (info == null)
            {
                writer.WriteBoolean("available", false);
                writer.WriteEndObject();
                return;
            }

            writer.WriteBoolean("available", true);
            writer.WriteNumber("uid", info.UID);
            writer.WriteNumber("level", info.Level);
            writer.WriteNumber("exp", info.Exp);
            writer.WriteNumber("stamina", info.Stamina);
            writer.WriteNumber("enkephalin", info.Stamina);

            var maxStamina = 0;
            var reqBox = 0;
            try { maxStamina = info.GetMaxStamina(); } catch { }
            try { reqBox = info.GetRequiredEnkBoxToMax(); } catch { }
            writer.WriteNumber("maxStamina", maxStamina);
            writer.WriteNumber("maxEnkephalin", maxStamina);
            writer.WriteNumber("requiredEnkBoxToMax", reqBox);

            var staminaMgr = UnityLookup.FindAny<global::StaminaManager>();
            if (UnityLookup.IsUnityAlive(staminaMgr))
            {
                JsonWriterHelpers.WriteFiniteNumber(writer, "staminaSec", staminaMgr!.StaminaSec);
                double nextRecovery = 0;
                try { nextRecovery = staminaMgr.GetSecForNextRecovery(); } catch { }
                JsonWriterHelpers.WriteFiniteNumber(writer, "secForNextRecovery", nextRecovery);
            }
            else
            {
                writer.WriteNumber("staminaSec", 0);
                writer.WriteNumber("secForNextRecovery", 0);
            }
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("available", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static void WriteCurrencies(Utf8JsonWriter writer, global::UserDataManager udm)
    {
        writer.WriteStartObject("currencies");
        try
        {
            var items = udm._items;
            if (items == null)
            {
                writer.WriteBoolean("available", false);
                writer.WriteEndObject();
                return;
            }

            writer.WriteBoolean("available", true);

            var totalLunacy = 0;
            var paidLunacy = 0;
            var freeLunacy = 0;
            try { totalLunacy = items.GetTotalLunacy(); } catch { }
            try { paidLunacy = items.GetLunacy(true); } catch { }
            try { freeLunacy = items.GetLunacy(false); } catch { }

            writer.WriteNumber("totalLunacy", totalLunacy);
            writer.WriteNumber("paidLunacy", paidLunacy);
            writer.WriteNumber("freeLunacy", freeLunacy);

            // Verified in EN_Items.json: 11 = Enkephalin Module, 301 = Enkephalin Box (full inventory also exposed in items[]).
            var enkephalinModules = 0;
            var enkephalinBoxes = 0;
            try { enkephalinModules = items.GetItemNumber(11); } catch { }
            try { enkephalinBoxes = items.GetItemNumber(301); } catch { }
            writer.WriteNumber("enkephalinModules", enkephalinModules);
            writer.WriteNumber("enkephalinBoxes", enkephalinBoxes);

            writer.WriteStartArray("items");
            var rawList = items._itemList?._list;
            if (rawList != null)
            {
                for (var i = 0; i < rawList.Count; i++)
                {
                    var item = rawList[i];
                    var itemId = 0;
                    var itemNum = 0;
                    try
                    {
                        itemId = item.ID;
                        itemNum = item.Num;
                    }
                    catch
                    {
                        continue;
                    }

                    if (itemNum <= 0)
                    {
                        continue;
                    }

                    writer.WriteStartObject();
                    writer.WriteNumber("id", itemId);
                    writer.WriteNumber("num", itemNum);
                    writer.WriteEndObject();
                }
            }

            writer.WriteEndArray();
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("available", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static void WriteBattlePass(Utf8JsonWriter writer, global::UserDataManager udm)
    {
        writer.WriteStartObject("battlePass");
        try
        {
            var bp = udm._battlePass;
            if (bp == null)
            {
                writer.WriteBoolean("available", false);
                writer.WriteEndObject();
                return;
            }

            writer.WriteBoolean("available", true);
            writer.WriteNumber("level", bp.Level);
            writer.WriteNumber("exp", bp.EXP);
            writer.WriteBoolean("isLimbus", bp.IsLimbus);
            writer.WriteNumber("exRewardLevel", bp.ExRewardLevel);
            writer.WriteNumber("exRewardLimbusLevel", bp.ExRewardLimbusLevel);

            var redDot = bp.RedDotData;
            var hasRewardRedDot = false;
            var hasMissionRedDot = false;
            var isNotReceivedRemains = false;
            var isExRewardExist = false;
            var isOverLevelRemain = false;
            try { hasRewardRedDot = redDot.IsPassRewardRedDotExist(); } catch { }
            try { hasMissionRedDot = redDot.IsPassMissionRedDotExist(); } catch { }
            try { isNotReceivedRemains = bp.IsNotReceivedRewardRemains(); } catch { }
            try { isExRewardExist = bp.IsExRewardExist(); } catch { }
            try { isOverLevelRemain = bp.IsOverLevelRewardRemain(); } catch { }

            writer.WriteBoolean("dailyRedDot", redDot.IsDailyMissionRedDotExist);
            writer.WriteBoolean("weeklyRedDot", redDot.IsWeeklyMissionRedDotExist);
            writer.WriteBoolean("seasonRedDot", redDot.IsSeasonalMissionRedDotExist);
            writer.WriteBoolean("hasMissionRedDot", hasMissionRedDot);
            writer.WriteBoolean("hasRewardRedDot", hasRewardRedDot || isNotReceivedRemains || isOverLevelRemain);
            writer.WriteBoolean("isExRewardExist", isExRewardExist);
            writer.WriteBoolean("isOverLevelRewardRemain", isOverLevelRemain);

            var claimableDaily = CountClaimableMissions(bp._dailyMissionUIDataList);
            var claimableWeekly = CountClaimableMissions(bp._weeklyMissionUIDataList);
            var claimableSeason = CountClaimableMissions(bp._seasonMissionUIDataList);
            writer.WriteNumber("claimableDailyCount", claimableDaily);
            writer.WriteNumber("claimableWeeklyCount", claimableWeekly);
            writer.WriteNumber("claimableSeasonCount", claimableSeason);
            writer.WriteNumber("claimableMissionTotal", claimableDaily + claimableWeekly + claimableSeason);
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("available", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static int CountClaimableMissions(Il2CppSystem.Collections.Generic.List<global::BattlePassMissionUIData>? list)
    {
        if (list == null)
        {
            return 0;
        }

        var count = 0;
        for (var i = 0; i < list.Count; i++)
        {
            var m = list[i];
            if (m == null)
            {
                continue;
            }

            if (m.IsCurrentCountExceed && !m.IsAlreadyAcquried)
            {
                count++;
            }
        }

        return count;
    }

    private static void WriteMailbox(Utf8JsonWriter writer, global::UserDataManager udm)
    {
        writer.WriteStartObject("mailbox");
        try
        {
            var mailbox = udm._mailbox;
            if (mailbox == null)
            {
                writer.WriteBoolean("available", false);
                writer.WriteNumber("collectableCount", 0);
                writer.WriteNumber("totalCount", 0);
                writer.WriteEndObject();
                return;
            }

            var collectable = mailbox.GetAllCollectableMailIds();
            var all = mailbox.GetAllMailIds();
            writer.WriteBoolean("available", true);
            writer.WriteNumber("collectableCount", collectable?.Count ?? 0);
            writer.WriteNumber("totalCount", all?.Count ?? 0);
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("available", false);
            writer.WriteNumber("collectableCount", 0);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static void WriteAttendance(Utf8JsonWriter writer, global::UserDataManager udm)
    {
        writer.WriteStartObject("attendance");
        try
        {
            var att = udm._attendanceRewardData;
            if (att == null)
            {
                writer.WriteBoolean("available", false);
                writer.WriteBoolean("hasClaimableReward", false);
                writer.WriteEndObject();
                return;
            }

            var claimable = false;
            try { claimable = att.HaveAnyRewardCanBeAcquire(); } catch { }
            writer.WriteBoolean("available", true);
            writer.WriteBoolean("hasClaimableReward", claimable);
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("available", false);
            writer.WriteBoolean("hasClaimableReward", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static void WriteMirrorSummary(Utf8JsonWriter writer, global::UserDataManager udm)
    {
        writer.WriteStartObject("mirrorDungeon");
        try
        {
            var mdMgr = udm._mirrorDungeonSaveDataManager;
            var current = mdMgr?.CurrentRunning;
            var isEndDungeon = current != null && current.IsEndDungeon;
            var isRunning = current != null && current.isInitialized && current.DungeonId > 0 && !isEndDungeon;

            writer.WriteBoolean("isRunning", isRunning);
            writer.WriteBoolean("isEndDungeon", isEndDungeon);
            if (current != null && current.isInitialized)
            {
                writer.WriteNumber("dungeonId", current.DungeonId);
                writer.WriteNumber("typeIndex", current.TypeIndex);
                var diffName = string.Empty;
                try { diffName = current.GetCurrentDifficulty().ToString(); } catch { }
                writer.WriteString("difficulty", diffName);

                var node = current.currentInfo?.CurrentNode;
                writer.WriteNumber("currentFloor", node != null ? node.CurrentFloor : 0);
                writer.WriteNumber("currentNodeId", node != null ? node.nodeid : -1);
                writer.WriteNumber("cost", current.currentInfo?.Cost ?? 0);
            }
            else
            {
                writer.WriteNumber("dungeonId", 0);
                writer.WriteNumber("typeIndex", 0);
                writer.WriteString("difficulty", string.Empty);
                writer.WriteNumber("currentFloor", 0);
                writer.WriteNumber("currentNodeId", -1);
                writer.WriteNumber("cost", 0);
            }

            var weeklyRemaining = 0;
            var weeklyTotal = 0;
            try
            {
                var common = global::StaticDataManager._instance?._mirrorDungeonCommon;
                var chances = udm._chances;
                if (common != null && chances != null && common.weeklyMdpassLimitChanceId > 0)
                {
                    var rem = chances.GetRemainsData(common.weeklyMdpassLimitChanceId);
                    weeklyRemaining = rem.CurrentOverZero;
                    weeklyTotal = rem.Total;
                }
            }
            catch
            {
                // Ignore if static/chance data not loaded yet.
            }

            writer.WriteNumber("weeklyBonusRemaining", weeklyRemaining);
            writer.WriteNumber("weeklyBonusTotal", weeklyTotal);

            var achievementRedDot = false;
            try
            {
                var entrance = UnityLookup.FindAny<MirrorDungeonEntranceScrollUIPanel>();
                if (UnityLookup.IsUnityAlive(entrance) && UnityLookup.IsUnityAlive(entrance!._achievementRedDot))
                {
                    achievementRedDot = entrance._achievementRedDot.activeInHierarchy;
                }
                else
                {
                    var achPopup = UnityLookup.FindAny<MirrordungeonAchievementUIPopup>();
                    if (UnityLookup.IsUnityAlive(achPopup))
                    {
                        achievementRedDot = achPopup!.ReceivabaleRewardOrAchivement();
                    }
                }
            }
            catch
            {
                // Best-effort live UI red-dot check.
            }

            writer.WriteBoolean("achievementRedDot", achievementRedDot);
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("isRunning", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static void WritePersonalities(Utf8JsonWriter writer, global::UserDataManager udm)
    {
        writer.WriteStartArray("personalities");
        try
        {
            var persData = udm._personalities;
            var ids = persData?.GetIDList();
            if (persData != null && ids != null)
            {
                for (var i = 0; i < ids.Count; i++)
                {
                    var pid = ids[i];
                    var p = persData.GetUserData(pid);
                    if (p == null)
                    {
                        continue;
                    }

                    var pId = 0;
                    var charId = 0;
                    var name = string.Empty;
                    var level = 0;
                    var gacksung = 0;
                    var rank = 0;
                    var orderId = 0;
                    try
                    {
                        pId = p.ID;
                        var classInfo = p.ClassInfo;
                        charId = classInfo != null ? classInfo.CharacterId : 0;
                        rank = classInfo != null ? classInfo.Rank : 0;
                        try { name = p.GetPersonalityName() ?? string.Empty; } catch { }
                        level = p.Level;
                        gacksung = p.Gacksung;
                        orderId = p.OrderId;
                    }
                    catch
                    {
                        continue;
                    }

                    writer.WriteStartObject();
                    writer.WriteNumber("id", pId);
                    writer.WriteNumber("characterId", charId);
                    writer.WriteString("name", name);
                    writer.WriteNumber("level", level);
                    writer.WriteNumber("gacksung", gacksung);
                    writer.WriteNumber("rank", rank);
                    writer.WriteNumber("orderId", orderId);
                    writer.WriteEndObject();
                }
            }
        }
        catch
        {
            // Return partial array on unexpected IL2CPP state.
        }

        writer.WriteEndArray();
    }

    private static void WriteEgos(Utf8JsonWriter writer, global::UserDataManager udm)
    {
        writer.WriteStartArray("egos");
        try
        {
            var egoData = udm._egos;
            var ids = egoData?.GetIDList();
            if (egoData != null && ids != null)
            {
                for (var i = 0; i < ids.Count; i++)
                {
                    var eid = ids[i];
                    var ego = egoData.GetEgo(eid);
                    if (ego == null)
                    {
                        continue;
                    }

                    var egoId = 0;
                    var charId = 0;
                    var name = string.Empty;
                    var egoType = string.Empty;
                    var gacksung = 0;
                    try
                    {
                        egoId = ego.ID;
                        var classInfo = ego.ClassInfo;
                        charId = classInfo != null ? classInfo.CharacterId : 0;
                        try { name = classInfo?.GetEgoName() ?? string.Empty; } catch { }
                        egoType = ego.GetEgoType().ToString();
                        gacksung = ego.Gacksung;
                    }
                    catch
                    {
                        continue;
                    }

                    writer.WriteStartObject();
                    writer.WriteNumber("id", egoId);
                    writer.WriteNumber("characterId", charId);
                    writer.WriteString("name", name);
                    writer.WriteString("egoType", egoType);
                    writer.WriteNumber("gacksung", gacksung);
                    writer.WriteEndObject();
                }
            }
        }
        catch
        {
            // Return partial array on unexpected IL2CPP state.
        }

        writer.WriteEndArray();
    }

    private static void WriteFormations(Utf8JsonWriter writer, global::UserDataManager udm)
    {
        var formationsData = udm._formations;
        var currentFormationId = 0;
        try { currentFormationId = formationsData?.GetCurrentFormationId() ?? 0; } catch { }
        writer.WriteNumber("currentFormationId", currentFormationId);

        writer.WriteStartArray("formationOrder");
        try
        {
            var order = formationsData?.GetFormationOrder();
            if (order != null)
            {
                for (var i = 0; i < order.Count; i++)
                {
                    writer.WriteNumberValue(order[i]);
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();

        writer.WriteStartArray("formations");
        try
        {
            var list = formationsData?._formationList?._formationList;
            if (list != null)
            {
                for (var i = 0; i < list.Count; i++)
                {
                    var formation = list[i];
                    if (formation == null)
                    {
                        continue;
                    }

                    var formationId = 0;
                    try { formationId = formation.FormationId; } catch { continue; }

                    writer.WriteStartObject();
                    try
                    {
                        writer.WriteNumber("formationId", formationId);
                        writer.WriteBoolean("isCurrent", formationId == currentFormationId);

                        writer.WriteStartArray("units");
                        try
                        {
                            var details = formation.GetFormationDetailInfos();
                            if (details != null)
                            {
                                for (var j = 0; j < details.Count; j++)
                                {
                                    var unit = details[j];
                                    if (unit == null)
                                    {
                                        continue;
                                    }

                                    var uCharId = 0;
                                    var uPersId = 0;
                                    var uPart = false;
                                    var uOrder = 0;
                                    var uSkin = 0;
                                    var egoIds = new List<int>();
                                    try
                                    {
                                        uCharId = unit.CharacterId;
                                        uPersId = unit.PersonalityId;
                                        uPart = unit.IsParticipated;
                                        uOrder = unit.ParticipateOrder;
                                        uSkin = unit.SkinId;
                                        var egos = unit.GetEgosByList();
                                        if (egos != null)
                                        {
                                            for (var k = 0; k < egos.Count; k++)
                                            {
                                                var egoId = egos[k];
                                                if (egoId > 0)
                                                {
                                                    egoIds.Add(egoId);
                                                }
                                            }
                                        }
                                    }
                                    catch
                                    {
                                        continue;
                                    }

                                    writer.WriteStartObject();
                                    writer.WriteNumber("characterId", uCharId);
                                    writer.WriteNumber("sinnerId", uCharId);
                                    writer.WriteNumber("personalityId", uPersId);
                                    writer.WriteBoolean("isParticipated", uPart);
                                    writer.WriteNumber("participateOrder", uOrder);
                                    writer.WriteNumber("skinId", uSkin);

                                    writer.WriteStartArray("egos");
                                    for (var k = 0; k < egoIds.Count; k++)
                                    {
                                        writer.WriteNumberValue(egoIds[k]);
                                    }

                                    writer.WriteEndArray();
                                    writer.WriteEndObject();
                                }
                            }
                        }
                        finally
                        {
                            writer.WriteEndArray();
                        }
                    }
                    finally
                    {
                        writer.WriteEndObject();
                    }
                }
            }
        }
        catch
        {
            // Return partial array cleanly.
        }

        writer.WriteEndArray();
    }
}
