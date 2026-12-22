using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Reflection;
using System.Text;
using System.Threading;
using BepInEx.Logging;
using HarmonyLib;

namespace LimbudBridge;

/// <summary>
/// Strictly read-only, monitor-only Harmony prefix on Logger.Battle.BattleLogger_V2.SendLog().
/// Verifies schema anchors at startup by reflection (zero hardcoded VAs/offsets), reads an
/// immutable BattleLogSetSnapshot on each SendLog call, runs the 7-invariant BattleLogValidator,
/// and logs the structured result. Never skips SendLog and never mutates any game state.
/// </summary>
internal static class BattleLogDiagnosticsPatch
{
    private const string HarmonyId = "local.limbud.bridge.battlelogdiagnostics";
    private const string LoggerTypeName = "Logger.Battle.BattleLogger_V2";
    private const string TargetMethodName = "SendLog";
    private const string TargetDescription = "Logger.Battle.BattleLogger_V2.SendLog";
    private const int MaxCollectionLength = 1_000_000;

    private const BindingFlags MemberFlags =
        BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance;

    private static readonly (string TypeName, string[] Members)[] SchemaAnchors =
    {
        ("Logger.Battle.BattleLogger_V2", new[] { "uuid", "_logSet" }),
        ("Logger.Battle.BattleLogSet", new[] { "v", "before", "logs" }),
        ("Logger.Battle.BeforeStartLog", new[] { "t", "sid", "egi", "egs", "un", "f" }),
        ("Logger.Battle.EgoGiftLog", new[] { "id", "t", "un", "ul" }),
        ("Logger.Battle.UnitStartData", new[] { "pid", "l", "sl", "pn", "hp", "mp", "egs" }),
        ("Logger.Battle.EgoStartData", new[] { "id", "l" }),
        ("Logger.Battle.TurnLogSet", new[] { "w", "r", "ba", "sk", "egs", "dam" }),
        ("Logger.Battle.BattlerModelLog", new[] { "uid", "id", "hp", "mp", "bf" }),
        ("Logger.Battle.BuffLog", new[] { "id", "va" }),
        ("Logger.Battle.SkillLog", new[] { "uid", "aid", "sid", "ty", "ta", "i", "aw", "tc" }),
        ("Logger.Battle.DamageLog", new[] { "id1", "id2", "aid", "val", "dst", "bfk" }),
    };

    private static readonly object StateLock = new();

    private static Harmony? _harmony;
    private static ManualLogSource? _log;
    private static Dictionary<string, Dictionary<string, MemberAccessor>>? _accessors;
    private static int _battlesObserved;
    private static int _passCount;
    private static int _warnCount;
    private static int _failCount;
    private static string _lastStatus = string.Empty;
    private static string _lastSummary = string.Empty;

    public static bool IsPatchInstalled { get; private set; }
    public static bool DriftDetected { get; private set; }
    public static string PatchedTarget { get; private set; } = string.Empty;
    public static int BattlesObserved => Volatile.Read(ref _battlesObserved);
    public static int PassCount => Volatile.Read(ref _passCount);
    public static int WarnCount => Volatile.Read(ref _warnCount);
    public static int FailCount => Volatile.Read(ref _failCount);

    public static string LastStatus
    {
        get
        {
            lock (StateLock)
            {
                return _lastStatus;
            }
        }
    }

    public static string LastSummary
    {
        get
        {
            lock (StateLock)
            {
                return _lastSummary;
            }
        }
    }

    private sealed class MemberAccessor
    {
        private readonly PropertyInfo? _property;
        private readonly FieldInfo? _field;

        private MemberAccessor(PropertyInfo? property, FieldInfo? field)
        {
            _property = property;
            _field = field;
        }

        public static MemberAccessor? Resolve(Type type, string memberName)
        {
            var property = type.GetProperty(memberName, MemberFlags);
            if (property != null && property.CanRead && property.GetIndexParameters().Length == 0)
            {
                return new MemberAccessor(property, null);
            }

            var field = type.GetField(memberName, MemberFlags);
            if (field != null)
            {
                return new MemberAccessor(null, field);
            }

            return null;
        }

        public object? GetValue(object instance)
        {
            if (_property != null)
            {
                return _property.GetValue(instance);
            }

            return _field!.GetValue(instance);
        }
    }

