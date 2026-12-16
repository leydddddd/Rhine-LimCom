using System;
using System.Buffers;
using System.Text.Json;

namespace LimbudBridge
{

internal static class JsonWriterHelpers
{
    public static byte[] BuildJson(Action<Utf8JsonWriter> writeAction, int initialCapacity = 512, bool indented = false)
    {
        var buffer = new ArrayBufferWriter<byte>(initialCapacity);
        using (var writer = new Utf8JsonWriter(buffer, new JsonWriterOptions { Indented = indented }))
        {
            writeAction(writer);
        }

        return buffer.WrittenSpan.ToArray();
    }

    public static void WriteFiniteNumber(Utf8JsonWriter writer, string propertyName, float value)
    {
        writer.WriteNumber(propertyName, float.IsFinite(value) ? value : 0f);
    }

    public static void WriteFiniteNumber(Utf8JsonWriter writer, string propertyName, double value)
    {
        writer.WriteNumber(propertyName, double.IsFinite(value) ? value : 0d);
    }
}

internal sealed class SceneSnapshot
{
    public string Name { get; }
    public int BuildIndex { get; }
    public bool IsLoaded { get; }

    public SceneSnapshot(string Name, int BuildIndex, bool IsLoaded)
    {
        this.Name = Name;
        this.BuildIndex = BuildIndex;
        this.IsLoaded = IsLoaded;
    }
}

internal sealed class EngineSnapshot
{
    public int FrameCount { get; }
    public SceneSnapshot ActiveScene { get; }
    public float TimeScale { get; }
    public float FixedDeltaTime { get; }
    public float RealtimeSinceStartup { get; }
    public bool RunInBackground { get; }
    public string? Error { get; }

    public EngineSnapshot(
        int FrameCount,
        SceneSnapshot ActiveScene,
        float TimeScale,
        float FixedDeltaTime,
        float RealtimeSinceStartup,
        bool RunInBackground = true,
        string? Error = null)
    {
        this.FrameCount = FrameCount;
        this.ActiveScene = ActiveScene;
        this.TimeScale = TimeScale;
        this.FixedDeltaTime = FixedDeltaTime;
        this.RealtimeSinceStartup = RealtimeSinceStartup;
        this.RunInBackground = RunInBackground;
        this.Error = Error;
    }
}

internal sealed class TimeManagerSnapshot
{
    public bool Exists { get; }
    public int Count { get; }
    public bool ActiveInHierarchy { get; }
    public bool Enabled { get; }
    public float TimeCoefficient { get; }
    public float CurrentGlobalTimeScale { get; }
    public float ExpectedProduct { get; }
    public bool MatchesUnityTimeScale { get; }
    public string? Error { get; }

    public TimeManagerSnapshot(
        bool Exists,
        int Count,
        bool ActiveInHierarchy,
        bool Enabled,
        float TimeCoefficient,
        float CurrentGlobalTimeScale,
        float ExpectedProduct,
        bool MatchesUnityTimeScale,
        string? Error = null)
    {
        this.Exists = Exists;
        this.Count = Count;
        this.ActiveInHierarchy = ActiveInHierarchy;
        this.Enabled = Enabled;
        this.TimeCoefficient = TimeCoefficient;
        this.CurrentGlobalTimeScale = CurrentGlobalTimeScale;
        this.ExpectedProduct = ExpectedProduct;
        this.MatchesUnityTimeScale = MatchesUnityTimeScale;
        this.Error = Error;
    }
}

internal sealed class ComponentStatusSnapshot
{
    public bool Instantiated { get; }
    public int Count { get; }
    public bool ActiveInHierarchy { get; }
    public bool Enabled { get; }
    public string? Error { get; }

