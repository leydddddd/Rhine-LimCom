using System;
using System.Buffers;
using System.Globalization;
using System.Net;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using BepInEx.Logging;

namespace LimbudBridge;

internal sealed class LocalHttpServer
{
    private const int MaxRequestBodyBytes = 16384;

    private readonly int _port;
    private readonly TimeSpan _dispatchTimeout;
    private readonly MainThreadDispatcher _dispatcher;
    private readonly RuntimeProbeService _probeService;
    private readonly SpeedController _speedController;
    private readonly AccountService _accountService;
    private readonly StaticDataService _staticDataService;
    private readonly MirrorService _mirrorService;
    private readonly BattleService _battleService;
    private readonly UiDispatchService _uiDispatchService;
    private readonly ManualLogSource _log;
    private readonly CancellationToken _shutdownCt;

    private HttpListener? _listener;
    private Task? _acceptTask;
    private volatile bool _stopped;

    public LocalHttpServer(
        int port,
        TimeSpan dispatchTimeout,
        MainThreadDispatcher dispatcher,
        RuntimeProbeService probeService,
        SpeedController speedController,
        AccountService accountService,
        StaticDataService staticDataService,
        MirrorService mirrorService,
        BattleService battleService,
        UiDispatchService uiDispatchService,
        ManualLogSource log,
        CancellationToken shutdownCt)
    {
        _port = port;
        _dispatchTimeout = dispatchTimeout;
        _dispatcher = dispatcher;
        _probeService = probeService;
        _speedController = speedController;
        _accountService = accountService;
        _staticDataService = staticDataService;
        _mirrorService = mirrorService;
        _battleService = battleService;
        _uiDispatchService = uiDispatchService;
        _log = log;
        _shutdownCt = shutdownCt;
    }

    public void Start()
    {
        try
        {
            var listener = new HttpListener();
            listener.Prefixes.Add($"http://127.0.0.1:{_port}/");
            listener.Start();
            _listener = listener;
            _acceptTask = Task.Run(AcceptLoopAsync);
            _log.LogInfo($"LimbudBridge HTTP server listening on http://127.0.0.1:{_port}/");
        }
        catch (HttpListenerException ex)
        {
            _log.LogError($"Failed to start HttpListener on http://127.0.0.1:{_port}/ (error {ex.ErrorCode}): {ex.Message}. HTTP bridge disabled.");
            Stop();
        }
        catch (Exception ex)
        {
            _log.LogError($"Unexpected error starting HttpListener: {ex.Message}. HTTP bridge disabled.");
            Stop();
        }
    }

    public void Stop()
    {
        _stopped = true;
        var listener = Interlocked.Exchange(ref _listener, null);
        if (listener == null)
        {
            return;
        }

        try
        {
            listener.Stop();
        }
        catch
        {
        }

        try
        {
            listener.Close();
        }
        catch
        {
        }
    }

    private async Task AcceptLoopAsync()
    {
        while (!_stopped && !_shutdownCt.IsCancellationRequested)
        {
            var listener = _listener;
            if (listener == null || !listener.IsListening)
            {
                break;
            }

            HttpListenerContext context;
            try
            {
                context = await listener.GetContextAsync().ConfigureAwait(false);
            }
            catch (HttpListenerException) when (_stopped || _shutdownCt.IsCancellationRequested)
            {
                break;
            }
            catch (ObjectDisposedException)
            {
                break;
            }
            catch (Exception ex)
            {
                if (_stopped || _shutdownCt.IsCancellationRequested)
                {
                    break;
                }

                _log.LogWarning($"HttpListener accept error: {ex.Message}");
                continue;
            }

            _ = HandleRequestAsync(context);
        }
    }

