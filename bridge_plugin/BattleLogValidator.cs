using System;
using System.Collections.Generic;
using System.Text;

namespace LimbudBridge;

internal enum InvariantSeverity
{
    PASS,
    WARN,
    FAIL,
}

internal sealed class EgoGiftLogSnapshot
{
    public int Id { get; }
    public int T { get; }
    public int Un { get; }
    public int Ul { get; }

    public EgoGiftLogSnapshot(int id, int t, int un, int ul)
    {
        Id = id;
        T = t;
        Un = un;
        Ul = ul;
    }
}

internal sealed class EgoStartDataSnapshot
{
    public int Id { get; }
    public int L { get; }

    public EgoStartDataSnapshot(int id, int l)
    {
        Id = id;
        L = l;
    }
}

internal sealed class UnitStartDataSnapshot
{
    public int Pid { get; }
    public int L { get; }
    public int Sl { get; }
    public int Pn { get; }
    public int Hp { get; }
    public int Mp { get; }
    public IReadOnlyList<EgoStartDataSnapshot> Egs { get; }

    public UnitStartDataSnapshot(
        int pid,
        int l,
        int sl,
        int pn,
        int hp,
        int mp,
        IReadOnlyList<EgoStartDataSnapshot>? egs)
    {
        Pid = pid;
        L = l;
        Sl = sl;
        Pn = pn;
        Hp = hp;
        Mp = mp;
        Egs = egs ?? Array.Empty<EgoStartDataSnapshot>();
    }
}

internal sealed class BeforeStartLogSnapshot
{
    public int T { get; }
    public int Sid { get; }
    public IReadOnlyList<EgoGiftLogSnapshot> Egi { get; }
    public IReadOnlyList<int> Egs { get; }
    public IReadOnlyList<UnitStartDataSnapshot> Un { get; }
    public int F { get; }

    public BeforeStartLogSnapshot(
        int t,
        int sid,
        IReadOnlyList<EgoGiftLogSnapshot>? egi,
        IReadOnlyList<int>? egs,
        IReadOnlyList<UnitStartDataSnapshot>? un,
        int f)
    {
        T = t;
        Sid = sid;
        Egi = egi ?? Array.Empty<EgoGiftLogSnapshot>();
        Egs = egs ?? Array.Empty<int>();
        Un = un ?? Array.Empty<UnitStartDataSnapshot>();
        F = f;
    }
}

internal sealed class BuffLogSnapshot
{
    public int Id { get; }
    public int Va { get; }

    public BuffLogSnapshot(int id, int va)
    {
        Id = id;
        Va = va;
    }
}

internal sealed class BattlerModelLogSnapshot
{
    public int Uid { get; }
    public int Id { get; }
    public int Hp { get; }
    public int Mp { get; }
    public IReadOnlyList<BuffLogSnapshot> Bf { get; }

    public BattlerModelLogSnapshot(
        int uid,
        int id,
        int hp,
        int mp,
        IReadOnlyList<BuffLogSnapshot>? bf)
    {
        Uid = uid;
        Id = id;
        Hp = hp;
        Mp = mp;
        Bf = bf ?? Array.Empty<BuffLogSnapshot>();
    }
}

internal sealed class SkillLogSnapshot
{
    public int Uid { get; }
    public int Aid { get; }
    public int Sid { get; }
    public int Ty { get; }
    public int Ta { get; }
    public int I { get; }
    public int Aw { get; }
    public int Tc { get; }

    public SkillLogSnapshot(int uid, int aid, int sid, int ty, int ta, int i, int aw, int tc)
    {
        Uid = uid;
        Aid = aid;
        Sid = sid;
        Ty = ty;
        Ta = ta;
        I = i;
        Aw = aw;
        Tc = tc;
    }
}

internal sealed class DamageLogSnapshot
{
    public int Id1 { get; }
    public int Id2 { get; }
    public int Aid { get; }
    public int Val { get; }
    public int Dst { get; }
    public int Bfk { get; }

    public DamageLogSnapshot(int id1, int id2, int aid, int val, int dst, int bfk)
    {
        Id1 = id1;
        Id2 = id2;
        Aid = aid;
        Val = val;
        Dst = dst;
        Bfk = bfk;
    }
}

internal sealed class TurnLogSetSnapshot
{
    public int W { get; }
    public int R { get; }
    public IReadOnlyList<BattlerModelLogSnapshot> Ba { get; }
    public IReadOnlyList<SkillLogSnapshot> Sk { get; }
    public IReadOnlyList<int> Egs { get; }
    public IReadOnlyList<DamageLogSnapshot> Dam { get; }

    public TurnLogSetSnapshot(
        int w,
        int r,
        IReadOnlyList<BattlerModelLogSnapshot>? ba,
        IReadOnlyList<SkillLogSnapshot>? sk,
        IReadOnlyList<int>? egs,
        IReadOnlyList<DamageLogSnapshot>? dam)
    {
        W = w;
        R = r;
        Ba = ba ?? Array.Empty<BattlerModelLogSnapshot>();
        Sk = sk ?? Array.Empty<SkillLogSnapshot>();
        Egs = egs ?? Array.Empty<int>();
        Dam = dam ?? Array.Empty<DamageLogSnapshot>();
    }
}

