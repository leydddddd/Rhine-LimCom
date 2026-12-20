using System;
using System.Collections.Generic;
using System.Text.Json;
using ChoiceEvent;
using MainUI;
using TMPro;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.SceneManagement;
using UnityEngine.UI;

namespace LimbudBridge;

internal sealed class UiDispatchService
{
    private const int MaxButtonsReturned = 250;

    private static readonly string[] BlockedButtonPatterns =
    {
        "btn_purchaselevel",
        "[button]quit",
        "button_allcacheclear",
        "clear all caches",
        "paidgachabutton",
        "10gachabutton",
        "1gachabutton",
        "ticketimage_buynotyet",
        "[rect]package/[button]purchase",
    };

    private static readonly HashSet<string> ExcludedNavPanelTypes = new(StringComparer.OrdinalIgnoreCase)
    {
        "FadeEffect",
        "FadeEffectUIPanel",
        "UniTaskFadeEffectUIPanel",
    };

    private static readonly HashSet<string> ExcludedNavPopupTypes = new(StringComparer.OrdinalIgnoreCase)
    {
        "ELEMENTTOOLTIP",
        "SIDE_NOTICE",
    };

    public byte[] CaptureUiSnapshotJson()
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var scene = SceneManager.GetActiveScene();
                var eventSystem = EventSystem.current;

                writer.WriteBoolean("available", true);
                writer.WriteString("scene", scene.name ?? string.Empty);
                writer.WriteBoolean("hasEventSystem", UnityLookup.IsUnityAlive(eventSystem));
                writer.WriteNumber("screenWidth", Screen.width);
                writer.WriteNumber("screenHeight", Screen.height);

