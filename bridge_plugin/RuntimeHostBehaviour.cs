using System;
using UnityEngine;

namespace LimbudBridge;

public sealed class RuntimeHostBehaviour : MonoBehaviour
{
    private static MainThreadDispatcher? _dispatcher;
    private static SpeedController? _speedController;
    private static Action? _onShutdown;

    public RuntimeHostBehaviour(IntPtr ptr) : base(ptr)
    {
    }

    internal static void Initialize(MainThreadDispatcher dispatcher, SpeedController speedController, Action onShutdown)
    {
        _dispatcher = dispatcher;
        _speedController = speedController;
        _onShutdown = onShutdown;
    }

    private void Update()
    {
        _dispatcher?.DrainFrame(maxItems: 8, maxMilliseconds: 4.0);
    }

    private void LateUpdate()
    {
        _speedController?.TickLateUpdate();
    }

    private void OnApplicationQuit()
    {
        _onShutdown?.Invoke();
    }

    private void OnDestroy()
    {
        _onShutdown?.Invoke();
    }
}