    private async Task HandleRequestAsync(HttpListenerContext context)
    {
        try
        {
            var path = context.Request.Url?.AbsolutePath ?? "/";
            var method = context.Request.HttpMethod ?? string.Empty;

            switch (path)
            {
                case "/health":
                    await HandleHealthAsync(context, method).ConfigureAwait(false);
                    return;
                case "/time/scale":
                case "/speed":
                    await HandleTimeScaleAsync(context, method, path).ConfigureAwait(false);
                    return;
                case "/time/reset":
                    await HandleTimeResetAsync(context, method).ConfigureAwait(false);
                    return;
                case "/account":
                    await HandleSimpleGetAsync(context, method, "/account", _accountService.CaptureAccountJson).ConfigureAwait(false);
                    return;
                case "/roster":
                    await HandleSimpleGetAsync(context, method, "/roster", _accountService.CaptureRosterJson).ConfigureAwait(false);
                    return;
                case "/static/mirror":
                    await HandleSimpleGetAsync(context, method, "/static/mirror", _staticDataService.CaptureMirrorStaticJson).ConfigureAwait(false);
                    return;
                case "/ui":
                    await HandleSimpleGetAsync(context, method, "/ui", _uiDispatchService.CaptureUiSnapshotJson).ConfigureAwait(false);
                    return;
                case "/mirror/state":
                    await HandleSimpleGetAsync(context, method, "/mirror/state", _mirrorService.CaptureMirrorStateJson).ConfigureAwait(false);
                    return;
                case "/mirror/select_theme":
                    await HandleMirrorSelectThemeAsync(context, method).ConfigureAwait(false);
                    return;
                case "/mirror/advance_event":
                    await HandleMirrorAdvanceEventAsync(context, method).ConfigureAwait(false);
                    return;
                case "/battle/state":
                    await HandleSimpleGetAsync(context, method, "/battle/state", _battleService.CaptureBattleStateJson).ConfigureAwait(false);
                    return;
                case "/ui/click":
                    await HandleUiClickAsync(context, method).ConfigureAwait(false);
                    return;
                case "/ui/click_button":
                    await HandleUiClickButtonAsync(context, method).ConfigureAwait(false);
                    return;
                case "/battle/auto":
                    await HandleBattleAutoAsync(context, method).ConfigureAwait(false);
                    return;
                case "/battle/action":
                    await HandleBattleActionAsync(context, method).ConfigureAwait(false);
                    return;
                default:
                    await WriteJsonAsync(context.Response, 404, SerializeSimpleStatus("not_found", $"Unknown route: {path}")).ConfigureAwait(false);
                    return;
            }
        }
        catch (OperationCanceledException) when (_shutdownCt.IsCancellationRequested)
        {
            try
            {
                await WriteJsonAsync(context.Response, 503, SerializeUnavailable("shutting_down")).ConfigureAwait(false);
            }
            catch
            {
            }
        }
        catch (Exception ex)
        {
            try
            {
                await WriteJsonAsync(context.Response, 500, SerializeSimpleStatus("error", ex.Message)).ConfigureAwait(false);
            }
            catch
            {
            }
        }
        finally
        {
            try
            {
                context.Response.Close();
            }
            catch
            {
            }
        }
    }

    private async Task HandleSimpleGetAsync(HttpListenerContext context, string method, string route, Func<byte[]> producer)
    {
        if (!string.Equals(method, "GET", StringComparison.OrdinalIgnoreCase))
        {
            await WriteJsonAsync(context.Response, 405, SerializeSimpleStatus("method_not_allowed", $"Only GET is supported on {route}.")).ConfigureAwait(false);
            return;
        }

        var (ok, payload) = await TryDispatchAsync(context.Response, producer).ConfigureAwait(false);
        if (ok && payload != null)
        {
            await WriteJsonAsync(context.Response, 200, payload).ConfigureAwait(false);
        }
    }

    private async Task HandleHealthAsync(HttpListenerContext context, string method)
    {
        if (!string.Equals(method, "GET", StringComparison.OrdinalIgnoreCase))
        {
            await WriteJsonAsync(context.Response, 405, SerializeSimpleStatus("method_not_allowed", "Only GET is supported on /health.")).ConfigureAwait(false);
            return;
        }

        var (ok, snapshot) = await TryDispatchAsync(context.Response, _probeService.CaptureSnapshot).ConfigureAwait(false);
        if (ok && snapshot != null)
        {
            await WriteJsonAsync(context.Response, 200, SerializeSnapshot(snapshot)).ConfigureAwait(false);
        }
    }

    private async Task HandleTimeScaleAsync(HttpListenerContext context, string method, string route)
    {
        if (!string.Equals(method, "POST", StringComparison.OrdinalIgnoreCase))
        {
            await WriteJsonAsync(context.Response, 405, SerializeSimpleStatus("method_not_allowed", $"Only POST is supported on {route}.")).ConfigureAwait(false);
            return;
        }

        var (tooLarge, body) = await ReadBoundedBodyAsync(context.Request, _shutdownCt).ConfigureAwait(false);
        if (tooLarge)
        {
            context.Response.KeepAlive = false;
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", $"Request body exceeds {MaxRequestBodyBytes}-byte limit.")).ConfigureAwait(false);
            return;
        }

        if (!TryParseRequestedScale(body, out var requestedScale, out var errorDetail))
        {
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", errorDetail ?? "Invalid scale request.")).ConfigureAwait(false);
            return;
        }

        var (ok, result) = await TryDispatchAsync(
            context.Response,
            () => _speedController.ApplyTargetScale(requestedScale, "http_post")).ConfigureAwait(false);
        if (ok && result != null)
        {
            await WriteJsonAsync(context.Response, 200, SerializeScaleChangeResult(result)).ConfigureAwait(false);
        }
    }

