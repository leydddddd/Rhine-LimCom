"""Read-only wire-schema parser for Limbus Company BattleLogSet payloads.

Grounded in ``LimbusDump/cs/il2cpp.cs`` ``namespace Logger.Battle``
``[SerializeField]`` definitions (all wire fields are plain ``int``/arrays,
no ``Obscured*`` wrappers).
"""

from __future__ import annotations

import base64
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

SCHEMA_ANCHORS: dict[str, tuple[str, ...]] = {
    "BattleLogSet": ("v", "before", "logs"),
    "BeforeStartLog": ("t", "sid", "egi", "egs", "un", "f"),
    "EgoGiftLog": ("id", "t", "un", "ul"),
    "UnitStartData": ("pid", "l", "sl", "pn", "hp", "mp", "egs"),
    "EgoStartData": ("id", "l"),
    "TurnLogSet": ("w", "r", "ba", "sk", "egs", "dam"),
    "BattlerModelLog": ("uid", "id", "hp", "mp", "bf"),
    "BuffLog": ("id", "va"),
    "SkillLog": ("uid", "aid", "sid", "ty", "ta", "i", "aw", "tc"),
    "DamageLog": ("id1", "id2", "aid", "val", "dst", "bfk"),
    "ReqPacket_BattleLog": ("type", "uuid", "platform", "log"),
}

_ENVELOPE_OPTIONAL_ALIAS_PAIRS: tuple[tuple[str, str], ...] = (
    ("packetId", "packet_id"),
    ("requestDateMs", "request_date_ms"),
    ("battleStartMs", "battle_start_ms"),
)
_ENVELOPE_ALLOWED_KEYS: frozenset[str] = frozenset(
    SCHEMA_ANCHORS["ReqPacket_BattleLog"]
    + tuple(alias for pair in _ENVELOPE_OPTIONAL_ALIAS_PAIRS for alias in pair)
)


class BattleLogParseError(ValueError):
    """Raised when a BattleLogSet or ReqPacket_BattleLog payload fails schema validation."""


@dataclass(frozen=True, slots=True)
class EgoGiftLog:
    id: int
    t: int
    un: int
    ul: int


@dataclass(frozen=True, slots=True)
class EgoStartData:
    id: int
    l: int


@dataclass(frozen=True, slots=True)
class UnitStartData:
    pid: int
    l: int
    sl: int
    pn: int
    hp: int
    mp: int
    egs: tuple[EgoStartData, ...]


@dataclass(frozen=True, slots=True)
class BeforeStartLog:
    t: int
    sid: int
    egi: tuple[EgoGiftLog, ...]
    egs: tuple[int, ...]
    un: tuple[UnitStartData, ...]
    f: int


@dataclass(frozen=True, slots=True)
class BuffLog:
    id: int
    va: int


@dataclass(frozen=True, slots=True)
class BattlerModelLog:
    uid: int
    id: int
    hp: int
    mp: int
    bf: tuple[BuffLog, ...]


@dataclass(frozen=True, slots=True)
class SkillLog:
    uid: int
    aid: int
    sid: int
    ty: int
    ta: int
    i: int
    aw: int
    tc: int


@dataclass(frozen=True, slots=True)
class DamageLog:
    id1: int
    id2: int
    aid: int
    val: int
    dst: int
    bfk: int


@dataclass(frozen=True, slots=True)
class TurnLogSet:
    w: int
    r: int
    ba: tuple[BattlerModelLog, ...]
    sk: tuple[SkillLog, ...]
    egs: tuple[int, ...]
    dam: tuple[DamageLog, ...]


@dataclass(frozen=True, slots=True)
class BattleLogSet:
    v: int
    before: BeforeStartLog
    logs: tuple[TurnLogSet, ...]


@dataclass(frozen=True, slots=True)
class BattleLogEnvelope:
    type: str
    uuid: str
    platform: int
    packet_id: int | None = None
    request_date_ms: int | None = None
    battle_start_ms: int | None = None