    public ComponentStatusSnapshot(
        bool Instantiated,
        int Count,
        bool ActiveInHierarchy,
        bool Enabled,
        string? Error = null)
    {
        this.Instantiated = Instantiated;
        this.Count = Count;
        this.ActiveInHierarchy = ActiveInHierarchy;
        this.Enabled = Enabled;
        this.Error = Error;
    }
}

internal sealed class SpeedHackDetectorSnapshot
{
    public bool Instantiated { get; }
    public int Count { get; }
    public bool ActiveInHierarchy { get; }
    public bool Enabled { get; }
    public bool IsStarted { get; }
    public bool IsRunning { get; }
    public bool IsCheatDetected { get; }
    public string? Error { get; }

    public SpeedHackDetectorSnapshot(
        bool Instantiated,
        int Count,
        bool ActiveInHierarchy,
        bool Enabled,
        bool IsStarted,
        bool IsRunning,
        bool IsCheatDetected,
        string? Error = null)
    {
        this.Instantiated = Instantiated;
        this.Count = Count;
        this.ActiveInHierarchy = ActiveInHierarchy;
        this.Enabled = Enabled;
        this.IsStarted = IsStarted;
        this.IsRunning = IsRunning;
        this.IsCheatDetected = IsCheatDetected;
        this.Error = Error;
    }
}

internal sealed class ObscuredCheatingDetectorSnapshot
{
    public bool Instantiated { get; }
    public int Count { get; }
    public bool ActiveInHierarchy { get; }
    public bool Enabled { get; }
    public bool ExistsAndIsRunning { get; }
    public string? Error { get; }

    public ObscuredCheatingDetectorSnapshot(
        bool Instantiated,
        int Count,
        bool ActiveInHierarchy,
        bool Enabled,
        bool ExistsAndIsRunning,
        string? Error = null)
    {
        this.Instantiated = Instantiated;
        this.Count = Count;
        this.ActiveInHierarchy = ActiveInHierarchy;
        this.Enabled = Enabled;
        this.ExistsAndIsRunning = ExistsAndIsRunning;
        this.Error = Error;
    }
}

internal sealed class ComponentsSnapshot
{
    public ComponentStatusSnapshot BattleCamManager { get; }
    public SpeedHackDetectorSnapshot SpeedHackDetector { get; }
    public ObscuredCheatingDetectorSnapshot ObscuredCheatingDetector { get; }

    public ComponentsSnapshot(
        ComponentStatusSnapshot BattleCamManager,
        SpeedHackDetectorSnapshot SpeedHackDetector,
        ObscuredCheatingDetectorSnapshot ObscuredCheatingDetector)
    {
        this.BattleCamManager = BattleCamManager;
        this.SpeedHackDetector = SpeedHackDetector;
        this.ObscuredCheatingDetector = ObscuredCheatingDetector;
    }
}

internal sealed class SpeedControllerSnapshot
{
    public float TargetCoefficient { get; }
    public bool IsOverrideActive { get; }
    public string ReconcilerState { get; }
    public long ReapplyCount { get; }
    public int LastReapplyFrame { get; }
    public float LastAppliedScale { get; }
    public string LastTransitionReason { get; }
    public float MinScale { get; }
    public float MaxScale { get; }

    public SpeedControllerSnapshot(
        float TargetCoefficient,
        bool IsOverrideActive,
        string ReconcilerState,
        long ReapplyCount,
        int LastReapplyFrame,
        float LastAppliedScale,
        string LastTransitionReason,
        float MinScale,
        float MaxScale)
    {
        this.TargetCoefficient = TargetCoefficient;
        this.IsOverrideActive = IsOverrideActive;
        this.ReconcilerState = ReconcilerState;
        this.ReapplyCount = ReapplyCount;
        this.LastReapplyFrame = LastReapplyFrame;
        this.LastAppliedScale = LastAppliedScale;
        this.LastTransitionReason = LastTransitionReason;
        this.MinScale = MinScale;
        this.MaxScale = MaxScale;
    }
}

internal sealed class ScaleChangeResult
{
    public string Status { get; }
    public float PreviousCoefficient { get; }
    public float TargetCoefficient { get; }
    public float CurrentGlobalTimeScale { get; }
    public float ExpectedProduct { get; }
    public float ObservedTimeScale { get; }
    public bool AppliedImmediately { get; }
    public string ReconcilerState { get; }
    public string Reason { get; }

