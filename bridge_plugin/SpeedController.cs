using System;
using System.Diagnostics;
using BepInEx.Logging;
using UnityEngine;

namespace LimbudBridge;

internal sealed class SpeedController
{
    public const string StateInactive = "inactive";
    public const string StateTracking = "tracking";
    public const string StateSuspendedPause = "suspended_pause";
    public const string StateSuspendedSlowMo = "suspended_slowmo";
    public const string StateBackedOff = "backed_off";
    public const string StateWaitingTimeManager = "waiting_time_manager";

    private const float Epsilon = 0.001f;
    private const int LookupIntervalFrames = 30;
    private const int ReapplyHistoryCapacity = 5;
    private const int TugOfWarWindowFrames = 10;
    private const float BackoffDurationSeconds = 0.5f;
    private const double WarningThrottleSeconds = 5.0;

    private readonly ManualLogSource _log;
    private readonly int[] _recentReapplyFrames = new int[ReapplyHistoryCapacity];

    private global::TimeManager? _cachedTimeManager;
    private bool _hasLookupAttempt;
    private int _lastLookupFrame;
    private int _baselineStableFrames;
    private bool _wasInSlowMo;
    private float _backoffUntilRealtime;
    private int _reapplyHistoryIndex;
    private int _reapplyHistoryCount;
    private long _lastWarningTimestamp;
    private volatile bool _shuttingDown;

    public float MinScale { get; }
    public float MaxScale { get; }
    public float TargetCoefficient { get; private set; } = 1.0f;
    public bool IsOverrideActive => MathF.Abs(TargetCoefficient - 1.0f) > Epsilon;
    public string ReconcilerState { get; private set; } = StateInactive;
    public long ReapplyCount { get; private set; }
    public int LastReapplyFrame { get; private set; } = -1;
    public float LastAppliedScale { get; private set; } = 1.0f;
    public string LastTransitionReason { get; private set; } = "none";

    public SpeedController(float minScale, float maxScale, ManualLogSource log)
    {
        MinScale = minScale;
        MaxScale = maxScale;
        _log = log;
    }

    public void Shutdown()
    {
        _shuttingDown = true;
    }

    public ScaleChangeResult ApplyTargetScale(float requestedScale, string reason)
    {
        if (!float.IsFinite(requestedScale) || requestedScale <= 0.0f)
        {
            throw new ArgumentOutOfRangeException(nameof(requestedScale), "Requested scale must be finite and > 0.");
        }

        var normalizedReason = string.IsNullOrEmpty(reason) ? "unspecified" : reason;

        TargetCoefficient = requestedScale;
        _baselineStableFrames = 0;
        _wasInSlowMo = false;
        _backoffUntilRealtime = 0f;
        _reapplyHistoryIndex = 0;
        _reapplyHistoryCount = 0;
        LastTransitionReason = normalizedReason;

        if (!UnityLookup.IsUnityAlive(_cachedTimeManager))
        {
            _hasLookupAttempt = true;
            _lastLookupFrame = Time.frameCount;
            _cachedTimeManager = UnityLookup.FindAny<global::TimeManager>();
        }

        if (UnityLookup.IsUnityAlive(_cachedTimeManager))
        {
            var tm = _cachedTimeManager!;
            var previousCoefficient = tm._timeCoefficient;
            tm.SetTimeScale(TargetCoefficient);

            var currentGlobal = tm.CurrentGlobalTimeScale();
            if (!float.IsFinite(currentGlobal))
            {
                currentGlobal = 1.0f;
            }

            var observedTimeScale = Time.timeScale;
            var expectedProduct = currentGlobal * TargetCoefficient;

            LastAppliedScale = float.IsFinite(observedTimeScale) ? observedTimeScale : TargetCoefficient;
            ReconcilerState = IsOverrideActive ? StateTracking : StateInactive;

            return new ScaleChangeResult(
                Status: "ok",
                PreviousCoefficient: float.IsFinite(previousCoefficient) ? previousCoefficient : 0f,
                TargetCoefficient: TargetCoefficient,
                CurrentGlobalTimeScale: currentGlobal,
                ExpectedProduct: float.IsFinite(expectedProduct) ? expectedProduct : TargetCoefficient,
                ObservedTimeScale: float.IsFinite(observedTimeScale) ? observedTimeScale : 0f,
                AppliedImmediately: true,
                ReconcilerState: ReconcilerState,
                Reason: normalizedReason);
        }

        _cachedTimeManager = null;
        ReconcilerState = IsOverrideActive ? StateWaitingTimeManager : StateInactive;
        var currentTimeScale = Time.timeScale;

        return new ScaleChangeResult(
            Status: "ok",
            PreviousCoefficient: 0f,
            TargetCoefficient: TargetCoefficient,
            CurrentGlobalTimeScale: 0f,
            ExpectedProduct: 0f,
            ObservedTimeScale: float.IsFinite(currentTimeScale) ? currentTimeScale : 0f,
            AppliedImmediately: false,
            ReconcilerState: ReconcilerState,
            Reason: normalizedReason);
    }