def _require_int(value: Any, *, field_path: str) -> int:
    # Reject bool explicitly because isinstance(True, int) is True in Python.
    if isinstance(value, bool) or not isinstance(value, int):
        raise BattleLogParseError(
            f"{field_path}: expected int, got {type(value).__name__}"
        )
    return value


def _require_str(value: Any, *, field_path: str) -> str:
    if not isinstance(value, str):
        raise BattleLogParseError(
            f"{field_path}: expected str, got {type(value).__name__}"
        )
    return value


def _require_mapping(value: Any, *, field_path: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise BattleLogParseError(
            f"{field_path}: expected object/mapping, got {type(value).__name__}"
        )
    return value


def _require_sequence(value: Any, *, field_path: str) -> Sequence[Any]:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Sequence):
        raise BattleLogParseError(
            f"{field_path}: expected array/sequence, got {type(value).__name__}"
        )
    return value


def _validate_keys(
    raw: Mapping[str, Any],
    struct_name: str,
    *,
    strict: bool,
    field_path: str,
    allowed_extra: frozenset[str] = frozenset(),
) -> None:
    expected = SCHEMA_ANCHORS[struct_name]
    missing = [key for key in expected if key not in raw]
    if missing:
        raise BattleLogParseError(
            f"{field_path} ({struct_name}): missing required keys {missing}"
        )
    if strict:
        allowed = frozenset(expected) | allowed_extra
        extra = [key for key in raw if key not in allowed]
        if extra:
            raise BattleLogParseError(
                f"{field_path} ({struct_name}): unexpected keys {extra}"
            )


def _decode_json_object(
    data: str | bytes | Mapping[str, Any], *, field_path: str
) -> Mapping[str, Any]:
    if isinstance(data, Mapping):
        return data
    if isinstance(data, bytes):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise BattleLogParseError(f"{field_path}: invalid UTF-8 bytes") from exc
    elif isinstance(data, str):
        text = data.lstrip("\ufeff")
    else:
        raise BattleLogParseError(
            f"{field_path}: expected str, bytes, or Mapping, got {type(data).__name__}"
        )
    try:
        loaded = json.loads(text)
    except json.JSONDecodeError as exc:
        raise BattleLogParseError(f"{field_path}: malformed JSON ({exc})") from exc
    return _require_mapping(loaded, field_path=field_path)


def _parse_ego_gift(raw: Any, *, strict: bool, path: str) -> EgoGiftLog:
    obj = _require_mapping(raw, field_path=path)
    _validate_keys(obj, "EgoGiftLog", strict=strict, field_path=path)
    return EgoGiftLog(
        id=_require_int(obj["id"], field_path=f"{path}.id"),
        t=_require_int(obj["t"], field_path=f"{path}.t"),
        un=_require_int(obj["un"], field_path=f"{path}.un"),
        ul=_require_int(obj["ul"], field_path=f"{path}.ul"),
    )


def _parse_ego_start(raw: Any, *, strict: bool, path: str) -> EgoStartData:
    obj = _require_mapping(raw, field_path=path)
    _validate_keys(obj, "EgoStartData", strict=strict, field_path=path)
    return EgoStartData(
        id=_require_int(obj["id"], field_path=f"{path}.id"),
        l=_require_int(obj["l"], field_path=f"{path}.l"),
    )


def _parse_unit_start(raw: Any, *, strict: bool, path: str) -> UnitStartData:
    obj = _require_mapping(raw, field_path=path)
    _validate_keys(obj, "UnitStartData", strict=strict, field_path=path)
    egs_raw = _require_sequence(obj["egs"], field_path=f"{path}.egs")
    egs = tuple(
        _parse_ego_start(item, strict=strict, path=f"{path}.egs[{idx}]")
        for idx, item in enumerate(egs_raw)
    )
    return UnitStartData(
        pid=_require_int(obj["pid"], field_path=f"{path}.pid"),
        l=_require_int(obj["l"], field_path=f"{path}.l"),
        sl=_require_int(obj["sl"], field_path=f"{path}.sl"),
        pn=_require_int(obj["pn"], field_path=f"{path}.pn"),
        hp=_require_int(obj["hp"], field_path=f"{path}.hp"),
        mp=_require_int(obj["mp"], field_path=f"{path}.mp"),
        egs=egs,
    )