    public static void Install(ManualLogSource? log)
    {
        _log = log;
        if (IsPatchInstalled)
        {
            return;
        }

        DriftDetected = false;

        try
        {
            var loggerType = AccessTools.TypeByName(LoggerTypeName);
            if (loggerType == null)
            {
                DriftDetected = true;
                IsPatchInstalled = false;
                PatchedTarget = string.Empty;
                log?.LogWarning(
                    $"BattleLogDiagnosticsPatch: schema drift — type '{LoggerTypeName}' not found; monitor-only diagnostics disabled.");
                return;
            }

            var targetMethod = AccessTools.Method(loggerType, TargetMethodName, Type.EmptyTypes);
            if (targetMethod == null)
            {
                DriftDetected = true;
                IsPatchInstalled = false;
                PatchedTarget = string.Empty;
                log?.LogWarning(
                    $"BattleLogDiagnosticsPatch: schema drift — method '{TargetDescription}()' not found; monitor-only diagnostics disabled.");
                return;
            }

            var missingItems = new List<string>();
            var resolvedAccessors = new Dictionary<string, Dictionary<string, MemberAccessor>>(SchemaAnchors.Length);

            for (var i = 0; i < SchemaAnchors.Length; i++)
            {
                var (typeName, members) = SchemaAnchors[i];
                var resolvedType = AccessTools.TypeByName(typeName);
                if (resolvedType == null)
                {
                    missingItems.Add($"{typeName} (missing type)");
                    continue;
                }

                var memberMap = new Dictionary<string, MemberAccessor>(members.Length);
                for (var m = 0; m < members.Length; m++)
                {
                    var memberName = members[m];
                    var accessor = MemberAccessor.Resolve(resolvedType, memberName);
                    if (accessor == null)
                    {
                        missingItems.Add($"{typeName}.{memberName}");
                    }
                    else
                    {
                        memberMap[memberName] = accessor;
                    }
                }

                resolvedAccessors[typeName] = memberMap;
            }

            if (missingItems.Count > 0)
            {
                DriftDetected = true;
                IsPatchInstalled = false;
                PatchedTarget = string.Empty;
                _accessors = null;
                log?.LogWarning(
                    $"BattleLogDiagnosticsPatch: schema drift detected — missing [{string.Join(", ", missingItems)}]; monitor-only diagnostics disabled without patching.");
                return;
            }

            var prefix = AccessTools.Method(typeof(BattleLogDiagnosticsPatch), nameof(SendLogPrefix));
            if (prefix == null)
            {
                IsPatchInstalled = false;
                PatchedTarget = string.Empty;
                _accessors = null;
                log?.LogWarning("BattleLogDiagnosticsPatch: prefix method lookup failed.");
                return;
            }

            _accessors = resolvedAccessors;

            var harmony = new Harmony(HarmonyId);
            harmony.Patch(targetMethod, prefix: new HarmonyMethod(prefix));
            _harmony = harmony;
            IsPatchInstalled = true;
            PatchedTarget = TargetDescription;
            log?.LogInfo(
                $"BattleLogDiagnosticsPatch: schema check passed ({SchemaAnchors.Length} types); installed read-only prefix on {PatchedTarget}.");
        }
        catch (Exception ex)
        {
            _accessors = null;
            IsPatchInstalled = false;
            PatchedTarget = string.Empty;
            log?.LogWarning($"BattleLogDiagnosticsPatch: failed to install monitor-only Harmony patch: {ex.Message}");
        }
    }

    public static void Uninstall(ManualLogSource? log)
    {
        if (_harmony == null && !IsPatchInstalled)
        {
            _accessors = null;
            _log = null;
            return;
        }

        try
        {
            _harmony?.UnpatchSelf();
            log?.LogInfo("BattleLogDiagnosticsPatch: unpatched.");
        }
        catch (Exception ex)
        {
            log?.LogWarning($"BattleLogDiagnosticsPatch: error while unpatching: {ex.Message}");
        }
        finally
        {
            _harmony = null;
            _accessors = null;
            _log = null;
            IsPatchInstalled = false;
            PatchedTarget = string.Empty;
        }
    }

