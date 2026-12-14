using System;
using CodeStage.AntiCheat.Detectors;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.SceneManagement;

namespace LimbudBridge;

internal sealed class RuntimeProbeService
{
    private readonly SpeedController _speedController;

    public RuntimeProbeService(SpeedController speedController)
    {
        _speedController = speedController;
    }

    public HealthSnapshot CaptureSnapshot()
    {
        var timestampUtc = DateTime.UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ");

        var engine = CaptureEngine();
        var timeManager = CaptureTimeManager(engine.TimeScale);
        var speedController = _speedController.CaptureSnapshot();
        var battleCam = CaptureBattleCamManager();
        var speedHack = CaptureSpeedHackDetector();
        var obscuredCheating = CaptureObscuredCheatingDetector();
        var hasEventSystem = CheckHasEventSystem();
        var runInBackground = engine.RunInBackground;

        return new HealthSnapshot(
            Status: "ok",
            Phase: 2,
            TimestampUtc: timestampUtc,
            HasEventSystem: hasEventSystem,
            RunInBackground: runInBackground,
            Engine: engine,
            TimeManager: timeManager,
            SpeedController: speedController,
            Components: new ComponentsSnapshot(
                BattleCamManager: battleCam,
                SpeedHackDetector: speedHack,
                ObscuredCheatingDetector: obscuredCheating));
    }

    private static bool CheckHasEventSystem()
    {
        try
        {
            return UnityLookup.IsUnityAlive(EventSystem.current);
        }
        catch
        {
            return false;
        }
    }

    private static EngineSnapshot CaptureEngine()
    {
        try
        {
            var scene = SceneManager.GetActiveScene();
            var sceneSnap = new SceneSnapshot(
                Name: scene.name ?? string.Empty,
                BuildIndex: scene.buildIndex,
                IsLoaded: scene.isLoaded);

            return new EngineSnapshot(
                FrameCount: Time.frameCount,
                ActiveScene: sceneSnap,
                TimeScale: Time.timeScale,
                FixedDeltaTime: Time.fixedDeltaTime,
                RealtimeSinceStartup: Time.realtimeSinceStartup,
                RunInBackground: Application.runInBackground);
        }
        catch (Exception ex)
        {
            return new EngineSnapshot(
                FrameCount: 0,
                ActiveScene: new SceneSnapshot(string.Empty, -1, false),
                TimeScale: 0f,
                FixedDeltaTime: 0f,
                RealtimeSinceStartup: 0f,
                RunInBackground: false,
                Error: ex.Message);
        }
    }

    private static TimeManagerSnapshot CaptureTimeManager(float unityTimeScale)
    {
        try
        {
            var matches = UnityLookup.FindAll<global::TimeManager>();
            if (matches.Count == 0)
            {
                return new TimeManagerSnapshot(
                    Exists: false,
                    Count: 0,
                    ActiveInHierarchy: false,
                    Enabled: false,
                    TimeCoefficient: 0f,
                    CurrentGlobalTimeScale: 0f,
                    ExpectedProduct: 0f,
                    MatchesUnityTimeScale: false);
            }

            var tm = matches[0];
            var active = UnityLookup.IsUnityAlive(tm.gameObject) && tm.gameObject.activeInHierarchy;
            var enabled = tm.enabled;
            var coeff = tm._timeCoefficient;
            var globalScale = tm.CurrentGlobalTimeScale();
            var expected = globalScale * coeff;
            var matchesUnity = MathF.Abs(unityTimeScale - expected) <= 0.001f;

            return new TimeManagerSnapshot(
                Exists: true,
                Count: matches.Count,
                ActiveInHierarchy: active,
                Enabled: enabled,
                TimeCoefficient: coeff,
                CurrentGlobalTimeScale: globalScale,
                ExpectedProduct: expected,
                MatchesUnityTimeScale: matchesUnity);
        }
        catch (Exception ex)
        {
            return new TimeManagerSnapshot(
                Exists: false,
                Count: 0,
                ActiveInHierarchy: false,
                Enabled: false,
                TimeCoefficient: 0f,
                CurrentGlobalTimeScale: 0f,
                ExpectedProduct: 0f,
                MatchesUnityTimeScale: false,
                Error: ex.Message);
        }
    }

    private static ComponentStatusSnapshot CaptureBattleCamManager()
    {
        try
        {
            var matches = UnityLookup.FindAll<global::BattleCamManager>();
            if (matches.Count == 0)
            {
                return new ComponentStatusSnapshot(
                    Instantiated: false,
                    Count: 0,
                    ActiveInHierarchy: false,
                    Enabled: false);
            }

            var bcm = matches[0];
            var active = UnityLookup.IsUnityAlive(bcm.gameObject) && bcm.gameObject.activeInHierarchy;
            return new ComponentStatusSnapshot(
                Instantiated: true,
                Count: matches.Count,
                ActiveInHierarchy: active,
                Enabled: bcm.enabled);
        }
        catch (Exception ex)
        {
            return new ComponentStatusSnapshot(
                Instantiated: false,
                Count: 0,
                ActiveInHierarchy: false,
                Enabled: false,
                Error: ex.Message);
        }
    }

    private static SpeedHackDetectorSnapshot CaptureSpeedHackDetector()
    {
        try
        {
            var matches = UnityLookup.FindAll<SpeedHackDetector>();
            if (matches.Count == 0)
            {
                return new SpeedHackDetectorSnapshot(
                    Instantiated: false,
                    Count: 0,
                    ActiveInHierarchy: false,
                    Enabled: false,
                    IsStarted: false,
                    IsRunning: false,
                    IsCheatDetected: false);
            }

            var det = matches[0];
            var active = UnityLookup.IsUnityAlive(det.gameObject) && det.gameObject.activeInHierarchy;
            return new SpeedHackDetectorSnapshot(
                Instantiated: true,
                Count: matches.Count,
                ActiveInHierarchy: active,
                Enabled: det.enabled,
                IsStarted: det.IsStarted,
                IsRunning: det.IsRunning,
                IsCheatDetected: det.IsCheatDetected);
        }
        catch (Exception ex)
        {
            return new SpeedHackDetectorSnapshot(
                Instantiated: false,
                Count: 0,
                ActiveInHierarchy: false,
                Enabled: false,
                IsStarted: false,
                IsRunning: false,
                IsCheatDetected: false,
                Error: ex.Message);
        }
    }

    private static ObscuredCheatingDetectorSnapshot CaptureObscuredCheatingDetector()
    {
        try
        {
            var existsAndIsRunning = ObscuredCheatingDetector.ExistsAndIsRunning;
            var matches = UnityLookup.FindAll<ObscuredCheatingDetector>();
            if (matches.Count == 0)
            {
                return new ObscuredCheatingDetectorSnapshot(
                    Instantiated: false,
                    Count: 0,
                    ActiveInHierarchy: false,
                    Enabled: false,
                    ExistsAndIsRunning: existsAndIsRunning);
            }

            var det = matches[0];
            var active = UnityLookup.IsUnityAlive(det.gameObject) && det.gameObject.activeInHierarchy;
            return new ObscuredCheatingDetectorSnapshot(
                Instantiated: true,
                Count: matches.Count,
                ActiveInHierarchy: active,
                Enabled: det.enabled,
                ExistsAndIsRunning: existsAndIsRunning);
        }
        catch (Exception ex)
        {
            return new ObscuredCheatingDetectorSnapshot(
                Instantiated: false,
                Count: 0,
                ActiveInHierarchy: false,
                Enabled: false,
                ExistsAndIsRunning: false,
                Error: ex.Message);
        }
    }
}
