using System;
using System.Collections.Generic;
using System.Text.Json;

namespace LimbudBridge;

internal sealed class StaticDataService
{
    public byte[] CaptureMirrorStaticJson()
    {
        return JsonWriterHelpers.BuildJson(writer =>
        {
            writer.WriteStartObject();
            try
            {
                var sdm = global::StaticDataManager._instance;
                if (sdm == null)
                {
                    writer.WriteBoolean("available", false);
                    writer.WriteString("reason", "StaticDataManager not initialized");
                    writer.WriteEndObject();
                    return;
                }

                writer.WriteBoolean("available", true);
                writer.WriteString("timestampUtc", DateTime.UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ"));

                var common = sdm._mirrorDungeonCommon;
                writer.WriteNumber("currentDungeonId", common != null ? common.GetCurrentDungeonId() : 0);

                var giftMap = WriteEgoGifts(writer, sdm);
                WriteCombineRecipes(writer, common, giftMap);
                WriteCombineTierTable(writer, common);
                WriteThemePacks(writer, sdm);
                WriteStartBuffs(writer, sdm);
                WriteChoiceEvents(writer, sdm);
            }
            catch (Exception ex)
            {
                writer.WriteBoolean("available", false);
                writer.WriteString("error", ex.Message);
            }

            writer.WriteEndObject();
        }, initialCapacity: 32768, indented: false);
    }

    private static Dictionary<int, (string Keyword, int Tier)> WriteEgoGifts(Utf8JsonWriter writer, global::StaticDataManager sdm)
    {
        var giftMeta = new Dictionary<int, (string Keyword, int Tier)>();
        writer.WriteStartArray("egoGifts");
        try
        {
            var list = sdm._mirrorDungeonEgoGiftList?.GetList();
            if (list != null)
            {
                for (var i = 0; i < list.Count; i++)
                {
                    var gift = list[i];
                    if (gift == null)
                    {
                        continue;
                    }

                    var id = gift.ID;
                    var tier = 1;
                    try { tier = gift.GetTier(); } catch { }
                    var kw = !string.IsNullOrWhiteSpace(gift.keyword)
                        ? gift.keyword
                        : gift.Keyword.ToString();
                    if (string.Equals(kw, "None", StringComparison.OrdinalIgnoreCase))
                    {
                        kw = string.Empty;
                    }

                    var name = string.Empty;
                    try { name = gift.GetName() ?? string.Empty; } catch { }

                    giftMeta[id] = (kw, tier);

                    writer.WriteStartObject();
                    writer.WriteNumber("giftId", id);
                    writer.WriteNumber("id", id);
                    writer.WriteString("name", name);
                    writer.WriteNumber("tier", tier);
                    writer.WriteString("keyword", kw);
                    writer.WriteNumber("price", gift.Price);
                    writer.WriteNumber("combineCost", gift.Price);
                    writer.WriteString("attributeType", gift.AttributeType.ToString());

                    var maxUpgrade = 0;
                    var isHardShip = false;
                    var isConstraint = false;
                    var isNotForCombine = false;
                    var isNoSale = false;
                    try { maxUpgrade = gift.GetMaxUpgradeLevel(); } catch { }
                    try { isHardShip = gift.IsHardShip(); } catch { }
                    try { isConstraint = gift.IsConstraint(); } catch { }
                    try { isNotForCombine = gift.IsNotForCombineIngredient(); } catch { }
                    try { isNoSale = gift.IsNoSale(); } catch { }

                    writer.WriteNumber("maxUpgradeLevel", maxUpgrade);
                    writer.WriteBoolean("isHardShip", isHardShip);
                    writer.WriteBoolean("isConstraint", isConstraint);
                    writer.WriteBoolean("isNotForCombineIngredient", isNotForCombine);
                    writer.WriteBoolean("isNoSale", isNoSale);

                    writer.WriteStartArray("tags");
                    var rawTags = gift.tag;
                    if (rawTags != null)
                    {
                        for (var t = 0; t < rawTags.Length; t++)
                        {
                            var tagVal = rawTags[t];
                            if (!string.IsNullOrWhiteSpace(tagVal))
                            {
                                writer.WriteStringValue(tagVal);
                            }
                        }
                    }

                    writer.WriteEndArray();
                    writer.WriteEndObject();
                }
            }
        }
        catch
        {
            // Keep partial gift catalog if an entry fails.
        }

        writer.WriteEndArray();
        return giftMeta;
    }

    private static void WriteCombineRecipes(
        Utf8JsonWriter writer,
        global::MirrorDungeonCommonStaticData? common,
        Dictionary<int, (string Keyword, int Tier)> giftMeta)
    {
        writer.WriteStartArray("combineRecipes");
        try
        {
            var fixedList = common?.egoGiftCombineFixedTable?.CombineFixed;
            if (fixedList != null)
            {
                for (var i = 0; i < fixedList.Count; i++)
                {
                    var recipe = fixedList[i];
                    if (recipe == null)
                    {
                        continue;
                    }

                    var resultId = recipe.ResultEgoGiftId;
                    var reqs = recipe.RequiredEgoGiftIds;
                    if (resultId <= 0 || reqs == null || reqs.Count == 0)
                    {
                        continue;
                    }

                    giftMeta.TryGetValue(resultId, out var meta);

                    writer.WriteStartObject();
                    writer.WriteNumber("resultGiftId", resultId);
                    writer.WriteString("resultKeyword", meta.Keyword ?? string.Empty);
                    writer.WriteNumber("resultTier", meta.Tier);
                    writer.WriteStartArray("ingredientIds");
                    for (var j = 0; j < reqs.Count; j++)
                    {
                        writer.WriteNumberValue(reqs[j]);
                    }

                    writer.WriteEndArray();
                    writer.WriteEndObject();
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
    }

    private static void WriteCombineTierTable(Utf8JsonWriter writer, global::MirrorDungeonCommonStaticData? common)
    {
        writer.WriteStartObject("combineTierTable");
        try
        {
            var table = common?.egoGiftCombineTierTable;
            if (table == null)
            {
                writer.WriteBoolean("available", false);
                writer.WriteEndObject();
                return;
            }

            writer.WriteBoolean("available", true);
            writer.WriteNumber("maximumAvailableTier", table.MaximumAvailableTier);

            writer.WriteStartArray("scoreByTier");
            var scores = table.CombineScoreByEgoGiftTier;
            if (scores != null)
            {
                for (var i = 0; i < scores.Count; i++)
                {
                    var entry = scores[i];
                    if (entry == null) continue;
                    writer.WriteStartObject();
                    writer.WriteNumber("tier", entry.EgoGiftTier);
                    writer.WriteNumber("score", entry.CombineScore);
                    writer.WriteEndObject();
                }
            }

            writer.WriteEndArray();

            WriteTierScoreRangeArray(writer, "resultByScore", table.CombineTierResultByCombineScore);
            WriteTierScoreRangeArray(writer, "enhancedResultByScore", table.EnhancedCombineTierResultByCombineScore);
        }
        catch (Exception ex)
        {
            writer.WriteBoolean("available", false);
            writer.WriteString("error", ex.Message);
        }

        writer.WriteEndObject();
    }

    private static void WriteTierScoreRangeArray(
        Utf8JsonWriter writer,
        string propertyName,
        Il2CppSystem.Collections.Generic.List<EGOGift.StaticData.EgoGiftCombineTierResultByCombineScore>? list)
    {
        writer.WriteStartArray(propertyName);
        if (list != null)
        {
            for (var i = 0; i < list.Count; i++)
            {
                var entry = list[i];
                if (entry == null) continue;
                writer.WriteStartObject();
                writer.WriteNumber("min", entry.CombineScoreRangeMin);
                writer.WriteNumber("max", entry.CombineScoreRangeMax);
                writer.WriteNumber("tierResult", entry.TierResult);
                writer.WriteEndObject();
            }
        }

        writer.WriteEndArray();
    }

    private static void WriteThemePacks(Utf8JsonWriter writer, global::StaticDataManager sdm)
    {
        writer.WriteStartArray("themePacks");
        try
        {
            var themeList = sdm.GetMirrorDungeonThemeFloorStaticDataList()?.GetList();
            if (themeList != null)
            {
                for (var i = 0; i < themeList.Count; i++)
                {
                    var theme = themeList[i];
                    if (theme == null)
                    {
                        continue;
                    }

                    var id = theme.GetId();
                    var typeName = theme.type ?? theme.Type.ToString();
                    var isEvent = theme.relatedEventId > 0 ||
                                  typeName.Contains("EVENT", StringComparison.OrdinalIgnoreCase);

                    var name = string.Empty;
                    try
                    {
                        var textData = theme.GetTextData();
                        if (textData != null)
                        {
                            name = UnityLookup.TryGetMember(textData, "name") as string
                                   ?? UnityLookup.TryGetMember(textData, "title") as string
                                   ?? string.Empty;
                        }
                    }
                    catch
                    {
                    }

                    writer.WriteStartObject();
                    writer.WriteNumber("themeId", id);
                    writer.WriteNumber("id", id);
                    writer.WriteString("name", name);
                    writer.WriteString("type", typeName);
                    writer.WriteBoolean("isEvent", isEvent);
                    writer.WriteNumber("relatedEventId", theme.relatedEventId);
                    writer.WriteBoolean("isUnrecordable", theme.isUnrecordable);

                    writer.WriteStartArray("egoGiftPool");
                    var pool = theme.egoGiftPool;
                    if (pool != null)
                    {
                        for (var j = 0; j < pool.Length; j++)
                        {
                            writer.WriteNumberValue(pool[j]);
                        }
                    }

                    writer.WriteEndArray();

                    writer.WriteStartArray("specificEgoGiftPool");
                    var specPool = theme.specificEgoGiftPool;
                    if (specPool != null)
                    {
                        for (var j = 0; j < specPool.Length; j++)
                        {
                            writer.WriteNumberValue(specPool[j]);
                        }
                    }

                    writer.WriteEndArray();
                    writer.WriteEndObject();
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
    }

    private static void WriteStartBuffs(Utf8JsonWriter writer, global::StaticDataManager sdm)
    {
        writer.WriteStartArray("startBuffs");
        try
        {
            var setList = sdm._mirrorDungeonStartBuffStaticDataList?.GetList();
            if (setList != null)
            {
                for (var i = 0; i < setList.Count; i++)
                {
                    var set = setList[i];
                    var buffs = set?.Buffs;
                    if (set == null || buffs == null)
                    {
                        continue;
                    }

                    for (var j = 0; j < buffs.Count; j++)
                    {
                        var buff = buffs[j];
                        if (buff == null)
                        {
                            continue;
                        }

                        var name = string.Empty;
                        var desc = string.Empty;
                        try { name = buff.GetName(false) ?? string.Empty; } catch { }
                        try { desc = buff.GetDescription() ?? string.Empty; } catch { }

                        writer.WriteStartObject();
                        writer.WriteNumber("id", buff.Id);
                        writer.WriteNumber("dungeonId", set.DungeonId);
                        writer.WriteNumber("baseId", buff.BaseId);
                        writer.WriteNumber("level", buff.Level);
                        writer.WriteNumber("cost", buff.Cost);
                        writer.WriteString("code", buff.localizeId ?? string.Empty);
                        writer.WriteString("name", name);
                        writer.WriteString("description", desc);
                        writer.WriteString("nodeType", buff.nodeType ?? buff.NodeType.ToString());
                        writer.WriteEndObject();
                    }
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
    }

    private static void WriteChoiceEvents(Utf8JsonWriter writer, global::StaticDataManager sdm)
    {
        writer.WriteStartArray("choiceEvents");
        try
        {
            var events = sdm._abnormalityEventStaticDataList?.GetList();
            if (events != null)
            {
                for (var i = 0; i < events.Count; i++)
                {
                    var ev = events[i];
                    if (ev == null)
                    {
                        continue;
                    }

                    writer.WriteStartObject();
                    writer.WriteNumber("eventId", ev.Id);
                    writer.WriteNumber("id", ev.Id);
                    writer.WriteString("eventType", ev.eventType ?? ev.Type.ToString());
                    writer.WriteBoolean("canSkip", ev.CanSkip);
                    writer.WriteNumber("illustId", ev.IllustId);
                    writer.WriteEndObject();
                }
            }
        }
        catch
        {
        }

        writer.WriteEndArray();
    }
}