    // Strictly void return so this prefix can NEVER skip or modify SendLog.
    private static void SendLogPrefix(object? __instance)
    {
        try
        {
            var accessors = _accessors;
            var log = _log;
            if (accessors == null || __instance == null || IsNullIl2CppPointer(__instance))
            {
                return;
            }

            var loggerAccessors = accessors["Logger.Battle.BattleLogger_V2"];
            var uuid = loggerAccessors["uuid"].GetValue(__instance) as string;
            var rawLogSet = loggerAccessors["_logSet"].GetValue(__instance);
            if (rawLogSet == null || IsNullIl2CppPointer(rawLogSet))
            {
                log?.LogWarning("BattleLogDiagnosticsPatch: observed SendLog with null _logSet; skipping validation.");
                return;
            }

            var snapshot = ReadBattleLogSet(rawLogSet, accessors);
            var envelope = !string.IsNullOrEmpty(uuid)
                ? new BattleLogEnvelopeSnapshot("ReqPacket_BattleLog", uuid, 0)
                : null;

            var report = BattleLogValidator.Validate(snapshot, envelope);
            var battleNum = Interlocked.Increment(ref _battlesObserved);
            switch (report.Status)
            {
                case InvariantSeverity.PASS:
                    Interlocked.Increment(ref _passCount);
                    break;
                case InvariantSeverity.WARN:
                    Interlocked.Increment(ref _warnCount);
                    break;
                case InvariantSeverity.FAIL:
                    Interlocked.Increment(ref _failCount);
                    break;
            }

            var summaryLine = FormatLogLine(battleNum, report);
            lock (StateLock)
            {
                _lastStatus = report.Status.ToString();
                _lastSummary = report.FormatSummary();
            }

            if (report.Status == InvariantSeverity.PASS)
            {
                log?.LogInfo(summaryLine);
            }
            else
            {
                log?.LogWarning(summaryLine);
            }
        }
        catch (Exception ex)
        {
            // Never disrupt BattleLogger_V2.SendLog on unexpected IL2CPP/runtime state.
            try
            {
                _log?.LogWarning($"BattleLogDiagnosticsPatch: diagnostics error (SendLog unaffected): {ex.Message}");
            }
            catch
            {
            }
        }
    }

    private static string FormatLogLine(int battleNum, BattleLogValidationReport report)
    {
        var sb = new StringBuilder();
        sb.Append($"BattleLogDiagnostics [#{battleNum}] {report.Status} |");
        for (var i = 0; i < report.Results.Count; i++)
        {
            var r = report.Results[i];
            sb.Append($" #{r.InvariantId}:{r.Name}={r.Status}");
            if (r.Status != InvariantSeverity.PASS && r.Details.Count > 0)
            {
                sb.Append($" ({string.Join("; ", r.Details)})");
            }
        }

        return sb.ToString();
    }

    private static bool IsNullIl2CppPointer(object obj)
    {
        var ptrProp = obj.GetType().GetProperty("Pointer", BindingFlags.Public | BindingFlags.Instance);
        if (ptrProp != null && ptrProp.PropertyType == typeof(IntPtr) && ptrProp.CanRead)
        {
            if (ptrProp.GetValue(obj) is IntPtr ptr && ptr == IntPtr.Zero)
            {
                return true;
            }
        }

        return false;
    }

    private static int ReadInt(Dictionary<string, MemberAccessor> map, object instance, string memberName)
    {
        var raw = map[memberName].GetValue(instance);
        if (raw == null)
        {
            return 0;
        }

        if (raw is int i)
        {
            return i;
        }

        return Convert.ToInt32(raw, CultureInfo.InvariantCulture);
    }

    private static List<object?> ReadSequence(object? collection)
    {
        var items = new List<object?>();
        if (collection == null || collection is string || IsNullIl2CppPointer(collection))
        {
            return items;
        }

        var type = collection.GetType();

        // Check Count + get_Item(int) first for Il2CppSystem.Collections.Generic.List<T> and managed List<T>.
        var countProp = type.GetProperty("Count", BindingFlags.Public | BindingFlags.Instance);
        var getItem = type.GetMethod("get_Item", BindingFlags.Public | BindingFlags.Instance, null, new[] { typeof(int) }, null);
        if (countProp != null && countProp.CanRead && countProp.PropertyType == typeof(int) && getItem != null)
        {
            var count = (int)(countProp.GetValue(collection) ?? 0);
            if (count > 0 && count <= MaxCollectionLength)
            {
                var idxArgs = new object[1];
                for (var i = 0; i < count; i++)
                {
                    idxArgs[0] = i;
                    items.Add(getItem.Invoke(collection, idxArgs));
                }
            }

            return items;
        }

        // Check Length + get_Item(int) for Il2CppStructArray<T>, Il2CppReferenceArray<T>, Il2CppArrayBase<T>.
        var lengthProp = type.GetProperty("Length", BindingFlags.Public | BindingFlags.Instance);
        if (lengthProp != null && lengthProp.CanRead && lengthProp.PropertyType == typeof(int) && getItem != null)
        {
            var length = (int)(lengthProp.GetValue(collection) ?? 0);
            if (length > 0 && length <= MaxCollectionLength)
            {
                var idxArgs = new object[1];
                for (var i = 0; i < length; i++)
                {
                    idxArgs[0] = i;
                    items.Add(getItem.Invoke(collection, idxArgs));
                }
            }

            return items;
        }

        if (collection is Array array)
        {
            if (array.Length > 0 && array.Length <= MaxCollectionLength)
            {
                for (var i = 0; i < array.Length; i++)
                {
                    items.Add(array.GetValue(i));
                }
            }

            return items;
        }

        if (collection is IEnumerable enumerable)
        {
            var count = 0;
            foreach (var item in enumerable)
            {
                if (++count > MaxCollectionLength)
                {
                    break;
                }

                items.Add(item);
            }
        }

        return items;
    }