    private async Task HandleTimeResetAsync(HttpListenerContext context, string method)
    {
        if (!string.Equals(method, "POST", StringComparison.OrdinalIgnoreCase))
        {
            await WriteJsonAsync(context.Response, 405, SerializeSimpleStatus("method_not_allowed", "Only POST is supported on /time/reset.")).ConfigureAwait(false);
            return;
        }

        var (tooLarge, _) = await ReadBoundedBodyAsync(context.Request, _shutdownCt).ConfigureAwait(false);
        if (tooLarge)
        {
            context.Response.KeepAlive = false;
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", $"Request body exceeds {MaxRequestBodyBytes}-byte limit.")).ConfigureAwait(false);
            return;
        }

        var (ok, result) = await TryDispatchAsync(context.Response, _speedController.ResetScale).ConfigureAwait(false);
        if (ok && result != null)
        {
            await WriteJsonAsync(context.Response, 200, SerializeScaleChangeResult(result)).ConfigureAwait(false);
        }
    }

    private async Task HandleUiClickAsync(HttpListenerContext context, string method)
    {
        if (!string.Equals(method, "POST", StringComparison.OrdinalIgnoreCase))
        {
            await WriteJsonAsync(context.Response, 405, SerializeSimpleStatus("method_not_allowed", "Only POST is supported on /ui/click.")).ConfigureAwait(false);
            return;
        }

        var (tooLarge, body) = await ReadBoundedBodyAsync(context.Request, _shutdownCt).ConfigureAwait(false);
        if (tooLarge)
        {
            context.Response.KeepAlive = false;
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", $"Request body exceeds {MaxRequestBodyBytes}-byte limit.")).ConfigureAwait(false);
            return;
        }

        if (!TryParseUiClick(body, out var req, out var errorDetail))
        {
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", errorDetail ?? "Invalid click request.")).ConfigureAwait(false);
            return;
        }

        var (ok, payload) = await TryDispatchAsync(
            context.Response,
            () => _uiDispatchService.ClickAtJson(req.X, req.Y)).ConfigureAwait(false);
        if (ok && payload != null)
        {
            await WriteJsonAsync(context.Response, 200, payload).ConfigureAwait(false);
        }
    }

    private async Task HandleUiClickButtonAsync(HttpListenerContext context, string method)
    {
        if (!string.Equals(method, "POST", StringComparison.OrdinalIgnoreCase))
        {
            await WriteJsonAsync(context.Response, 405, SerializeSimpleStatus("method_not_allowed", "Only POST is supported on /ui/click_button.")).ConfigureAwait(false);
            return;
        }

        var (tooLarge, body) = await ReadBoundedBodyAsync(context.Request, _shutdownCt).ConfigureAwait(false);
        if (tooLarge)
        {
            context.Response.KeepAlive = false;
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", $"Request body exceeds {MaxRequestBodyBytes}-byte limit.")).ConfigureAwait(false);
            return;
        }

        if (!TryParseUiClickButton(body, out var req, out var errorDetail))
        {
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", errorDetail ?? "Invalid click_button request.")).ConfigureAwait(false);
            return;
        }

        var (ok, payload) = await TryDispatchAsync(
            context.Response,
            () => _uiDispatchService.ClickButtonJson(req)).ConfigureAwait(false);
        if (ok && payload != null)
        {
            await WriteJsonAsync(context.Response, 200, payload).ConfigureAwait(false);
        }
    }

    private async Task HandleMirrorSelectThemeAsync(HttpListenerContext context, string method)
    {
        if (!string.Equals(method, "POST", StringComparison.OrdinalIgnoreCase))
        {
            await WriteJsonAsync(context.Response, 405, SerializeSimpleStatus("method_not_allowed", "Only POST is supported on /mirror/select_theme.")).ConfigureAwait(false);
            return;
        }

        var (tooLarge, body) = await ReadBoundedBodyAsync(context.Request, _shutdownCt).ConfigureAwait(false);
        if (tooLarge)
        {
            context.Response.KeepAlive = false;
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", $"Request body exceeds {MaxRequestBodyBytes}-byte limit.")).ConfigureAwait(false);
            return;
        }

        if (!TryParseMirrorSelectTheme(body, out var req, out var errorDetail))
        {
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", errorDetail ?? "Invalid mirror/select_theme request.")).ConfigureAwait(false);
            return;
        }

        var (ok, payload) = await TryDispatchAsync(
            context.Response,
            () => _mirrorService.SelectThemeJson(req)).ConfigureAwait(false);
        if (ok && payload != null)
        {
            await WriteJsonAsync(context.Response, 200, payload).ConfigureAwait(false);
        }
    }