    public ScaleChangeResult(
        string Status,
        float PreviousCoefficient,
        float TargetCoefficient,
        float CurrentGlobalTimeScale,
        float ExpectedProduct,
        float ObservedTimeScale,
        bool AppliedImmediately,
        string ReconcilerState,
        string Reason)
    {
        this.Status = Status;
        this.PreviousCoefficient = PreviousCoefficient;
        this.TargetCoefficient = TargetCoefficient;
        this.CurrentGlobalTimeScale = CurrentGlobalTimeScale;
        this.ExpectedProduct = ExpectedProduct;
        this.ObservedTimeScale = ObservedTimeScale;
        this.AppliedImmediately = AppliedImmediately;
        this.ReconcilerState = ReconcilerState;
        this.Reason = Reason;
    }
}

internal sealed class HealthSnapshot
{
    public string Status { get; }
    public int Phase { get; }
    public string TimestampUtc { get; }
    public bool HasEventSystem { get; }
    public bool RunInBackground { get; }
    public EngineSnapshot Engine { get; }
    public TimeManagerSnapshot TimeManager { get; }
    public SpeedControllerSnapshot SpeedController { get; }
    public ComponentsSnapshot Components { get; }

    public HealthSnapshot(
        string Status,
        int Phase,
        string TimestampUtc,
        bool HasEventSystem,
        bool RunInBackground,
        EngineSnapshot Engine,
        TimeManagerSnapshot TimeManager,
        SpeedControllerSnapshot SpeedController,
        ComponentsSnapshot Components)
    {
        this.Status = Status;
        this.Phase = Phase;
        this.TimestampUtc = TimestampUtc;
        this.HasEventSystem = HasEventSystem;
        this.RunInBackground = RunInBackground;
        this.Engine = Engine;
        this.TimeManager = TimeManager;
        this.SpeedController = SpeedController;
        this.Components = Components;
    }
}

internal sealed class UiClickRequest
{
    public int X { get; set; }
    public int Y { get; set; }
}

internal sealed class UiClickButtonRequest
{
    public string Path { get; set; } = string.Empty;
    public string Text { get; set; } = string.Empty;
    public int FallbackX { get; set; }
    public int FallbackY { get; set; }
    public int? TargetX { get; set; }
    public int? TargetY { get; set; }
}

internal sealed class MirrorSelectThemeRequest
{
    public int Index { get; set; }
    public int ThemeId { get; set; }
}

internal sealed class BattleAutoRequest
{
    public string Mode { get; set; } = "win_rate";
    public bool StartBattle { get; set; }
}

internal sealed class BattleActionRequest
{
    public string Action { get; set; } = string.Empty;
    public int? SinnerId { get; set; }
    public int SlotIndex { get; set; }
    public int? TargetUnitId { get; set; }
    public int? TargetPartId { get; set; }
    public int? EgoId { get; set; }
}
}

namespace System.Runtime.CompilerServices
{
    [AttributeUsage(
        AttributeTargets.Class | AttributeTargets.Property | AttributeTargets.Field |
        AttributeTargets.Event | AttributeTargets.Parameter | AttributeTargets.ReturnValue |
        AttributeTargets.GenericParameter,
        AllowMultiple = false,
        Inherited = false)]
    internal sealed class NullableAttribute : Attribute
    {
        public readonly byte[] NullableFlags;

        public NullableAttribute(byte flag)
        {
            NullableFlags = new[] { flag };
        }

        public NullableAttribute(byte[] flags)
        {
            NullableFlags = flags;
        }
    }

    [AttributeUsage(
        AttributeTargets.Class | AttributeTargets.Struct | AttributeTargets.Method |
        AttributeTargets.Interface | AttributeTargets.Delegate,
        AllowMultiple = false,
        Inherited = false)]
    internal sealed class NullableContextAttribute : Attribute
    {
        public readonly byte Flag;

        public NullableContextAttribute(byte flag)
        {
            Flag = flag;
        }
    }
}
