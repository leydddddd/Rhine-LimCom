using System;
using System.Collections.Concurrent;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;

namespace LimbudBridge;

internal sealed class DispatcherQueueFullException : Exception
{
    public DispatcherQueueFullException() : base("Main-thread dispatch queue is full.")
    {
    }
}

internal sealed class MainThreadDispatcher
{
    public const int MaxPending = 32;

    private interface IWorkItem
    {
        void Execute();
        void Cancel();
    }

    private sealed class WorkItem<T> : IWorkItem
    {
        private readonly Func<T> _work;
        private readonly TaskCompletionSource<T> _tcs;
        private readonly CancellationToken _ct;

        public WorkItem(Func<T> work, TaskCompletionSource<T> tcs, CancellationToken ct)
        {
            _work = work;
            _tcs = tcs;
            _ct = ct;
        }

        public void Execute()
        {
            if (_ct.IsCancellationRequested)
            {
                _tcs.TrySetCanceled(_ct);
                return;
            }

            try
            {
                var result = _work();
                _tcs.TrySetResult(result);
            }
            catch (Exception ex)
            {
                _tcs.TrySetException(ex);
            }
        }

        public void Cancel()
        {
            _tcs.TrySetCanceled();
        }
    }

    private readonly ConcurrentQueue<IWorkItem> _queue = new();
    private int _pendingCount;
    private volatile bool _shuttingDown;

    public async Task<T> EnqueueAsync<T>(Func<T> work, TimeSpan timeout, CancellationToken shutdownCt)
    {
        if (_shuttingDown || shutdownCt.IsCancellationRequested)
        {
            throw new OperationCanceledException("Dispatcher is shutting down.", shutdownCt);
        }

        var newCount = Interlocked.Increment(ref _pendingCount);
        if (newCount > MaxPending)
        {
            Interlocked.Decrement(ref _pendingCount);
            throw new DispatcherQueueFullException();
        }

        var tcs = new TaskCompletionSource<T>(TaskCreationOptions.RunContinuationsAsynchronously);
        using var timeoutCts = new CancellationTokenSource(timeout);
        using var linkedCts = CancellationTokenSource.CreateLinkedTokenSource(shutdownCt, timeoutCts.Token);

        var item = new WorkItem<T>(work, tcs, linkedCts.Token);
        _queue.Enqueue(item);

        if (_shuttingDown)
        {
            tcs.TrySetCanceled();
            throw new OperationCanceledException("Dispatcher is shutting down.");
        }

        using var reg = linkedCts.Token.Register(() =>
        {
            if (shutdownCt.IsCancellationRequested || _shuttingDown)
            {
                tcs.TrySetCanceled(shutdownCt);
            }
            else
            {
                tcs.TrySetException(new TimeoutException("Main-thread bridge dispatch timed out."));
            }
        });

        return await tcs.Task.ConfigureAwait(false);
    }

    public void DrainFrame(int maxItems, double maxMilliseconds)
    {
        if (_shuttingDown && _queue.IsEmpty)
        {
            return;
        }

        var sw = Stopwatch.StartNew();
        var processed = 0;

        while (processed < maxItems && _queue.TryDequeue(out var item))
        {
            Interlocked.Decrement(ref _pendingCount);

            if (_shuttingDown)
            {
                item.Cancel();
            }
            else
            {
                item.Execute();
            }

            processed++;
            if (sw.Elapsed.TotalMilliseconds >= maxMilliseconds)
            {
                break;
            }
        }
    }

    public void Shutdown()
    {
        _shuttingDown = true;
        while (_queue.TryDequeue(out var item))
        {
            Interlocked.Decrement(ref _pendingCount);
            item.Cancel();
        }
    }
}