    private async Task HandleMirrorAdvanceEventAsync(HttpListenerContext context, string method)
    {
        if (!string.Equals(method, "POST", StringComparison.OrdinalIgnoreCase))
        {
            await WriteJsonAsync(context.Response, 405, SerializeSimpleStatus("method_not_allowed", "Only POST is supported on /mirror/advance_event.")).ConfigureAwait(false);
            return;
        }

        var (tooLarge, _) = await ReadBoundedBodyAsync(context.Request, _shutdownCt).ConfigureAwait(false);
        if (tooLarge)
        {
            context.Response.KeepAlive = false;
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", $"Request body exceeds {MaxRequestBodyBytes}-byte limit.")).ConfigureAwait(false);
            return;
        }

        var (ok, payload) = await TryDispatchAsync(
            context.Response,
            _mirrorService.AdvanceChoiceEventJson).ConfigureAwait(false);
        if (ok && payload != null)
        {
            await WriteJsonAsync(context.Response, 200, payload).ConfigureAwait(false);
        }
    }

    private async Task HandleBattleAutoAsync(HttpListenerContext context, string method)
    {
        if (!string.Equals(method, "POST", StringComparison.OrdinalIgnoreCase))
        {
            await WriteJsonAsync(context.Response, 405, SerializeSimpleStatus("method_not_allowed", "Only POST is supported on /battle/auto.")).ConfigureAwait(false);
            return;
        }

        var (tooLarge, body) = await ReadBoundedBodyAsync(context.Request, _shutdownCt).ConfigureAwait(false);
        if (tooLarge)
        {
            context.Response.KeepAlive = false;
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", $"Request body exceeds {MaxRequestBodyBytes}-byte limit.")).ConfigureAwait(false);
            return;
        }

        if (!TryParseBattleAuto(body, out var req, out var errorDetail))
        {
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", errorDetail ?? "Invalid battle/auto request.")).ConfigureAwait(false);
            return;
        }

        var (ok, payload) = await TryDispatchAsync(
            context.Response,
            () => _battleService.ExecuteBattleAutoJson(req)).ConfigureAwait(false);
        if (ok && payload != null)
        {
            await WriteJsonAsync(context.Response, 200, payload).ConfigureAwait(false);
        }
    }

    private async Task HandleBattleActionAsync(HttpListenerContext context, string method)
    {
        if (!string.Equals(method, "POST", StringComparison.OrdinalIgnoreCase))
        {
            await WriteJsonAsync(context.Response, 405, SerializeSimpleStatus("method_not_allowed", "Only POST is supported on /battle/action.")).ConfigureAwait(false);
            return;
        }

        var (tooLarge, body) = await ReadBoundedBodyAsync(context.Request, _shutdownCt).ConfigureAwait(false);
        if (tooLarge)
        {
            context.Response.KeepAlive = false;
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", $"Request body exceeds {MaxRequestBodyBytes}-byte limit.")).ConfigureAwait(false);
            return;
        }

        if (!TryParseBattleAction(body, out var req, out var errorDetail))
        {
            await WriteJsonAsync(context.Response, 400, SerializeSimpleStatus("bad_request", errorDetail ?? "Invalid battle/action request.")).ConfigureAwait(false);
            return;
        }

        var (ok, payload) = await TryDispatchAsync(
            context.Response,
            () => _battleService.ExecuteBattleActionJson(req)).ConfigureAwait(false);
        if (ok && payload != null)
        {
            await WriteJsonAsync(context.Response, 200, payload).ConfigureAwait(false);
        }
    }

    private async Task<(bool Ok, T? Result)> TryDispatchAsync<T>(HttpListenerResponse response, Func<T> work)
    {
        try
        {
            var result = await _dispatcher
                .EnqueueAsync(work, _dispatchTimeout, _shutdownCt)
                .ConfigureAwait(false);
            return (true, result);
        }
        catch (DispatcherQueueFullException)
        {
            await WriteJsonAsync(response, 503, SerializeUnavailable("queue_full")).ConfigureAwait(false);
            return (false, default);
        }
        catch (TimeoutException)
        {
            await WriteJsonAsync(response, 503, SerializeUnavailable("timeout")).ConfigureAwait(false);
            return (false, default);
        }
        catch (OperationCanceledException)
        {
            await WriteJsonAsync(response, 503, SerializeUnavailable("shutting_down")).ConfigureAwait(false);
            return (false, default);
        }
    }

