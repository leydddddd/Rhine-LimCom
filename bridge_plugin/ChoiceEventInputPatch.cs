using System;
using System.Threading;
using BepInEx.Logging;
using HarmonyLib;
using LimbusCompany.ChoiceEventUILibs.InputLibs;
using UnityEngine;

namespace LimbudBridge;

/// <summary>
/// Isolated consume-once Harmony prefix on ChoiceEventDescriptionInput._WaitMouseInput_d__0.MoveNext()
/// so background-mode ChoiceEvent narration waits advance cleanly without requiring window focus
/// or OS mouse/keyboard input. Patches the iterator's virtual MoveNext() rather than the private
/// static IsProgressKeyDown() helper, which IL2CPP/MSVC inlines into MoveNext().
/// </summary>
internal static class ChoiceEventInputPatch
{
    private const string HarmonyId = "local.limbud.bridge.choiceeventinput";
    private const string TargetDescription = "ChoiceEventDescriptionInput._WaitMouseInput_d__0.MoveNext";
    private const int DefaultTtlFrames = 30;

    private static Harmony? _harmony;
    private static int _pending;
    private static int _expiresAtFrame;
    private static int _consumedCount;
    private static int _moveNextTicks;
    private static int _lastMoveNextFrame;
    private static int _lastObservedState = -999;
    private static int _lastHasDisplayClass;

    public static bool IsPatchInstalled { get; private set; }
    public static int ConsumedCount => Volatile.Read(ref _consumedCount);
    public static int MoveNextTicks => Volatile.Read(ref _moveNextTicks);
    public static int LastObservedState => Volatile.Read(ref _lastObservedState);
    public static bool LastHasDisplayClass => Volatile.Read(ref _lastHasDisplayClass) != 0;
    public static string PatchedTarget { get; private set; } = string.Empty;

    public static bool IsWaitingMouseInput
    {
        get
        {
            if (Volatile.Read(ref _moveNextTicks) <= 0)
            {
                return false;
            }

            try
            {
                var delta = Time.frameCount - Volatile.Read(ref _lastMoveNextFrame);
                return delta >= 0 && delta <= 2;
            }
            catch
            {
                return false;
            }
        }
    }

    public static void Install(ManualLogSource? log)
    {
        if (IsPatchInstalled)
        {
            return;
        }

        try
        {
            var iteratorType = typeof(ChoiceEventDescriptionInput._WaitMouseInput_d__0);
            var target = AccessTools.Method(iteratorType, "MoveNext");
            if (target == null)
            {
                log?.LogWarning($"ChoiceEventInputPatch: {TargetDescription} not found; background advance patch disabled.");
                IsPatchInstalled = false;
                PatchedTarget = string.Empty;
                return;
            }

            var prefix = AccessTools.Method(typeof(ChoiceEventInputPatch), nameof(MoveNextPrefix));
            if (prefix == null)
            {
                log?.LogWarning("ChoiceEventInputPatch: prefix method lookup failed.");
                IsPatchInstalled = false;
                PatchedTarget = string.Empty;
                return;
            }

            var harmony = new Harmony(HarmonyId);
            harmony.Patch(target, prefix: new HarmonyMethod(prefix));
            _harmony = harmony;
            IsPatchInstalled = true;
            PatchedTarget = TargetDescription;
            log?.LogInfo($"ChoiceEventInputPatch: installed prefix on {PatchedTarget} ({iteratorType.FullName}.{target.Name}).");
        }
        catch (Exception ex)
        {
            IsPatchInstalled = false;
            PatchedTarget = string.Empty;
            log?.LogWarning($"ChoiceEventInputPatch: failed to install Harmony patch: {ex.Message}");
        }
    }

    public static void Uninstall(ManualLogSource? log)
    {
        Interlocked.Exchange(ref _pending, 0);
        Volatile.Write(ref _lastMoveNextFrame, 0);
        Volatile.Write(ref _moveNextTicks, 0);
        Volatile.Write(ref _lastObservedState, -999);
        Volatile.Write(ref _lastHasDisplayClass, 0);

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
            PatchedTarget = string.Empty;
        }
    }

    /// <summary>
    /// Arm a single consume-once progress pulse expiring after <paramref name="ttlFrames"/> frames.
    /// Must be called on the Unity main thread.
    /// </summary>
    public static void Pulse(int ttlFrames = DefaultTtlFrames)
    {
        var span = Math.Max(1, ttlFrames);
        Volatile.Write(ref _expiresAtFrame, Time.frameCount + span);
        Interlocked.Exchange(ref _pending, 1);
    }

    private static bool MoveNextPrefix(ChoiceEventDescriptionInput._WaitMouseInput_d__0? __instance, ref bool __result)
    {
        try
        {
            var currentFrame = Time.frameCount;
            Volatile.Write(ref _lastMoveNextFrame, currentFrame);
            Interlocked.Increment(ref _moveNextTicks);

            if (__instance == null || __instance.Pointer == IntPtr.Zero)
            {
                return true;
            }

            var state = __instance.__1__state;
            Volatile.Write(ref _lastObservedState, state);

            var displayClass = __instance.__8__1;
            var hasDisplayClass = displayClass != null && displayClass.Pointer != IntPtr.Zero;
            Volatile.Write(ref _lastHasDisplayClass, hasDisplayClass ? 1 : 0);

            if (state <= 0)
            {
                return true;
            }

            if (Interlocked.Exchange(ref _pending, 0) == 0)
            {
                return true;
            }

            if (currentFrame <= Volatile.Read(ref _expiresAtFrame))
            {
                if (hasDisplayClass)
                {
                    displayClass!.isInputByButton = true;
                }

                __instance._isMouseButtonDown_5__2 = true;
                __instance._isMouseButtonUp_5__3 = true;

                try
                {
                    __instance.handler?.OnNextDescription();
                }
                catch
                {
                }

                __instance.__1__state = -1;
                __result = false;
                Interlocked.Increment(ref _consumedCount);
                return false;
            }
        }
        catch
        {
            // Never disrupt game coroutine on unexpected IL2CPP/Unity state.
        }

        return true;
    }
}
