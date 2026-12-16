using System;
using System.Collections.Generic;
using System.Text.Json;
using System.Text.RegularExpressions;
using ChoiceEvent;
using Dungeon.Map;
using Dungeon.Mirror;
using Dungeon.Mirror.Map.UI;
using Dungeon.Shop;
using MainUI;

namespace LimbudBridge;

internal sealed class MirrorService
{
    public byte[] SelectThemeJson(MirrorSelectThemeRequest request)
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var panel = UnityLookup.FindAny<global::MirrorDungeonSelectThemeUIPanel>();
                var panelActive = UnityLookup.IsUnityAlive(panel) &&
                                  UnityLookup.IsUnityAlive(panel!.gameObject) &&
                                  panel.gameObject.activeInHierarchy &&
                                  (panel.cg_main == null || panel.cg_main.alpha > 0.05f);

                if (!panelActive)
                {
                    writer.WriteBoolean("ok", false);
                    writer.WriteNumber("index", request.Index);
                    writer.WriteNumber("themeId", request.ThemeId);
                    writer.WriteString("reason", "MirrorDungeonSelectThemeUIPanel is not active");
                    writer.WriteEndObject();
                    return;
                }

                panel!.Confirm(request.Index, request.ThemeId);
                writer.WriteBoolean("ok", true);
                writer.WriteNumber("index", request.Index);
                writer.WriteNumber("themeId", request.ThemeId);
                writer.WriteString("reason", string.Empty);
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("ok", false);
                writer.WriteNumber("index", request.Index);
                writer.WriteNumber("themeId", request.ThemeId);
                writer.WriteString("reason", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 256, indented: false);
    }

    public byte[] CaptureMirrorStateJson()
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var udm = global::UserDataManager._instance;
                var saveMgr = udm?._mirrorDungeonSaveDataManager;
                var saveData = saveMgr?.CurrentRunning;
                var mdManager = UnityLookup.FindAny<MirrorDungeonManager>();
                var themePanel = UnityLookup.FindAny<global::MirrorDungeonSelectThemeUIPanel>();
                var shopController = UnityLookup.FindAny<MirrorDungeonShopUIController>();
                var choiceController = UnityLookup.FindAny<ChoiceEventController>();
                var battleRewardPopup = UnityLookup.FindAny<global::MirrorDungeonBattleRewardPopup>();
                var egoGiftPanel = UnityLookup.FindAny<SelectEgoGiftPanel>();
                var mountingTrialPanel = UnityLookup.FindAny<SelectEgoGiftWithEnemyBuffPanel>();
                var achPopup = UnityLookup.FindAny<MirrordungeonAchievementUIPopup>();
                var entrancePanel = UnityLookup.FindAny<MirrorDungeonEntranceScrollUIPanel>();

                var hasSave = saveData != null && saveData.isInitialized;
                var hasAnyUi = UnityLookup.IsUnityAlive(mdManager)
                               || UnityLookup.IsUnityAlive(themePanel)
                               || UnityLookup.IsUnityAlive(shopController)
                               || UnityLookup.IsUnityAlive(choiceController)
                               || UnityLookup.IsUnityAlive(battleRewardPopup)
                               || UnityLookup.IsUnityAlive(egoGiftPanel)
                               || UnityLookup.IsUnityAlive(mountingTrialPanel)
                               || UnityLookup.IsUnityAlive(achPopup)
                               || UnityLookup.IsUnityAlive(entrancePanel);

                if (!hasSave && !hasAnyUi)
                {
                    writer.WriteBoolean("available", false);
                    writer.WriteBoolean("isRunning", false);
                    writer.WriteString("processType", "None");
                    writer.WriteNumber("processTypeId", 0);
                    writer.WriteEndObject();
                    return;
                }

                writer.WriteBoolean("available", true);
                var isRunning = hasSave && saveData!.DungeonId > 0 && !saveData.IsEndDungeon;
                writer.WriteBoolean("isRunning", isRunning);

                var processType = global::MIRROR_DUNGEON_PROCESS_TYPES.None;
                if (hasSave)
                {
                    try { processType = saveData!.GetStatus(); } catch { }
                    WriteSaveCore(writer, saveData!);
                    WriteOwnedGifts(writer, saveData!);
                    WritePartyUnits(writer, saveData!);
                    WriteMapGraph(writer, saveData!, mdManager);
                    WriteRemainRewardEvents(writer, saveData!);
                }
                else
                {
                    writer.WriteNumber("dungeonId", 0);
                    writer.WriteNumber("typeIndex", 0);
                    writer.WriteString("difficulty", string.Empty);
                    writer.WriteBoolean("isHardMode", false);
                    writer.WriteNumber("maxFloorCount", 0);
                    writer.WriteBoolean("isEndDungeon", true);
                    writer.WriteString("processType", "None");
                    writer.WriteNumber("processTypeId", 0);
                    writer.WriteString("currentEncounter", "START");
                    writer.WriteNumber("currentEncounterId", 0);
                    writer.WriteNumber("currentFloor", 0);
                    writer.WriteNumber("currentSector", 0);
                    writer.WriteNumber("currentNodeId", -1);
                    writer.WriteNumber("currentThemeId", 0);
                    writer.WriteNumber("cost", 0);
                    writer.WriteNumber("usedCost", 0);
                    writer.WriteString("startKeyword", string.Empty);
                    writer.WriteNumber("startBufPoint", 0);
                    writer.WriteNumber("ownedStarlight", 0);
                    writer.WriteNumber("totalStarlight", 0);
                    writer.WriteStartArray("ownedGiftIds");
                    writer.WriteEndArray();
                    writer.WriteStartArray("egoGifts");
                    writer.WriteEndArray();
                    writer.WriteStartArray("partyUnits");
                    writer.WriteEndArray();
                    writer.WriteStartObject("map");
                    writer.WriteStartArray("nodes");
                    writer.WriteEndArray();
                    writer.WriteEndObject();
                    writer.WriteStartArray("remainRewardEvents");
                    writer.WriteEndArray();
                }

                WriteThemeSelection(writer, saveData, themePanel, processType);
                WriteShopState(writer, saveData, shopController);
                WriteChoiceEventState(writer, choiceController);
                WriteBattleRewardPopup(writer, battleRewardPopup);
                WriteEgoGiftSelection(writer, egoGiftPanel, mountingTrialPanel);
                WriteAchievementStatus(writer, entrancePanel, achPopup);
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("available", false);
                writer.WriteString("error", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 8192, indented: false);
    }

    private static void WriteSaveCore(Utf8JsonWriter writer, global::UserMirrorDungeonSaveData saveData)
    {
        writer.WriteNumber("dungeonId", saveData.DungeonId);
        writer.WriteNumber("typeIndex", saveData.TypeIndex);

        var diff = string.Empty;
        var isHard = false;
        var maxFloor = 0;
        var processType = global::MIRROR_DUNGEON_PROCESS_TYPES.None;
        var encounter = ENCOUNTER.START;
        var currentThemeId = 0;

        try { diff = saveData.GetCurrentDifficulty().ToString(); } catch { }
        try { isHard = saveData.IsHardMode(); } catch { }
        try { maxFloor = saveData.GetMaxFloorCount(); } catch { }
        try { processType = saveData.GetStatus(); } catch { }
        try { encounter = saveData.GetCurrentEncounter(); } catch { }
        try { currentThemeId = saveData.GetCurrentThemeId(); } catch { }

        writer.WriteString("difficulty", diff);
        writer.WriteBoolean("isHardMode", isHard);
        writer.WriteNumber("maxFloorCount", maxFloor);
        writer.WriteBoolean("isEndDungeon", saveData.IsEndDungeon);
        writer.WriteString("processType", processType.ToString());
        writer.WriteNumber("processTypeId", (int)processType);
        writer.WriteString("currentEncounter", encounter.ToString());
        writer.WriteNumber("currentEncounterId", (int)encounter);

        var info = saveData.currentInfo;
        var curNode = info?.CurrentNode;
        writer.WriteNumber("currentFloor", curNode != null ? curNode.CurrentFloor : 0);
        writer.WriteNumber("currentSector", curNode != null ? curNode.sectoridx : 0);
        writer.WriteNumber("currentNodeId", curNode != null ? curNode.nodeid : -1);
        writer.WriteNumber("currentThemeId", currentThemeId);

        writer.WriteNumber("cost", info?.Cost ?? 0);
        writer.WriteNumber("usedCost", info?._UsedCost_k__BackingField ?? 0);
        writer.WriteString("startKeyword", info?.StartKeyword ?? string.Empty);
        writer.WriteNumber("startBufPoint", info?.StartBufPoint ?? 0);

        var ownedStarlight = 0;
        var totalStarlight = 0;
        try { ownedStarlight = info?.GetOwnedStarlightPoint() ?? 0; } catch { }
        try { totalStarlight = info?.GetTotalStarlight() ?? 0; } catch { }
        writer.WriteNumber("ownedStarlight", ownedStarlight);
        writer.WriteNumber("totalStarlight", totalStarlight);
    }

    private static void WriteOwnedGifts(Utf8JsonWriter writer, global::UserMirrorDungeonSaveData saveData)
    {
        var gifts = saveData.currentInfo?.GetEgoGifts();

        writer.WriteStartArray("ownedGiftIds");
        if (gifts != null)
        {
            for (var i = 0; i < gifts.Count; i++)
            {
                var g = gifts[i];
                if (g != null)
                {
                    writer.WriteNumberValue(g.GetId());
                }
            }
        }

        writer.WriteEndArray();

        writer.WriteStartArray("egoGifts");
        if (gifts != null)
        {
            for (var i = 0; i < gifts.Count; i++)
            {
                var g = gifts[i];
                if (g == null) continue;
                writer.WriteStartObject();
                writer.WriteNumber("id", g.GetId());
                writer.WriteNumber("upgradeLevel", g.upgradeLevel);
                writer.WriteNumber("stackNumber", g.stackNumber);
                writer.WriteNumber("usedNumber", g.usedNumber);
                writer.WriteNumber("acquiredOrder", g.AcquiredOrder);
                writer.WriteEndObject();
            }
        }

        writer.WriteEndArray();
    }

    private static void WritePartyUnits(Utf8JsonWriter writer, global::UserMirrorDungeonSaveData saveData)
    {
        writer.WriteStartArray("partyUnits");
        try
        {
            var units = saveData.currentInfo?.DungeonUnitList;
            if (units != null)
            {
                for (var i = 0; i < units.Count; i++)
                {
                    var u = units[i];
                    if (u == null) continue;
                    var sinnerId = 0;
                    var personalityId = 0;
                    var name = string.Empty;
                    var hp = 0;
                    var maxHp = 0;
                    var isDead = false;
                    var hpRatio = 1.0f;
                    var level = 0;
                    var syncLevel = 0;
                    try { personalityId = u.GetPersonalityId(); } catch { }
                    try { sinnerId = u.GetClassInfo()?.CharacterId ?? u.CharacterIndex; } catch { }
                    try { name = u.GetPersonalityName() ?? string.Empty; } catch { }
                    try { hp = u.GetHp(); } catch { }
                    try { maxHp = u.GetMaxHp(); } catch { }
                    try { isDead = !u.IsAlive(); } catch { }
                    try { hpRatio = u.GetHpRatio(); } catch { }
                    try { level = u.GetLevel(); } catch { }
                    try { syncLevel = u.GetSyncLevel(); } catch { }

                    writer.WriteStartObject();
                    writer.WriteNumber("sinnerId", sinnerId);
                    writer.WriteNumber("unitId", personalityId);
                    writer.WriteNumber("personalityId", personalityId);
                    writer.WriteString("name", name);
                    writer.WriteNumber("hp", hp);
                    writer.WriteNumber("maxHp", maxHp);
                    JsonWriterHelpers.WriteFiniteNumber(writer, "hpRatio", hpRatio);
                    writer.WriteNumber("mp", u.CurrentMp);
                    writer.WriteBoolean("isDead", isDead);
                    writer.WriteNumber("level", level);
                    writer.WriteNumber("syncLevel", syncLevel);
                    writer.WriteEndObject();
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
    }

    private static void WriteMapGraph(
        Utf8JsonWriter writer,
        global::UserMirrorDungeonSaveData saveData,
        MirrorDungeonManager? mdManager)
    {
        writer.WriteStartObject("map");
        writer.WriteStartArray("nodes");
        try
        {
            var nodeDict = UnityLookup.IsUnityAlive(mdManager) ? mdManager!._nodeDictionary : null;
            var nodes = saveData.dungeonMap?.nodes;
            if (nodes != null)
            {
                for (var i = 0; i < nodes.Count; i++)
                {
                    var node = nodes[i];
                    if (node == null) continue;

                    var encounterEnum = ENCOUNTER.START;
                    try { encounterEnum = node.GetEncounterType(); } catch { }

                    var hasEgoGiftIcon = false;
                    var buttonPath = string.Empty;
                    if (nodeDict != null && nodeDict.ContainsKey(node.nodeId))
                    {
                        var nodeUi = nodeDict[node.nodeId];
                        if (UnityLookup.IsUnityAlive(nodeUi))
                        {
                            if (UnityLookup.IsUnityAlive(nodeUi!._egoGiftIcon) &&
                                UnityLookup.IsUnityAlive(nodeUi._egoGiftIcon.gameObject))
                            {
                                hasEgoGiftIcon = nodeUi._egoGiftIcon.gameObject.activeInHierarchy;
                            }

                            if (UnityLookup.IsUnityAlive(nodeUi.btn_node))
                            {
                                buttonPath = UnityLookup.GetHierarchyPath(nodeUi.btn_node.transform);
                            }
                        }
                    }

                    writer.WriteStartObject();
                    writer.WriteNumber("nodeId", node.nodeId);
                    writer.WriteNumber("floor", node.floorNumber);
                    writer.WriteNumber("sector", node.sectorNumber);
                    writer.WriteNumber("encounter", node.encounter);
                    writer.WriteString("encounterName", encounterEnum.ToString());
                    writer.WriteNumber("encounterId", node.encounterId);
                    writer.WriteNumber("roomIndex", node.RoomIndex);
                    writer.WriteBoolean("hasEgoGiftIcon", hasEgoGiftIcon);
                    writer.WriteString("buttonPath", buttonPath);

                    writer.WriteStartArray("nextNodes");
                    var next = node.nextNodes;
                    if (next != null)
                    {
                        for (var j = 0; j < next.Count; j++)
                        {
                            writer.WriteNumberValue(next[j]);
                        }
                    }

                    writer.WriteEndArray();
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

    private static void WriteRemainRewardEvents(Utf8JsonWriter writer, global::UserMirrorDungeonSaveData saveData)
    {
        writer.WriteStartArray("remainRewardEvents");
        try
        {
            var events = saveData.currentInfo?.RemainRewardEvents;
            if (events != null)
            {
                for (var i = 0; i < events.Count; i++)
                {
                    var ev = events[i];
                    if (ev == null) continue;
                    writer.WriteStartObject();
                    writer.WriteString("rewardType", ev.RewardType.ToString());
                    writer.WriteString("rewardTypeRaw", ev.rewardType ?? string.Empty);
                    writer.WriteNumber("selectNumber", ev.selectNumber);
                    writer.WriteNumber("showNumber", ev.showNumber);

                    writer.WriteStartArray("pool");
                    if (ev.pool != null)
                    {
                        for (var j = 0; j < ev.pool.Count; j++)
                        {
                            writer.WriteNumberValue(ev.pool[j]);
                        }
                    }

                    writer.WriteEndArray();

                    writer.WriteStartArray("poolV2");
                    if (ev.pool_v2 != null)
                    {
                        for (var j = 0; j < ev.pool_v2.Count; j++)
                        {
                            writer.WriteNumberValue(ev.pool_v2[j]);
                        }
                    }

                    writer.WriteEndArray();

                    writer.WriteStartArray("poolV3");
                    if (ev.pool_v3 != null)
                    {
                        for (var j = 0; j < ev.pool_v3.Count; j++)
                        {
                            writer.WriteNumberValue(ev.pool_v3[j]);
                        }
                    }

                    writer.WriteEndArray();
                    writer.WriteEndObject();
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
    }

    private static int ParseRefreshCountText(string? rawText)
    {
        if (string.IsNullOrWhiteSpace(rawText))
        {
            return 0;
        }

        var clean = Regex.Replace(rawText, "<[^>]+>", string.Empty).Trim();
        if (string.IsNullOrWhiteSpace(clean))
        {
            return 0;
        }

        var slash = clean.IndexOf('/');
        var head = slash >= 0 ? clean.Substring(0, slash) : clean;
        return int.TryParse(head.Trim(), out var parsed) && parsed >= 0 ? parsed : 0;
    }

    private static void WriteThemeSelection(
        Utf8JsonWriter writer,
        global::UserMirrorDungeonSaveData? saveData,
        global::MirrorDungeonSelectThemeUIPanel? panel,
        global::MIRROR_DUNGEON_PROCESS_TYPES processType)
    {
        writer.WriteStartObject("themeSelection");
        try
        {
            var panelActive = UnityLookup.IsUnityAlive(panel) &&
                              UnityLookup.IsUnityAlive(panel!.gameObject) &&
                              panel.gameObject.activeInHierarchy &&
                              (panel.cg_main == null || panel.cg_main.alpha > 0.05f);
            var selectData = saveData?.currentInfo?.GetSelectThemeData();
            var isWaiting = selectData != null && selectData.IsWaiting();
            var themeActive = panelActive || (isWaiting && processType == global::MIRROR_DUNGEON_PROCESS_TYPES.SelectThemeOfFloor);

            writer.WriteBoolean("active", themeActive);
            writer.WriteBoolean("panelActive", panelActive);
            writer.WriteNumber("reloadCount", selectData?._reloadCount ?? 0);

            var freeRefreshesLeft = 0;
            var viewDifficulty = string.Empty;
            if (panelActive)
            {
                var hasRecreateableInfo = false;
                var isRecreateable = true;
                var modelObj = UnityLookup.TryGetMember(panel, "_model") ??
                               UnityLookup.TryGetMember(panel, "_data") ??
                               panel!._data;
                if (modelObj != null)
                {
                    var recFlag = UnityLookup.TryInvoke(modelObj, "IsRecreateable");
                    if (recFlag is bool b)
                    {
                        hasRecreateableInfo = true;
                        isRecreateable = b;
                    }

                    var vdObj = UnityLookup.TryInvoke(modelObj, "GetViewDifficulty") ??
                                UnityLookup.TryGetMember(modelObj, "_viewDifficulty");
                    if (vdObj != null)
                    {
                        viewDifficulty = vdObj.ToString() ?? string.Empty;
                    }

                    var recTextObj = UnityLookup.TryInvoke(modelObj, "GetRecreateableText");
                    if (recTextObj is string recText && !string.IsNullOrWhiteSpace(recText))
                    {
                        freeRefreshesLeft = ParseRefreshCountText(recText);
                    }

                    if (freeRefreshesLeft == 0 && isRecreateable)
                    {
                        var recreateObj = UnityLookup.TryGetMember(modelObj, "_recreate");
                        if (recreateObj != null)
                        {
                            var curObj = UnityLookup.TryInvoke(recreateObj, "GetCurrentCount");
                            var totalObj = UnityLookup.TryInvoke(recreateObj, "GetTotalCount");
                            if (curObj is int curCount && totalObj is int totalCount)
                            {
                                freeRefreshesLeft = curCount > 0 ? curCount : Math.Max(0, totalCount - curCount);
                            }
                            else if (curObj is int c && c > 0)
                            {
                                freeRefreshesLeft = c;
                            }
                        }
                    }
                }

                if (UnityLookup.IsUnityAlive(panel!.tmp_refreshCount))
                {
                    var textParsed = ParseRefreshCountText(panel.tmp_refreshCount.text);
                    if (!string.IsNullOrWhiteSpace(panel.tmp_refreshCount.text))
                    {
                        freeRefreshesLeft = textParsed;
                    }
                }

                if (hasRecreateableInfo && !isRecreateable)
                {
                    freeRefreshesLeft = 0;
                }
            }

            writer.WriteNumber("freeRefreshesLeft", freeRefreshesLeft);
            writer.WriteString("viewDifficulty", viewDifficulty);
            writer.WriteString(
                "refreshButtonPath",
                panelActive && UnityLookup.IsUnityAlive(panel!.btn_refresh)
                    ? UnityLookup.GetHierarchyPath(panel.btn_refresh.transform)
                    : string.Empty);

            writer.WriteStartArray("candidates");
            if (selectData != null)
            {
                var candidates = selectData.GetThemeCandidates();
                if (candidates != null)
                {
                    var count = candidates.Count;
                    for (var i = 0; i < count; i++)
                    {
                        var fmt = candidates[i];
                        if (fmt == null) continue;

                        var themeId = 0;
                        var difficultyStr = string.Empty;
                        try { themeId = fmt.GetThemeId(); } catch { }
                        try { difficultyStr = fmt.GetDifficulty().ToString(); } catch { }
                        var floorIndex = saveData?.currentInfo?.CurrentNode?.CurrentFloor ?? 0;

                        writer.WriteStartObject();
                        writer.WriteNumber("index", i);
                        writer.WriteNumber("poolIdx", fmt.idx);
                        writer.WriteNumber("themeId", themeId);
                        writer.WriteNumber("tid", themeId);
                        writer.WriteNumber("themeFloorId", fmt.tfid);
                        writer.WriteNumber("floorIndex", floorIndex);
                        writer.WriteString("difficulty", difficultyStr);

                        var isEvent = false;
                        try
                        {
                            var td = global::StaticDataManager._instance?.GetMirrorDungeonThemeFloorStaticDataList()?.GetData(themeId);
                            if (td != null)
                            {
                                isEvent = td.relatedEventId > 0 ||
                                          (td.type ?? string.Empty).Contains("EVENT", StringComparison.OrdinalIgnoreCase);
                            }
                        }
                        catch
                        {
                        }

                        writer.WriteBoolean("isEvent", isEvent);

                        writer.WriteStartArray("egs");
                        if (fmt.egs != null)
                        {
                            for (var j = 0; j < fmt.egs.Length; j++)
                            {
                                writer.WriteNumberValue(fmt.egs[j]);
                            }
                        }

                        writer.WriteEndArray();

                        writer.WriteStartArray("upegs");
                        if (fmt.upegs != null)
                        {
                            for (var j = 0; j < fmt.upegs.Length; j++)
                            {
                                writer.WriteNumberValue(fmt.upegs[j]);
                            }
                        }

                        writer.WriteEndArray();
                        writer.WriteEndObject();
                    }
                }
            }

            writer.WriteEndArray();
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static void WriteShopState(
        Utf8JsonWriter writer,
        global::UserMirrorDungeonSaveData? saveData,
        MirrorDungeonShopUIController? shopUi)
    {
        writer.WriteStartObject("shop");
        try
        {
            var uiActive = UnityLookup.IsUnityAlive(shopUi) &&
                           UnityLookup.IsUnityAlive(shopUi!.gameObject) &&
                           shopUi.gameObject.activeInHierarchy &&
                           (shopUi._canvasGroup == null || shopUi._canvasGroup.alpha > 0.05f);
            var shopData = saveData?.currentInfo?.Shop;

            writer.WriteBoolean("active", uiActive);
            writer.WriteBoolean("hasShopData", shopData != null);
            writer.WriteBoolean("isShopMode", uiActive && shopUi!._isShopMode);

            if (shopData != null)
            {
                writer.WriteBoolean("isHealPurchased", shopData.IsHealPurchased);
                writer.WriteBoolean("canHeal", !shopData.IsHealPurchased);
                writer.WriteBoolean("isChangeFormationPurchased", shopData.IsChangeFormationPurchased);
                writer.WriteBoolean("isSelledEgoGift", shopData.IsSelledEgoGift);
                writer.WriteNumber("refreshCount", shopData.RefreshCount);
                writer.WriteNumber("fre", shopData.FreeRefreshCount);
                writer.WriteNumber("freeNormalRefreshes", shopData.FreeRefreshCount);
                writer.WriteNumber("fkre", shopData.FreeKeywordRefreshCount);
                writer.WriteNumber("freeKeywordRefreshes", shopData.FreeKeywordRefreshCount);

                writer.WriteStartArray("slots");
                var slots = shopData.GetShopProductSlotFormats();
                if (slots != null)
                {
                    for (var i = 0; i < slots.Count; i++)
                    {
                        var slot = slots[i];
                        if (slot == null) continue;

                        var price = 0;
                        if (string.Equals(slot.t, "eg", StringComparison.OrdinalIgnoreCase))
                        {
                            try
                            {
                                var giftStatic = global::StaticDataManager._instance?.GetMirrorEgoGift(slot.id);
                                if (giftStatic != null)
                                {
                                    price = giftStatic.Price;
                                }
                            }
                            catch
                            {
                            }
                        }

                        writer.WriteStartObject();
                        writer.WriteNumber("index", i);
                        writer.WriteString("type", slot.t ?? string.Empty);
                        writer.WriteNumber("id", slot.id);
                        writer.WriteNumber("giftId", slot.id);
                        writer.WriteNumber("state", slot.s);
                        writer.WriteBoolean("isSoldOut", slot.IsSoldOut);
                        writer.WriteNumber("price", price);
                        writer.WriteEndObject();
                    }
                }

                writer.WriteEndArray();
            }
            else
            {
                writer.WriteBoolean("canHeal", false);
                writer.WriteNumber("fre", 0);
                writer.WriteNumber("fkre", 0);
                writer.WriteStartArray("slots");
                writer.WriteEndArray();
            }
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static void WriteChoiceEventState(Utf8JsonWriter writer, ChoiceEventController? controller)
    {
        writer.WriteStartObject("choiceEvent");
        try
        {
            var active = UnityLookup.IsUnityAlive(controller) &&
                         controller!.IsActivated &&
                         UnityLookup.IsUnityAlive(controller.gameObject) &&
                         controller.gameObject.activeInHierarchy;
            writer.WriteBoolean("active", active);
            if (!active)
            {
                writer.WriteNumber("eventId", 0);
                writer.WriteStartArray("options");
                writer.WriteEndArray();
                writer.WriteEndObject();
                return;
            }

            var eventId = 0;
            try { eventId = controller!.GetCurrentEventID(); } catch { }
            writer.WriteNumber("eventId", eventId);
            writer.WriteString("eventType", controller!._currentEventType.ToString());
            writer.WriteString("sceneState", controller._currentSceneType.ToString());

            writer.WriteStartArray("options");
            var btnMgr = controller._choiceSectionUI?._actionChoiceButtonManager;
            var buttons = UnityLookup.IsUnityAlive(btnMgr) ? btnMgr!._actionButtons : null;
            if (buttons != null)
            {
                for (var i = 0; i < buttons.Length; i++)
                {
                    var btn = buttons[i];
                    if (!UnityLookup.IsUnityAlive(btn) || !btn!.gameObject.activeInHierarchy)
                    {
                        continue;
                    }

                    var content = string.Empty;
                    try { content = btn.GetButtonContent() ?? string.Empty; } catch { }

                    writer.WriteStartObject();
                    writer.WriteNumber("index", i);
                    writer.WriteString("text", content);
                    writer.WriteBoolean("interactable", btn.IsAvailable());
                    writer.WriteString("buttonPath", UnityLookup.GetHierarchyPath(btn.transform));
                    writer.WriteEndObject();
                }
            }

            writer.WriteEndArray();
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static void WriteBattleRewardPopup(Utf8JsonWriter writer, global::MirrorDungeonBattleRewardPopup? popup)
    {
        writer.WriteStartObject("battleRewardPopup");
        try
        {
            var active = UnityLookup.IsUnityAlive(popup) &&
                         UnityLookup.IsUnityAlive(popup!.gameObject) &&
                         popup.gameObject.activeInHierarchy &&
                         popup.IsOpened;
            writer.WriteBoolean("active", active);
            writer.WriteNumber("maxSelectableCount", active ? popup!._maxSelectableCount : 0);

            writer.WriteStartArray("cards");
            if (active && popup!._cardUIList != null)
            {
                var cards = popup._cardUIList;
                var models = popup._rewardDataModelList;
                for (var i = 0; i < cards.Count; i++)
                {
                    var card = cards[i];
                    if (!UnityLookup.IsUnityAlive(card) || !card!.gameObject.activeInHierarchy)
                    {
                        continue;
                    }

                    var rewardType = string.Empty;
                    var level = 0;
                    var desc = UnityLookup.IsUnityAlive(card.tmp_rewardContent) ? (card.tmp_rewardContent.text ?? string.Empty) : string.Empty;
                    if (models != null && i < models.Count && models[i] != null)
                    {
                        rewardType = UnityLookup.TryGetMember(models[i], "rewardType")?.ToString() ?? string.Empty;
                        var lvlObj = UnityLookup.TryGetMember(models[i], "level");
                        if (lvlObj is int l) level = l;
                    }

                    writer.WriteStartObject();
                    writer.WriteNumber("index", i);
                    writer.WriteString("rewardType", rewardType);
                    writer.WriteNumber("level", level);
                    writer.WriteString("desc", desc);
                    writer.WriteString(
                        "buttonPath",
                        UnityLookup.IsUnityAlive(card.btn_slot)
                            ? UnityLookup.GetHierarchyPath(card.btn_slot.transform)
                            : UnityLookup.GetHierarchyPath(card.transform));
                    writer.WriteEndObject();
                }
            }

            writer.WriteEndArray();
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static void WriteEgoGiftSelection(
        Utf8JsonWriter writer,
        SelectEgoGiftPanel? egoGiftPanel,
        SelectEgoGiftWithEnemyBuffPanel? mountingPanel)
    {
        writer.WriteStartObject("egoGiftSelect");
        try
        {
            var isMounting = UnityLookup.IsUnityAlive(mountingPanel) &&
                             UnityLookup.IsUnityAlive(mountingPanel!.gameObject) &&
                             mountingPanel.gameObject.activeInHierarchy &&
                             mountingPanel.IsOpened;
            var isStandard = UnityLookup.IsUnityAlive(egoGiftPanel) &&
                             UnityLookup.IsUnityAlive(egoGiftPanel!.gameObject) &&
                             egoGiftPanel.gameObject.activeInHierarchy &&
                             egoGiftPanel.IsOpened;

            writer.WriteBoolean("active", isMounting || isStandard);
            writer.WriteBoolean("isMountingTrial", isMounting);

            writer.WriteStartArray("items");
            if (isMounting && mountingPanel!._itemList != null)
            {
                var items = mountingPanel._itemList;
                for (var i = 0; i < items.Count; i++)
                {
                    var item = items[i];
                    if (!UnityLookup.IsUnityAlive(item) || !item!.gameObject.activeInHierarchy) continue;

                    var data = item._data;
                    writer.WriteStartObject();
                    writer.WriteNumber("index", data != null ? data.Index : i);
                    writer.WriteNumber("egoGiftId", data != null ? data.EgoGiftId : item.EgoGiftId);
                    writer.WriteNumber("enemyBuffId", data != null ? data.EnemyBuffId : 0);
                    writer.WriteNumber("additionalLevel", data != null ? data.AdditionalLevel : 0);
                    writer.WriteBoolean("isOwned", data != null && data._isOwned);
                    writer.WriteString("enemyBuffName", UnityLookup.IsUnityAlive(item.tmp_enemyBuffName) ? (item.tmp_enemyBuffName.text ?? string.Empty) : string.Empty);
                    writer.WriteString("enemyBuffDesc", UnityLookup.IsUnityAlive(item.tmp_enemyBuffDesc) ? (item.tmp_enemyBuffDesc.text ?? string.Empty) : string.Empty);
                    writer.WriteString(
                        "buttonPath",
                        UnityLookup.IsUnityAlive(item.btn_main)
                            ? UnityLookup.GetHierarchyPath(item.btn_main.transform)
                            : UnityLookup.GetHierarchyPath(item.transform));
                    writer.WriteEndObject();
                }
            }

            writer.WriteEndArray();
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static void WriteAchievementStatus(
        Utf8JsonWriter writer,
        MirrorDungeonEntranceScrollUIPanel? entrance,
        MirrordungeonAchievementUIPopup? popup)
    {
        writer.WriteStartObject("achievement");
        try
        {
            var entranceRedDot = UnityLookup.IsUnityAlive(entrance) &&
                                 UnityLookup.IsUnityAlive(entrance!._achievementRedDot) &&
                                 entrance._achievementRedDot.activeInHierarchy;
            var popupActive = UnityLookup.IsUnityAlive(popup) &&
                              UnityLookup.IsUnityAlive(popup!.gameObject) &&
                              popup.gameObject.activeInHierarchy &&
                              popup.IsOpened;

            var rewardRedDot = false;
            var achRedDot = false;
            var receivable = false;
            var curLevel = string.Empty;
            var maxLevel = string.Empty;
            var progress = string.Empty;

            if (UnityLookup.IsUnityAlive(popup))
            {
                if (UnityLookup.IsUnityAlive(popup!._rewardRedDot))
                {
                    rewardRedDot = popup._rewardRedDot.activeInHierarchy;
                }

                if (UnityLookup.IsUnityAlive(popup._achievementRedDot))
                {
                    achRedDot = popup._achievementRedDot.activeInHierarchy;
                }

                try { receivable = popup.ReceivabaleRewardOrAchivement(); } catch { }
                if (UnityLookup.IsUnityAlive(popup._currentLevelText)) curLevel = popup._currentLevelText.text ?? string.Empty;
                if (UnityLookup.IsUnityAlive(popup._maxLevelText)) maxLevel = popup._maxLevelText.text ?? string.Empty;
                if (UnityLookup.IsUnityAlive(popup.tmp_progress)) progress = popup.tmp_progress.text ?? string.Empty;
            }

            writer.WriteBoolean("popupActive", popupActive);
            writer.WriteBoolean("entranceRedDot", entranceRedDot);
            writer.WriteBoolean("rewardRedDot", rewardRedDot);
            writer.WriteBoolean("achievementRedDot", entranceRedDot || rewardRedDot || achRedDot || receivable);
            writer.WriteBoolean("receivable", receivable);
            writer.WriteString("currentLevelText", curLevel);
            writer.WriteString("maxLevelText", maxLevel);
            writer.WriteString("progressText", progress);
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("popupActive", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }
}