    private static async Task<(bool TooLarge, byte[] Body)> ReadBoundedBodyAsync(HttpListenerRequest request, CancellationToken ct)
    {
        if (request.ContentLength64 > MaxRequestBodyBytes)
        {
            return (true, Array.Empty<byte>());
        }

        if (!request.HasEntityBody)
        {
            return (false, Array.Empty<byte>());
        }

        var buffer = new byte[MaxRequestBodyBytes + 1];
        var totalRead = 0;

        while (totalRead < buffer.Length)
        {
            var read = await request.InputStream
                .ReadAsync(buffer, totalRead, buffer.Length - totalRead, ct)
                .ConfigureAwait(false);
            if (read == 0)
            {
                break;
            }

            totalRead += read;
            if (totalRead > MaxRequestBodyBytes)
            {
                return (true, Array.Empty<byte>());
            }
        }

        if (totalRead == 0)
        {
            return (false, Array.Empty<byte>());
        }

        var body = new byte[totalRead];
        Buffer.BlockCopy(buffer, 0, body, 0, totalRead);
        return (false, body);
    }

    private bool TryParseRequestedScale(byte[] body, out float scale, out string? errorDetail)
    {
        scale = 0f;
        if (body == null || body.Length == 0)
        {
            errorDetail = "Request body is empty; expected JSON object with numeric 'scale' property.";
            return false;
        }

        try
        {
            using var doc = JsonDocument.Parse(body);
            if (doc.RootElement.ValueKind != JsonValueKind.Object)
            {
                errorDetail = "JSON body must be an object.";
                return false;
            }

            if (!doc.RootElement.TryGetProperty("scale", out var scaleElement))
            {
                errorDetail = "Missing required 'scale' property.";
                return false;
            }

            if (scaleElement.ValueKind != JsonValueKind.Number)
            {
                errorDetail = "Property 'scale' must be a JSON number.";
                return false;
            }

            if (!scaleElement.TryGetSingle(out scale) || float.IsNaN(scale) || float.IsInfinity(scale))
            {
                errorDetail = "Property 'scale' must be a finite number.";
                return false;
            }

            if (scale <= 0.0f)
            {
                errorDetail = "Property 'scale' must be greater than 0.";
                return false;
            }

            if (scale < _speedController.MinScale || scale > _speedController.MaxScale)
            {
                errorDetail = string.Format(
                    CultureInfo.InvariantCulture,
                    "Requested scale {0} is outside configured range [{1}, {2}].",
                    scale,
                    _speedController.MinScale,
                    _speedController.MaxScale);
                return false;
            }

            errorDetail = null;
            return true;
        }
        catch (JsonException ex)
        {
            errorDetail = $"Invalid JSON body: {ex.Message}";
            return false;
        }
    }

    private static bool TryParseUiClick(byte[] body, out UiClickRequest request, out string? errorDetail)
    {
        request = new UiClickRequest();
        if (body == null || body.Length == 0)
        {
            errorDetail = "Request body is empty; expected JSON object with integer 'x' and 'y'.";
            return false;
        }

        try
        {
            using var doc = JsonDocument.Parse(body);
            if (doc.RootElement.ValueKind != JsonValueKind.Object)
            {
                errorDetail = "JSON body must be an object.";
                return false;
            }

            if (!doc.RootElement.TryGetProperty("x", out var xEl) || !xEl.TryGetInt32(out var x) ||
                !doc.RootElement.TryGetProperty("y", out var yEl) || !yEl.TryGetInt32(out var y))
            {
                errorDetail = "Properties 'x' and 'y' must be integers.";
                return false;
            }

            request.X = x;
            request.Y = y;
            errorDetail = null;
            return true;
        }
        catch (JsonException ex)
        {
            errorDetail = $"Invalid JSON body: {ex.Message}";
            return false;
        }
    }