    public ScaleChangeResult ResetScale()
    {
        return ApplyTargetScale(1.0f, "explicit_reset");
    }

    public SpeedControllerSnapshot CaptureSnapshot()
    {
        return new SpeedControllerSnapshot(
            TargetCoefficient: TargetCoefficient,
            IsOverrideActive: IsOverrideActive,
            ReconcilerState: ReconcilerState,
            ReapplyCount: ReapplyCount,
            LastReapplyFrame: LastReapplyFrame,
            LastAppliedScale: LastAppliedScale,
            LastTransitionReason: LastTransitionReason,
            MinScale: MinScale,
            MaxScale: MaxScale);
    }

    public void TickLateUpdate()
    {
        if (_shuttingDown)
        {
            return;
        }

        try
        {
            if (!IsOverrideActive)
            {
                ReconcilerState = StateInactive;
                _baselineStableFrames = 0;
                _wasInSlowMo = false;
                return;
            }

            var nowRealtime = Time.realtimeSinceStartup;
            if (_backoffUntilRealtime > 0f)
            {
                if (nowRealtime < _backoffUntilRealtime)
                {
                    ReconcilerState = StateBackedOff;
                    return;
                }

                _backoffUntilRealtime = 0f;
            }

            var currentFrame = Time.frameCount;
            if (!UnityLookup.IsUnityAlive(_cachedTimeManager))
            {
                _cachedTimeManager = null;
                if (!_hasLookupAttempt || currentFrame - _lastLookupFrame >= LookupIntervalFrames)
                {
                    _hasLookupAttempt = true;
                    _lastLookupFrame = currentFrame;
                    _cachedTimeManager = UnityLookup.FindAny<global::TimeManager>();
                }

                if (!UnityLookup.IsUnityAlive(_cachedTimeManager))
                {
                    _cachedTimeManager = null;
                    _baselineStableFrames = 0;
                    ReconcilerState = StateWaitingTimeManager;
                    return;
                }
            }

            var tm = _cachedTimeManager!;
            var current = Time.timeScale;
            var globalScale = tm.CurrentGlobalTimeScale();
            var currentCoeff = tm._timeCoefficient;

            if (float.IsNaN(globalScale) || float.IsInfinity(globalScale) || globalScale <= Epsilon)
            {
                globalScale = 1.0f;
            }

            var expected = globalScale * TargetCoefficient;

            // 1. Paused: never override 0.0f.
            if (current <= Epsilon)
            {
                ReconcilerState = StateSuspendedPause;
                _baselineStableFrames = 0;
                return;
            }

            // 2. Slow-mo dip: yield to cinematic/battle slow-motion.
            if ((TargetCoefficient > 1.0f && current < globalScale - Epsilon) ||
                (TargetCoefficient < 1.0f && current < expected - Epsilon))
            {
                ReconcilerState = StateSuspendedSlowMo;
                _wasInSlowMo = true;
                _baselineStableFrames = 0;
                return;
            }

            // 3. Already at target.
            if (MathF.Abs(current - expected) <= Epsilon &&
                float.IsFinite(currentCoeff) &&
                MathF.Abs(currentCoeff - TargetCoefficient) <= Epsilon)
            {
                ReconcilerState = StateTracking;
                _wasInSlowMo = false;
                _baselineStableFrames = 0;
                return;
            }

            // 4. Snap-back / coefficient drift.
            if (MathF.Abs(current - globalScale) <= Epsilon ||
                !float.IsFinite(currentCoeff) ||
                MathF.Abs(currentCoeff - TargetCoefficient) > Epsilon)
            {
                _baselineStableFrames++;
                var requiredFrames = _wasInSlowMo ? 1 : 2;
                if (_baselineStableFrames < requiredFrames)
                {
                    ReconcilerState = StateTracking;
                    return;
                }

                tm.SetTimeScale(TargetCoefficient);

                var appliedScale = Time.timeScale;
                ReapplyCount++;
                LastReapplyFrame = currentFrame;
                LastAppliedScale = float.IsFinite(appliedScale) ? appliedScale : TargetCoefficient;
                LastTransitionReason = _wasInSlowMo ? "post_slowmo_resync" : "baseline_drift_resync";
                _wasInSlowMo = false;
                _baselineStableFrames = 0;
                ReconcilerState = StateTracking;

                RecordReapplyAndCheckCircuitBreaker(currentFrame);
                return;
            }

            _baselineStableFrames = 0;
            ReconcilerState = StateTracking;
        }
        catch (Exception ex)
        {
            LogThrottledException("SpeedController.TickLateUpdate failed", ex);
        }
    }