                WriteNavState(writer);
                WriteActivePanels(writer);
                WriteButtons(writer);
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("available", false);
                writer.WriteString("error", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 16384, indented: false);
    }

    public byte[] ClickAtJson(int x, int y)
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var eventSystem = EventSystem.current;
                if (!UnityLookup.IsUnityAlive(eventSystem))
                {
                    writer.WriteBoolean("ok", false);
                    writer.WriteString("reason", "EventSystem.current is null");
                    writer.WriteEndObject();
                    return;
                }

                var (hit, hitObj, usedX, usedY) = RaycastAndClick(eventSystem!, x, y);
                if (!hit && y >= 0 && y <= Screen.height)
                {
                    var flippedY = Screen.height - y;
                    if (flippedY != y)
                    {
                        (hit, hitObj, usedX, usedY) = RaycastAndClick(eventSystem!, x, flippedY);
                    }
                }

                writer.WriteBoolean("ok", hit);
                writer.WriteNumber("x", usedX);
                writer.WriteNumber("y", usedY);
                writer.WriteString("hitPath", UnityLookup.IsUnityAlive(hitObj) ? UnityLookup.GetHierarchyPath(hitObj!.transform) : string.Empty);
                if (!hit)
                {
                    writer.WriteString("reason", "No UI raycast hit at coordinates");
                }
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("ok", false);
                writer.WriteString("error", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 512, indented: false);
    }

    public byte[] ClickButtonJson(UiClickButtonRequest request)
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var targetPath = (request.Path ?? string.Empty).Trim();
                var targetText = (request.Text ?? string.Empty).Trim();

                if (IsBlockedTarget(targetPath) || IsBlockedTarget(targetText))
                {
                    writer.WriteBoolean("ok", false);
                    writer.WriteBoolean("blocked", true);
                    writer.WriteString("reason", "Refused paid/blocked button target");
                    writer.WriteEndObject();
                    return;
                }

                var match = FindBestButton(
                    targetPath,
                    targetText,
                    request.TargetX,
                    request.TargetY,
                    request.FallbackX,
                    request.FallbackY);
                if (match != null)
                {
                    if (IsBlockedTarget(match.Path) || IsBlockedTarget(match.Name))
                    {
                        writer.WriteBoolean("ok", false);
                        writer.WriteBoolean("blocked", true);
                        writer.WriteString("reason", $"Refused blocked button: {match.Path}");
                        writer.WriteEndObject();
                        return;
                    }

                    var invoked = InvokeMatchedButton(match);
                    writer.WriteBoolean("ok", invoked);
                    writer.WriteBoolean("usedFallback", false);
                    writer.WriteString("kind", match.Kind);
                    writer.WriteString("slotType", match.SlotType);
                    writer.WriteString("matchedPath", match.Path);
                    writer.WriteString("matchedText", match.Text);
                    writer.WriteEndObject();
                    return;
                }

                if (request.FallbackX > 0 || request.FallbackY > 0)
                {
                    var eventSystem = EventSystem.current;
                    if (UnityLookup.IsUnityAlive(eventSystem))
                    {
                        var (hit, hitObj, usedX, usedY) = RaycastAndClick(eventSystem!, request.FallbackX, request.FallbackY);
                        if (!hit && request.FallbackY >= 0 && request.FallbackY <= Screen.height)
                        {
                            var flippedY = Screen.height - request.FallbackY;
                            if (flippedY != request.FallbackY)
                            {
                                (hit, hitObj, usedX, usedY) = RaycastAndClick(eventSystem!, request.FallbackX, flippedY);
                            }
                        }

                        writer.WriteBoolean("ok", hit);
                        writer.WriteBoolean("usedFallback", true);
                        writer.WriteNumber("x", usedX);
                        writer.WriteNumber("y", usedY);
                        writer.WriteString("matchedPath", UnityLookup.IsUnityAlive(hitObj) ? UnityLookup.GetHierarchyPath(hitObj!.transform) : string.Empty);
                        writer.WriteEndObject();
                        return;
                    }
                }

                writer.WriteBoolean("ok", false);
                writer.WriteBoolean("usedFallback", false);
                writer.WriteString("reason", $"No matching interactable button found for path='{targetPath}', text='{targetText}'");
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("ok", false);
                writer.WriteString("error", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 512, indented: false);
    }

    private sealed class ButtonCandidate
    {
        public string Kind { get; init; } = string.Empty;
        public string SlotType { get; init; } = string.Empty;
        public string Path { get; init; } = string.Empty;
        public string Name { get; init; } = string.Empty;
        public string Text { get; init; } = string.Empty;
        public GameObject? GameObject { get; init; }
        public global::UISlot? UiSlot { get; init; }
        public global::UIButton? UiButton { get; init; }
        public Button? UnityButton { get; init; }
        public Toggle? UnityToggle { get; init; }
        public global::VirtualToggle? VirtualToggle { get; init; }
        public int CenterX { get; init; }
        public int CenterY { get; init; }
        public int Width { get; init; }
        public int Height { get; init; }
        public int CanvasOrder { get; init; }
        public bool OnScreen { get; init; }
        public bool IsToggle { get; init; }
        public bool IsOn { get; init; }
        public int Score { get; init; }
    }

    private static bool IsBlockedTarget(string value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return false;
        }

        for (var i = 0; i < BlockedButtonPatterns.Length; i++)
        {
            if (value.Contains(BlockedButtonPatterns[i], StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
        }

        return false;
    }

    private static List<ButtonCandidate> CollectButtons()
    {
        var results = new List<ButtonCandidate>();
        var seen = new HashSet<IntPtr>();

        void AddCandidate(
            string kind,
            Component component,
            global::UISlot? uiSlot = null,
            global::UIButton? uiButton = null,
            Button? unityButton = null,
            Toggle? unityToggle = null,
            global::VirtualToggle? virtualToggle = null,
            string? slotTypeOverride = null,
            string? textOverride = null,
            Transform? boundsTransformOverride = null)
        {
            if (!UnityLookup.IsUnityAlive(component) || !UnityLookup.IsUnityAlive(component.gameObject))
            {
                return;
            }

            var go = component.gameObject;
            if (!seen.Add(go.Pointer))
            {
                return;
            }

            var transform = component.transform;
            if (!UnityLookup.IsVisibleInCanvasGroups(transform))
            {
                return;
            }

            var slotType = slotTypeOverride ?? string.Empty;
            if (string.IsNullOrEmpty(slotType))
            {
                try
                {
                    slotType = component.GetIl2CppType().Name ?? kind;
                }
                catch
                {
                    slotType = kind;
                }
            }

            var path = UnityLookup.GetHierarchyPath(transform);
            var name = go.name ?? string.Empty;
            var text = !string.IsNullOrWhiteSpace(textOverride)
                ? textOverride!.Trim()
                : ExtractButtonText(transform);
            var boundsTransform = UnityLookup.IsUnityAlive(boundsTransformOverride)
                ? boundsTransformOverride!
                : transform;
            var (cx, cy, width, height) = UnityLookup.GetScreenBounds(boundsTransform);
            var canvasOrder = UnityLookup.GetCanvasSortingOrder(transform);
            var onScreen = width > 0 && height > 0 && cx >= 0 && cx <= Screen.width && cy >= 0 && cy <= Screen.height;

            var tglComp = unityToggle ?? go.GetComponent<Toggle>();
            var vtComp = virtualToggle ?? (UnityLookup.IsUnityAlive(tglComp) ? null : go.GetComponent<global::VirtualToggle>());
            var obsToggle = go.GetComponent<global::ObservationEgoGiftEnableToggle>()
                ?? go.GetComponentInParent<global::ObservationEgoGiftEnableToggle>();
            var isObsToggle = UnityLookup.IsUnityAlive(obsToggle) &&
                (obsToggle!.gameObject == go ||
                 (UnityLookup.IsUnityAlive(uiButton) &&
                  UnityLookup.IsUnityAlive(obsToggle._mainButton) &&
                  obsToggle._mainButton == uiButton));

            var isToggle = UnityLookup.IsUnityAlive(tglComp) || UnityLookup.IsUnityAlive(vtComp) || isObsToggle;
            var isOn = isObsToggle
                ? obsToggle!._isEnableEgoGiftDetectToggle
                : (UnityLookup.IsUnityAlive(tglComp)
                    ? tglComp!.isOn
                    : (UnityLookup.IsUnityAlive(vtComp) && vtComp!.isOn));

            results.Add(new ButtonCandidate
            {
                Kind = kind,
                SlotType = slotType,
                Path = path,
                Name = name,
                Text = text,
                GameObject = go,
                UiSlot = uiSlot,
                UiButton = uiButton,
                UnityButton = unityButton,
                UnityToggle = unityToggle,
                VirtualToggle = virtualToggle,
                CenterX = cx,
                CenterY = cy,
                Width = width,
                Height = height,
                CanvasOrder = canvasOrder,
                OnScreen = onScreen,
                IsToggle = isToggle,
                IsOn = isOn,
            });
        }

        // 1. UISlot (covers UIButton, LowerMenuButtonSlot, MainLobbyBannerSlot, EgoGift*Slot, StageIconUISlot, etc.)
        var uiSlots = UnityLookup.FindActive<global::UISlot>();
        for (var i = 0; i < uiSlots.Count; i++)
        {
            var slot = uiSlots[i];
            if (!UnityLookup.IsUnityAlive(slot) || !slot.interactable || !slot.isActiveAndEnabled)
            {
                continue;
            }

            var ub = slot.TryCast<global::UIButton>();
            if (UnityLookup.IsUnityAlive(ub))
            {
                if (!ub!.IsAvailable())
                {
                    continue;
                }

                AddCandidate("UIButton", ub, uiSlot: slot, uiButton: ub);
            }
            else
            {
                AddCandidate("UISlot", slot, uiSlot: slot);
            }
        }

        // 2. UnityEngine.UI.Button
        var unityButtons = UnityLookup.FindActive<Button>();
        for (var i = 0; i < unityButtons.Count; i++)
        {
            var btn = unityButtons[i];
            if (!UnityLookup.IsUnityAlive(btn) || !btn.interactable || !btn.isActiveAndEnabled)
            {
                continue;
            }

            AddCandidate("Button", btn, unityButton: btn);
        }

        // 3. UnityEngine.UI.Toggle
        var toggles = UnityLookup.FindActive<Toggle>();
        for (var i = 0; i < toggles.Count; i++)
        {
            var tgl = toggles[i];
            if (!UnityLookup.IsUnityAlive(tgl) || !tgl.interactable || !tgl.isActiveAndEnabled)
            {
                continue;
            }

            AddCandidate("Toggle", tgl, unityToggle: tgl);
        }

        // 4. VirtualToggle
        var virtualToggles = UnityLookup.FindActive<global::VirtualToggle>();
        for (var i = 0; i < virtualToggles.Count; i++)
        {
            var vt = virtualToggles[i];
            if (!UnityLookup.IsUnityAlive(vt) || !vt.interactable || !vt.isActiveAndEnabled)
            {
                continue;
            }

            AddCandidate("VirtualToggle", vt, virtualToggle: vt);
        }

        // 5. ChoiceEvent.PersonalityChoiceButton (COIN_EVENT sinner portraits)
        var personalityButtons = UnityLookup.FindActive<PersonalityChoiceButton>();
        for (var i = 0; i < personalityButtons.Count; i++)
        {
            var pBtn = personalityButtons[i];
            if (!UnityLookup.IsUnityAlive(pBtn) || !pBtn!.isActiveAndEnabled)
            {
                continue;
            }

            var cantSelect = false;
            try { cantSelect = pBtn.CantSelectButton(); } catch { }
            if (cantSelect)
            {
                continue;
            }

            var targetComp = UnityLookup.IsUnityAlive(pBtn._trigger) ? (Component)pBtn._trigger : pBtn;
            Transform? boundsOverride = null;
            if (UnityLookup.IsUnityAlive(pBtn._trigger))
            {
                var (_, _, tw, th) = UnityLookup.GetScreenBounds(pBtn._trigger.transform);
                if (tw <= 0 || th <= 0)
                {
                    if (UnityLookup.IsUnityAlive(pBtn.rect_actionObject))
                    {
                        var (_, _, rw, rh) = UnityLookup.GetScreenBounds(pBtn.rect_actionObject.transform);
                        if (rw > 0 && rh > 0)
                        {
                            boundsOverride = pBtn.rect_actionObject.transform;
                        }
                    }

                    if (boundsOverride == null)
                    {
                        boundsOverride = pBtn.transform;
                    }
                }
            }
            var sinnerName = string.Empty;
            var sinnerId = 0;
            var rate = 0f;
            try
            {
                var unit = pBtn.UnitModel;
                if (unit != null)
                {
                    sinnerId = unit.GetCharacterID();
                    sinnerName = unit.GetName() ?? string.Empty;
                }
            }
            catch
            {
            }

            try { rate = pBtn.SuccessRate; } catch { }
            var rateText = UnityLookup.IsUnityAlive(pBtn.tmp_successRate)
                ? (pBtn.tmp_successRate.text ?? string.Empty).Trim()
                : string.Empty;
            var labelParts = new List<string>(2);
            if (!string.IsNullOrEmpty(sinnerName))
            {
                labelParts.Add(sinnerName);
            }
            else if (sinnerId > 0)
            {
                labelParts.Add($"Sinner_{sinnerId}");
            }

            if (!string.IsNullOrEmpty(rateText))
            {
                labelParts.Add(rateText);
            }
            else if (rate > 0f)
            {
                var pct = rate <= 1.0f ? MathF.Round(rate * 100f) : MathF.Round(rate);
                labelParts.Add($"{pct}%");
            }

            AddCandidate(
                "EventTrigger",
                targetComp,
                slotTypeOverride: "PersonalityChoiceButton",
                textOverride: labelParts.Count > 0 ? string.Join(" ", labelParts) : null,
                boundsTransformOverride: boundsOverride);
        }

        // 6. LoginSceneManager trigger_gameStart ([Trigger]TouchArea)
        var loginAdded = false;
        var loginMgr = UnityLookup.FindAny<global::LoginSceneManager>();
        var loginInputBlocked = false;
        if (UnityLookup.IsUnityAlive(loginMgr))
        {
            try
            {
                loginInputBlocked = UnityLookup.IsUnityAlive(loginMgr!.img_blockInput) &&
                                    loginMgr.img_blockInput.gameObject.activeInHierarchy &&
                                    loginMgr.img_blockInput.enabled &&
                                    loginMgr.img_blockInput.raycastTarget;
            }
            catch
            {
                loginInputBlocked = false;
            }

            if (!loginInputBlocked)
            {
                try
                {
                    var startTrigger = loginMgr!.trigger_gameStart;
                    if (UnityLookup.IsUnityAlive(startTrigger) &&
                        UnityLookup.IsUnityAlive(startTrigger!.gameObject) &&
                        startTrigger.gameObject.activeInHierarchy)
                    {
                        AddCandidate(
                            "EventTrigger",
                            startTrigger,
                            slotTypeOverride: "LoginTouchArea",
                            textOverride: "Touch to Start");
                        loginAdded = true;
                    }
                }
                catch
                {
                }
            }
        }

        if (!loginAdded &&
            !loginInputBlocked &&
            string.Equals(SceneManager.GetActiveScene().name, "LoginScene", StringComparison.OrdinalIgnoreCase))
        {
            var triggers = UnityLookup.FindActive<EventTrigger>();
            for (var i = 0; i < triggers.Count; i++)
            {
                var trigger = triggers[i];
                if (!UnityLookup.IsUnityAlive(trigger) || !UnityLookup.IsUnityAlive(trigger!.gameObject))
                {
                    continue;
                }

                var triggerPath = UnityLookup.GetHierarchyPath(trigger.transform);
                if (triggerPath.Contains("[Trigger]TouchArea", StringComparison.OrdinalIgnoreCase))
                {
                    AddCandidate(
                        "EventTrigger",
                        trigger,
                        slotTypeOverride: "LoginTouchArea",
                        textOverride: "Touch to Start");
                    break;
                }
            }
        }

        return results;
    }

    private static ButtonCandidate? FindBestButton(
        string targetPath,
        string targetText,
        int? targetX,
        int? targetY,
        int fallbackX,
        int fallbackY)
    {
        var candidates = CollectButtons();
        var hasTieCoords = (targetX.HasValue && targetY.HasValue) || fallbackX > 0 || fallbackY > 0;
        var tieX = targetX ?? fallbackX;
        var tieY = targetY ?? fallbackY;

        ButtonCandidate? best = null;
        long bestDistSq = long.MaxValue;

        for (var i = 0; i < candidates.Count; i++)
        {
            var cand = candidates[i];
            var score = ScoreButtonMatch(cand.Path, cand.Name, cand.Text, targetPath, targetText);
            if (score <= 0)
            {
                continue;
            }

            long distSq = 0;
            if (hasTieCoords)
            {
                long dx = cand.CenterX - tieX;
                long dy = cand.CenterY - tieY;
                distSq = (dx * dx) + (dy * dy);
            }

            var isBetter = false;
            if (best == null)
            {
                isBetter = true;
            }
            else if (score != best.Score)
            {
                isBetter = score > best.Score;
            }
            else if (cand.OnScreen != best.OnScreen)
            {
                isBetter = cand.OnScreen;
            }
            else if (cand.CanvasOrder != best.CanvasOrder)
            {
                isBetter = cand.CanvasOrder > best.CanvasOrder;
            }
            else if (hasTieCoords && distSq != bestDistSq)
            {
                isBetter = distSq < bestDistSq;
            }

            if (isBetter)
            {
                best = new ButtonCandidate
                {
                    Kind = cand.Kind,
                    SlotType = cand.SlotType,
                    Path = cand.Path,
                    Name = cand.Name,
                    Text = cand.Text,
                    GameObject = cand.GameObject,
                    UiSlot = cand.UiSlot,
                    UiButton = cand.UiButton,
                    UnityButton = cand.UnityButton,
                    UnityToggle = cand.UnityToggle,
                    VirtualToggle = cand.VirtualToggle,
                    CenterX = cand.CenterX,
                    CenterY = cand.CenterY,
                    Width = cand.Width,
                    Height = cand.Height,
                    CanvasOrder = cand.CanvasOrder,
                    OnScreen = cand.OnScreen,
                    IsToggle = cand.IsToggle,
                    IsOn = cand.IsOn,
                    Score = score,
                };
                bestDistSq = distSq;
            }
        }

        return best;
    }

    private static int ScoreButtonMatch(string path, string name, string text, string targetPath, string targetText)
    {
        var score = 0;

        if (!string.IsNullOrEmpty(targetPath))
        {
            if (string.Equals(path, targetPath, StringComparison.OrdinalIgnoreCase))
            {
                score += 1000;
            }
            else if (path.EndsWith("/" + targetPath, StringComparison.OrdinalIgnoreCase) ||
                     string.Equals(name, targetPath, StringComparison.OrdinalIgnoreCase))
            {
                score += 900;
            }
            else if (path.Contains("/" + targetPath + "/", StringComparison.OrdinalIgnoreCase))
            {
                score += 850;
            }
            else if (path.Contains(targetPath, StringComparison.OrdinalIgnoreCase))
            {
                score += 500;
            }
        }

        if (!string.IsNullOrEmpty(targetText) && !string.IsNullOrEmpty(text))
        {
            if (string.Equals(text, targetText, StringComparison.OrdinalIgnoreCase))
            {
                score += 600;
            }
            else if (text.Contains(targetText, StringComparison.OrdinalIgnoreCase))
            {
                score += 300;
            }
        }

        return score;
    }

    private static (bool Blocked, bool Handled) DispatchPointerClickSequence(
        EventSystem eventSystem,
        GameObject target,
        PointerEventData pointer)
    {
        var path = UnityLookup.GetHierarchyPath(target.transform);
        if (IsBlockedTarget(path) || IsAnyClickableAncestorBlocked(target))
        {
            return (true, false);
        }

        var eventHandler = ExecuteEvents.GetEventHandler<IPointerClickHandler>(target);
        if (UnityLookup.IsUnityAlive(eventHandler) && IsBlockedTarget(UnityLookup.GetHierarchyPath(eventHandler!.transform)))
        {
            return (true, false);
        }

        ExecuteEvents.ExecuteHierarchy(target, pointer, ExecuteEvents.pointerEnterHandler);
        ExecuteEvents.ExecuteHierarchy(target, pointer, ExecuteEvents.pointerDownHandler);
        ExecuteEvents.ExecuteHierarchy(target, pointer, ExecuteEvents.pointerUpHandler);
        var clickedGo = ExecuteEvents.ExecuteHierarchy(target, pointer, ExecuteEvents.pointerClickHandler);
        ExecuteEvents.ExecuteHierarchy(target, pointer, ExecuteEvents.pointerExitHandler);

        return (false, UnityLookup.IsUnityAlive(clickedGo));
    }

    private static bool InvokeMatchedButton(ButtonCandidate match)
    {
        var go = match.GameObject;
        if (!UnityLookup.IsUnityAlive(go))
        {
            return false;
        }

        if (IsBlockedTarget(UnityLookup.GetHierarchyPath(go!.transform)))
        {
            return false;
        }

        var es = EventSystem.current;
        if (match.Kind == "EventTrigger")
        {
            if (UnityLookup.IsUnityAlive(es))
            {
                var ped = new PointerEventData(es!)
                {
                    position = new Vector2(match.CenterX, match.CenterY),
                    button = PointerEventData.InputButton.Left,
                    clickCount = 1,
                };

                var (blocked, handled) = DispatchPointerClickSequence(es!, go, ped);
                if (blocked)
                {
                    return false;
                }

                if (handled)
                {
                    return true;
                }

                var trigger = go.GetComponent<EventTrigger>();
                if (UnityLookup.IsUnityAlive(trigger) && trigger!.triggers != null)
                {
                    for (var i = 0; i < trigger.triggers.Count; i++)
                    {
                        var entry = trigger.triggers[i];
                        if (entry != null &&
                            (entry.eventID == EventTriggerType.PointerClick ||
                             entry.eventID == EventTriggerType.PointerDown ||
                             entry.eventID == EventTriggerType.PointerUp))
                        {
                            return true;
                        }
                    }
                }
            }

            return false;
        }

        if (UnityLookup.IsUnityAlive(es))
        {
            var ped = new PointerEventData(es!)
            {
                position = new Vector2(match.CenterX, match.CenterY),
                button = PointerEventData.InputButton.Left,
                clickCount = 1,
            };

            var (blocked, handled) = DispatchPointerClickSequence(es!, go, ped);
            if (blocked)
            {
                return false;
            }

            if (handled)
            {
                return true;
            }
        }

        if (match.UiButton != null && UnityLookup.IsUnityAlive(match.UiButton))
        {
            var btn = match.UiButton;
            if (btn.IsAvailable())
            {
                btn.OnClickIfAvailable(false);
                return true;
            }

            if (btn._onClick != null)
            {
                btn._onClick.Invoke();
                return true;
            }
        }

        if (match.UiSlot != null && UnityLookup.IsUnityAlive(match.UiSlot) && match.UiSlot.interactable)
        {
            match.UiSlot.OnClick(false);
            return true;
        }

        if (match.UnityButton != null && UnityLookup.IsUnityAlive(match.UnityButton) && match.UnityButton.onClick != null)
        {
            match.UnityButton.onClick.Invoke();
            return true;
        }

        if (match.UnityToggle != null && UnityLookup.IsUnityAlive(match.UnityToggle) && match.UnityToggle.interactable)
        {
            match.UnityToggle.isOn = !match.UnityToggle.isOn;
            return true;
        }

        if (match.VirtualToggle != null && UnityLookup.IsUnityAlive(match.VirtualToggle) && match.VirtualToggle.interactable)
        {
            match.VirtualToggle.isOn = !match.VirtualToggle.isOn;
            return true;
        }

        return false;
    }

    private static bool IsAnyClickableAncestorBlocked(GameObject go)
    {
        var uiButton = go.GetComponentInParent<global::UIButton>();
        if (UnityLookup.IsUnityAlive(uiButton) && IsBlockedTarget(UnityLookup.GetHierarchyPath(uiButton!.transform)))
        {
            return true;
        }

        var uiSlot = go.GetComponentInParent<global::UISlot>();
        if (UnityLookup.IsUnityAlive(uiSlot) && IsBlockedTarget(UnityLookup.GetHierarchyPath(uiSlot!.transform)))
        {
            return true;
        }

        var unityButton = go.GetComponentInParent<Button>();
        if (UnityLookup.IsUnityAlive(unityButton) && IsBlockedTarget(UnityLookup.GetHierarchyPath(unityButton!.transform)))
        {
            return true;
        }

        var unityToggle = go.GetComponentInParent<Toggle>();
        if (UnityLookup.IsUnityAlive(unityToggle) && IsBlockedTarget(UnityLookup.GetHierarchyPath(unityToggle!.transform)))
        {
            return true;
        }

        var virtualToggle = go.GetComponentInParent<global::VirtualToggle>();
        if (UnityLookup.IsUnityAlive(virtualToggle) && IsBlockedTarget(UnityLookup.GetHierarchyPath(virtualToggle!.transform)))
        {
            return true;
        }

        return false;
    }

    private static (bool Hit, GameObject? HitObj, int UsedX, int UsedY) RaycastAndClick(EventSystem eventSystem, int x, int y)
    {
        var pointer = new PointerEventData(eventSystem)
        {
            position = new Vector2(x, y),
            button = PointerEventData.InputButton.Left,
            clickCount = 1,
        };

        var results = new Il2CppSystem.Collections.Generic.List<RaycastResult>();
        eventSystem.RaycastAll(pointer, results);
        if (results.Count == 0)
        {
            return (false, null, x, y);
        }

        for (var i = 0; i < results.Count; i++)
        {
            var res = results[i];
            var go = res.gameObject;
            if (!UnityLookup.IsUnityAlive(go))
            {
                continue;
            }

            var path = UnityLookup.GetHierarchyPath(go.transform);
            if (IsBlockedTarget(path) || IsAnyClickableAncestorBlocked(go))
            {
                return (false, go, x, y);
            }

            pointer.pointerCurrentRaycast = res;
            pointer.pointerPressRaycast = res;

            var (blocked, handled) = DispatchPointerClickSequence(eventSystem, go, pointer);
            if (blocked)
            {
                return (false, go, x, y);
            }

            if (handled)
            {
                return (true, go, x, y);
            }

            var uiButton = go.GetComponentInParent<global::UIButton>();
            if (UnityLookup.IsUnityAlive(uiButton) && uiButton!.IsAvailable())
            {
                uiButton.OnClickIfAvailable(false);
                return (true, uiButton.gameObject, x, y);
            }

            var uiSlot = go.GetComponentInParent<global::UISlot>();
            if (UnityLookup.IsUnityAlive(uiSlot) && uiSlot!.interactable)
            {
                uiSlot.OnClick(false);
                return (true, uiSlot.gameObject, x, y);
            }

            var unityButton = go.GetComponentInParent<Button>();
            if (UnityLookup.IsUnityAlive(unityButton) && unityButton!.interactable)
            {
                unityButton.onClick?.Invoke();
                return (true, unityButton.gameObject, x, y);
            }

            return (true, go, x, y);
        }

        return (false, null, x, y);
    }

    private static void WriteNavState(Utf8JsonWriter writer)
    {
        writer.WriteStartObject("nav");
        try
        {
            MainUI.UIController? ctrl = null;
            try { ctrl = MainUI.UIController.Instance; } catch { }
            if (!UnityLookup.IsUnityAlive(ctrl))
            {
                ctrl = UnityLookup.FindAny<MainUI.UIController>();
            }

            var available = UnityLookup.IsUnityAlive(ctrl);
            writer.WriteBoolean("available", available);
            writer.WriteString("currentPhase", available ? ctrl!.CurrentPhase.ToString() : string.Empty);
            writer.WriteString("currentOpenPhase", available ? ctrl!.CurrentOpenPhase.ToString() : string.Empty);
            writer.WriteString("prevPhase", available ? ctrl!.PrevPhase.ToString() : string.Empty);

            var inTransition = false;
            try
            {
                var fades = UnityLookup.FindActive<global::FadeEffectUI>();
                for (var i = 0; i < fades.Count; i++)
                {
                    var fade = fades[i];
                    if (UnityLookup.IsUnityAlive(fade) && fade.IsRunningFade)
                    {
                        inTransition = true;
                        break;
                    }
                }
            }
            catch
            {
            }

            var hasErrorUi = false;
            var isConnecting = false;
            try
            {
                Server.HttpApiRequester? api = null;
                try { api = Server.HttpApiRequester.Instance; } catch { }
                if (!UnityLookup.IsUnityAlive(api))
                {
                    api = UnityLookup.FindAny<Server.HttpApiRequester>();
                }

                var seenNui = new HashSet<IntPtr>();
                void InspectNetworkingUi(global::NetworkingUI? nui)
                {
                    if (!UnityLookup.IsUnityAlive(nui) || !seenNui.Add(nui!.Pointer))
                    {
                        return;
                    }

                    try
                    {
                        var errObj = nui.errorUI;
                        if (UnityLookup.IsUnityAlive(errObj) && errObj!.activeInHierarchy)
                        {
                            hasErrorUi = true;
                        }
                    }
                    catch
                    {
                    }

                    try
                    {
                        var connObj = nui._connectingRoot;
                        if (UnityLookup.IsUnityAlive(connObj) && connObj!.activeInHierarchy)
                        {
                            isConnecting = true;
                        }
                    }
                    catch
                    {
                    }
                }

                if (UnityLookup.IsUnityAlive(api))
                {
                    try { InspectNetworkingUi(api!.NetworkingUI); } catch { }
                    try { InspectNetworkingUi(api!.AddressableNetworkingUI); } catch { }
                }

                var activeNuis = UnityLookup.FindActive<global::NetworkingUI>();
                for (var i = 0; i < activeNuis.Count; i++)
                {
                    InspectNetworkingUi(activeNuis[i]);
                }

                if (hasErrorUi)
                {
                    isConnecting = false;
                }
                else if (!isConnecting && UnityLookup.IsUnityAlive(api))
                {
                    try
                    {
                        if (api!._isProcessing)
                        {
                            isConnecting = true;
                        }
                    }
                    catch
                    {
                    }

                    if (!isConnecting)
                    {
                        try
                        {
                            var queue = api!._requestQueue;
                            if (queue != null && queue.Count > 0)
                            {
                                isConnecting = true;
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

            writer.WriteBoolean("isNetworking", isConnecting);
            writer.WriteBoolean("inTransition", !hasErrorUi && (inTransition || isConnecting));

            writer.WriteStartArray("openPanels");
            try
            {
                var panels = UnityLookup.FindActive<UIPanel>();
                for (var i = 0; i < panels.Count; i++)
                {
                    var panel = panels[i];
                    if (!UnityLookup.IsUnityAlive(panel) || !panel.IsOpened)
                    {
                        continue;
                    }

                    var typeName = panel.GetIl2CppType().Name ?? string.Empty;
                    if (ExcludedNavPanelTypes.Contains(typeName))
                    {
                        continue;
                    }

                    var panelType = panel.PanelType.ToString();
                    var label = !string.IsNullOrWhiteSpace(panelType) &&
                                !string.Equals(panelType, "NONE", StringComparison.OrdinalIgnoreCase)
                        ? panelType
                        : typeName;
                    if (!string.IsNullOrWhiteSpace(label))
                    {
                        writer.WriteStringValue(label);
                    }
                }
            }
            catch
            {
            }

            writer.WriteEndArray();

            writer.WriteStartArray("openPopups");
            try
            {
                var popups = UnityLookup.FindActive<UIPopup>();
                for (var i = 0; i < popups.Count; i++)
                {
                    var popup = popups[i];
                    if (!UnityLookup.IsUnityAlive(popup) || !popup.IsOpened)
                    {
                        continue;
                    }

                    var popupType = popup.PopupType.ToString();
                    var typeName = popup.GetIl2CppType().Name ?? string.Empty;
                    if (ExcludedNavPopupTypes.Contains(popupType) || ExcludedNavPopupTypes.Contains(typeName))
                    {
                        continue;
                    }

                    var label = !string.IsNullOrWhiteSpace(popupType) &&
                                !string.Equals(popupType, "NONE", StringComparison.OrdinalIgnoreCase)
                        ? popupType
                        : typeName;
                    if (!string.IsNullOrWhiteSpace(label))
                    {
                        writer.WriteStringValue(label);
                    }
                }
            }
            catch
            {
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

    private static void WriteActivePanels(Utf8JsonWriter writer)
    {
        writer.WriteStartArray("activePanels");
        try
        {
            var panels = UnityLookup.FindActive<UIPanel>();
            for (var i = 0; i < panels.Count; i++)
            {
                var panel = panels[i];
                if (!UnityLookup.IsUnityAlive(panel)) continue;

                string typeName;
                string panelType;
                bool isOpened;
                string path;
                try
                {
                    typeName = panel.GetIl2CppType().Name ?? string.Empty;
                    panelType = panel.PanelType.ToString();
                    isOpened = panel.IsOpened;
                    path = UnityLookup.GetHierarchyPath(panel.transform);
                }
                catch
                {
                    continue;
                }

                writer.WriteStartObject();
                writer.WriteString("kind", "UIPanel");
                writer.WriteString("typeName", typeName);
                writer.WriteString("panelType", panelType);
                writer.WriteBoolean("isOpened", isOpened);
                writer.WriteString("path", path);
                writer.WriteEndObject();
            }

            var popups = UnityLookup.FindActive<UIPopup>();
            for (var i = 0; i < popups.Count; i++)
            {
                var popup = popups[i];
                if (!UnityLookup.IsUnityAlive(popup)) continue;

                string typeName;
                string popupType;
                bool isOpened;
                string path;
                try
                {
                    typeName = popup.GetIl2CppType().Name ?? string.Empty;
                    popupType = popup.PopupType.ToString();
                    isOpened = popup.IsOpened;
                    path = UnityLookup.GetHierarchyPath(popup.transform);
                }
                catch
                {
                    continue;
                }

                writer.WriteStartObject();
                writer.WriteString("kind", "UIPopup");
                writer.WriteString("typeName", typeName);
                writer.WriteString("popupType", popupType);
                writer.WriteBoolean("isOpened", isOpened);
                writer.WriteString("path", path);
                writer.WriteEndObject();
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

    private static void WriteButtons(Utf8JsonWriter writer)
    {
        writer.WriteStartArray("buttons");
        try
        {
            var candidates = CollectButtons();
            candidates.Sort((a, b) =>
            {
                var screenCmp = b.OnScreen.CompareTo(a.OnScreen);
                if (screenCmp != 0)
                {
                    return screenCmp;
                }

                return b.CanvasOrder.CompareTo(a.CanvasOrder);
            });

            var limit = Math.Min(candidates.Count, MaxButtonsReturned);
            for (var i = 0; i < limit; i++)
            {
                WriteButtonEntry(writer, candidates[i]);
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
    }

    private static void WriteButtonEntry(Utf8JsonWriter writer, ButtonCandidate cand)
    {
        writer.WriteStartObject();
        writer.WriteString("kind", cand.Kind);
        writer.WriteString("slotType", cand.SlotType);
        writer.WriteString("path", cand.Path);
        writer.WriteString("name", cand.Name);
        writer.WriteString("text", cand.Text);
        writer.WriteBoolean("interactable", true);
        writer.WriteNumber("centerX", cand.CenterX);
        writer.WriteNumber("centerY", cand.CenterY);
        writer.WriteNumber("width", cand.Width);
        writer.WriteNumber("height", cand.Height);
        writer.WriteNumber("canvasOrder", cand.CanvasOrder);
        writer.WriteBoolean("onScreen", cand.OnScreen);
        writer.WriteBoolean("isToggle", cand.IsToggle);
        writer.WriteBoolean("isOn", cand.IsOn);
        writer.WriteEndObject();
    }

    private static string ExtractButtonText(Transform transform)
    {
        try
        {
            var tmp = transform.GetComponentInChildren<TMP_Text>(false);
            if (UnityLookup.IsUnityAlive(tmp) && !string.IsNullOrWhiteSpace(tmp!.text))
            {
                return tmp.text.Trim();
            }

            var legacy = transform.GetComponentInChildren<Text>(false);
            if (UnityLookup.IsUnityAlive(legacy) && !string.IsNullOrWhiteSpace(legacy!.text))
            {
                return legacy.text.Trim();
            }
        }
        catch
        {
        }

        return string.Empty;
    }
}
