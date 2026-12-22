"""Tests for offline CLI battle-log observation recording (--record-battle)."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path

import pytest

from limbud_assist import cli
from limbud_assist.battle_log import CANONICAL_INVARIANTS
from limbud_assist.cli import main

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "battle_log"


def _write_clean_config(tmp_path: Path, battle_log_yaml: str = "") -> Path:
    cfg_path = tmp_path / "config.yaml"
    content = "bridge:\n  port: 8767\n"
    if battle_log_yaml:
        content += battle_log_yaml
    cfg_path.write_text(content, encoding="utf-8")
    return cfg_path


def _read_jsonl(path: Path) -> list[dict[str, object]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_record_battle_valid_envelope(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg_path = _write_clean_config(tmp_path)
    obs_path = tmp_path / "obs" / "battle_log_observations.jsonl"
    fixture = FIXTURES_DIR / "valid_envelope.json"

    code = main(
        [
            "--config",
            str(cfg_path),
            "--record-battle",
            str(fixture),
            "--variant",
            "baseline",
            "--observations",
            str(obs_path),
        ]
    )
    captured = capsys.readouterr()

    assert code == 0
    assert captured.err == ""
    assert "Recorded: PASS (validation=PASS) variant=baseline" in captured.out
    assert obs_path.is_file()

    rows = _read_jsonl(obs_path)
    assert len(rows) == 1
    row = rows[0]

    parsed_ts = datetime.fromisoformat(str(row["timestamp"]))
    assert parsed_ts.tzinfo is not None

    assert row["variant"] == "baseline"
    assert row["source_file"] == str(fixture)
    assert row["kind"] == "envelope"
    assert row["status"] == "PASS"
    assert row["validation_status"] == "PASS"
    assert row["config_variant"] == {
        "sanitize_enabled": False,
        "enabled_transforms": ["damage_amplifier", "defense_modifier"],
        "damage_factor": 1.5,
        "defense_hp_delta": 0,
        "defense_mp_delta": 0,
        "sanitize_max_timescale": 2.0,
    }
    assert row["transforms_applied"] == []
    assert row["server_acceptance"] == {
        "reward_settlement": None,
        "error_popups": None,
        "integrity_flags": None,
    }
    assert row["notes"] == ""

    invariants = row["invariants"]
    assert isinstance(invariants, list)
    assert len(invariants) == len(CANONICAL_INVARIANTS)
    for idx, (inv, expected_name) in enumerate(zip(invariants, CANONICAL_INVARIANTS), start=1):
        assert inv["id"] == idx
        assert inv["name"] == expected_name
        assert inv["status"] == "PASS"
        assert isinstance(inv["details"], list)


def test_record_battle_invariant_breaking_log_records_warn(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg_path = _write_clean_config(tmp_path)
    obs_path = tmp_path / "observations.jsonl"
    fixture = FIXTURES_DIR / "invalid_hp_mismatch.json"

    code = main(
        [
            "--config",
            str(cfg_path),
            "--record-battle",
            str(fixture),
            "--variant",
            "dmg_1_5x",
            "--observations",
            str(obs_path),
        ]
    )
    captured = capsys.readouterr()

    assert code == 0
    assert captured.err == ""
    assert "Recorded: WARN (validation=FAIL) variant=dmg_1_5x" in captured.out

    rows = _read_jsonl(obs_path)
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "WARN"
    assert row["validation_status"] == "FAIL"
    assert row["kind"] == "envelope"

    invariants = row["invariants"]
    assert isinstance(invariants, list)
    assert invariants[0]["id"] == 1
    assert invariants[0]["name"] == "hp_mp_reconciliation"
    assert invariants[0]["status"] == "FAIL"
    assert len(invariants[0]["details"]) >= 1
    for inv in invariants[1:]:
        assert inv["status"] == "PASS"


def test_record_battle_standalone_warn(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg_path = _write_clean_config(tmp_path)
    obs_path = tmp_path / "observations.jsonl"
    fixture = FIXTURES_DIR / "standalone_warn.json"

    code = main(
        [
            "--config",
            str(cfg_path),
            "--record-battle",
            str(fixture),
            "--variant",
            "standalone_check",
            "--observations",
            str(obs_path),
        ]
    )
    captured = capsys.readouterr()

    assert code == 0
    assert captured.err == ""
    assert "Recorded: WARN (validation=WARN) variant=standalone_check" in captured.out

    rows = _read_jsonl(obs_path)
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "WARN"
    assert row["validation_status"] == "WARN"
    assert row["kind"] == "standalone"

    invariants = row["invariants"]
    assert isinstance(invariants, list)
    assert invariants[-1]["id"] == 7
    assert invariants[-1]["name"] == "envelope_coherence"
    assert invariants[-1]["status"] == "WARN"


def test_record_battle_appends_multiple_rows(tmp_path: Path) -> None:
    cfg_path = _write_clean_config(tmp_path)
    obs_path = tmp_path / "observations.jsonl"
    valid_fixture = FIXTURES_DIR / "valid_envelope.json"
    invalid_fixture = FIXTURES_DIR / "invalid_hp_mismatch.json"

    assert (
        main(
            [
                "--config",
                str(cfg_path),
                "--record-battle",
                str(valid_fixture),
                "--variant",
                "run_1",
                "--observations",
                str(obs_path),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--config",
                str(cfg_path),
                "--record-battle",
                str(invalid_fixture),
                "--variant",
                "run_2",
                "--observations",
                str(obs_path),
            ]
        )
        == 0
    )

    rows = _read_jsonl(obs_path)
    assert len(rows) == 2
    assert rows[0]["variant"] == "run_1"
    assert rows[0]["status"] == "PASS"
    assert rows[0]["validation_status"] == "PASS"
    assert rows[0]["source_file"] == str(valid_fixture)

    assert rows[1]["variant"] == "run_2"
    assert rows[1]["status"] == "WARN"
    assert rows[1]["validation_status"] == "FAIL"
    assert rows[1]["source_file"] == str(invalid_fixture)


@pytest.mark.parametrize("variant_args", [[], ["--variant", "   "], ["--variant", ""]])
def test_record_battle_missing_or_empty_variant_fails(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    variant_args: list[str],
) -> None:
    cfg_path = _write_clean_config(tmp_path)
    obs_path = tmp_path / "observations.jsonl"
    fixture = FIXTURES_DIR / "valid_envelope.json"

    code = main(
        [
            "--config",
            str(cfg_path),
            "--record-battle",
            str(fixture),
            *variant_args,
            "--observations",
            str(obs_path),
        ]
    )
    captured = capsys.readouterr()

    assert code == 1
    assert "--variant" in captured.err
    assert not obs_path.exists()


def test_record_battle_malformed_and_missing_file_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg_path = _write_clean_config(tmp_path)
    obs_path = tmp_path / "observations.jsonl"

    bad_file = tmp_path / "malformed.json"
    bad_file.write_text("{bad json", encoding="utf-8")

    code_bad = main(
        [
            "--config",
            str(cfg_path),
            "--record-battle",
            str(bad_file),
            "--variant",
            "bad",
            "--observations",
            str(obs_path),
        ]
    )
    cap_bad = capsys.readouterr()
    assert code_bad == 1
    assert "malformed JSON" in cap_bad.err
    assert not obs_path.exists()

    missing_file = tmp_path / "missing.json"
    code_missing = main(
        [
            "--config",
            str(cfg_path),
            "--record-battle",
            str(missing_file),
            "--variant",
            "missing",
            "--observations",
            str(obs_path),
        ]
    )
    cap_missing = capsys.readouterr()
    assert code_missing == 1
    assert str(missing_file) in cap_missing.err
    assert not obs_path.exists()


def test_record_battle_uses_default_data_dir_when_observations_omitted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path = _write_clean_config(tmp_path)
    fake_data_dir = tmp_path / "data"
    monkeypatch.setattr(cli, "default_data_dir", lambda: fake_data_dir)
    fixture = FIXTURES_DIR / "valid_envelope.json"

    code = main(
        [
            "--config",
            str(cfg_path),
            "--record-battle",
            str(fixture),
            "--variant",
            "default_path",
        ]
    )

    assert code == 0
    expected_path = fake_data_dir / "battle_log_observations.jsonl"
    assert expected_path.is_file()
    rows = _read_jsonl(expected_path)
    assert len(rows) == 1
    assert rows[0]["variant"] == "default_path"


def test_record_battle_reflects_battle_log_config_variant(tmp_path: Path) -> None:
    cfg_path = _write_clean_config(
        tmp_path,
        battle_log_yaml=(
            "battle_log:\n"
            "  sanitize_enabled: true\n"
            "  enabled_transforms:\n"
            "    - damage_amplifier\n"
            "  damage_factor: 1.25\n"
            "  defense_hp_delta: -10\n"
            "  defense_mp_delta: 5\n"
            "  sanitize_max_timescale: 1.5\n"
        ),
    )
    obs_path = tmp_path / "observations.jsonl"
    fixture = FIXTURES_DIR / "valid_envelope.json"

    code = main(
        [
            "--config",
            str(cfg_path),
            "--record-battle",
            str(fixture),
            "--variant",
            "custom_cfg",
            "--observations",
            str(obs_path),
        ]
    )

    assert code == 0
    rows = _read_jsonl(obs_path)
    assert len(rows) == 1
    assert rows[0]["config_variant"] == {
        "sanitize_enabled": True,
        "enabled_transforms": ["damage_amplifier"],
        "damage_factor": 1.25,
        "defense_hp_delta": -10,
        "defense_mp_delta": 5,
        "sanitize_max_timescale": 1.5,
    }


def test_record_battle_makes_no_bridge_or_network_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _forbid_bridge(*args: object, **kwargs: object) -> object:
        raise AssertionError("DirectBridgeClient must not be instantiated during --record-battle")

    monkeypatch.setattr(cli, "DirectBridgeClient", _forbid_bridge)
    monkeypatch.setattr(
        cli,
        "ensure_native_bridge_attached",
        lambda *a, **kw: pytest.fail("ensure_native_bridge_attached must not be called"),
    )

    cfg_path = _write_clean_config(tmp_path)
    obs_path = tmp_path / "observations.jsonl"
    fixture = FIXTURES_DIR / "valid_envelope.json"

    code = main(
        [
            "--config",
            str(cfg_path),
            "--record-battle",
            str(fixture),
            "--variant",
            "offline_only",
            "--observations",
            str(obs_path),
        ]
    )

    assert code == 0
    assert len(_read_jsonl(obs_path)) == 1