    private static List<int> ReadIntSequence(object? collection)
    {
        var rawItems = ReadSequence(collection);
        var values = new List<int>(rawItems.Count);
        for (var i = 0; i < rawItems.Count; i++)
        {
            var raw = rawItems[i];
            if (raw == null)
            {
                values.Add(0);
            }
            else if (raw is int v)
            {
                values.Add(v);
            }
            else
            {
                values.Add(Convert.ToInt32(raw, CultureInfo.InvariantCulture));
            }
        }

        return values;
    }

    private static BattleLogSetSnapshot ReadBattleLogSet(
        object rawLogSet,
        Dictionary<string, Dictionary<string, MemberAccessor>> accessors)
    {
        var map = accessors["Logger.Battle.BattleLogSet"];
        var v = ReadInt(map, rawLogSet, "v");
        var rawBefore = map["before"].GetValue(rawLogSet);
        var before = (rawBefore != null && !IsNullIl2CppPointer(rawBefore))
            ? ReadBeforeStartLog(rawBefore, accessors)
            : new BeforeStartLogSnapshot(0, 0, null, null, null, 0);

        var rawLogs = ReadSequence(map["logs"].GetValue(rawLogSet));
        var logs = new List<TurnLogSetSnapshot>(rawLogs.Count);
        for (var i = 0; i < rawLogs.Count; i++)
        {
            var item = rawLogs[i];
            if (item != null && !IsNullIl2CppPointer(item))
            {
                logs.Add(ReadTurnLogSet(item, accessors));
            }
        }

        return new BattleLogSetSnapshot(v, before, logs);
    }

    private static BeforeStartLogSnapshot ReadBeforeStartLog(
        object rawBefore,
        Dictionary<string, Dictionary<string, MemberAccessor>> accessors)
    {
        var map = accessors["Logger.Battle.BeforeStartLog"];
        var t = ReadInt(map, rawBefore, "t");
        var sid = ReadInt(map, rawBefore, "sid");
        var f = ReadInt(map, rawBefore, "f");

        var rawEgi = ReadSequence(map["egi"].GetValue(rawBefore));
        var egi = new List<EgoGiftLogSnapshot>(rawEgi.Count);
        var giftMap = accessors["Logger.Battle.EgoGiftLog"];
        for (var i = 0; i < rawEgi.Count; i++)
        {
            var item = rawEgi[i];
            if (item != null && !IsNullIl2CppPointer(item))
            {
                egi.Add(new EgoGiftLogSnapshot(
                    ReadInt(giftMap, item, "id"),
                    ReadInt(giftMap, item, "t"),
                    ReadInt(giftMap, item, "un"),
                    ReadInt(giftMap, item, "ul")));
            }
        }

        var egs = ReadIntSequence(map["egs"].GetValue(rawBefore));

        var rawUn = ReadSequence(map["un"].GetValue(rawBefore));
        var un = new List<UnitStartDataSnapshot>(rawUn.Count);
        for (var i = 0; i < rawUn.Count; i++)
        {
            var item = rawUn[i];
            if (item != null && !IsNullIl2CppPointer(item))
            {
                un.Add(ReadUnitStartData(item, accessors));
            }
        }

        return new BeforeStartLogSnapshot(t, sid, egi, egs, un, f);
    }