def _parse_before_start(raw: Any, *, strict: bool, path: str) -> BeforeStartLog:
    obj = _require_mapping(raw, field_path=path)
    _validate_keys(obj, "BeforeStartLog", strict=strict, field_path=path)
    egi_raw = _require_sequence(obj["egi"], field_path=f"{path}.egi")
    egs_raw = _require_sequence(obj["egs"], field_path=f"{path}.egs")
    un_raw = _require_sequence(obj["un"], field_path=f"{path}.un")
    return BeforeStartLog(
        t=_require_int(obj["t"], field_path=f"{path}.t"),
        sid=_require_int(obj["sid"], field_path=f"{path}.sid"),
        egi=tuple(
            _parse_ego_gift(item, strict=strict, path=f"{path}.egi[{idx}]")
            for idx, item in enumerate(egi_raw)
        ),
        egs=tuple(
            _require_int(item, field_path=f"{path}.egs[{idx}]")
            for idx, item in enumerate(egs_raw)
        ),
        un=tuple(
            _parse_unit_start(item, strict=strict, path=f"{path}.un[{idx}]")
            for idx, item in enumerate(un_raw)
        ),
        f=_require_int(obj["f"], field_path=f"{path}.f"),
    )


def _parse_buff_log(raw: Any, *, strict: bool, path: str) -> BuffLog:
    obj = _require_mapping(raw, field_path=path)
    _validate_keys(obj, "BuffLog", strict=strict, field_path=path)
    return BuffLog(
        id=_require_int(obj["id"], field_path=f"{path}.id"),
        va=_require_int(obj["va"], field_path=f"{path}.va"),
    )


def _parse_battler_model(raw: Any, *, strict: bool, path: str) -> BattlerModelLog:
    obj = _require_mapping(raw, field_path=path)
    _validate_keys(obj, "BattlerModelLog", strict=strict, field_path=path)
    bf_raw = _require_sequence(obj["bf"], field_path=f"{path}.bf")
    return BattlerModelLog(
        uid=_require_int(obj["uid"], field_path=f"{path}.uid"),
        id=_require_int(obj["id"], field_path=f"{path}.id"),
        hp=_require_int(obj["hp"], field_path=f"{path}.hp"),
        mp=_require_int(obj["mp"], field_path=f"{path}.mp"),
        bf=tuple(
            _parse_buff_log(item, strict=strict, path=f"{path}.bf[{idx}]")
            for idx, item in enumerate(bf_raw)
        ),
    )


def _parse_skill_log(raw: Any, *, strict: bool, path: str) -> SkillLog:
    obj = _require_mapping(raw, field_path=path)
    _validate_keys(obj, "SkillLog", strict=strict, field_path=path)
    return SkillLog(
        uid=_require_int(obj["uid"], field_path=f"{path}.uid"),
        aid=_require_int(obj["aid"], field_path=f"{path}.aid"),
        sid=_require_int(obj["sid"], field_path=f"{path}.sid"),
        ty=_require_int(obj["ty"], field_path=f"{path}.ty"),
        ta=_require_int(obj["ta"], field_path=f"{path}.ta"),
        i=_require_int(obj["i"], field_path=f"{path}.i"),
        aw=_require_int(obj["aw"], field_path=f"{path}.aw"),
        tc=_require_int(obj["tc"], field_path=f"{path}.tc"),
    )


