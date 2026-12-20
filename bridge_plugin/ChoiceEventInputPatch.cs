using System;
using System.Threading;
using BepInEx.Logging;
using HarmonyLib;
using LimbusCompany.ChoiceEventUILibs.InputLibs;
using UnityEngine;

namespace LimbudBridge;

/// <summary>
/// Isolated consume-once Harmony postfix on ChoiceEventDescriptionInput.IsProgressKeyDown()
/// so background-mode ChoiceEvent narration waits (WaitMouseInput) advance cleanly without
/// requiring window focus or OS mouse/keyboard input.
/// </summary>
internal static class ChoiceEventInputPatch
{
    private const string HarmonyId = "local.limbud.bridge.choiceeventinput";
    private const int DefaultTtlFrames = 30;

    private static Harmony? _harmony;
    private static int _pending;
    private static int _expiresAtFrame;
    private static int _consumedCount;

    public static bool IsPatchInstalled { get; private set; }
    public static int ConsumedCount => Volatile.Read(ref _consumedCount);

    public static void Install(ManualLogSource? log)
    {
        if (IsPatchInstalled)
        {
            return;
        }

        try
        {
            var target = AccessTools.Method(typeof(ChoiceEventDescriptionInput), "IsProgressKeyDown");
            if (target == null)
            {
                log?.LogWarning("ChoiceEventInputPatch: ChoiceEventDescriptionInput.IsProgressKeyDown not found; background advance patch disabled.");
                IsPatchInstalled = false;
                return;
            }

            var postfix = AccessTools.Method(typeof(ChoiceEventInputPatch), nameof(IsProgressKeyDownPostfix));
            if (postfix == null)
            {
                log?.LogWarning("ChoiceEventInputPatch: postfix method lookup failed.");
                IsPatchInstalled = false;
                return;
            }

            var harmony = new Harmony(HarmonyId);
            harmony.Patch(target, postfix: new HarmonyMethod(postfix));
            _harmony = harmony;
            IsPatchInstalled = true;
            log?.LogInfo("ChoiceEventInputPatch: installed postfix on ChoiceEventDescriptionInput.IsProgressKeyDown.");
        }
        catch (Exception ex)
        {
            IsPatchInstalled = false;
            log?.LogWarning($"ChoiceEventInputPatch: failed to install Harmony patch: {ex.Message}");
        }
    }

    public static void Uninstall(ManualLogSource? log)
    {
        Interlocked.Exchange(ref _pending, 0);

        if (_harmony == null && !IsPatchInstalled)
        {
            return;
        }

        try
        {
            _harmony?.UnpatchSelf();
            log?.LogInfo("ChoiceEventInputPatch: unpatched.");
        }
        catch (Exception ex)
        {
            log?.LogWarning($"ChoiceEventInputPatch: error while unpatching: {ex.Message}");
        }
        finally
        {
            _harmony = null;
            IsPatchInstalled = false;
        }
    }

    /// <summary>
    /// Arm a single consume-once progress-key pulse expiring after <paramref name="ttlFrames"/> frames.
    /// Must be called on the Unity main thread.
    /// </summary>
    public static void Pulse(int ttlFrames = DefaultTtlFrames)
    {
        var span = Math.Max(1, ttlFrames);
        Volatile.Write(ref _expiresAtFrame, Time.frameCount + span);
        Interlocked.Exchange(ref _pending, 1);
    }

    private static void IsProgressKeyDownPostfix(ref bool __result)
    {
        if (Interlocked.Exchange(ref _pending, 0) == 0)
        {
            return;
        }

        try
        {
            if (Time.frameCount <= Volatile.Read(ref _expiresAtFrame))
            {
                __result = true;
                Interlocked.Increment(ref _consumedCount);
            }
        }
        catch
        {
            // Never disrupt game coroutine on unexpected frameCount access.
        }
    }
}