    private static bool TryParseUiClickButton(byte[] body, out UiClickButtonRequest request, out string? errorDetail)
    {
        request = new UiClickButtonRequest();
        if (body == null || body.Length == 0)
        {
            errorDetail = "Request body is empty; expected JSON object.";
            return false;
        }

        try
        {
            using var doc = JsonDocument.Parse(body);
            if (doc.RootElement.ValueKind != JsonValueKind.Object)
            {
                errorDetail = "JSON body must be an object.";
                return false;
            }

            var root = doc.RootElement;
            if (root.TryGetProperty("path", out var pathEl) && pathEl.ValueKind == JsonValueKind.String)
            {
                request.Path = pathEl.GetString() ?? string.Empty;
            }

            if (root.TryGetProperty("text", out var textEl) && textEl.ValueKind == JsonValueKind.String)
            {
                request.Text = textEl.GetString() ?? string.Empty;
            }

            if (root.TryGetProperty("fallbackX", out var fxEl) && fxEl.TryGetInt32(out var fx))
            {
                request.FallbackX = fx;
            }

            if (root.TryGetProperty("fallbackY", out var fyEl) && fyEl.TryGetInt32(out var fy))
            {
                request.FallbackY = fy;
            }

            if (root.TryGetProperty("targetX", out var txEl) && txEl.ValueKind != JsonValueKind.Null && txEl.TryGetInt32(out var tx))
            {
                request.TargetX = tx;
            }

            if (root.TryGetProperty("targetY", out var tyEl) && tyEl.ValueKind != JsonValueKind.Null && tyEl.TryGetInt32(out var ty))
            {
                request.TargetY = ty;
            }

            errorDetail = null;
            return true;
        }
        catch (JsonException ex)
        {
            errorDetail = $"Invalid JSON body: {ex.Message}";
            return false;
        }
    }

    private static bool TryParseMirrorSelectTheme(byte[] body, out MirrorSelectThemeRequest request, out string? errorDetail)
    {
        request = new MirrorSelectThemeRequest();
        if (body == null || body.Length == 0)
        {
            errorDetail = "Request body is empty; expected JSON object with integer 'index' and 'themeId'.";
            return false;
        }

        try
        {
            using var doc = JsonDocument.Parse(body);
            if (doc.RootElement.ValueKind != JsonValueKind.Object)
            {
                errorDetail = "JSON body must be an object.";
                return false;
            }

            var root = doc.RootElement;
            if (!root.TryGetProperty("index", out var indexEl) || !indexEl.TryGetInt32(out var index))
            {
                errorDetail = "Missing or invalid integer 'index' property.";
                return false;
            }

            if (!root.TryGetProperty("themeId", out var themeEl) || !themeEl.TryGetInt32(out var themeId))
            {
                errorDetail = "Missing or invalid integer 'themeId' property.";
                return false;
            }

            request.Index = index;
            request.ThemeId = themeId;
            errorDetail = null;
            return true;
        }
        catch (JsonException ex)
        {
            errorDetail = $"Invalid JSON body: {ex.Message}";
            return false;
        }
    }

    private static bool TryParseBattleAuto(byte[] body, out BattleAutoRequest request, out string? errorDetail)
    {
        request = new BattleAutoRequest();
        if (body == null || body.Length == 0)
        {
            errorDetail = "Request body is empty; expected JSON object with 'mode'.";
            return false;
        }

        try
        {
            using var doc = JsonDocument.Parse(body);
            if (doc.RootElement.ValueKind != JsonValueKind.Object)
            {
                errorDetail = "JSON body must be an object.";
                return false;
            }

            var root = doc.RootElement;
            if (root.TryGetProperty("mode", out var modeEl) && modeEl.ValueKind == JsonValueKind.String)
            {
                request.Mode = modeEl.GetString() ?? string.Empty;
            }

            if (root.TryGetProperty("startBattle", out var startEl) &&
                (startEl.ValueKind == JsonValueKind.True || startEl.ValueKind == JsonValueKind.False))
            {
                request.StartBattle = startEl.GetBoolean();
            }

            errorDetail = null;
            return true;
        }
        catch (JsonException ex)
        {
            errorDetail = $"Invalid JSON body: {ex.Message}";
            return false;
        }
    }

    private static bool TryParseBattleAction(byte[] body, out BattleActionRequest request, out string? errorDetail)
    {
        request = new BattleActionRequest();
        if (body == null || body.Length == 0)
        {
            errorDetail = "Request body is empty; expected JSON object with 'action'.";
            return false;
        }

        try
        {
            using var doc = JsonDocument.Parse(body);
            if (doc.RootElement.ValueKind != JsonValueKind.Object)
            {
                errorDetail = "JSON body must be an object.";
                return false;
            }

            var root = doc.RootElement;
            if (!root.TryGetProperty("action", out var actionEl) || actionEl.ValueKind != JsonValueKind.String)
            {
                errorDetail = "Missing required string 'action' property.";
                return false;
            }

            request.Action = actionEl.GetString() ?? string.Empty;
            if (root.TryGetProperty("sinnerId", out var sinnerEl) && sinnerEl.TryGetInt32(out var sinnerId))
            {
                request.SinnerId = sinnerId;
            }

            if (root.TryGetProperty("slotIndex", out var slotEl) && slotEl.TryGetInt32(out var slotIndex))
            {
                request.SlotIndex = slotIndex;
            }

            if (root.TryGetProperty("targetUnitId", out var unitEl) && unitEl.TryGetInt32(out var unitId))
            {
                request.TargetUnitId = unitId;
            }

            if (root.TryGetProperty("targetPartId", out var partEl) && partEl.TryGetInt32(out var partId))
            {
                request.TargetPartId = partId;
            }

            if (root.TryGetProperty("egoId", out var egoEl) && egoEl.TryGetInt32(out var egoId))
            {
                request.EgoId = egoId;
            }

            errorDetail = null;
            return true;
        }
        catch (JsonException ex)
        {
            errorDetail = $"Invalid JSON body: {ex.Message}";
            return false;
        }
    }