def _parse_damage_log(raw: Any, *, strict: bool, path: str) -> DamageLog:
    obj = _require_mapping(raw, field_path=path)
    _validate_keys(obj, "DamageLog", strict=strict, field_path=path)
    return DamageLog(
        id1=_require_int(obj["id1"], field_path=f"{path}.id1"),
        id2=_require_int(obj["id2"], field_path=f"{path}.id2"),
        aid=_require_int(obj["aid"], field_path=f"{path}.aid"),
        val=_require_int(obj["val"], field_path=f"{path}.val"),
        dst=_require_int(obj["dst"], field_path=f"{path}.dst"),
        bfk=_require_int(obj["bfk"], field_path=f"{path}.bfk"),
    )


def _parse_turn_log(raw: Any, *, strict: bool, path: str) -> TurnLogSet:
    obj = _require_mapping(raw, field_path=path)
    _validate_keys(obj, "TurnLogSet", strict=strict, field_path=path)
    ba_raw = _require_sequence(obj["ba"], field_path=f"{path}.ba")
    sk_raw = _require_sequence(obj["sk"], field_path=f"{path}.sk")
    egs_raw = _require_sequence(obj["egs"], field_path=f"{path}.egs")
    dam_raw = _require_sequence(obj["dam"], field_path=f"{path}.dam")
    return TurnLogSet(
        w=_require_int(obj["w"], field_path=f"{path}.w"),
        r=_require_int(obj["r"], field_path=f"{path}.r"),
        ba=tuple(
            _parse_battler_model(item, strict=strict, path=f"{path}.ba[{idx}]")
            for idx, item in enumerate(ba_raw)
        ),
        sk=tuple(
            _parse_skill_log(item, strict=strict, path=f"{path}.sk[{idx}]")
            for idx, item in enumerate(sk_raw)
        ),
        egs=tuple(
            _require_int(item, field_path=f"{path}.egs[{idx}]")
            for idx, item in enumerate(egs_raw)
        ),
        dam=tuple(
            _parse_damage_log(item, strict=strict, path=f"{path}.dam[{idx}]")
            for idx, item in enumerate(dam_raw)
        ),
    )


def parse_battle_log_set(
    data: str | bytes | Mapping[str, Any], *, strict: bool = True
) -> BattleLogSet:
    """Parse and strictly type-check a ``BattleLogSet`` JSON payload."""
    obj = _decode_json_object(data, field_path="BattleLogSet")
    _validate_keys(obj, "BattleLogSet", strict=strict, field_path="BattleLogSet")
    logs_raw = _require_sequence(obj["logs"], field_path="BattleLogSet.logs")
    return BattleLogSet(
        v=_require_int(obj["v"], field_path="BattleLogSet.v"),
        before=_parse_before_start(
            obj["before"], strict=strict, path="BattleLogSet.before"
        ),
        logs=tuple(
            _parse_turn_log(item, strict=strict, path=f"BattleLogSet.logs[{idx}]")
            for idx, item in enumerate(logs_raw)
        ),
    )


def parse_battle_log_file(
    path: str | Path, *, strict: bool = True
) -> BattleLogSet:
    """Read a UTF-8 / UTF-8-SIG JSON file and parse it as a ``BattleLogSet``."""
    file_path = Path(path)
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BattleLogParseError(f"{file_path}: invalid UTF-8 encoding") from exc
    return parse_battle_log_set(text, strict=strict)


