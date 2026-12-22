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
using UnityEngine;
using UnityEngine.EventSystems;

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

    public byte[] AdvanceChoiceEventJson()
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var controller = UnityLookup.FindAny<ChoiceEventController>();
                var active = UnityLookup.IsUnityAlive(controller) &&
                             controller!.IsActivated &&
                             UnityLookup.IsUnityAlive(controller.gameObject) &&
                             controller.gameObject.activeInHierarchy;
                if (!active)
                {
                    writer.WriteBoolean("ok", false);
                    writer.WriteBoolean("progressInvoked", false);
                    writer.WriteBoolean("skippedText", false);
                    writer.WriteString("sceneState", "NONE");
                    writer.WriteString("method", string.Empty);
                    writer.WriteStartArray("attempted");
                    writer.WriteEndArray();
                    writer.WriteBoolean("hasControllerProgressButton", false);
                    writer.WriteBoolean("hasBoxProgressButton", false);
                    writer.WriteBoolean("inputPatchInstalled", ChoiceEventInputPatch.IsPatchInstalled);
                    writer.WriteNumber("inputPatchConsumedCount", ChoiceEventInputPatch.ConsumedCount);
                    writer.WriteNumber("waitMoveNextTicks", ChoiceEventInputPatch.MoveNextTicks);
                    writer.WriteBoolean("isWaitingMouseInput", ChoiceEventInputPatch.IsWaitingMouseInput);
                    writer.WriteString("reason", "ChoiceEventController is not active");
                    writer.WriteEndObject();
                    return;
                }

                var sceneState = string.Empty;
                try { sceneState = controller!._currentSceneType.ToString(); } catch { }

                var skippedText = false;
                var progressInvoked = false;
                var method = string.Empty;
                var skipMethod = string.Empty;
                var attempted = new List<string>();
                var boxProgressButtons = new List<global::UIButton>();
                var hasBoxProgressButton = false;
                var hasControllerProgressButton = false;

                // 1. Trigger typewriter skip on active non-blocked ChoiceScrollViewBoxes
                //    without short-circuiting narration progress buttons.
                try
                {
                    var scrollBoxes = controller!.GetComponentsInChildren<global::ChoiceScrollViewBox>(false);
                    if (scrollBoxes != null)
                    {
                        for (var i = 0; i < scrollBoxes.Length; i++)
                        {
                            var box = scrollBoxes[i];
                            if (!UnityLookup.IsUnityAlive(box) || !box!.gameObject.activeInHierarchy)
                            {
                                continue;
                            }

                            var blocked = false;
                            try { blocked = box.IsInputBlocked(); } catch { }
                            if (blocked)
                            {
                                continue;
                            }

                            try
                            {
                                if (UnityLookup.IsUnityAlive(box.btn_storySkip) &&
                                    box.btn_storySkip.gameObject.activeInHierarchy &&
                                    box.btn_storySkip.IsAvailable())
                                {
                                    box.btn_storySkip.OnClickIfAvailable(false);
                                    skippedText = true;
                                    if (string.IsNullOrEmpty(skipMethod)) skipMethod = "ChoiceScrollViewBox.btn_storySkip";
                                    attempted.Add("ChoiceScrollViewBox.btn_storySkip");
                                }
                                else if (UnityLookup.IsUnityAlive(box.btn_storySkipSide) &&
                                         box.btn_storySkipSide.gameObject.activeInHierarchy &&
                                         box.btn_storySkipSide.IsAvailable())
                                {
                                    box.btn_storySkipSide.OnClickIfAvailable(false);
                                    skippedText = true;
                                    if (string.IsNullOrEmpty(skipMethod)) skipMethod = "ChoiceScrollViewBox.btn_storySkipSide";
                                    attempted.Add("ChoiceScrollViewBox.btn_storySkipSide");
                                }
                            }
                            catch
                            {
                            }

                            try
                            {
                                box.OnNextDescription();
                                skippedText = true;
                                if (string.IsNullOrEmpty(skipMethod)) skipMethod = "ChoiceScrollViewBox.OnNextDescription";
                                attempted.Add("ChoiceScrollViewBox.OnNextDescription");
                            }
                            catch
                            {
                            }

                            try
                            {
                                var progressBtn = box.GetChoiceEventProgressButton();
                                if (UnityLookup.IsUnityAlive(progressBtn))
                                {
                                    hasBoxProgressButton = true;
                                    boxProgressButtons.Add(progressBtn!);
                                }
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

                // 2. Attempt ALL progress triggers until one succeeds.
                for (var i = 0; i < boxProgressButtons.Count && !progressInvoked; i++)
                {
                    attempted.Add("ChoiceScrollViewBox.progressButton");
                    if (InvokeProgressButton(boxProgressButtons[i]))
                    {
                        progressInvoked = true;
                        method = "ChoiceScrollViewBox.progressButton";
                    }
                }

                try
                {
                    var ctrlProgressBtn = controller!.btn_choiceEventController;
                    hasControllerProgressButton = UnityLookup.IsUnityAlive(ctrlProgressBtn);
                    if (!progressInvoked && hasControllerProgressButton)
                    {
                        attempted.Add("ChoiceEventController.btn_choiceEventController");
                        if (InvokeProgressButton(ctrlProgressBtn))
                        {
                            progressInvoked = true;
                            method = "ChoiceEventController.btn_choiceEventController";
                        }
                    }
                }
                catch
                {
                }

                if (!progressInvoked && UnityLookup.IsUnityAlive(controller!._choiceSectionUI))
                {
                    try
                    {
                        var skipBtn = controller._choiceSectionUI!.btn_skip;
                        if (UnityLookup.IsUnityAlive(skipBtn) &&
                            skipBtn.gameObject.activeInHierarchy &&
                            skipBtn.IsAvailable())
                        {
                            attempted.Add("ChoiceSectionUI.btn_skip");
                            skipBtn.OnClickIfAvailable(false);
                            progressInvoked = true;
                            method = "ChoiceSectionUI.btn_skip";
                        }
                    }
                    catch
                    {
                    }
                }

                if (!progressInvoked && UnityLookup.IsUnityAlive(controller!._resultSectionUI))
                {
                    try
                    {
                        var resProgress = controller!._resultSectionUI!.GetChoiceEventProgressButton();
                        if (UnityLookup.IsUnityAlive(resProgress))
                        {
                            attempted.Add("ResultSectionUI.progressButton");
                            if (InvokeProgressButton(resProgress))
                            {
                                progressInvoked = true;
                                method = "ResultSectionUI.progressButton";
                            }
                        }
                    }
                    catch
                    {
                    }

                    if (!progressInvoked &&
                        UnityLookup.IsUnityAlive(controller._resultSectionUI.trigger_nextEvent) &&
                        controller._resultSectionUI.trigger_nextEvent.gameObject.activeInHierarchy &&
                        UnityLookup.IsUnityAlive(EventSystem.current))
                    {
                        try
                        {
                            attempted.Add("ResultSectionUI.trigger_nextEvent");
                            var triggerGo = controller._resultSectionUI.trigger_nextEvent.gameObject;
                            var ped = new PointerEventData(EventSystem.current!)
                            {
                                button = PointerEventData.InputButton.Left,
                                clickCount = 1,
                            };
                            ExecuteEvents.ExecuteHierarchy(triggerGo, ped, ExecuteEvents.pointerEnterHandler);
                            ExecuteEvents.ExecuteHierarchy(triggerGo, ped, ExecuteEvents.pointerDownHandler);
                            ExecuteEvents.ExecuteHierarchy(triggerGo, ped, ExecuteEvents.pointerUpHandler);
                            var clicked = ExecuteEvents.ExecuteHierarchy(triggerGo, ped, ExecuteEvents.pointerClickHandler);
                            ExecuteEvents.ExecuteHierarchy(triggerGo, ped, ExecuteEvents.pointerExitHandler);
                            if (UnityLookup.IsUnityAlive(clicked))
                            {
                                progressInvoked = true;
                                method = "ResultSectionUI.trigger_nextEvent";
                            }
                        }
                        catch
                        {
                        }
                    }
                }

                if (!progressInvoked && ChoiceEventInputPatch.IsPatchInstalled)
                {
                    const string patchTarget = "ChoiceEventDescriptionInput._WaitMouseInput_d__0.MoveNext";
                    attempted.Add(patchTarget);
                    ChoiceEventInputPatch.Pulse();
                    progressInvoked = true;
                    method = patchTarget;
                }

                var ok = progressInvoked || skippedText;
                if (string.IsNullOrEmpty(method))
                {
                    method = skipMethod;
                }

                writer.WriteBoolean("ok", ok);
                writer.WriteBoolean("progressInvoked", progressInvoked);
                writer.WriteBoolean("skippedText", skippedText);
                writer.WriteString("sceneState", sceneState);
                writer.WriteString("method", method);
                writer.WriteStartArray("attempted");
                for (var i = 0; i < attempted.Count; i++)
                {
                    writer.WriteStringValue(attempted[i]);
                }
                writer.WriteEndArray();
                writer.WriteBoolean("hasControllerProgressButton", hasControllerProgressButton);
                writer.WriteBoolean("hasBoxProgressButton", hasBoxProgressButton);
                writer.WriteBoolean("inputPatchInstalled", ChoiceEventInputPatch.IsPatchInstalled);
                writer.WriteNumber("inputPatchConsumedCount", ChoiceEventInputPatch.ConsumedCount);
                writer.WriteNumber("waitMoveNextTicks", ChoiceEventInputPatch.MoveNextTicks);
                writer.WriteBoolean("isWaitingMouseInput", ChoiceEventInputPatch.IsWaitingMouseInput);
                writer.WriteNumber("lastWaitState", ChoiceEventInputPatch.LastObservedState);
                writer.WriteBoolean("lastHasDisplayClass", ChoiceEventInputPatch.LastHasDisplayClass);
                writer.WriteString("reason", ok ? string.Empty : "No active ChoiceEvent narration progress button available");
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("ok", false);
                writer.WriteBoolean("progressInvoked", false);
                writer.WriteBoolean("skippedText", false);
                writer.WriteString("sceneState", "NONE");
                writer.WriteString("method", string.Empty);
                writer.WriteStartArray("attempted");
                writer.WriteEndArray();
                writer.WriteBoolean("hasControllerProgressButton", false);
                writer.WriteBoolean("hasBoxProgressButton", false);
                writer.WriteBoolean("inputPatchInstalled", ChoiceEventInputPatch.IsPatchInstalled);
                writer.WriteNumber("inputPatchConsumedCount", ChoiceEventInputPatch.ConsumedCount);
                writer.WriteNumber("waitMoveNextTicks", ChoiceEventInputPatch.MoveNextTicks);
                writer.WriteBoolean("isWaitingMouseInput", ChoiceEventInputPatch.IsWaitingMouseInput);
                writer.WriteString("reason", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 512, indented: false);
    }

    private static bool InvokeProgressButton(global::UIButton? btn)
    {
        if (!UnityLookup.IsUnityAlive(btn))
        {
            return false;
        }

        try
        {
            if (btn!.IsAvailable())
            {
                btn.OnClickIfAvailable(false);
                return true;
            }
        }
        catch
        {
        }

        try
        {
            if (btn!._onClick != null)
            {
                btn._onClick.Invoke();
                return true;
            }
        }
        catch
        {
        }

        try
        {
            btn!.OnClick(false);
            return true;
        }
        catch
        {
        }

        return false;
    }

    public byte[] CaptureMirrorStateJson()
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var sceneName = string.Empty;
                try { sceneName = UnityEngine.SceneManagement.SceneManager.GetActiveScene().name ?? string.Empty; } catch { }
                var inBattle = false;
                try
                {
                    var sc = global::StageController._instance;
                    inBattle = sc != null && sc.IsStageRunning;
                }
                catch { }

                writer.WriteString("scene", sceneName);
                writer.WriteBoolean("inBattle", inBattle);

                var udm = global::UserDataManager._instance;
                var saveMgr = udm?._mirrorDungeonSaveDataManager;
                var saveData = saveMgr?.CurrentRunning;
                var mdManager = UnityLookup.FindAny<MirrorDungeonManager>();
                var themePanel = UnityLookup.FindAny<global::MirrorDungeonSelectThemeUIPanel>();
                var shopController = UnityLookup.FindAny<MirrorDungeonShopUIController>();
                var choiceController = UnityLookup.FindAny<ChoiceEventController>();
                var battleRewardPopup = UnityLookup.FindAny<global::MirrorDungeonBattleRewardPopup>();
                var rewardPopup = UnityLookup.FindAny<global::MainUI.MirrorDungeonRewardPopup_Season4>();
                var rewardPopupActive = UnityLookup.IsUnityAlive(rewardPopup) &&
                                        UnityLookup.IsUnityAlive(rewardPopup!.gameObject) &&
                                        rewardPopup.gameObject.activeInHierarchy &&
                                        rewardPopup.IsOpened;
                var egoGiftPanel = UnityLookup.FindAny<SelectEgoGiftPanel>();
                var mountingTrialPanel = UnityLookup.FindAny<SelectEgoGiftWithEnemyBuffPanel>();
                var achPopup = UnityLookup.FindAny<MirrordungeonAchievementUIPopup>();
                var entrancePanel = UnityLookup.FindAny<MirrorDungeonEntranceScrollUIPanel>();
                var obsToggle = UnityLookup.FindAny<global::ObservationEgoGiftEnableToggle>();
                var obsToggleActive = UnityLookup.IsUnityAlive(obsToggle) &&
                                      UnityLookup.IsUnityAlive(obsToggle!.gameObject) &&
                                      obsToggle.gameObject.activeInHierarchy;

                var hasSave = saveData != null && saveData.isInitialized;
                var hasAnyUi = UnityLookup.IsUnityAlive(mdManager)
                               || UnityLookup.IsUnityAlive(themePanel)
                               || UnityLookup.IsUnityAlive(shopController)
                               || UnityLookup.IsUnityAlive(choiceController)
                               || UnityLookup.IsUnityAlive(battleRewardPopup)
                               || rewardPopupActive
                               || UnityLookup.IsUnityAlive(egoGiftPanel)
                               || UnityLookup.IsUnityAlive(mountingTrialPanel)
                               || UnityLookup.IsUnityAlive(achPopup)
                               || UnityLookup.IsUnityAlive(entrancePanel)
                               || obsToggleActive;

                if (!hasSave && !hasAnyUi)
                {
                    writer.WriteBoolean("available", false);
                    writer.WriteBoolean("isRunning", false);
                    writer.WriteString("processType", "None");
                    writer.WriteNumber("processTypeId", 0);
                    writer.WriteBoolean("giftSearchEnabled", false);
                    writer.WriteBoolean("hasEnoughStarlightForSearch", false);
                    writer.WriteEndObject();
                    return;
                }

                writer.WriteBoolean("available", true);
                var isRunning = hasSave && saveData!.DungeonId > 0 && !saveData.IsEndDungeon;
                writer.WriteBoolean("isRunning", isRunning);

                var giftSearchEnabled = false;
                var hasEnoughStarlightForSearch = false;
                if (obsToggleActive)
                {
                    try { giftSearchEnabled = obsToggle!._isEnableEgoGiftDetectToggle; } catch { }
                    try { hasEnoughStarlightForSearch = obsToggle!._hasEnoughStarlight; } catch { }
                }

                writer.WriteBoolean("giftSearchEnabled", giftSearchEnabled);
                writer.WriteBoolean("hasEnoughStarlightForSearch", hasEnoughStarlightForSearch);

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

                WriteThemeSelection(writer, saveData, themePanel, processType, isRunning);
                WriteShopState(writer, saveData, shopController);
                WriteChoiceEventState(writer, choiceController);
                WriteBattleRewardPopup(writer, battleRewardPopup);
                WriteRewardPopup(writer, saveData, rewardPopup);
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
        var giftIds = new List<int>();
        var giftEntries = new List<(int Id, int UpgradeLevel, int StackNumber, int UsedNumber, int AcquiredOrder)>();
        if (gifts != null)
        {
            for (var i = 0; i < gifts.Count; i++)
            {
                var g = gifts[i];
                if (g == null) continue;
                try
                {
                    var gid = g.GetId();
                    giftIds.Add(gid);
                    giftEntries.Add((gid, g.upgradeLevel, g.stackNumber, g.usedNumber, g.AcquiredOrder));
                }
                catch
                {
                }
            }
        }

        writer.WriteStartArray("ownedGiftIds");
        for (var i = 0; i < giftIds.Count; i++)
        {
            writer.WriteNumberValue(giftIds[i]);
        }

        writer.WriteEndArray();

        writer.WriteStartArray("egoGifts");
        for (var i = 0; i < giftEntries.Count; i++)
        {
            var g = giftEntries[i];
            writer.WriteStartObject();
            writer.WriteNumber("id", g.Id);
            writer.WriteNumber("upgradeLevel", g.UpgradeLevel);
            writer.WriteNumber("stackNumber", g.StackNumber);
            writer.WriteNumber("usedNumber", g.UsedNumber);
            writer.WriteNumber("acquiredOrder", g.AcquiredOrder);
            writer.WriteEndObject();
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
                    var mp = 0;
                    var isDead = false;
                    var hpRatio = 1.0f;
                    var level = 0;
                    var syncLevel = 0;
                    try { personalityId = u.GetPersonalityId(); } catch { }
                    try { sinnerId = u.GetClassInfo()?.CharacterId ?? u.CharacterIndex; } catch { }
                    try { name = u.GetPersonalityName() ?? string.Empty; } catch { }
                    try { hp = u.GetHp(); } catch { }
                    try { maxHp = u.GetMaxHp(); } catch { }
                    try { mp = u.CurrentMp; } catch { }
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
                    writer.WriteNumber("mp", mp);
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
        finally
        {
            writer.WriteEndArray();
        }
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
            var currentNodeId = saveData.currentInfo?.CurrentNode != null
                ? saveData.currentInfo.CurrentNode.nodeid
                : -1;
            var reachableFromCurrent = new HashSet<int>();
            if (nodes != null && currentNodeId >= 0)
            {
                for (var i = 0; i < nodes.Count; i++)
                {
                    var n = nodes[i];
                    if (n != null && n.nodeId == currentNodeId && n.nextNodes != null)
                    {
                        for (var j = 0; j < n.nextNodes.Count; j++)
                        {
                            reachableFromCurrent.Add(n.nextNodes[j]);
                        }
                        break;
                    }
                }
            }

            if (nodes != null)
            {
                for (var i = 0; i < nodes.Count; i++)
                {
                    var node = nodes[i];
                    if (node == null) continue;

                    int nodeId;
                    int floorNum;
                    int sectorNum;
                    int encounterNum;
                    string encounterName;
                    int encounterId;
                    int roomIndex;
                    var nextNodeIds = new List<int>();
                    try
                    {
                        nodeId = node.nodeId;
                        floorNum = node.floorNumber;
                        sectorNum = node.sectorNumber;
                        encounterNum = node.encounter;
                        var encounterEnum = ENCOUNTER.START;
                        try { encounterEnum = node.GetEncounterType(); } catch { }
                        encounterName = encounterEnum.ToString();
                        encounterId = node.encounterId;
                        roomIndex = node.RoomIndex;
                        var next = node.nextNodes;
                        if (next != null)
                        {
                            for (var j = 0; j < next.Count; j++)
                            {
                                nextNodeIds.Add(next[j]);
                            }
                        }
                    }
                    catch
                    {
                        continue;
                    }

                    var hasEgoGiftIcon = false;
                    var buttonPath = string.Empty;
                    var cx = 0;
                    var cy = 0;
                    var width = 0;
                    var height = 0;
                    var onScreen = false;
                    var isNextable = false;
                    var btnAvailable = false;

                    try
                    {
                        if (nodeDict != null && nodeDict.ContainsKey(nodeId))
                        {
                            var nodeUi = nodeDict[nodeId];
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
                                    try
                                    {
                                        btnAvailable = nodeUi.btn_node.interactable &&
                                                       nodeUi.btn_node.isActiveAndEnabled &&
                                                       nodeUi.btn_node.IsAvailable();
                                    }
                                    catch
                                    {
                                    }
                                }

                                try { isNextable = nodeUi.GetData()?.IsNextable() ?? false; } catch { }

                                var boundsTransform = UnityLookup.IsUnityAlive(nodeUi.btn_node)
                                    ? nodeUi.btn_node.transform
                                    : nodeUi.transform;
                                (cx, cy, width, height) = UnityLookup.GetScreenBounds(boundsTransform);
                                onScreen = width > 0 && height > 0 &&
                                           cx >= 0 && cx <= Screen.width &&
                                           cy >= 0 && cy <= Screen.height;
                            }
                        }
                    }
                    catch
                    {
                    }

                    var isReachable = nodeId != currentNodeId &&
                                      (reachableFromCurrent.Count > 0
                                          ? reachableFromCurrent.Contains(nodeId)
                                          : (isNextable || btnAvailable));

                    writer.WriteStartObject();
                    writer.WriteNumber("nodeId", nodeId);
                    writer.WriteNumber("floor", floorNum);
                    writer.WriteNumber("sector", sectorNum);
                    writer.WriteNumber("encounter", encounterNum);
                    writer.WriteString("encounterName", encounterName);
                    writer.WriteNumber("encounterId", encounterId);
                    writer.WriteNumber("roomIndex", roomIndex);
                    writer.WriteBoolean("hasEgoGiftIcon", hasEgoGiftIcon);
                    writer.WriteString("buttonPath", buttonPath);
                    writer.WriteNumber("centerX", cx);
                    writer.WriteNumber("centerY", cy);
                    writer.WriteNumber("width", width);
                    writer.WriteNumber("height", height);
                    writer.WriteBoolean("onScreen", onScreen);
                    writer.WriteBoolean("isReachable", isReachable);
                    writer.WriteBoolean("isInteractable", btnAvailable);
                    writer.WriteBoolean("isTransitivelyReachable", isNextable);

                    writer.WriteStartArray("nextNodes");
                    for (var j = 0; j < nextNodeIds.Count; j++)
                    {
                        writer.WriteNumberValue(nextNodeIds[j]);
                    }

                    writer.WriteEndArray();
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
            writer.WriteEndObject();
        }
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

                    string rewardType;
                    string rewardTypeRaw;
                    int selectNumber;
                    int showNumber;
                    var pool1 = new List<int>();
                    var pool2 = new List<int>();
                    var pool3 = new List<int>();
                    try
                    {
                        rewardType = ev.RewardType.ToString();
                        rewardTypeRaw = ev.rewardType ?? string.Empty;
                        selectNumber = ev.selectNumber;
                        showNumber = ev.showNumber;
                        if (ev.pool != null)
                        {
                            for (var j = 0; j < ev.pool.Count; j++) pool1.Add(ev.pool[j]);
                        }
                        if (ev.pool_v2 != null)
                        {
                            for (var j = 0; j < ev.pool_v2.Count; j++) pool2.Add(ev.pool_v2[j]);
                        }
                        if (ev.pool_v3 != null)
                        {
                            for (var j = 0; j < ev.pool_v3.Count; j++) pool3.Add(ev.pool_v3[j]);
                        }
                    }
                    catch
                    {
                        continue;
                    }

                    writer.WriteStartObject();
                    writer.WriteString("rewardType", rewardType);
                    writer.WriteString("rewardTypeRaw", rewardTypeRaw);
                    writer.WriteNumber("selectNumber", selectNumber);
                    writer.WriteNumber("showNumber", showNumber);

                    writer.WriteStartArray("pool");
                    for (var j = 0; j < pool1.Count; j++) writer.WriteNumberValue(pool1[j]);
                    writer.WriteEndArray();

                    writer.WriteStartArray("poolV2");
                    for (var j = 0; j < pool2.Count; j++) writer.WriteNumberValue(pool2[j]);
                    writer.WriteEndArray();

                    writer.WriteStartArray("poolV3");
                    for (var j = 0; j < pool3.Count; j++) writer.WriteNumberValue(pool3[j]);
                    writer.WriteEndArray();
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
        global::MIRROR_DUNGEON_PROCESS_TYPES processType,
        bool isRunning)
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
            var themeActive = panelActive || (isRunning && isWaiting && processType == global::MIRROR_DUNGEON_PROCESS_TYPES.SelectThemeOfFloor);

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
            try
            {
                if (selectData != null)
                {
                    var candidates = selectData.GetThemeCandidates();
                    if (candidates != null)
                    {
                        var floorIndex = saveData?.currentInfo?.CurrentNode?.CurrentFloor ?? 0;
                        var count = candidates.Count;
                        for (var i = 0; i < count; i++)
                        {
                            var fmt = candidates[i];
                            if (fmt == null) continue;

                            var themeId = 0;
                            var difficultyStr = string.Empty;
                            int poolIdx;
                            int tfid;
                            var egsList = new List<int>();
                            var upegsList = new List<int>();
                            var isEvent = false;
                            try
                            {
                                try { themeId = fmt.GetThemeId(); } catch { }
                                try { difficultyStr = fmt.GetDifficulty().ToString(); } catch { }
                                poolIdx = fmt.idx;
                                tfid = fmt.tfid;
                                if (fmt.egs != null)
                                {
                                    for (var j = 0; j < fmt.egs.Length; j++) egsList.Add(fmt.egs[j]);
                                }
                                if (fmt.upegs != null)
                                {
                                    for (var j = 0; j < fmt.upegs.Length; j++) upegsList.Add(fmt.upegs[j]);
                                }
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
                            }
                            catch
                            {
                                continue;
                            }

                            writer.WriteStartObject();
                            writer.WriteNumber("index", i);
                            writer.WriteNumber("poolIdx", poolIdx);
                            writer.WriteNumber("themeId", themeId);
                            writer.WriteNumber("tid", themeId);
                            writer.WriteNumber("themeFloorId", tfid);
                            writer.WriteNumber("floorIndex", floorIndex);
                            writer.WriteString("difficulty", difficultyStr);
                            writer.WriteBoolean("isEvent", isEvent);

                            writer.WriteStartArray("egs");
                            for (var j = 0; j < egsList.Count; j++) writer.WriteNumberValue(egsList[j]);
                            writer.WriteEndArray();

                            writer.WriteStartArray("upegs");
                            for (var j = 0; j < upegsList.Count; j++) writer.WriteNumberValue(upegsList[j]);
                            writer.WriteEndArray();
                            writer.WriteEndObject();
                        }
                    }
                }
            }
            finally
            {
                writer.WriteEndArray();
            }
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }
        finally
        {
            writer.WriteEndObject();
        }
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
                try
                {
                    var giftButtonPathsById = new Dictionary<int, string>();
                    var fallbackGiftButtonPaths = new List<string>();
                    if (uiActive && UnityLookup.IsUnityAlive(shopUi))
                    {
                        CollectShopEgoGiftButtonPaths(shopUi!, giftButtonPathsById, fallbackGiftButtonPaths);
                    }

                    var slots = shopData.GetShopProductSlotFormats();
                    if (slots != null)
                    {
                        var egoGiftOrdinal = 0;
                        for (var i = 0; i < slots.Count; i++)
                        {
                            var slot = slots[i];
                            if (slot == null) continue;

                            string slotType;
                            int slotId;
                            int slotState;
                            bool isSoldOut;
                            var price = 0;
                            var buttonPath = string.Empty;
                            try
                            {
                                slotType = slot.t ?? string.Empty;
                                slotId = slot.id;
                                slotState = slot.s;
                                isSoldOut = slot.IsSoldOut;
                                if (string.Equals(slotType, "eg", StringComparison.OrdinalIgnoreCase))
                                {
                                    try
                                    {
                                        var giftStatic = global::StaticDataManager._instance?.GetMirrorEgoGift(slotId);
                                        if (giftStatic != null)
                                        {
                                            price = giftStatic.Price;
                                        }
                                    }
                                    catch
                                    {
                                    }

                                    if (uiActive)
                                    {
                                        if (giftButtonPathsById.TryGetValue(slotId, out var directPath))
                                        {
                                            buttonPath = directPath;
                                        }
                                        else if (egoGiftOrdinal < fallbackGiftButtonPaths.Count)
                                        {
                                            buttonPath = fallbackGiftButtonPaths[egoGiftOrdinal];
                                        }
                                    }

                                    egoGiftOrdinal++;
                                }
                            }
                            catch
                            {
                                continue;
                            }

                            writer.WriteStartObject();
                            writer.WriteNumber("index", i);
                            writer.WriteString("type", slotType);
                            writer.WriteNumber("id", slotId);
                            writer.WriteNumber("giftId", slotId);
                            writer.WriteNumber("state", slotState);
                            writer.WriteBoolean("isSoldOut", isSoldOut);
                            writer.WriteNumber("price", price);
                            writer.WriteString("buttonPath", buttonPath);
                            writer.WriteEndObject();
                        }
                    }
                }
                finally
                {
                    writer.WriteEndArray();
                }
            }
            else
            {
                writer.WriteBoolean("canHeal", false);
                writer.WriteNumber("fre", 0);
                writer.WriteNumber("fkre", 0);
                writer.WriteStartArray("slots");
                writer.WriteEndArray();
            }

            WriteShopSubModals(writer, shopUi);
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }
        finally
        {
            writer.WriteEndObject();
        }
    }

    private static string GetUnityButtonPath(global::UIButton? btn)
    {
        try
        {
            return UnityLookup.IsUnityAlive(btn)
                ? UnityLookup.GetHierarchyPath(btn!.transform)
                : string.Empty;
        }
        catch
        {
            return string.Empty;
        }
    }

    private static bool IsComponentActiveInHierarchy(UnityEngine.Component? comp)
    {
        try
        {
            return UnityLookup.IsUnityAlive(comp) &&
                   UnityLookup.IsUnityAlive(comp!.gameObject) &&
                   comp.gameObject.activeInHierarchy;
        }
        catch
        {
            return false;
        }
    }

    private static int TryReadGiftStaticId(global::EGOGiftStaticData? data)
    {
        if (data == null)
        {
            return 0;
        }

        try
        {
            return data.ID;
        }
        catch
        {
            var idObj = UnityLookup.TryGetMember(data, "ID") ?? UnityLookup.TryGetMember(data, "id");
            return idObj is int i ? i : 0;
        }
    }

    private static void WriteShopSubModals(Utf8JsonWriter writer, MirrorDungeonShopUIController? shopUi)
    {
        writer.WriteStartObject("subModals");
        try
        {
            WriteShopFusionSubModal(writer);
            WriteShopEnhanceSubModal(writer, shopUi);
            WriteShopHealSubModal(writer, shopUi);
        }
        finally
        {
            writer.WriteEndObject();
        }
    }

    private static void WriteShopFusionSubModal(Utf8JsonWriter writer)
    {
        writer.WriteStartObject("fusion");
        try
        {
            global::EGOGift.EgoGiftCombinePanelUIForMirror4? combineMirror4 = null;
            var mirror4Active = false;
            try
            {
                combineMirror4 = UnityLookup.FindAny<global::EGOGift.EgoGiftCombinePanelUIForMirror4>();
                mirror4Active = IsComponentActiveInHierarchy(combineMirror4);
            }
            catch
            {
            }

            global::EGOGift.EgoGiftCombinePanelUI? combinePanel = mirror4Active ? combineMirror4 : null;
            var combineActive = mirror4Active;
            if (!combineActive)
            {
                try
                {
                    combinePanel = UnityLookup.FindAny<global::EGOGift.EgoGiftCombinePanelUI>();
                    combineActive = IsComponentActiveInHierarchy(combinePanel);
                }
                catch
                {
                }
            }

            writer.WriteBoolean("active", combineActive);
            if (!combineActive || !UnityLookup.IsUnityAlive(combinePanel))
            {
                writer.WriteBoolean("confirmActive", false);
                writer.WriteString("confirmOkButtonPath", string.Empty);
                writer.WriteString("confirmCloseButtonPath", string.Empty);
                writer.WriteBoolean("keywordSelectActive", false);
                writer.WriteString("keywordOkButtonPath", string.Empty);
                writer.WriteString("keywordSelectButtonPath", string.Empty);
                writer.WriteString("selectedKeyword", string.Empty);
                writer.WriteString("combineButtonPath", string.Empty);
                writer.WriteString("closeButtonPath", string.Empty);
                writer.WriteStartArray("ownedSlots");
                writer.WriteEndArray();
                return;
            }

            var confirmActive = false;
            var confirmOkPath = string.Empty;
            var confirmClosePath = string.Empty;
            try
            {
                var confirmUi = combinePanel!._confirmUI;
                confirmActive = IsComponentActiveInHierarchy(confirmUi);
                if (confirmActive && UnityLookup.IsUnityAlive(confirmUi))
                {
                    confirmOkPath = GetUnityButtonPath(confirmUi!.btn_ok);
                    confirmClosePath = GetUnityButtonPath(confirmUi.btn_close);
                }
            }
            catch
            {
            }

            var kwActive = false;
            var kwOkPath = string.Empty;
            var kwSelectBtnPath = string.Empty;
            var selectedKeyword = string.Empty;
            if (mirror4Active && UnityLookup.IsUnityAlive(combineMirror4))
            {
                try { kwSelectBtnPath = GetUnityButtonPath(combineMirror4!.btn_keywordSelect); } catch { }
                try { selectedKeyword = combineMirror4!._keyword.ToString(); } catch { }
                try
                {
                    var kwUi = combineMirror4!._keywordSelectUI;
                    kwActive = IsComponentActiveInHierarchy(kwUi);
                    if (kwActive && UnityLookup.IsUnityAlive(kwUi))
                    {
                        kwOkPath = GetUnityButtonPath(kwUi!.btn_ok);
                    }
                }
                catch
                {
                }
            }

            var combineBtnPath = string.Empty;
            var closeBtnPath = string.Empty;
            try { combineBtnPath = GetUnityButtonPath(combinePanel!.btn_combine); } catch { }
            try { closeBtnPath = GetUnityButtonPath(combinePanel!.btn_close); } catch { }

            writer.WriteBoolean("confirmActive", confirmActive);
            writer.WriteString("confirmOkButtonPath", confirmOkPath);
            writer.WriteString("confirmCloseButtonPath", confirmClosePath);
            writer.WriteBoolean("keywordSelectActive", kwActive);
            writer.WriteString("keywordOkButtonPath", kwOkPath);
            writer.WriteString("keywordSelectButtonPath", kwSelectBtnPath);
            writer.WriteString("selectedKeyword", selectedKeyword);
            writer.WriteString("combineButtonPath", combineBtnPath);
            writer.WriteString("closeButtonPath", closeBtnPath);

            writer.WriteStartArray("ownedSlots");
            try
            {
                var ownedSlots = combinePanel!._ownedSlotList;
                if (ownedSlots != null)
                {
                    for (var i = 0; i < ownedSlots.Count; i++)
                    {
                        var slot = ownedSlots[i];
                        if (!IsComponentActiveInHierarchy(slot))
                        {
                            continue;
                        }

                        var giftId = 0;
                        var isSelected = false;
                        var allowCombine = true;
                        var buttonPath = string.Empty;
                        try
                        {
                            try { giftId = TryReadGiftStaticId(slot!.Data); } catch { }
                            if (giftId <= 0)
                            {
                                var uiData = UnityLookup.TryGetMember(slot, "_uiData");
                                var dataObj = UnityLookup.TryGetMember(uiData, "data");
                                var idObj = UnityLookup.TryGetMember(dataObj, "ID") ?? UnityLookup.TryGetMember(dataObj, "id");
                                if (idObj is int parsedId)
                                {
                                    giftId = parsedId;
                                }
                            }

                            if (giftId <= 0)
                            {
                                continue;
                            }

                            try { isSelected = slot!.IsSelected(); } catch { }
                            try { allowCombine = slot!.AllowCombine; } catch { }
                            buttonPath = UnityLookup.GetHierarchyPath(slot!.transform);
                        }
                        catch
                        {
                            continue;
                        }

                        writer.WriteStartObject();
                        writer.WriteNumber("giftId", giftId);
                        writer.WriteBoolean("isSelected", isSelected);
                        writer.WriteBoolean("allowCombine", allowCombine);
                        writer.WriteString("buttonPath", buttonPath);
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
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }
        finally
        {
            writer.WriteEndObject();
        }
    }

    private static void WriteShopEnhanceSubModal(Utf8JsonWriter writer, MirrorDungeonShopUIController? shopUi)
    {
        writer.WriteStartObject("enhance");
        try
        {
            global::EGOGift.EgoGiftUpgradePanelUI? upgradePanel = null;
            if (UnityLookup.IsUnityAlive(shopUi))
            {
                try { upgradePanel = shopUi!._egoGiftUpgradeUI; } catch { }
            }

            if (!UnityLookup.IsUnityAlive(upgradePanel))
            {
                try { upgradePanel = UnityLookup.FindAny<global::EGOGift.EgoGiftUpgradePanelUI>(); } catch { }
            }

            var active = IsComponentActiveInHierarchy(upgradePanel);
            writer.WriteBoolean("active", active);
            if (!active || !UnityLookup.IsUnityAlive(upgradePanel))
            {
                writer.WriteBoolean("confirmActive", false);
                writer.WriteString("confirmOkButtonPath", string.Empty);
                writer.WriteString("confirmCloseButtonPath", string.Empty);
                writer.WriteString("upgradeButtonPath", string.Empty);
                writer.WriteString("closeButtonPath", string.Empty);
                writer.WriteNumber("selectedGiftId", 0);
                writer.WriteStartArray("slots");
                writer.WriteEndArray();
                return;
            }

            var confirmActive = false;
            var confirmOkPath = string.Empty;
            var confirmClosePath = string.Empty;
            try
            {
                var confirmUi = upgradePanel!._confirmUI;
                confirmActive = IsComponentActiveInHierarchy(confirmUi);
                if (confirmActive && UnityLookup.IsUnityAlive(confirmUi))
                {
                    confirmOkPath = GetUnityButtonPath(confirmUi!.btn_ok);
                    confirmClosePath = GetUnityButtonPath(confirmUi.btn_close);
                }
            }
            catch
            {
            }

            var upgradeBtnPath = string.Empty;
            var closeBtnPath = string.Empty;
            var selectedGiftId = 0;
            try { upgradeBtnPath = GetUnityButtonPath(upgradePanel!.btn_upgrade); } catch { }
            try { closeBtnPath = GetUnityButtonPath(upgradePanel!.btn_close); } catch { }
            try { selectedGiftId = upgradePanel!._currentSelectingEgoGiftId; } catch { }

            writer.WriteBoolean("confirmActive", confirmActive);
            writer.WriteString("confirmOkButtonPath", confirmOkPath);
            writer.WriteString("confirmCloseButtonPath", confirmClosePath);
            writer.WriteString("upgradeButtonPath", upgradeBtnPath);
            writer.WriteString("closeButtonPath", closeBtnPath);
            writer.WriteNumber("selectedGiftId", selectedGiftId);

            writer.WriteStartArray("slots");
            try
            {
                var slots = upgradePanel!._slotList;
                if (slots != null)
                {
                    for (var i = 0; i < slots.Count; i++)
                    {
                        var slot = slots[i];
                        if (!IsComponentActiveInHierarchy(slot))
                        {
                            continue;
                        }

                        var giftId = 0;
                        var upgradeLevel = 0;
                        var buttonPath = string.Empty;
                        try
                        {
                            var data = slot!.Data;
                            if (data == null)
                            {
                                continue;
                            }

                            giftId = TryReadGiftStaticId(data);
                            if (giftId <= 0)
                            {
                                continue;
                            }

                            try { upgradeLevel = slot.UpgradeLevel; } catch { }
                            buttonPath = UnityLookup.GetHierarchyPath(slot.transform);
                        }
                        catch
                        {
                            continue;
                        }

                        writer.WriteStartObject();
                        writer.WriteNumber("giftId", giftId);
                        writer.WriteNumber("upgradeLevel", upgradeLevel);
                        writer.WriteString("buttonPath", buttonPath);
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
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }
        finally
        {
            writer.WriteEndObject();
        }
    }

    private static void WriteShopHealSubModal(Utf8JsonWriter writer, MirrorDungeonShopUIController? shopUi)
    {
        writer.WriteStartObject("heal");
        try
        {
            var active = false;
            var personalitySelectActive = false;
            var confirmButtonPath = string.Empty;

            if (UnityLookup.IsUnityAlive(shopUi))
            {
                var bgActive = false;
                var mgrActive = false;
                try { bgActive = IsComponentActiveInHierarchy(shopUi!.img_healBackground); } catch { }
                try { mgrActive = IsComponentActiveInHierarchy(shopUi!._personalityChoiceManager); } catch { }
                active = bgActive || mgrActive;

                if (active)
                {
                    try { personalitySelectActive = IsComponentActiveInHierarchy(shopUi!._personalityChoiceButtonManager); } catch { }
                    try
                    {
                        var mainBtn = shopUi!.btn_main;
                        if (UnityLookup.IsUnityAlive(mainBtn))
                        {
                            var innerPath = GetUnityButtonPath(mainBtn!.btn_confirm);
                            confirmButtonPath = !string.IsNullOrEmpty(innerPath)
                                ? innerPath
                                : UnityLookup.GetHierarchyPath(mainBtn.transform);
                        }
                    }
                    catch
                    {
                    }
                }
            }

            writer.WriteBoolean("active", active);
            writer.WriteBoolean("personalitySelectActive", personalitySelectActive);
            writer.WriteString("confirmButtonPath", confirmButtonPath);
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteBoolean("personalitySelectActive", false);
            writer.WriteString("confirmButtonPath", string.Empty);
            writer.WriteString("error", ex.Message);
        }
        finally
        {
            writer.WriteEndObject();
        }
    }

    private static int ParseTrailingParenIndex(string name)
    {
        if (string.IsNullOrEmpty(name))
        {
            return 0;
        }

        var open = name.LastIndexOf('(');
        var close = name.LastIndexOf(')');
        if (open >= 0 && close > open + 1)
        {
            var inner = name.Substring(open + 1, close - open - 1).Trim();
            if (int.TryParse(inner, out var idx) && idx >= 0)
            {
                return idx;
            }
        }

        return 0;
    }

    private static void CollectShopEgoGiftButtonPaths(
        MirrorDungeonShopUIController shopUi,
        Dictionary<int, string> giftButtonPathsById,
        List<string> fallbackGiftButtonPaths)
    {
        try
        {
            var slotMgr = shopUi._shopItemManager;
            var egoList = UnityLookup.IsUnityAlive(slotMgr) ? slotMgr!._egoGiftItemList : null;
            if (egoList != null)
            {
                for (var i = 0; i < egoList.Count; i++)
                {
                    var slotUi = egoList[i];
                    if (!UnityLookup.IsUnityAlive(slotUi) || !slotUi!.gameObject.activeInHierarchy)
                    {
                        continue;
                    }

                    var itemId = 0;
                    try { itemId = slotUi._item != null ? slotUi._item.GetId() : 0; } catch { }
                    var btn = UnityLookup.IsUnityAlive(slotUi.btn_main) ? slotUi.btn_main : null;
                    if (!UnityLookup.IsUnityAlive(btn))
                    {
                        continue;
                    }

                    var path = UnityLookup.GetHierarchyPath(btn!.transform);
                    if (string.IsNullOrEmpty(path))
                    {
                        continue;
                    }

                    if (itemId > 0 && !giftButtonPathsById.ContainsKey(itemId))
                    {
                        giftButtonPathsById[itemId] = path;
                    }
                }
            }
        }
        catch
        {
        }

        try
        {
            var buttons = shopUi.GetComponentsInChildren<global::UIButton>(false);
            var matched = new List<(int Suffix, string Path)>();
            if (buttons != null)
            {
                for (var i = 0; i < buttons.Length; i++)
                {
                    var btn = buttons[i];
                    if (!UnityLookup.IsUnityAlive(btn) || !btn!.gameObject.activeInHierarchy)
                    {
                        continue;
                    }

                    var name = btn.name ?? string.Empty;
                    var path = UnityLookup.GetHierarchyPath(btn.transform);
                    if (name.StartsWith("DungeonShop_ProductItem_Season5_EgoGift", StringComparison.OrdinalIgnoreCase))
                    {
                        matched.Add((ParseTrailingParenIndex(name), path));
                    }
                    else if (path.Contains("DungeonShop_ProductItem_Season5_EgoGift", StringComparison.OrdinalIgnoreCase) &&
                             !path.Contains("btn_egoGift", StringComparison.OrdinalIgnoreCase))
                    {
                        var markerIdx = path.IndexOf("DungeonShop_ProductItem_Season5_EgoGift", StringComparison.OrdinalIgnoreCase);
                        var segmentEnd = path.IndexOf('/', markerIdx);
                        var segment = segmentEnd > markerIdx ? path.Substring(markerIdx, segmentEnd - markerIdx) : path.Substring(markerIdx);
                        matched.Add((ParseTrailingParenIndex(segment), path));
                    }
                }
            }

            matched.Sort((a, b) =>
            {
                var cmp = a.Suffix.CompareTo(b.Suffix);
                return cmp != 0 ? cmp : string.CompareOrdinal(a.Path, b.Path);
            });

            var seen = new HashSet<string>(StringComparer.Ordinal);
            for (var i = 0; i < matched.Count; i++)
            {
                if (seen.Add(matched[i].Path))
                {
                    fallbackGiftButtonPaths.Add(matched[i].Path);
                }
            }
        }
        catch
        {
        }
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
                writer.WriteBoolean("confirmButtonInteractable", false);
                writer.WriteString("confirmButtonKind", string.Empty);
                writer.WriteBoolean("isResultPhase", false);
                writer.WriteBoolean("isPersonalitySelectionActive", false);
                writer.WriteBoolean("isWaitingMouseInput", ChoiceEventInputPatch.IsWaitingMouseInput);
                writer.WriteStartArray("options");
                writer.WriteEndArray();
                writer.WriteStartArray("personalities");
                writer.WriteEndArray();
                return;
            }

            var eventId = 0;
            try { eventId = controller!.GetCurrentEventID(); } catch { }
            var eventType = string.Empty;
            var sceneState = string.Empty;
            try { eventType = controller!._currentEventType.ToString(); } catch { }
            try { sceneState = controller!._currentSceneType.ToString(); } catch { }
            writer.WriteNumber("eventId", eventId);
            writer.WriteString("eventType", eventType);
            writer.WriteString("sceneState", sceneState);

            var confirmButtonPath = string.Empty;
            var confirmButtonText = string.Empty;
            var confirmButtonKind = string.Empty;
            var confirmButtonInteractable = false;
            try
            {
                var choiceConfirm = controller!._choiceSectionUI?.btn_Judgement;
                var resultConfirm = controller._resultSectionUI?.btn_confirm;
                var (choiceOpen, choiceInteractable) = EvaluateConfirmButton(choiceConfirm);
                var (resultOpen, resultInteractable) = EvaluateConfirmButton(resultConfirm);

                ChoiceConfirmButton? confirmBtn = null;
                if (resultOpen && resultInteractable && !(choiceOpen && choiceInteractable))
                {
                    confirmBtn = resultConfirm;
                    confirmButtonKind = "result";
                    confirmButtonInteractable = true;
                }
                else if (choiceOpen)
                {
                    confirmBtn = choiceConfirm;
                    confirmButtonKind = "judgement";
                    confirmButtonInteractable = choiceInteractable;
                }
                else if (resultOpen)
                {
                    confirmBtn = resultConfirm;
                    confirmButtonKind = "result";
                    confirmButtonInteractable = resultInteractable;
                }

                if (UnityLookup.IsUnityAlive(confirmBtn))
                {
                    var targetTransform = UnityLookup.IsUnityAlive(confirmBtn!.btn_confirm)
                        ? confirmBtn.btn_confirm.transform
                        : confirmBtn.transform;
                    confirmButtonPath = UnityLookup.GetHierarchyPath(targetTransform);
                    if (UnityLookup.IsUnityAlive(confirmBtn.tmp_buttonContent))
                    {
                        confirmButtonText = (confirmBtn.tmp_buttonContent.text ?? string.Empty).Trim();
                    }
                }
            }
            catch
            {
            }

            var isResultPhase = string.Equals(confirmButtonKind, "result", StringComparison.Ordinal);
            if (!isResultPhase)
            {
                try
                {
                    var resUi = controller!._resultSectionUI;
                    if (UnityLookup.IsUnityAlive(resUi) &&
                        UnityLookup.IsUnityAlive(resUi!.gameObject) &&
                        resUi.gameObject.activeInHierarchy &&
                        UnityLookup.IsVisibleInCanvasGroups(resUi.transform))
                    {
                        isResultPhase = true;
                    }
                }
                catch
                {
                }
            }

            var pMgr = UnityLookup.IsUnityAlive(controller!._personalityChoiceButtonManager)
                ? controller._personalityChoiceButtonManager
                : controller._choiceSectionUI?.PersonalityChoiceButtonManager;
            var pMgrOpenForSelection = false;
            try
            {
                if (UnityLookup.IsUnityAlive(pMgr) &&
                    UnityLookup.IsUnityAlive(pMgr!.gameObject) &&
                    pMgr.gameObject.activeInHierarchy &&
                    UnityLookup.IsVisibleInCanvasGroups(pMgr.transform))
                {
                    var cgOk = !UnityLookup.IsUnityAlive(pMgr.cg_self) ||
                               (pMgr.cg_self.alpha > 0.05f && pMgr.cg_self.interactable);
                    var sectionOk = pMgr._currentSectionType == PERSONALITY_CHOICE_PROGRESSING_SECTION.CHOICE;
                    pMgrOpenForSelection = cgOk && sectionOk;
                }
            }
            catch
            {
            }

            var activePersonalityEntries = new List<(int Index, int SinnerId, float SuccessRate, bool IsSelected, bool CantSelect, string BtnPath, int Cx, int Cy)>();
            try
            {
                var pButtons = UnityLookup.IsUnityAlive(pMgr) ? pMgr!._personalityChoiceButtons : null;
                if (pButtons != null)
                {
                    for (var i = 0; i < pButtons.Count; i++)
                    {
                        var pBtn = pButtons[i];
                        if (!UnityLookup.IsUnityAlive(pBtn) || !pBtn!.gameObject.activeInHierarchy)
                        {
                            continue;
                        }

                        var sinnerId = 0;
                        var successRate = 0f;
                        var isSelected = false;
                        var cantSelect = false;
                        var btnPath = string.Empty;
                        var cx = 0;
                        var cy = 0;
                        try
                        {
                            var unit = pBtn.UnitModel;
                            if (unit != null)
                            {
                                try { sinnerId = unit.GetCharacterID(); } catch { }
                            }

                            try { successRate = pBtn.SuccessRate; } catch { }
                            try { isSelected = pBtn.IsSelected(); } catch { }
                            try { cantSelect = pBtn.CantSelectButton(); } catch { }

                            var targetTransform = UnityLookup.IsUnityAlive(pBtn._trigger)
                                ? pBtn._trigger.transform
                                : pBtn.transform;
                            btnPath = UnityLookup.GetHierarchyPath(targetTransform);
                            (cx, cy, _, _) = UnityLookup.GetScreenBounds(targetTransform);
                        }
                        catch
                        {
                            continue;
                        }

                        activePersonalityEntries.Add((i, sinnerId, successRate, isSelected, cantSelect, btnPath, cx, cy));
                    }
                }
            }
            catch
            {
            }

            var isPersonalitySelectionActive = !isResultPhase &&
                                               pMgrOpenForSelection &&
                                               activePersonalityEntries.Count > 0;

            writer.WriteString("confirmButtonPath", confirmButtonPath);
            writer.WriteString("confirmButtonText", confirmButtonText);
            writer.WriteBoolean("confirmButtonInteractable", confirmButtonInteractable);
            writer.WriteString("confirmButtonKind", confirmButtonKind);
            writer.WriteBoolean("isResultPhase", isResultPhase);
            writer.WriteBoolean("isPersonalitySelectionActive", isPersonalitySelectionActive);
            writer.WriteBoolean("isWaitingMouseInput", ChoiceEventInputPatch.IsWaitingMouseInput);

            writer.WriteStartArray("options");
            try
            {
                var btnMgr = controller!._choiceSectionUI?._actionChoiceButtonManager;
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
                        var interactable = false;
                        var btnPath = string.Empty;
                        try
                        {
                            try { content = btn.GetButtonContent() ?? string.Empty; } catch { }
                            try { interactable = btn.IsAvailable(); } catch { }
                            btnPath = UnityLookup.GetHierarchyPath(btn.transform);
                        }
                        catch
                        {
                            continue;
                        }

                        writer.WriteStartObject();
                        writer.WriteNumber("index", i);
                        writer.WriteString("text", content);
                        writer.WriteBoolean("interactable", interactable);
                        writer.WriteString("buttonPath", btnPath);
                        writer.WriteEndObject();
                    }
                }
            }
            finally
            {
                writer.WriteEndArray();
            }

            writer.WriteStartArray("personalities");
            try
            {
                for (var i = 0; i < activePersonalityEntries.Count; i++)
                {
                    var p = activePersonalityEntries[i];
                    writer.WriteStartObject();
                    writer.WriteNumber("index", p.Index);
                    writer.WriteNumber("sinnerId", p.SinnerId);
                    JsonWriterHelpers.WriteFiniteNumber(writer, "successRate", p.SuccessRate);
                    writer.WriteBoolean("isSelected", p.IsSelected);
                    writer.WriteBoolean("cantSelect", p.CantSelect);
                    writer.WriteString("buttonPath", p.BtnPath);
                    writer.WriteNumber("centerX", p.Cx);
                    writer.WriteNumber("centerY", p.Cy);
                    writer.WriteEndObject();
                }
            }
            finally
            {
                writer.WriteEndArray();
            }
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }
        finally
        {
            writer.WriteEndObject();
        }
    }

    private static (bool IsOpen, bool IsInteractable) EvaluateConfirmButton(ChoiceConfirmButton? btn)
    {
        if (!UnityLookup.IsUnityAlive(btn) || !UnityLookup.IsUnityAlive(btn!.gameObject) || !btn.gameObject.activeInHierarchy)
        {
            return (false, false);
        }

        var isOpen = false;
        try { isOpen = btn.IsOpened(); } catch { }
        if (!isOpen)
        {
            return (false, false);
        }

        var cgOk = true;
        try
        {
            cgOk = !UnityLookup.IsUnityAlive(btn.cg_self) || btn.cg_self.alpha > 0.05f;
        }
        catch
        {
            cgOk = false;
        }

        var targetTransform = UnityLookup.IsUnityAlive(btn.btn_confirm) ? btn.btn_confirm.transform : btn.transform;
        var visOk = cgOk && UnityLookup.IsVisibleInCanvasGroups(targetTransform);
        var innerOk = true;
        try
        {
            if (UnityLookup.IsUnityAlive(btn.btn_confirm))
            {
                innerOk = btn.btn_confirm.gameObject.activeInHierarchy &&
                          btn.btn_confirm.interactable &&
                          btn.btn_confirm.IsAvailable();
            }
        }
        catch
        {
            innerOk = false;
        }

        return (true, visOk && innerOk);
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
            try
            {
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

                        if (models != null && (i >= models.Count || models[i] == null))
                        {
                            continue;
                        }

                        if (!UnityLookup.IsVisibleInCanvasGroups(card.transform))
                        {
                            continue;
                        }

                        if (UnityLookup.IsUnityAlive(card.btn_slot) &&
                            (!card.btn_slot.gameObject.activeInHierarchy || !card.btn_slot.IsAvailable()))
                        {
                            continue;
                        }

                        var rewardType = string.Empty;
                        var level = 0;
                        var desc = string.Empty;
                        var btnPath = string.Empty;
                        try
                        {
                            desc = UnityLookup.IsUnityAlive(card.tmp_rewardContent) ? (card.tmp_rewardContent.text ?? string.Empty) : string.Empty;
                            if (models != null && i < models.Count && models[i] != null)
                            {
                                var model = models[i]!;
                                try
                                {
                                    rewardType = model.GetRewardType().ToString();
                                }
                                catch
                                {
                                    rewardType = UnityLookup.TryInvoke(model, "GetRewardType")?.ToString()
                                                 ?? UnityLookup.TryGetMember(model, "rewardType")?.ToString()
                                                 ?? string.Empty;
                                }

                                try
                                {
                                    var staticData = model._rewardStaticData;
                                    if (staticData != null)
                                    {
                                        level = staticData.RewardLevel;
                                    }
                                }
                                catch
                                {
                                    var staticObj = UnityLookup.TryGetMember(model, "_rewardStaticData");
                                    var lvlObj = UnityLookup.TryGetMember(staticObj, "RewardLevel")
                                                 ?? UnityLookup.TryGetMember(staticObj, "rewardLV")
                                                 ?? UnityLookup.TryGetMember(model, "level");
                                    if (lvlObj is int l) level = l;
                                }
                            }

                            btnPath = UnityLookup.IsUnityAlive(card.btn_slot)
                                ? UnityLookup.GetHierarchyPath(card.btn_slot.transform)
                                : UnityLookup.GetHierarchyPath(card.transform);
                        }
                        catch
                        {
                            continue;
                        }

                        writer.WriteStartObject();
                        writer.WriteNumber("index", i);
                        writer.WriteString("rewardType", rewardType);
                        writer.WriteNumber("level", level);
                        writer.WriteString("desc", desc);
                        writer.WriteString("buttonPath", btnPath);
                        writer.WriteEndObject();
                    }
                }
            }
            finally
            {
                writer.WriteEndArray();
            }
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }
        finally
        {
            writer.WriteEndObject();
        }
    }

    private static void WriteRewardPopup(
        Utf8JsonWriter writer,
        global::UserMirrorDungeonSaveData? saveData,
        global::MainUI.MirrorDungeonRewardPopup_Season4? popup)
    {
        var active = false;
        var clearedFloor = 0;
        var moduleConsumption = 0;
        var battlePassExp = 0;
        var userExp = 0;
        var remainChanceCount = 0;
        var useChanceCount = 0;
        var totalChanceCount = 0;
        var isConfirmable = false;
        var errorMsg = string.Empty;

        try
        {
            active = UnityLookup.IsUnityAlive(popup) &&
                     UnityLookup.IsUnityAlive(popup!.gameObject) &&
                     popup.gameObject.activeInHierarchy &&
                     popup.IsOpened;
            try { clearedFloor = saveData?.currentInfo?.CurrentNode?.CurrentFloor ?? 0; } catch { }

            if (UnityLookup.IsUnityAlive(popup))
            {
                global::MainUI.MirrorDungeonRewardPopup_Season4_Model? model = null;
                try { model = popup!._data; } catch { }
                if (model != null)
                {
                    try { remainChanceCount = model.GetRemainChanceCount(); } catch { }
                    try { useChanceCount = model.GetUseChanceCount(); } catch { }
                    try { totalChanceCount = model.GetTotalChanceCount(); } catch { }

                    global::MirrorDungeonRewardData? rewardData = null;
                    try { rewardData = model.GetRewardData(); } catch { }
                    if (rewardData != null)
                    {
                        try { moduleConsumption = rewardData.ModuleConsumption; } catch { }
                        try { battlePassExp = rewardData.battlePassCount; } catch { }
                        try { userExp = rewardData.userExpCount; } catch { }
                        try { isConfirmable = rewardData.IsConfirmable(); } catch { }
                    }
                }
            }
        }
        catch (Exception ex)
        {
            active = false;
            errorMsg = ex.Message;
        }

        writer.WriteStartObject("rewardPopup");
        try
        {
            writer.WriteBoolean("active", active);
            writer.WriteNumber("clearedFloor", clearedFloor);
            writer.WriteNumber("moduleConsumption", moduleConsumption);
            writer.WriteNumber("battlePassExp", battlePassExp);
            writer.WriteNumber("userExp", userExp);
            writer.WriteNumber("remainChanceCount", remainChanceCount);
            writer.WriteNumber("useChanceCount", useChanceCount);
            writer.WriteNumber("totalChanceCount", totalChanceCount);
            writer.WriteBoolean("isConfirmable", isConfirmable);
            if (!string.IsNullOrEmpty(errorMsg))
            {
                writer.WriteString("error", errorMsg);
            }
        }
        finally
        {
            writer.WriteEndObject();
        }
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
            try
            {
                var itemsEmitted = 0;
                if (isMounting && mountingPanel!._itemList != null)
                {
                    var items = mountingPanel._itemList;
                    for (var i = 0; i < items.Count; i++)
                    {
                        var item = items[i];
                        if (!UnityLookup.IsUnityAlive(item) || !item!.gameObject.activeInHierarchy) continue;

                        int indexVal;
                        int egoGiftId;
                        int enemyBuffId;
                        int additionalLevel;
                        bool isOwned;
                        string buffName;
                        string buffDesc;
                        string btnPath;
                        try
                        {
                            var data = item._data;
                            indexVal = data != null ? data.Index : i;
                            egoGiftId = data != null ? data.EgoGiftId : item.EgoGiftId;
                            enemyBuffId = data != null ? data.EnemyBuffId : 0;
                            additionalLevel = data != null ? data.AdditionalLevel : 0;
                            isOwned = data != null && data._isOwned;
                            buffName = UnityLookup.IsUnityAlive(item.tmp_enemyBuffName) ? (item.tmp_enemyBuffName.text ?? string.Empty) : string.Empty;
                            buffDesc = UnityLookup.IsUnityAlive(item.tmp_enemyBuffDesc) ? (item.tmp_enemyBuffDesc.text ?? string.Empty) : string.Empty;
                            btnPath = UnityLookup.IsUnityAlive(item.btn_main)
                                ? UnityLookup.GetHierarchyPath(item.btn_main.transform)
                                : UnityLookup.GetHierarchyPath(item.transform);
                        }
                        catch
                        {
                            continue;
                        }

                        writer.WriteStartObject();
                        writer.WriteNumber("index", indexVal);
                        writer.WriteNumber("egoGiftId", egoGiftId);
                        writer.WriteNumber("enemyBuffId", enemyBuffId);
                        writer.WriteNumber("additionalLevel", additionalLevel);
                        writer.WriteBoolean("isOwned", isOwned);
                        writer.WriteString("enemyBuffName", buffName);
                        writer.WriteString("enemyBuffDesc", buffDesc);
                        writer.WriteString("buttonPath", btnPath);
                        writer.WriteEndObject();
                        itemsEmitted++;
                    }
                }

                if (isStandard && itemsEmitted == 0 && UnityLookup.IsUnityAlive(egoGiftPanel))
                {
                    global::MainUI.SelectEgoGiftScrollViewItem[]? scrollItems = null;
                    try
                    {
                        scrollItems = egoGiftPanel!.GetComponentsInChildren<global::MainUI.SelectEgoGiftScrollViewItem>(false);
                    }
                    catch
                    {
                    }

                    if (scrollItems != null)
                    {
                        for (var i = 0; i < scrollItems.Length; i++)
                        {
                            var item = scrollItems[i];
                            if (!UnityLookup.IsUnityAlive(item) || !item!.gameObject.activeInHierarchy) continue;

                            int egoGiftId;
                            string btnPath;
                            try
                            {
                                egoGiftId = item.EgoGiftId;
                                btnPath = UnityLookup.GetHierarchyPath(item.transform);
                            }
                            catch
                            {
                                continue;
                            }

                            writer.WriteStartObject();
                            writer.WriteNumber("index", itemsEmitted);
                            writer.WriteNumber("egoGiftId", egoGiftId);
                            writer.WriteString("buttonPath", btnPath);
                            writer.WriteEndObject();
                            itemsEmitted++;
                        }
                    }
                }
            }
            finally
            {
                writer.WriteEndArray();
            }
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("active", false);
            writer.WriteString("error", ex.Message);
        }
        finally
        {
            writer.WriteEndObject();
        }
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