internal sealed class BattleLogSetSnapshot
{
    public int V { get; }
    public BeforeStartLogSnapshot Before { get; }
    public IReadOnlyList<TurnLogSetSnapshot> Logs { get; }

    public BattleLogSetSnapshot(
        int v,
        BeforeStartLogSnapshot? before,
        IReadOnlyList<TurnLogSetSnapshot>? logs)
    {
        V = v;
        Before = before ?? new BeforeStartLogSnapshot(0, 0, null, null, null, 0);
        Logs = logs ?? Array.Empty<TurnLogSetSnapshot>();
    }
}

internal sealed class BattleLogEnvelopeSnapshot
{
    public string Type { get; }
    public string Uuid { get; }
    public int Platform { get; }
    public int? PacketId { get; }
    public long? RequestDateMs { get; }
    public long? BattleStartMs { get; }

    public BattleLogEnvelopeSnapshot(
        string type,
        string uuid,
        int platform,
        int? packetId = null,
        long? requestDateMs = null,
        long? battleStartMs = null)
    {
        Type = type ?? string.Empty;
        Uuid = uuid ?? string.Empty;
        Platform = platform;
        PacketId = packetId;
        RequestDateMs = requestDateMs;
        BattleStartMs = battleStartMs;
    }
}

internal sealed class BattleLogValidationConfig
{
    private static readonly IReadOnlySet<int> DefaultValidDamageSourceTypes =
        new HashSet<int> { 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 };

    public static BattleLogValidationConfig Default { get; } = new();

    public int MinMp { get; }
    public int MaxMp { get; }
    public int MinDamageValue { get; }
    public int WarnSingleHitDamage { get; }
    public int MaxSingleHitDamage { get; }
    public double MaxSingleHitToLevelRatio { get; }
    public IReadOnlySet<int> ValidDamageSourceTypes { get; }
    public int ExpectedEgoStockLen { get; }
    public int MaxEgoStockValue { get; }
    public int MaxEgoStockDeltaPerTurn { get; }
    public int MaxMpDeltaPerRound { get; }
    public bool AllowUnloggedHpHeal { get; }
    public double MinSecondsPerRound { get; }
    public double WarnSecondsPerRound { get; }

    public BattleLogValidationConfig(
        int minMp = -45,
        int maxMp = 45,
        int minDamageValue = 0,
        int warnSingleHitDamage = 2500,
        int maxSingleHitDamage = 10000,
        double maxSingleHitToLevelRatio = 150.0,
        IReadOnlySet<int>? validDamageSourceTypes = null,
        int expectedEgoStockLen = 7,
        int maxEgoStockValue = 999,
        int maxEgoStockDeltaPerTurn = 30,
        int maxMpDeltaPerRound = 45,
        bool allowUnloggedHpHeal = false,
        double minSecondsPerRound = 2.0,
        double warnSecondsPerRound = 5.0)
    {
        MinMp = minMp;
        MaxMp = maxMp;
        MinDamageValue = minDamageValue;
        WarnSingleHitDamage = warnSingleHitDamage;
        MaxSingleHitDamage = maxSingleHitDamage;
        MaxSingleHitToLevelRatio = maxSingleHitToLevelRatio;
        ValidDamageSourceTypes = validDamageSourceTypes ?? DefaultValidDamageSourceTypes;
        ExpectedEgoStockLen = expectedEgoStockLen;
        MaxEgoStockValue = maxEgoStockValue;
        MaxEgoStockDeltaPerTurn = maxEgoStockDeltaPerTurn;
        MaxMpDeltaPerRound = maxMpDeltaPerRound;
        AllowUnloggedHpHeal = allowUnloggedHpHeal;
        MinSecondsPerRound = minSecondsPerRound;
        WarnSecondsPerRound = warnSecondsPerRound;
    }
}

internal sealed class InvariantCheckResult
{
    public int InvariantId { get; }
    public string Name { get; }
    public InvariantSeverity Status { get; }
    public IReadOnlyList<string> Details { get; }

    public InvariantCheckResult(
        int invariantId,
        string name,
        InvariantSeverity status,
        IReadOnlyList<string>? details = null)
    {
        InvariantId = invariantId;
        Name = name;
        Status = status;
        Details = details ?? Array.Empty<string>();
    }
}

internal sealed class BattleLogValidationReport
{
    public IReadOnlyList<InvariantCheckResult> Results { get; }
    public InvariantSeverity Status { get; }
    public bool Passed { get; }
    public bool HasWarnings { get; }

    public BattleLogValidationReport(IReadOnlyList<InvariantCheckResult> results)
    {
        Results = results ?? Array.Empty<InvariantCheckResult>();

        var overall = InvariantSeverity.PASS;
        var hasFail = false;
        var hasWarn = false;

        for (var i = 0; i < Results.Count; i++)
        {
            var s = Results[i].Status;
            if (s == InvariantSeverity.FAIL)
            {
                hasFail = true;
                overall = InvariantSeverity.FAIL;
            }
            else if (s == InvariantSeverity.WARN)
            {
                hasWarn = true;
                if (!hasFail)
                {
                    overall = InvariantSeverity.WARN;
                }
            }
        }

        Status = overall;
        Passed = !hasFail;
        HasWarnings = hasWarn;
    }