    private static UnitStartDataSnapshot ReadUnitStartData(
        object rawUnit,
        Dictionary<string, Dictionary<string, MemberAccessor>> accessors)
    {
        var map = accessors["Logger.Battle.UnitStartData"];
        var egoMap = accessors["Logger.Battle.EgoStartData"];

        var rawEgs = ReadSequence(map["egs"].GetValue(rawUnit));
        var egs = new List<EgoStartDataSnapshot>(rawEgs.Count);
        for (var i = 0; i < rawEgs.Count; i++)
        {
            var item = rawEgs[i];
            if (item != null && !IsNullIl2CppPointer(item))
            {
                egs.Add(new EgoStartDataSnapshot(
                    ReadInt(egoMap, item, "id"),
                    ReadInt(egoMap, item, "l")));
            }
        }

        return new UnitStartDataSnapshot(
            ReadInt(map, rawUnit, "pid"),
            ReadInt(map, rawUnit, "l"),
            ReadInt(map, rawUnit, "sl"),
            ReadInt(map, rawUnit, "pn"),
            ReadInt(map, rawUnit, "hp"),
            ReadInt(map, rawUnit, "mp"),
            egs);
    }

    private static TurnLogSetSnapshot ReadTurnLogSet(
        object rawTurn,
        Dictionary<string, Dictionary<string, MemberAccessor>> accessors)
    {
        var map = accessors["Logger.Battle.TurnLogSet"];
        var battlerMap = accessors["Logger.Battle.BattlerModelLog"];
        var buffMap = accessors["Logger.Battle.BuffLog"];
        var skillMap = accessors["Logger.Battle.SkillLog"];
        var dmgMap = accessors["Logger.Battle.DamageLog"];

        var w = ReadInt(map, rawTurn, "w");
        var r = ReadInt(map, rawTurn, "r");

        var rawBa = ReadSequence(map["ba"].GetValue(rawTurn));
        var ba = new List<BattlerModelLogSnapshot>(rawBa.Count);
        for (var i = 0; i < rawBa.Count; i++)
        {
            var bItem = rawBa[i];
            if (bItem == null || IsNullIl2CppPointer(bItem))
            {
                continue;
            }

            var rawBf = ReadSequence(battlerMap["bf"].GetValue(bItem));
            var bf = new List<BuffLogSnapshot>(rawBf.Count);
            for (var j = 0; j < rawBf.Count; j++)
            {
                var bfItem = rawBf[j];
                if (bfItem != null && !IsNullIl2CppPointer(bfItem))
                {
                    bf.Add(new BuffLogSnapshot(
                        ReadInt(buffMap, bfItem, "id"),
                        ReadInt(buffMap, bfItem, "va")));
                }
            }

            ba.Add(new BattlerModelLogSnapshot(
                ReadInt(battlerMap, bItem, "uid"),
                ReadInt(battlerMap, bItem, "id"),
                ReadInt(battlerMap, bItem, "hp"),
                ReadInt(battlerMap, bItem, "mp"),
                bf));
        }

        var rawSk = ReadSequence(map["sk"].GetValue(rawTurn));
        var sk = new List<SkillLogSnapshot>(rawSk.Count);
        for (var i = 0; i < rawSk.Count; i++)
        {
            var sItem = rawSk[i];
            if (sItem != null && !IsNullIl2CppPointer(sItem))
            {
                sk.Add(new SkillLogSnapshot(
                    ReadInt(skillMap, sItem, "uid"),
                    ReadInt(skillMap, sItem, "aid"),
                    ReadInt(skillMap, sItem, "sid"),
                    ReadInt(skillMap, sItem, "ty"),
                    ReadInt(skillMap, sItem, "ta"),
                    ReadInt(skillMap, sItem, "i"),
                    ReadInt(skillMap, sItem, "aw"),
                    ReadInt(skillMap, sItem, "tc")));
            }
        }

        var egs = ReadIntSequence(map["egs"].GetValue(rawTurn));

        var rawDam = ReadSequence(map["dam"].GetValue(rawTurn));
        var dam = new List<DamageLogSnapshot>(rawDam.Count);
        for (var i = 0; i < rawDam.Count; i++)
        {
            var dItem = rawDam[i];
            if (dItem != null && !IsNullIl2CppPointer(dItem))
            {
                dam.Add(new DamageLogSnapshot(
                    ReadInt(dmgMap, dItem, "id1"),
                    ReadInt(dmgMap, dItem, "id2"),
                    ReadInt(dmgMap, dItem, "aid"),
                    ReadInt(dmgMap, dItem, "val"),
                    ReadInt(dmgMap, dItem, "dst"),
                    ReadInt(dmgMap, dItem, "bfk")));
            }
        }

        return new TurnLogSetSnapshot(w, r, ba, sk, egs, dam);
    }
}