    private static async Task WriteJsonAsync(HttpListenerResponse response, int statusCode, byte[] payload)
    {
        response.StatusCode = statusCode;
        response.ContentType = "application/json; charset=utf-8";
        response.ContentEncoding = Encoding.UTF8;
        response.ContentLength64 = payload.Length;
        await response.OutputStream.WriteAsync(payload, 0, payload.Length).ConfigureAwait(false);
    }

    private static byte[] SerializeSnapshot(HealthSnapshot s)
    {
        var buffer = new ArrayBufferWriter<byte>(1024);
        using (var writer = new Utf8JsonWriter(buffer, new JsonWriterOptions { Indented = true }))
        {
            writer.WriteStartObject();
            writer.WriteString("status", s.Status);
            writer.WriteNumber("phase", s.Phase);
            writer.WriteString("timestampUtc", s.TimestampUtc);
            writer.WriteBoolean("hasEventSystem", s.HasEventSystem);
            writer.WriteBoolean("runInBackground", s.RunInBackground);

            writer.WriteStartObject("engine");
            writer.WriteNumber("frameCount", s.Engine.FrameCount);
            writer.WriteStartObject("activeScene");
            writer.WriteString("name", s.Engine.ActiveScene.Name);
            writer.WriteNumber("buildIndex", s.Engine.ActiveScene.BuildIndex);
            writer.WriteBoolean("isLoaded", s.Engine.ActiveScene.IsLoaded);
            writer.WriteEndObject();
            JsonWriterHelpers.WriteFiniteNumber(writer, "timeScale", s.Engine.TimeScale);
            JsonWriterHelpers.WriteFiniteNumber(writer, "fixedDeltaTime", s.Engine.FixedDeltaTime);
            JsonWriterHelpers.WriteFiniteNumber(writer, "realtimeSinceStartup", s.Engine.RealtimeSinceStartup);
            writer.WriteBoolean("runInBackground", s.Engine.RunInBackground);
            if (s.Engine.Error != null) writer.WriteString("error", s.Engine.Error);
            writer.WriteEndObject();

            writer.WriteStartObject("timeManager");
            writer.WriteBoolean("exists", s.TimeManager.Exists);
            writer.WriteNumber("count", s.TimeManager.Count);
            writer.WriteBoolean("activeInHierarchy", s.TimeManager.ActiveInHierarchy);
            writer.WriteBoolean("enabled", s.TimeManager.Enabled);
            JsonWriterHelpers.WriteFiniteNumber(writer, "timeCoefficient", s.TimeManager.TimeCoefficient);
            JsonWriterHelpers.WriteFiniteNumber(writer, "currentGlobalTimeScale", s.TimeManager.CurrentGlobalTimeScale);
            JsonWriterHelpers.WriteFiniteNumber(writer, "expectedProduct", s.TimeManager.ExpectedProduct);
            writer.WriteBoolean("matchesUnityTimeScale", s.TimeManager.MatchesUnityTimeScale);
            if (s.TimeManager.Error != null) writer.WriteString("error", s.TimeManager.Error);
            writer.WriteEndObject();

            writer.WriteStartObject("speedController");
            JsonWriterHelpers.WriteFiniteNumber(writer, "targetCoefficient", s.SpeedController.TargetCoefficient);
            writer.WriteBoolean("isOverrideActive", s.SpeedController.IsOverrideActive);
            writer.WriteString("reconcilerState", s.SpeedController.ReconcilerState);
            writer.WriteNumber("reapplyCount", s.SpeedController.ReapplyCount);
            writer.WriteNumber("lastReapplyFrame", s.SpeedController.LastReapplyFrame);
            JsonWriterHelpers.WriteFiniteNumber(writer, "lastAppliedScale", s.SpeedController.LastAppliedScale);
            writer.WriteString("lastTransitionReason", s.SpeedController.LastTransitionReason);
            JsonWriterHelpers.WriteFiniteNumber(writer, "minScale", s.SpeedController.MinScale);
            JsonWriterHelpers.WriteFiniteNumber(writer, "maxScale", s.SpeedController.MaxScale);
            writer.WriteEndObject();

            writer.WriteStartObject("components");

            writer.WriteStartObject("battleCamManager");
            writer.WriteBoolean("instantiated", s.Components.BattleCamManager.Instantiated);
            writer.WriteNumber("count", s.Components.BattleCamManager.Count);
            writer.WriteBoolean("activeInHierarchy", s.Components.BattleCamManager.ActiveInHierarchy);
            writer.WriteBoolean("enabled", s.Components.BattleCamManager.Enabled);
            if (s.Components.BattleCamManager.Error != null) writer.WriteString("error", s.Components.BattleCamManager.Error);
            writer.WriteEndObject();

            writer.WriteStartObject("speedHackDetector");
            writer.WriteBoolean("instantiated", s.Components.SpeedHackDetector.Instantiated);
            writer.WriteNumber("count", s.Components.SpeedHackDetector.Count);
            writer.WriteBoolean("activeInHierarchy", s.Components.SpeedHackDetector.ActiveInHierarchy);
            writer.WriteBoolean("enabled", s.Components.SpeedHackDetector.Enabled);
            writer.WriteBoolean("isStarted", s.Components.SpeedHackDetector.IsStarted);
            writer.WriteBoolean("isRunning", s.Components.SpeedHackDetector.IsRunning);
            writer.WriteBoolean("isCheatDetected", s.Components.SpeedHackDetector.IsCheatDetected);
            if (s.Components.SpeedHackDetector.Error != null) writer.WriteString("error", s.Components.SpeedHackDetector.Error);
            writer.WriteEndObject();

            writer.WriteStartObject("obscuredCheatingDetector");
            writer.WriteBoolean("instantiated", s.Components.ObscuredCheatingDetector.Instantiated);
            writer.WriteNumber("count", s.Components.ObscuredCheatingDetector.Count);
            writer.WriteBoolean("activeInHierarchy", s.Components.ObscuredCheatingDetector.ActiveInHierarchy);
            writer.WriteBoolean("enabled", s.Components.ObscuredCheatingDetector.Enabled);
            writer.WriteBoolean("existsAndIsRunning", s.Components.ObscuredCheatingDetector.ExistsAndIsRunning);
            if (s.Components.ObscuredCheatingDetector.Error != null) writer.WriteString("error", s.Components.ObscuredCheatingDetector.Error);
            writer.WriteEndObject();

            writer.WriteEndObject();
            writer.WriteEndObject();
        }

        return buffer.WrittenSpan.ToArray();
    }