    public string FormatSummary()
    {
        var sb = new StringBuilder();
        sb.Append($"ValidationReport [{Status}]");
        for (var i = 0; i < Results.Count; i++)
        {
            var item = Results[i];
            sb.AppendLine();
            sb.Append($"  [{item.Status}] #{item.InvariantId} {item.Name}");
            if (item.Details.Count > 0)
            {
                sb.Append(" — ");
                sb.Append(string.Join("; ", item.Details));
            }
        }

        return sb.ToString();
    }
}

/// <summary>
/// Pure read-only C# port of the canonical 7 battle-log invariants from
/// src/limbud_assist/battle_log/validator.py. Zero mutation, zero game dependencies.
/// </summary>
internal static class BattleLogValidator
{
    public static BattleLogValidationReport Validate(
        BattleLogSetSnapshot logSet,
        BattleLogEnvelopeSnapshot? envelope = null,
        BattleLogValidationConfig? config = null)
    {
        if (logSet == null)
        {
            throw new ArgumentNullException(nameof(logSet));
        }

        var cfg = config ?? BattleLogValidationConfig.Default;
        var (matchedPlayers, unmatchedPlayers) = MatchStartUnits(logSet);

        var results = new InvariantCheckResult[]
        {
            CheckHpMpReconciliation(logSet, matchedPlayers, unmatchedPlayers, cfg),
            CheckPerRoundMonotonicity(logSet, cfg),
            CheckUidRosterStability(logSet, matchedPlayers),
            CheckSequentialRoundWaveCounters(logSet),
            CheckEgoStockConsistency(logSet, cfg),
            CheckPlausibilityBoundaries(logSet, matchedPlayers, cfg),
            CheckEnvelopeCoherence(logSet, envelope, cfg),
        };

        return new BattleLogValidationReport(results);
    }

    private static InvariantSeverity MergeStatus(InvariantSeverity current, InvariantSeverity candidate)
    {
        if (current == InvariantSeverity.FAIL || candidate == InvariantSeverity.FAIL)
        {
            return InvariantSeverity.FAIL;
        }

        if (current == InvariantSeverity.WARN || candidate == InvariantSeverity.WARN)
        {
            return InvariantSeverity.WARN;
        }

        return InvariantSeverity.PASS;
    }

    private static (Dictionary<int, UnitStartDataSnapshot> Matched, List<UnitStartDataSnapshot> Unmatched)
        MatchStartUnits(BattleLogSetSnapshot logSet)
    {
        var matched = new Dictionary<int, UnitStartDataSnapshot>();
        var unmatched = new List<UnitStartDataSnapshot>();

        if (logSet.Logs.Count == 0)
        {
            for (var i = 0; i < logSet.Before.Un.Count; i++)
            {
                unmatched.Add(logSet.Before.Un[i]);
            }

            return (matched, unmatched);
        }

        var byId = new Dictionary<int, Queue<BattlerModelLogSnapshot>>();
        var turn0Ba = logSet.Logs[0].Ba;
        for (var i = 0; i < turn0Ba.Count; i++)
        {
            var battler = turn0Ba[i];
            if (!byId.TryGetValue(battler.Id, out var queue))
            {
                queue = new Queue<BattlerModelLogSnapshot>();
                byId[battler.Id] = queue;
            }

            queue.Enqueue(battler);
        }

        var beforeUn = logSet.Before.Un;
        for (var i = 0; i < beforeUn.Count; i++)
        {
            var unit = beforeUn[i];
            if (byId.TryGetValue(unit.Pid, out var queue) && queue.Count > 0)
            {
                var battler = queue.Dequeue();
                matched[battler.Uid] = unit;
            }
            else
            {
                unmatched.Add(unit);
            }
        }

        return (matched, unmatched);
    }

    private static Dictionary<int, int> SumPositiveDamageByTarget(IReadOnlyList<DamageLogSnapshot> damages)
    {
        var totals = new Dictionary<int, int>();
        for (var i = 0; i < damages.Count; i++)
        {
            var dmg = damages[i];
            if (dmg.Val > 0)
            {
                totals.TryGetValue(dmg.Id2, out var existing);
                totals[dmg.Id2] = existing + dmg.Val;
            }
        }

        return totals;
    }

    private static int SumPositiveDamageForTargetRange(
        IReadOnlyList<TurnLogSetSnapshot> logs,
        int startTurnInclusive,
        int endTurnExclusive,
        int targetUid)
    {
        var total = 0;
        for (var t = startTurnInclusive; t < endTurnExclusive; t++)
        {
            var damages = logs[t].Dam;
            for (var d = 0; d < damages.Count; d++)
            {
                var dmg = damages[d];
                if (dmg.Id2 == targetUid && dmg.Val > 0)
                {
                    total += dmg.Val;
                }
            }
        }

        return total;
    }

    private static Dictionary<int, BattlerModelLogSnapshot> IndexBattlersByUid(
        IReadOnlyList<BattlerModelLogSnapshot> battlers)
    {
        var map = new Dictionary<int, BattlerModelLogSnapshot>(battlers.Count);
        for (var i = 0; i < battlers.Count; i++)
        {
            var b = battlers[i];
            map[b.Uid] = b;
        }

        return map;
    }

