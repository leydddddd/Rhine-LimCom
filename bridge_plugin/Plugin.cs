using System;
using System.Threading;
using BepInEx;
using BepInEx.Configuration;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using UnityEngine;

namespace LimbudBridge;

[BepInPlugin("local.limbud.bridge", "LimbudBridge", "0.1.0")]
public sealed class Plugin : BasePlugin
{
    private const float HardMinScale = 0.05f;
    private const float HardMaxScale = 50.0f;
    private const float MinScaleSpan = 0.05f;

    private static ManualLogSource? _log;
    private static CancellationTokenSource? _shutdownCts;
    private static MainThreadDispatcher? _dispatcher;
    private static SpeedController? _speedController;
    private static RuntimeProbeService? _probeService;
    private static AccountService? _accountService;
    private static StaticDataService? _staticDataService;
    private static MirrorService? _mirrorService;
    private static BattleService? _battleService;
    private static UiDispatchService? _uiDispatchService;
    private static LocalHttpServer? _httpServer;
    private static RuntimeHostBehaviour? _hostBehaviour;
    private static int _shutdownOnce;

    private ConfigEntry<bool>? _enabled;
    private ConfigEntry<int>? _port;
    private ConfigEntry<int>? _dispatchTimeoutMs;
    private ConfigEntry<float>? _minScale;
    private ConfigEntry<float>? _maxScale;
    private ConfigEntry<bool>? _battleLogMonitorOnly;

    public override void Load()
    {
        _log = Log;
        _shutdownOnce = 0;

        _enabled = Config.Bind("General", "Enabled", true, "Enable the LimbudBridge HTTP bridge and speed controller.");
        _port = Config.Bind("Http", "Port", 8767, "Loopback HTTP port for LimbudBridge endpoints.");
        _dispatchTimeoutMs = Config.Bind("Http", "DispatchTimeoutMs", 2500, "Main-thread bridge dispatch timeout in milliseconds.");
        _minScale = Config.Bind("Speed", "MinScale", 0.1f, "Minimum allowed time scale multiplier (sanitized to [0.05, 50.0]).");
        _maxScale = Config.Bind("Speed", "MaxScale", 10.0f, "Maximum allowed time scale multiplier (sanitized to [0.05, 50.0] with MinScale < MaxScale).");
        _battleLogMonitorOnly = Config.Bind("BattleLogDiagnostics", "MonitorOnly", true, "Enable read-only 7-invariant diagnostics on BattleLogger_V2.SendLog (zero mutation).");

        if (!_enabled.Value)
        {
            Log.LogInfo("LimbudBridge disabled via config (General.Enabled = false).");
            return;
        }

        try
        {
            Application.runInBackground = true;
        }
        catch (Exception ex)
        {
            Log.LogWarning($"Failed to set Application.runInBackground = true: {ex.Message}");
        }

        var (minScale, maxScale) = SanitizeScaleBounds(_minScale.Value, _maxScale.Value);

        _shutdownCts = new CancellationTokenSource();
        _dispatcher = new MainThreadDispatcher();
        _speedController = new SpeedController(minScale, maxScale, Log);
        _probeService = new RuntimeProbeService(_speedController);
        _accountService = new AccountService();
        _staticDataService = new StaticDataService();
        _mirrorService = new MirrorService();
        _battleService = new BattleService();
        _uiDispatchService = new UiDispatchService();

        var timeoutMs = Math.Clamp(_dispatchTimeoutMs.Value, 100, 30000);
        var port = Math.Clamp(_port.Value, 1024, 65535);

        RuntimeHostBehaviour.Initialize(_dispatcher, _speedController, OnShutdown);
        _hostBehaviour = AddComponent<RuntimeHostBehaviour>();

        ChoiceEventInputPatch.Install(Log);

        if (_battleLogMonitorOnly.Value)
        {
            BattleLogDiagnosticsPatch.Install(Log);
        }
        else
        {
            Log.LogInfo("BattleLogDiagnosticsPatch disabled via config (BattleLogDiagnostics.MonitorOnly = false).");
        }

        _httpServer = new LocalHttpServer(
            port,
            TimeSpan.FromMilliseconds(timeoutMs),
            _dispatcher,
            _probeService,
            _speedController,
            _accountService,
            _staticDataService,
            _mirrorService,
            _battleService,
            _uiDispatchService,
            Log,
            _shutdownCts.Token);

        _httpServer.Start();
        Log.LogInfo($"LimbudBridge 0.1.0 loaded (host attached: {_hostBehaviour != null}, runInBackground: {Application.runInBackground}, port: {port}, scale bounds: [{minScale:0.##}, {maxScale:0.##}]).");
    }

    private static (float MinScale, float MaxScale) SanitizeScaleBounds(float rawMin, float rawMax)
    {
        var min = float.IsFinite(rawMin) ? rawMin : 0.1f;
        var max = float.IsFinite(rawMax) ? rawMax : 10.0f;

        min = Math.Clamp(min, HardMinScale, HardMaxScale - MinScaleSpan);
        max = Math.Clamp(max, HardMinScale, HardMaxScale);

        if (min >= max)
        {
            max = MathF.Min(HardMaxScale, min + MinScaleSpan);
            _log?.LogWarning($"Configured Speed bounds [{rawMin}, {rawMax}] were invalid; adjusted to [{min:0.##}, {max:0.##}].");
        }

        return (min, max);
    }

    public override bool Unload()
    {
        OnShutdown();
        return base.Unload();
    }

    private static void OnShutdown()
    {
        if (Interlocked.Exchange(ref _shutdownOnce, 1) != 0)
        {
            return;
        }

        try
        {
            BattleLogDiagnosticsPatch.Uninstall(_log);
        }
        catch (Exception ex)
        {
            _log?.LogWarning($"Error uninstalling BattleLogDiagnosticsPatch: {ex.Message}");
        }

        try
        {
            ChoiceEventInputPatch.Uninstall(_log);
        }
        catch (Exception ex)
        {
            _log?.LogWarning($"Error uninstalling ChoiceEventInputPatch: {ex.Message}");
        }

        try
        {
            _speedController?.Shutdown();
        }
        catch (Exception ex)
        {
            _log?.LogWarning($"Error shutting down speed controller: {ex.Message}");
        }

        try
        {
            _shutdownCts?.Cancel();
        }
        catch (Exception ex)
        {
            _log?.LogWarning($"Error cancelling shutdown CTS: {ex.Message}");
        }

        try
        {
            _dispatcher?.Shutdown();
        }
        catch (Exception ex)
        {
            _log?.LogWarning($"Error shutting down dispatcher: {ex.Message}");
        }

        try
        {
            _httpServer?.Stop();
        }
        catch (Exception ex)
        {
            _log?.LogWarning($"Error stopping HTTP server: {ex.Message}");
        }

        try
        {
            _shutdownCts?.Dispose();
        }
        catch
        {
        }

        _log?.LogInfo("LimbudBridge shutdown complete.");
    }
}