    private static byte[] SerializeScaleChangeResult(ScaleChangeResult r)
    {
        var buffer = new ArrayBufferWriter<byte>(256);
        using (var writer = new Utf8JsonWriter(buffer, new JsonWriterOptions { Indented = true }))
        {
            writer.WriteStartObject();
            writer.WriteString("status", r.Status);
            JsonWriterHelpers.WriteFiniteNumber(writer, "previousCoefficient", r.PreviousCoefficient);
            JsonWriterHelpers.WriteFiniteNumber(writer, "targetCoefficient", r.TargetCoefficient);
            JsonWriterHelpers.WriteFiniteNumber(writer, "currentGlobalTimeScale", r.CurrentGlobalTimeScale);
            JsonWriterHelpers.WriteFiniteNumber(writer, "expectedProduct", r.ExpectedProduct);
            JsonWriterHelpers.WriteFiniteNumber(writer, "observedTimeScale", r.ObservedTimeScale);
            writer.WriteBoolean("appliedImmediately", r.AppliedImmediately);
            writer.WriteString("reconcilerState", r.ReconcilerState);
            writer.WriteString("reason", r.Reason);
            writer.WriteEndObject();
        }

        return buffer.WrittenSpan.ToArray();
    }

    private static byte[] SerializeUnavailable(string reason)
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            writer.WriteString("status", "unavailable");
            writer.WriteString("reason", reason);
            writer.WriteEndObject();
        }, initialCapacity: 128, indented: false);
    }

    private static byte[] SerializeSimpleStatus(string status, string detail)
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            writer.WriteString("status", status);
            writer.WriteString("detail", detail);
            writer.WriteEndObject();
        }, initialCapacity: 128, indented: false);
    }
}