    private static InvariantCheckResult CheckHpMpReconciliation(
        BattleLogSetSnapshot logSet,
        Dictionary<int, UnitStartDataSnapshot> matchedPlayers,
        List<UnitStartDataSnapshot> unmatchedPlayers,
        BattleLogValidationConfig cfg)
    {
        const string name = "hp_mp_reconciliation";
        if (logSet.Logs.Count == 0)
        {
            return new InvariantCheckResult(1, name, InvariantSeverity.PASS, new[] { "No turn logs present." });
        }

        var status = InvariantSeverity.PASS;
        var details = new List<string>();

        for (var i = 0; i < unmatchedPlayers.Count; i++)
        {
            var unit = unmatchedPlayers[i];
            status = InvariantSeverity.FAIL;
            details.Add($"UnitStartData pid={unit.Pid} has no matching battler in turn 0 ba");
        }

        var turn0ByUid = IndexBattlersByUid(logSet.Logs[0].Ba);
        foreach (var kvp in matchedPlayers)
        {
            var uid = kvp.Key;
            var startUnit = kvp.Value;
            var b0 = turn0ByUid[uid];
            if (b0.Hp != startUnit.Hp || b0.Mp != startUnit.Mp)
            {
                status = InvariantSeverity.FAIL;
                details.Add(
                    $"Turn 0 battler uid={uid} (id={b0.Id}) mismatch vs before.un: " +
                    $"got (hp={b0.Hp}, mp={b0.Mp}), expected (hp={startUnit.Hp}, mp={startUnit.Mp})");
            }
        }

        for (var tIdx = 0; tIdx < logSet.Logs.Count; tIdx++)
        {
            var ba = logSet.Logs[tIdx].Ba;
            for (var bIdx = 0; bIdx < ba.Count; bIdx++)
            {
                var b = ba[bIdx];
                if (b.Hp < 0)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add($"Turn {tIdx} uid={b.Uid}: negative hp={b.Hp}");
                }

                if (b.Mp < cfg.MinMp || b.Mp > cfg.MaxMp)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add($"Turn {tIdx} uid={b.Uid}: mp={b.Mp} outside [{cfg.MinMp}, {cfg.MaxMp}]");
                }
            }
        }

        var unloggedHealUids = new HashSet<int>();
        var firstSeen = new Dictionary<int, (int TurnIdx, int Hp)>();
        var lastSeen = new Dictionary<int, (int TurnIdx, int Hp)>();

        for (var tIdx = 0; tIdx < logSet.Logs.Count; tIdx++)
        {
            var ba = logSet.Logs[tIdx].Ba;
            for (var bIdx = 0; bIdx < ba.Count; bIdx++)
            {
                var b = ba[bIdx];
                if (!firstSeen.ContainsKey(b.Uid))
                {
                    var startHp = tIdx == 0 && matchedPlayers.TryGetValue(b.Uid, out var startUnit)
                        ? startUnit.Hp
                        : b.Hp;
                    firstSeen[b.Uid] = (tIdx, startHp);
                }

                lastSeen[b.Uid] = (tIdx, b.Hp);
            }
        }

        for (var tIdx = 0; tIdx < logSet.Logs.Count - 1; tIdx++)
        {
            var currTurn = logSet.Logs[tIdx];
            var nextTurn = logSet.Logs[tIdx + 1];
            var nextByUid = IndexBattlersByUid(nextTurn.Ba);
            var dmgByTarget = SumPositiveDamageByTarget(currTurn.Dam);

            for (var bIdx = 0; bIdx < currTurn.Ba.Count; bIdx++)
            {
                var prevB = currTurn.Ba[bIdx];
                if (!nextByUid.TryGetValue(prevB.Uid, out var nextB))
                {
                    continue;
                }

                dmgByTarget.TryGetValue(prevB.Uid, out var turnDmg);
                if (nextB.Hp > 0)
                {
                    if (nextB.Hp > prevB.Hp)
                    {
                        unloggedHealUids.Add(prevB.Uid);
                        if (cfg.AllowUnloggedHpHeal)
                        {
                            status = MergeStatus(status, InvariantSeverity.WARN);
                            details.Add(
                                $"Turn {tIdx}->{tIdx + 1} uid={prevB.Uid}: unlogged HP heal {prevB.Hp}->{nextB.Hp}");
                        }
                        else
                        {
                            status = InvariantSeverity.FAIL;
                            details.Add(
                                $"Turn {tIdx}->{tIdx + 1} uid={prevB.Uid}: unlogged HP increase {prevB.Hp}->{nextB.Hp}");
                        }
                    }
                    else if (prevB.Hp - turnDmg != nextB.Hp)
                    {
                        status = InvariantSeverity.FAIL;
                        details.Add(
                            $"Turn {tIdx}->{tIdx + 1} uid={prevB.Uid}: " +
                            $"prev_hp({prevB.Hp}) - turn_dmg({turnDmg}) != next_hp({nextB.Hp})");
                    }
                }
                else
                {
                    if (prevB.Hp > 0 && prevB.Hp - turnDmg > 0)
                    {
                        status = InvariantSeverity.FAIL;
                        details.Add(
                            $"Turn {tIdx}->{tIdx + 1} uid={prevB.Uid}: " +
                            $"died from hp={prevB.Hp} with insufficient turn_dmg={turnDmg}");
                    }
                }
            }
        }

        foreach (var kvp in firstSeen)
        {
            var uid = kvp.Key;
            var (tStart, startHp) = kvp.Value;
            var (tEnd, endHp) = lastSeen[uid];
            var cumDmg = SumPositiveDamageForTargetRange(logSet.Logs, tStart, tEnd, uid);

            if (endHp > 0)
            {
                if (startHp - cumDmg != endHp)
                {
                    if (endHp > startHp - cumDmg && cfg.AllowUnloggedHpHeal && unloggedHealUids.Contains(uid))
                    {
                        status = MergeStatus(status, InvariantSeverity.WARN);
                    }
                    else
                    {
                        status = InvariantSeverity.FAIL;
                        details.Add(
                            $"End-state uid={uid}: start_hp({startHp}) - cumulative_dmg({cumDmg}) != end_hp({endHp})");
                    }
                }
            }
            else
            {
                if (startHp - cumDmg > 0)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add(
                        $"End-state uid={uid}: dead at end_hp=0 with start_hp({startHp}) - cumulative_dmg({cumDmg}) > 0");
                }
            }
        }

        return new InvariantCheckResult(1, name, status, details);
    }

    private static InvariantCheckResult CheckPerRoundMonotonicity(
        BattleLogSetSnapshot logSet,
        BattleLogValidationConfig cfg)
    {
        const string name = "per_round_monotonicity";
        if (logSet.Logs.Count == 0)
        {
            return new InvariantCheckResult(2, name, InvariantSeverity.PASS, new[] { "No turn logs present." });
        }

        var status = InvariantSeverity.PASS;
        var details = new List<string>();

        for (var tIdx = 0; tIdx < logSet.Logs.Count; tIdx++)
        {
            var ba = logSet.Logs[tIdx].Ba;
            for (var bIdx = 0; bIdx < ba.Count; bIdx++)
            {
                var b = ba[bIdx];
                if (b.Mp < cfg.MinMp || b.Mp > cfg.MaxMp)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add($"Turn {tIdx} uid={b.Uid}: mp={b.Mp} outside [{cfg.MinMp}, {cfg.MaxMp}]");
                }
            }
        }

        for (var tIdx = 0; tIdx < logSet.Logs.Count - 1; tIdx++)
        {
            var currTurn = logSet.Logs[tIdx];
            var nextTurn = logSet.Logs[tIdx + 1];
            var nextByUid = IndexBattlersByUid(nextTurn.Ba);
            var dmgByTarget = SumPositiveDamageByTarget(currTurn.Dam);

            for (var bIdx = 0; bIdx < currTurn.Ba.Count; bIdx++)
            {
                var prevB = currTurn.Ba[bIdx];
                if (!nextByUid.TryGetValue(prevB.Uid, out var nextB))
                {
                    continue;
                }

                if (prevB.Hp == 0)
                {
                    if (nextB.Hp != 0)
                    {
                        status = InvariantSeverity.FAIL;
                        details.Add($"Turn {tIdx}->{tIdx + 1} uid={prevB.Uid}: unlogged resurrection 0->{nextB.Hp}");
                    }

                    if (nextB.Mp > prevB.Mp)
                    {
                        status = InvariantSeverity.FAIL;
                        details.Add($"Turn {tIdx}->{tIdx + 1} uid={prevB.Uid}: dead unit gained MP {prevB.Mp}->{nextB.Mp}");
                    }
                }
                else
                {
                    if (nextB.Hp < prevB.Hp)
                    {
                        dmgByTarget.TryGetValue(prevB.Uid, out var turnDmg);
                        var hpDrop = prevB.Hp - nextB.Hp;
                        if (turnDmg < hpDrop)
                        {
                            status = InvariantSeverity.FAIL;
                            details.Add(
                                $"Turn {tIdx}->{tIdx + 1} uid={prevB.Uid}: " +
                                $"HP dropped by {hpDrop} with only {turnDmg} logged damage");
                        }
                    }
                    else if (nextB.Hp > prevB.Hp)
                    {
                        if (cfg.AllowUnloggedHpHeal)
                        {
                            status = MergeStatus(status, InvariantSeverity.WARN);
                            details.Add(
                                $"Turn {tIdx}->{tIdx + 1} uid={prevB.Uid}: unlogged HP heal {prevB.Hp}->{nextB.Hp}");
                        }
                        else
                        {
                            status = InvariantSeverity.FAIL;
                            details.Add(
                                $"Turn {tIdx}->{tIdx + 1} uid={prevB.Uid}: unlogged HP increase {prevB.Hp}->{nextB.Hp}");
                        }
                    }
                }

                var mpDelta = Math.Abs(nextB.Mp - prevB.Mp);
                if (mpDelta > cfg.MaxMpDeltaPerRound)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add(
                        $"Turn {tIdx}->{tIdx + 1} uid={prevB.Uid}: " +
                        $"MP delta {mpDelta} exceeds max_mp_delta_per_round={cfg.MaxMpDeltaPerRound}");
                }
            }
        }

        return new InvariantCheckResult(2, name, status, details);
    }

    private static InvariantCheckResult CheckUidRosterStability(
        BattleLogSetSnapshot logSet,
        Dictionary<int, UnitStartDataSnapshot> matchedPlayers)
    {
        const string name = "uid_roster_stability";
        if (logSet.Logs.Count == 0)
        {
            return new InvariantCheckResult(3, name, InvariantSeverity.PASS, new[] { "No turn logs present." });
        }

        var status = InvariantSeverity.PASS;
        var details = new List<string>();

        var uidToId = new Dictionary<int, int>();
        var firstPositiveHp = new Dictionary<int, (int TurnIdx, int Hp)>();
        var playerUids = new List<int>(matchedPlayers.Keys);

        for (var tIdx = 0; tIdx < logSet.Logs.Count; tIdx++)
        {
            var turn = logSet.Logs[tIdx];
            var seenInTurn = new HashSet<int>();

            for (var bIdx = 0; bIdx < turn.Ba.Count; bIdx++)
            {
                var b = turn.Ba[bIdx];
                if (!seenInTurn.Add(b.Uid))
                {
                    status = InvariantSeverity.FAIL;
                    details.Add($"Turn {tIdx}: duplicate uid={b.Uid} in ba");
                }

                if (uidToId.TryGetValue(b.Uid, out var existingId))
                {
                    if (existingId != b.Id)
                    {
                        status = InvariantSeverity.FAIL;
                        details.Add($"Turn {tIdx} uid={b.Uid}: unit id changed {existingId}->{b.Id}");
                    }
                }
                else
                {
                    uidToId[b.Uid] = b.Id;
                }

                if (b.Hp > 0 && !firstPositiveHp.ContainsKey(b.Uid))
                {
                    firstPositiveHp[b.Uid] = (tIdx, b.Hp);
                }
                else if (b.Hp == 0 && firstPositiveHp.TryGetValue(b.Uid, out var firstPos))
                {
                    var cumDmg = SumPositiveDamageForTargetRange(logSet.Logs, firstPos.TurnIdx, tIdx, b.Uid);
                    if (cumDmg < firstPos.Hp)
                    {
                        status = InvariantSeverity.FAIL;
                        details.Add(
                            $"Turn {tIdx} uid={b.Uid}: at hp=0 without lethal cumulative damage " +
                            $"({cumDmg} < {firstPos.Hp})");
                    }
                }
            }

            if (tIdx > 0)
            {
                var prevTurn = logSet.Logs[tIdx - 1];
                if (turn.W == prevTurn.W)
                {
                    var missingMidWave = new SortedSet<int>();
                    for (var i = 0; i < prevTurn.Ba.Count; i++)
                    {
                        var uid = prevTurn.Ba[i].Uid;
                        if (!seenInTurn.Contains(uid))
                        {
                            missingMidWave.Add(uid);
                        }
                    }

                    if (missingMidWave.Count > 0)
                    {
                        status = InvariantSeverity.FAIL;
                        details.Add(
                            $"Turn {tIdx} (wave {turn.W}): units vanished mid-wave [{string.Join(", ", missingMidWave)}]");
                    }
                }
                else
                {
                    var missingPlayers = new SortedSet<int>();
                    for (var i = 0; i < playerUids.Count; i++)
                    {
                        var uid = playerUids[i];
                        if (!seenInTurn.Contains(uid))
                        {
                            missingPlayers.Add(uid);
                        }
                    }

                    if (missingPlayers.Count > 0)
                    {
                        status = InvariantSeverity.FAIL;
                        details.Add(
                            $"Turn {tIdx} (wave {turn.W}): player uids missing across wave transition [{string.Join(", ", missingPlayers)}]");
                    }
                }
            }

            for (var dIdx = 0; dIdx < turn.Dam.Count; dIdx++)
            {
                var dmg = turn.Dam[dIdx];
                if (!seenInTurn.Contains(dmg.Id2))
                {
                    status = InvariantSeverity.FAIL;
                    details.Add($"Turn {tIdx} dam[{dIdx}]: target id2={dmg.Id2} not in turn ba");
                }
            }

            for (var sIdx = 0; sIdx < turn.Sk.Count; sIdx++)
            {
                var skill = turn.Sk[sIdx];
                if (!seenInTurn.Contains(skill.Uid))
                {
                    status = InvariantSeverity.FAIL;
                    details.Add($"Turn {tIdx} sk[{sIdx}]: uid={skill.Uid} not in turn ba");
                }
            }
        }

        return new InvariantCheckResult(3, name, status, details);
    }

    private static InvariantCheckResult CheckSequentialRoundWaveCounters(BattleLogSetSnapshot logSet)
    {
        const string name = "sequential_round_wave_counters";
        if (logSet.Logs.Count == 0)
        {
            return new InvariantCheckResult(4, name, InvariantSeverity.FAIL, new[] { "BattleLogSet.logs is empty." });
        }

        var status = InvariantSeverity.PASS;
        var details = new List<string>();

        var first = logSet.Logs[0];
        if (first.W != 1 || first.R != 1)
        {
            status = InvariantSeverity.FAIL;
            details.Add($"First turn must start at (w=1, r=1), got (w={first.W}, r={first.R})");
        }

        for (var tIdx = 1; tIdx < logSet.Logs.Count; tIdx++)
        {
            var prev = logSet.Logs[tIdx - 1];
            var curr = logSet.Logs[tIdx];

            if (curr.W == prev.W)
            {
                if (curr.R != prev.R + 1)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add($"Turn {tIdx}: same wave w={curr.W} requires r={prev.R + 1}, got r={curr.R}");
                }
            }
            else if (curr.W == prev.W + 1)
            {
                if (curr.R != prev.R + 1 && curr.R != 1)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add(
                        $"Turn {tIdx}: wave transition {prev.W}->{curr.W} requires r={prev.R + 1} or r=1, got r={curr.R}");
                }
            }
            else
            {
                status = InvariantSeverity.FAIL;
                details.Add($"Turn {tIdx}: invalid wave transition w={prev.W}->{curr.W}");
            }
        }

        return new InvariantCheckResult(4, name, status, details);
    }

    private static long SumInts(IReadOnlyList<int> values)
    {
        long total = 0;
        for (var i = 0; i < values.Count; i++)
        {
            total += values[i];
        }

        return total;
    }

    private static InvariantCheckResult CheckEgoStockConsistency(
        BattleLogSetSnapshot logSet,
        BattleLogValidationConfig cfg)
    {
        const string name = "ego_stock_consistency";
        var status = InvariantSeverity.PASS;
        var details = new List<string>();

        var beforeEgs = logSet.Before.Egs;
        if (beforeEgs.Count != cfg.ExpectedEgoStockLen)
        {
            status = InvariantSeverity.FAIL;
            details.Add($"before.egs length {beforeEgs.Count} != expected {cfg.ExpectedEgoStockLen}");
        }

        for (var sinIdx = 0; sinIdx < beforeEgs.Count; sinIdx++)
        {
            var val = beforeEgs[sinIdx];
            if (val < 0 || val > cfg.MaxEgoStockValue)
            {
                status = InvariantSeverity.FAIL;
                details.Add($"before.egs[{sinIdx}]={val} outside [0, {cfg.MaxEgoStockValue}]");
            }
        }

        for (var tIdx = 0; tIdx < logSet.Logs.Count; tIdx++)
        {
            var turn = logSet.Logs[tIdx];
            if (turn.Egs.Count != beforeEgs.Count)
            {
                status = InvariantSeverity.FAIL;
                details.Add($"Turn {tIdx} egs length {turn.Egs.Count} != before.egs length {beforeEgs.Count}");
            }

            for (var sinIdx = 0; sinIdx < turn.Egs.Count; sinIdx++)
            {
                var val = turn.Egs[sinIdx];
                if (val < 0 || val > cfg.MaxEgoStockValue)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add($"Turn {tIdx} egs[{sinIdx}]={val} outside [0, {cfg.MaxEgoStockValue}]");
                }
            }

            var prevEgs = tIdx == 0 ? beforeEgs : logSet.Logs[tIdx - 1].Egs;
            if (turn.Egs.Count == prevEgs.Count)
            {
                for (var sinIdx = 0; sinIdx < turn.Egs.Count; sinIdx++)
                {
                    var delta = Math.Abs(turn.Egs[sinIdx] - prevEgs[sinIdx]);
                    if (delta > cfg.MaxEgoStockDeltaPerTurn)
                    {
                        status = InvariantSeverity.FAIL;
                        details.Add(
                            $"Turn {tIdx} egs[{sinIdx}]: delta {delta} exceeds " +
                            $"max_ego_stock_delta_per_turn={cfg.MaxEgoStockDeltaPerTurn}");
                    }
                }
            }

            var prevSum = SumInts(prevEgs);
            var currSum = SumInts(turn.Egs);
            if (currSum > prevSum && turn.Sk.Count == 0)
            {
                status = InvariantSeverity.FAIL;
                details.Add(
                    $"Turn {tIdx}: total ego stock increased ({prevSum}->{currSum}) with empty skill list");
            }
        }

        return new InvariantCheckResult(5, name, status, details);
    }

    private static InvariantCheckResult CheckPlausibilityBoundaries(
        BattleLogSetSnapshot logSet,
        Dictionary<int, UnitStartDataSnapshot> matchedPlayers,
        BattleLogValidationConfig cfg)
    {
        const string name = "plausibility_boundaries";
        var status = InvariantSeverity.PASS;
        var details = new List<string>();

        var beforeUn = logSet.Before.Un;
        for (var uIdx = 0; uIdx < beforeUn.Count; uIdx++)
        {
            var unit = beforeUn[uIdx];
            if (unit.L < 1)
            {
                status = InvariantSeverity.FAIL;
                details.Add($"before.un[{uIdx}] pid={unit.Pid}: level l={unit.L} < 1");
            }

            if (unit.Hp <= 0)
            {
                status = InvariantSeverity.FAIL;
                details.Add($"before.un[{uIdx}] pid={unit.Pid}: hp={unit.Hp} <= 0");
            }

            if (unit.Mp < cfg.MinMp || unit.Mp > cfg.MaxMp)
            {
                status = InvariantSeverity.FAIL;
                details.Add($"before.un[{uIdx}] pid={unit.Pid}: mp={unit.Mp} outside [{cfg.MinMp}, {cfg.MaxMp}]");
            }
        }

        var playerLevels = new Dictionary<int, int>(matchedPlayers.Count);
        foreach (var kvp in matchedPlayers)
        {
            playerLevels[kvp.Key] = kvp.Value.L;
        }

        for (var tIdx = 0; tIdx < logSet.Logs.Count; tIdx++)
        {
            var turn = logSet.Logs[tIdx];

            for (var bIdx = 0; bIdx < turn.Ba.Count; bIdx++)
            {
                var b = turn.Ba[bIdx];
                if (b.Hp < 0)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add($"Turn {tIdx} uid={b.Uid}: negative hp={b.Hp}");
                }

                if (b.Mp < cfg.MinMp || b.Mp > cfg.MaxMp)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add($"Turn {tIdx} uid={b.Uid}: mp={b.Mp} outside [{cfg.MinMp}, {cfg.MaxMp}]");
                }
            }

            for (var dIdx = 0; dIdx < turn.Dam.Count; dIdx++)
            {
                var dmg = turn.Dam[dIdx];
                if (dmg.Val < cfg.MinDamageValue)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add(
                        $"Turn {tIdx} dam[{dIdx}]: val={dmg.Val} < min_damage_value={cfg.MinDamageValue}");
                }

                if (!cfg.ValidDamageSourceTypes.Contains(dmg.Dst))
                {
                    status = InvariantSeverity.FAIL;
                    details.Add($"Turn {tIdx} dam[{dIdx}]: invalid dst={dmg.Dst}");
                }

                if (dmg.Val > cfg.MaxSingleHitDamage)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add(
                        $"Turn {tIdx} dam[{dIdx}]: val={dmg.Val} exceeds max_single_hit_damage={cfg.MaxSingleHitDamage}");
                }
                else if (dmg.Val > cfg.WarnSingleHitDamage)
                {
                    status = MergeStatus(status, InvariantSeverity.WARN);
                    details.Add(
                        $"Turn {tIdx} dam[{dIdx}]: val={dmg.Val} exceeds warn_single_hit_damage={cfg.WarnSingleHitDamage}");
                }

                if (playerLevels.TryGetValue(dmg.Id1, out var attackerLevel) && attackerLevel >= 1)
                {
                    var levelCap = Math.Max(
                        cfg.WarnSingleHitDamage,
                        (int)(attackerLevel * cfg.MaxSingleHitToLevelRatio));
                    if (dmg.Val > levelCap)
                    {
                        status = InvariantSeverity.FAIL;
                        details.Add(
                            $"Turn {tIdx} dam[{dIdx}]: val={dmg.Val} exceeds level-scaled cap " +
                            $"{levelCap} for attacker uid={dmg.Id1} (level={attackerLevel})");
                    }
                }
            }
        }

        return new InvariantCheckResult(6, name, status, details);
    }

    private static bool IsCanonicalUuid(string? rawUuid)
    {
        if (string.IsNullOrEmpty(rawUuid))
        {
            return false;
        }

        return Guid.TryParseExact(rawUuid, "D", out var parsed)
            && string.Equals(parsed.ToString("D"), rawUuid.ToLowerInvariant(), StringComparison.Ordinal);
    }

    private static InvariantCheckResult CheckEnvelopeCoherence(
        BattleLogSetSnapshot logSet,
        BattleLogEnvelopeSnapshot? envelope,
        BattleLogValidationConfig cfg)
    {
        const string name = "envelope_coherence";
        if (envelope == null)
        {
            return new InvariantCheckResult(
                7,
                name,
                InvariantSeverity.WARN,
                new[] { "Envelope metadata was not supplied; cadence and packet checks skipped." });
        }

        var status = InvariantSeverity.PASS;
        var details = new List<string>();

        if (!IsCanonicalUuid(envelope.Uuid))
        {
            status = InvariantSeverity.FAIL;
            details.Add($"Invalid canonical UUID: '{envelope.Uuid}'");
        }

        if (string.IsNullOrWhiteSpace(envelope.Type))
        {
            status = InvariantSeverity.FAIL;
            details.Add("Envelope type must be non-empty");
        }

        if (envelope.Platform < 0)
        {
            status = InvariantSeverity.FAIL;
            details.Add($"Envelope platform={envelope.Platform} must be >= 0");
        }

        if (envelope.PacketId.HasValue && envelope.PacketId.Value <= 0)
        {
            status = InvariantSeverity.FAIL;
            details.Add($"Envelope packet_id={envelope.PacketId.Value} must be > 0");
        }

        if (envelope.BattleStartMs.HasValue && envelope.RequestDateMs.HasValue)
        {
            if (envelope.RequestDateMs.Value < envelope.BattleStartMs.Value)
            {
                status = InvariantSeverity.FAIL;
                details.Add(
                    $"request_date_ms({envelope.RequestDateMs.Value}) < battle_start_ms({envelope.BattleStartMs.Value})");
            }
            else
            {
                var durationSec = (envelope.RequestDateMs.Value - envelope.BattleStartMs.Value) / 1000.0;
                var secPerRound = durationSec / Math.Max(1, logSet.Logs.Count);
                if (secPerRound < cfg.MinSecondsPerRound)
                {
                    status = InvariantSeverity.FAIL;
                    details.Add(
                        $"sec_per_round={secPerRound:F2}s < min_seconds_per_round={cfg.MinSecondsPerRound:F2}s");
                }
                else if (secPerRound < cfg.WarnSecondsPerRound)
                {
                    status = MergeStatus(status, InvariantSeverity.WARN);
                    details.Add(
                        $"sec_per_round={secPerRound:F2}s < warn_seconds_per_round={cfg.WarnSecondsPerRound:F2}s");
                }
            }
        }

        return new InvariantCheckResult(7, name, status, details);
    }
}