    private void RecordReapplyAndCheckCircuitBreaker(int currentFrame)
    {
        _recentReapplyFrames[_reapplyHistoryIndex] = currentFrame;
        _reapplyHistoryIndex = (_reapplyHistoryIndex + 1) % ReapplyHistoryCapacity;
        if (_reapplyHistoryCount < ReapplyHistoryCapacity)
        {
            _reapplyHistoryCount++;
        }

        if (_reapplyHistoryCount < ReapplyHistoryCapacity)
        {
            return;
        }

        var oldestFrame = _recentReapplyFrames[_reapplyHistoryIndex];
        var span = currentFrame - oldestFrame;
        if (span <= TugOfWarWindowFrames)
        {
            _backoffUntilRealtime = Time.realtimeSinceStartup + BackoffDurationSeconds;
            _reapplyHistoryCount = 0;
            _reapplyHistoryIndex = 0;
            ReconcilerState = StateBackedOff;
            LastTransitionReason = "tug_of_war_backoff";
            LogThrottledWarning(
                $"Timescale tug-of-war detected ({ReapplyHistoryCapacity} reapplies in {span} frames); backing off for {BackoffDurationSeconds:0.0}s.");
        }
    }

    private void LogThrottledWarning(string message)
    {
        if (!TryAcquireWarningSlot())
        {
            return;
        }

        _log?.LogWarning(message);
    }

    private void LogThrottledException(string prefix, Exception ex)
    {
        if (!TryAcquireWarningSlot())
        {
            return;
        }

        _log?.LogWarning($"{prefix}: {ex.Message}");
    }

    private bool TryAcquireWarningSlot()
    {
        var nowTicks = Stopwatch.GetTimestamp();
        if (_lastWarningTimestamp != 0)
        {
            var elapsedSeconds = (double)(nowTicks - _lastWarningTimestamp) / Stopwatch.Frequency;
            if (elapsedSeconds < WarningThrottleSeconds)
            {
                return false;
            }
        }

        _lastWarningTimestamp = nowTicks;
        return true;
    }
}