def _decode_envelope_log_field(raw_log: Any) -> str | bytes | Mapping[str, Any]:
    if isinstance(raw_log, Mapping):
        return raw_log
    if isinstance(raw_log, str):
        stripped = raw_log.lstrip("\ufeff").strip()
        if stripped.startswith("{"):
            return stripped
        compact = re.sub(r"\s+", "", stripped)
        if not compact:
            raise BattleLogParseError("ReqPacket_BattleLog.log: empty string")
        try:
            decoded = base64.b64decode(compact, validate=True)
        except (ValueError, TypeError) as exc:
            raise BattleLogParseError(
                "ReqPacket_BattleLog.log: expected JSON object string or valid base64"
            ) from exc
        return decoded
    if isinstance(raw_log, Sequence) and not isinstance(raw_log, (bytes, bytearray)):
        byte_values: list[int] = []
        for idx, item in enumerate(raw_log):
            val = _require_int(item, field_path=f"ReqPacket_BattleLog.log[{idx}]")
            if not (0 <= val <= 255):
                raise BattleLogParseError(
                    f"ReqPacket_BattleLog.log[{idx}]: byte value {val} out of range 0..255"
                )
            byte_values.append(val)
        return bytes(byte_values)
    raise BattleLogParseError(
        "ReqPacket_BattleLog.log: expected JSON str, base64 str, list[int], or Mapping, "
        f"got {type(raw_log).__name__}"
    )


def _extract_optional_int_alias(
    obj: Mapping[str, Any], camel: str, snake: str
) -> int | None:
    has_camel = camel in obj
    has_snake = snake in obj
    camel_val = (
        None
        if not has_camel or obj[camel] is None
        else _require_int(obj[camel], field_path=f"ReqPacket_BattleLog.{camel}")
    )
    snake_val = (
        None
        if not has_snake or obj[snake] is None
        else _require_int(obj[snake], field_path=f"ReqPacket_BattleLog.{snake}")
    )
    if has_camel and has_snake and camel_val != snake_val:
        raise BattleLogParseError(
            f"ReqPacket_BattleLog: conflicting values for '{camel}' and '{snake}'"
        )
    return camel_val if has_camel else snake_val


def parse_battle_log_envelope(
    data: str | bytes | Mapping[str, Any], *, strict: bool = True
) -> tuple[BattleLogEnvelope, BattleLogSet]:
    """Parse a captured ``ReqPacket_BattleLog`` envelope and its nested ``BattleLogSet``."""
    obj = _decode_json_object(data, field_path="ReqPacket_BattleLog")
    _validate_keys(
        obj,
        "ReqPacket_BattleLog",
        strict=strict,
        field_path="ReqPacket_BattleLog",
        allowed_extra=_ENVELOPE_ALLOWED_KEYS,
    )
    envelope = BattleLogEnvelope(
        type=_require_str(obj["type"], field_path="ReqPacket_BattleLog.type"),
        uuid=_require_str(obj["uuid"], field_path="ReqPacket_BattleLog.uuid"),
        platform=_require_int(
            obj["platform"], field_path="ReqPacket_BattleLog.platform"
        ),
        packet_id=_extract_optional_int_alias(obj, "packetId", "packet_id"),
        request_date_ms=_extract_optional_int_alias(
            obj, "requestDateMs", "request_date_ms"
        ),
        battle_start_ms=_extract_optional_int_alias(
            obj, "battleStartMs", "battle_start_ms"
        ),
    )
    log_payload = _decode_envelope_log_field(obj["log"])
    log_set = parse_battle_log_set(log_payload, strict=strict)
    return envelope, log_set


def _check_mapping_keys(
    raw: Any,
    struct_name: str,
    path: str,
    findings: list[str],
    *,
    allowed_extra: frozenset[str] = frozenset(),
) -> Mapping[str, Any] | None:
    if not isinstance(raw, Mapping):
        findings.append(
            f"{path} ({struct_name}): expected Mapping, got {type(raw).__name__}"
        )
        return None
    expected = SCHEMA_ANCHORS[struct_name]
    missing = [key for key in expected if key not in raw]
    allowed = frozenset(expected) | allowed_extra
    extra = [key for key in raw if key not in allowed]
    if missing:
        findings.append(f"{path} ({struct_name}): missing fields {missing}")
    if extra:
        findings.append(f"{path} ({struct_name}): unexpected fields {extra}")
    return raw


