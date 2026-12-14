using System;
using System.Collections.Generic;
using System.Text.Json;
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

                var match = FindBestButton(targetPath, targetText);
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
        public string Path { get; init; } = string.Empty;
        public string Name { get; init; } = string.Empty;
        public string Text { get; init; } = string.Empty;
        public global::UIButton? UiButton { get; init; }
        public Button? UnityButton { get; init; }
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

    private static ButtonCandidate? FindBestButton(string targetPath, string targetText)
    {
        ButtonCandidate? best = null;

        var uiButtons = UnityLookup.FindActive<global::UIButton>();
        for (var i = 0; i < uiButtons.Count; i++)
        {
            var btn = uiButtons[i];
            if (!UnityLookup.IsUnityAlive(btn) || !btn.IsAvailable() || !UnityLookup.IsVisibleInCanvasGroups(btn.transform))
            {
                continue;
            }

            var path = UnityLookup.GetHierarchyPath(btn.transform);
            var name = btn.gameObject.name ?? string.Empty;
            var text = ExtractButtonText(btn.transform);
            var score = ScoreButtonMatch(path, name, text, targetPath, targetText);
            if (score > 0 && (best == null || score > best.Score))
            {
                best = new ButtonCandidate
                {
                    Kind = "UIButton",
                    Path = path,
                    Name = name,
                    Text = text,
                    UiButton = btn,
                    Score = score,
                };
            }
        }

        var unityButtons = UnityLookup.FindActive<Button>();
        for (var i = 0; i < unityButtons.Count; i++)
        {
            var btn = unityButtons[i];
            if (!UnityLookup.IsUnityAlive(btn) || !btn.interactable || !btn.isActiveAndEnabled || !UnityLookup.IsVisibleInCanvasGroups(btn.transform))
            {
                continue;
            }

            var path = UnityLookup.GetHierarchyPath(btn.transform);
            var name = btn.gameObject.name ?? string.Empty;
            var text = ExtractButtonText(btn.transform);
            var score = ScoreButtonMatch(path, name, text, targetPath, targetText);
            if (score > 0 && (best == null || score > best.Score))
            {
                best = new ButtonCandidate
                {
                    Kind = "Button",
                    Path = path,
                    Name = name,
                    Text = text,
                    UnityButton = btn,
                    Score = score,
                };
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
                score += 800;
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

    private static bool InvokeMatchedButton(ButtonCandidate match)
    {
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

        if (match.UnityButton != null && UnityLookup.IsUnityAlive(match.UnityButton))
        {
            var btn = match.UnityButton;
            if (btn.onClick != null)
            {
                btn.onClick.Invoke();
                return true;
            }

            var es = EventSystem.current;
            if (UnityLookup.IsUnityAlive(es))
            {
                var ped = new PointerEventData(es);
                ExecuteEvents.Execute(btn.gameObject, ped, ExecuteEvents.pointerClickHandler);
                return true;
            }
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
            if (IsBlockedTarget(path))
            {
                return (false, go, x, y);
            }

            pointer.pointerCurrentRaycast = res;
            pointer.pointerPressRaycast = res;

            var uiButton = go.GetComponentInParent<global::UIButton>();
            if (UnityLookup.IsUnityAlive(uiButton) && uiButton!.IsAvailable())
            {
                if (IsBlockedTarget(UnityLookup.GetHierarchyPath(uiButton.transform)))
                {
                    return (false, uiButton.gameObject, x, y);
                }

                uiButton.OnClickIfAvailable(false);
                return (true, uiButton.gameObject, x, y);
            }

            var unityButton = go.GetComponentInParent<Button>();
            if (UnityLookup.IsUnityAlive(unityButton) && unityButton!.interactable)
            {
                if (IsBlockedTarget(UnityLookup.GetHierarchyPath(unityButton.transform)))
                {
                    return (false, unityButton.gameObject, x, y);
                }

                unityButton.onClick?.Invoke();
                return (true, unityButton.gameObject, x, y);
            }

            ExecuteEvents.ExecuteHierarchy(go, pointer, ExecuteEvents.pointerEnterHandler);
            ExecuteEvents.ExecuteHierarchy(go, pointer, ExecuteEvents.pointerDownHandler);
            ExecuteEvents.ExecuteHierarchy(go, pointer, ExecuteEvents.pointerUpHandler);
            ExecuteEvents.ExecuteHierarchy(go, pointer, ExecuteEvents.pointerClickHandler);
            return (true, go, x, y);
        }

        return (false, null, x, y);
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
                writer.WriteStartObject();
                writer.WriteString("kind", "UIPanel");
                writer.WriteString("typeName", panel.GetIl2CppType().Name);
                writer.WriteString("panelType", panel.PanelType.ToString());
                writer.WriteBoolean("isOpened", panel.IsOpened);
                writer.WriteString("path", UnityLookup.GetHierarchyPath(panel.transform));
                writer.WriteEndObject();
            }

            var popups = UnityLookup.FindActive<UIPopup>();
            for (var i = 0; i < popups.Count; i++)
            {
                var popup = popups[i];
                if (!UnityLookup.IsUnityAlive(popup)) continue;
                writer.WriteStartObject();
                writer.WriteString("kind", "UIPopup");
                writer.WriteString("typeName", popup.GetIl2CppType().Name);
                writer.WriteString("popupType", popup.PopupType.ToString());
                writer.WriteBoolean("isOpened", popup.IsOpened);
                writer.WriteString("path", UnityLookup.GetHierarchyPath(popup.transform));
                writer.WriteEndObject();
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
    }

    private static void WriteButtons(Utf8JsonWriter writer)
    {
        writer.WriteStartArray("buttons");
        var written = 0;
        var seen = new HashSet<IntPtr>();

        try
        {
            var uiButtons = UnityLookup.FindActive<global::UIButton>();
            for (var i = 0; i < uiButtons.Count && written < MaxButtonsReturned; i++)
            {
                var btn = uiButtons[i];
                if (!UnityLookup.IsUnityAlive(btn) || !btn.IsAvailable() || !UnityLookup.IsVisibleInCanvasGroups(btn.transform))
                {
                    continue;
                }

                if (!seen.Add(btn.gameObject.Pointer))
                {
                    continue;
                }

                WriteButtonEntry(writer, "UIButton", btn.transform, true);
                written++;
            }

            var unityButtons = UnityLookup.FindActive<Button>();
            for (var i = 0; i < unityButtons.Count && written < MaxButtonsReturned; i++)
            {
                var btn = unityButtons[i];
                if (!UnityLookup.IsUnityAlive(btn) || !btn.interactable || !btn.isActiveAndEnabled || !UnityLookup.IsVisibleInCanvasGroups(btn.transform))
                {
                    continue;
                }

                if (!seen.Add(btn.gameObject.Pointer))
                {
                    continue;
                }

                WriteButtonEntry(writer, "Button", btn.transform, btn.interactable);
                written++;
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
    }

    private static void WriteButtonEntry(Utf8JsonWriter writer, string kind, Transform transform, bool interactable)
    {
        var path = UnityLookup.GetHierarchyPath(transform);
        var name = transform.gameObject.name ?? string.Empty;
        var text = ExtractButtonText(transform);
        var (cx, cy, width, height) = GetScreenBounds(transform);

        writer.WriteStartObject();
        writer.WriteString("kind", kind);
        writer.WriteString("path", path);
        writer.WriteString("name", name);
        writer.WriteString("text", text);
        writer.WriteBoolean("interactable", interactable);
        writer.WriteNumber("centerX", cx);
        writer.WriteNumber("centerY", cy);
        writer.WriteNumber("width", width);
        writer.WriteNumber("height", height);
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

    private static (int CenterX, int CenterY, int Width, int Height) GetScreenBounds(Transform transform)
    {
        try
        {
            var rect = transform.TryCast<RectTransform>();
            if (!UnityLookup.IsUnityAlive(rect))
            {
                return (0, 0, 0, 0);
            }

            var canvas = transform.GetComponentInParent<Canvas>();
            Camera? cam = null;
            if (UnityLookup.IsUnityAlive(canvas) && canvas!.renderMode != RenderMode.ScreenSpaceOverlay)
            {
                cam = canvas.worldCamera;
            }

            var corners = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<Vector3>(4);
            rect!.GetWorldCorners(corners);
            var minX = float.MaxValue;
            var minY = float.MaxValue;
            var maxX = float.MinValue;
            var maxY = float.MinValue;

            for (var i = 0; i < 4; i++)
            {
                var sp = RectTransformUtility.WorldToScreenPoint(cam, corners[i]);
                if (sp.x < minX) minX = sp.x;
                if (sp.y < minY) minY = sp.y;
                if (sp.x > maxX) maxX = sp.x;
                if (sp.y > maxY) maxY = sp.y;
            }

            var cx = (int)MathF.Round((minX + maxX) * 0.5f);
            var cy = (int)MathF.Round((minY + maxY) * 0.5f);
            var w = Math.Max(0, (int)MathF.Round(maxX - minX));
            var h = Math.Max(0, (int)MathF.Round(maxY - minY));
            return (cx, cy, w, h);
        }
        catch
        {
            return (0, 0, 0, 0);
        }
    }
}