def check_schema_anchors(raw: Mapping[str, Any]) -> list[str]:
    """Check a raw BattleLogSet or ReqPacket_BattleLog mapping for field-name drift."""
    findings: list[str] = []
    if not isinstance(raw, Mapping):
        return [f"root: expected Mapping, got {type(raw).__name__}"]

    log_root: Any = raw
    is_envelope = "log" in raw or ("type" in raw and "uuid" in raw)
    if is_envelope:
        env_map = _check_mapping_keys(
            raw,
            "ReqPacket_BattleLog",
            "ReqPacket_BattleLog",
            findings,
            allowed_extra=_ENVELOPE_ALLOWED_KEYS,
        )
        if env_map is None or "log" not in env_map:
            return findings
        try:
            decoded_log = _decode_envelope_log_field(env_map["log"])
            log_root = _decode_json_object(decoded_log, field_path="BattleLogSet")
        except BattleLogParseError as exc:
            findings.append(str(exc))
            return findings

    root_map = _check_mapping_keys(log_root, "BattleLogSet", "BattleLogSet", findings)
    if root_map is None:
        return findings

    if "before" in root_map:
        before_map = _check_mapping_keys(
            root_map["before"], "BeforeStartLog", "BattleLogSet.before", findings
        )
        if before_map is not None:
            egi = before_map.get("egi")
            if isinstance(egi, Sequence) and not isinstance(egi, (str, bytes, bytearray)):
                for idx, item in enumerate(egi):
                    _check_mapping_keys(
                        item, "EgoGiftLog", f"BattleLogSet.before.egi[{idx}]", findings
                    )
            un = before_map.get("un")
            if isinstance(un, Sequence) and not isinstance(un, (str, bytes, bytearray)):
                for u_idx, unit in enumerate(un):
                    u_map = _check_mapping_keys(
                        unit, "UnitStartData", f"BattleLogSet.before.un[{u_idx}]", findings
                    )
                    if u_map is not None:
                        u_egs = u_map.get("egs")
                        if isinstance(u_egs, Sequence) and not isinstance(
                            u_egs, (str, bytes, bytearray)
                        ):
                            for e_idx, ego in enumerate(u_egs):
                                _check_mapping_keys(
                                    ego,
                                    "EgoStartData",
                                    f"BattleLogSet.before.un[{u_idx}].egs[{e_idx}]",
                                    findings,
                                )

    logs = root_map.get("logs")
    if isinstance(logs, Sequence) and not isinstance(logs, (str, bytes, bytearray)):
        for t_idx, turn in enumerate(logs):
            t_path = f"BattleLogSet.logs[{t_idx}]"
            t_map = _check_mapping_keys(turn, "TurnLogSet", t_path, findings)
            if t_map is None:
                continue
            ba = t_map.get("ba")
            if isinstance(ba, Sequence) and not isinstance(ba, (str, bytes, bytearray)):
                for b_idx, battler in enumerate(ba):
                    b_path = f"{t_path}.ba[{b_idx}]"
                    b_map = _check_mapping_keys(
                        battler, "BattlerModelLog", b_path, findings
                    )
                    if b_map is not None:
                        bf = b_map.get("bf")
                        if isinstance(bf, Sequence) and not isinstance(
                            bf, (str, bytes, bytearray)
                        ):
                            for bf_idx, buff in enumerate(bf):
                                _check_mapping_keys(
                                    buff, "BuffLog", f"{b_path}.bf[{bf_idx}]", findings
                                )
            sk = t_map.get("sk")
            if isinstance(sk, Sequence) and not isinstance(sk, (str, bytes, bytearray)):
                for s_idx, skill in enumerate(sk):
                    _check_mapping_keys(
                        skill, "SkillLog", f"{t_path}.sk[{s_idx}]", findings
                    )
            dam = t_map.get("dam")
            if isinstance(dam, Sequence) and not isinstance(dam, (str, bytes, bytearray)):
                for d_idx, dmg in enumerate(dam):
                    _check_mapping_keys(
                        dmg, "DamageLog", f"{t_path}.dam[{d_idx}]", findings
                    )

    return findings
