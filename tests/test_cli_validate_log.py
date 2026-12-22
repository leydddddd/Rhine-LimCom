"""Tests for offline CLI battle-log validation (--validate-log / --validate-log-batch)."""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from limbud_assist.battle_log import CANONICAL_INVARIANTS
from limbud_assist.cli import main

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "battle_log"


def _assert_all_seven_invariants_present(output: str) -> None:
    for inv_id, name in enumerate(CANONICAL_INVARIANTS, start=1):
        assert f"#{inv_id} {name}" in output


def test_validate_log_valid_envelope_passes(capsys: pytest.CaptureFixture[str]) -> None:
    fixture = FIXTURES_DIR / "valid_envelope.json"
    code = main(["--validate-log", str(fixture)])
    captured = capsys.readouterr()

    assert code == 0
    assert captured.err == ""
    assert f"File: {fixture}" in captured.out
    assert "Kind: envelope" in captured.out
    assert "Status: PASS" in captured.out
    _assert_all_seven_invariants_present(captured.out)
    for inv_id, name in enumerate(CANONICAL_INVARIANTS, start=1):
        assert f"[PASS] #{inv_id} {name}" in captured.out


def test_validate_log_standalone_warns_and_exits_zero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fixture = FIXTURES_DIR / "standalone_warn.json"
    code = main(["--validate-log", str(fixture)])
    captured = capsys.readouterr()

    assert code == 0
    assert captured.err == ""
    assert "Kind: standalone" in captured.out
    assert "Status: WARN" in captured.out
    _assert_all_seven_invariants_present(captured.out)
    for inv_id, name in enumerate(CANONICAL_INVARIANTS[:-1], start=1):
        assert f"[PASS] #{inv_id} {name}" in captured.out
    assert "[WARN] #7 envelope_coherence" in captured.out


def test_validate_log_hp_mismatch_fails(capsys: pytest.CaptureFixture[str]) -> None:
    fixture = FIXTURES_DIR / "invalid_hp_mismatch.json"
    code = main(["--validate-log", str(fixture)])
    captured = capsys.readouterr()

    assert code == 1
    assert captured.err == ""
    assert "Kind: envelope" in captured.out
    assert "Status: FAIL" in captured.out
    _assert_all_seven_invariants_present(captured.out)
    assert "[FAIL] #1 hp_mp_reconciliation" in captured.out
    for inv_id, name in enumerate(CANONICAL_INVARIANTS[1:], start=2):
        assert f"[PASS] #{inv_id} {name}" in captured.out


def test_validate_log_malformed_json_and_missing_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_file = tmp_path / "malformed.json"
    bad_file.write_text("{not valid json", encoding="utf-8")

    code_bad = main(["--validate-log", str(bad_file)])
    cap_bad = capsys.readouterr()
    assert code_bad == 1
    assert "malformed JSON" in cap_bad.err

    missing_file = tmp_path / "does_not_exist.json"
    code_missing = main(["--validate-log", str(missing_file)])
    cap_missing = capsys.readouterr()
    assert code_missing == 1
    assert str(missing_file) in cap_missing.err


def test_validate_log_utf8_bom_and_non_object_root(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bom_file = tmp_path / "valid_bom.json"
    bom_file.write_bytes(
        b"\xef\xbb\xbf" + (FIXTURES_DIR / "valid_envelope.json").read_bytes()
    )
    code_bom = main(["--validate-log", str(bom_file)])
    cap_bom = capsys.readouterr()
    assert code_bom == 0
    assert "Status: PASS" in cap_bom.out

    array_file = tmp_path / "array.json"
    array_file.write_text("[1, 2, 3]", encoding="utf-8")
    code_arr = main(["--validate-log", str(array_file)])
    cap_arr = capsys.readouterr()
    assert code_arr == 1
    assert "expected JSON object" in cap_arr.err


def test_validate_log_batch_pass_and_warn_only_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    batch_dir = tmp_path / "ok_batch"
    nested = batch_dir / "nested"
    nested.mkdir(parents=True)
    shutil.copy2(FIXTURES_DIR / "valid_envelope.json", batch_dir / "valid_envelope.json")
    shutil.copy2(FIXTURES_DIR / "standalone_warn.json", nested / "standalone_warn.json")

    code = main(["--validate-log-batch", str(batch_dir)])
    captured = capsys.readouterr()

    assert code == 0
    assert captured.err == ""
    assert "Total: 2 | PASS: 1 | WARN: 1 | FAIL: 0 | ERROR: 0" in captured.out
    _assert_all_seven_invariants_present(captured.out)
    assert "#1 hp_mp_reconciliation: PASS=2 WARN=0 FAIL=0" in captured.out
    assert "#7 envelope_coherence: PASS=1 WARN=1 FAIL=0" in captured.out


def test_validate_log_batch_with_fail_exits_one(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(["--validate-log-batch", str(FIXTURES_DIR)])
    captured = capsys.readouterr()

    assert code == 1
    assert captured.err == ""
    assert "Total: 4 | PASS: 1 | WARN: 1 | FAIL: 2 | ERROR: 0" in captured.out
    assert "[PASS]" in captured.out
    assert "[WARN]" in captured.out
    assert "[FAIL]" in captured.out
    assert "hp_mp_reconciliation" in captured.out
    _assert_all_seven_invariants_present(captured.out)
    assert "#1 hp_mp_reconciliation: PASS=2 WARN=0 FAIL=2" in captured.out
    assert "#7 envelope_coherence: PASS=3 WARN=1 FAIL=0" in captured.out


def test_validate_log_batch_glob_pattern(capsys: pytest.CaptureFixture[str]) -> None:
    pattern = str(FIXTURES_DIR / "*valid*.json")
    code = main(["--validate-log-batch", pattern])
    captured = capsys.readouterr()

    assert code == 1
    assert "Total: 2 | PASS: 1 | WARN: 0 | FAIL: 1 | ERROR: 0" in captured.out
    _assert_all_seven_invariants_present(captured.out)

    pass_only_pattern = str(FIXTURES_DIR / "valid_*.json")
    code_ok = main(["--validate-log-batch", pass_only_pattern])
    cap_ok = capsys.readouterr()
    assert code_ok == 0
    assert "Total: 1 | PASS: 1 | WARN: 0 | FAIL: 0 | ERROR: 0" in cap_ok.out


def test_validate_log_batch_corrupt_json_continues_and_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    batch_dir = tmp_path / "mixed"
    batch_dir.mkdir()
    shutil.copy2(FIXTURES_DIR / "valid_envelope.json", batch_dir / "a_valid.json")
    (batch_dir / "b_corrupt.json").write_text("{broken", encoding="utf-8")
    shutil.copy2(FIXTURES_DIR / "standalone_warn.json", batch_dir / "c_warn.json")

    code = main(["--validate-log-batch", str(batch_dir)])
    captured = capsys.readouterr()

    assert code == 1
    assert "[ERROR]" in captured.out
    assert "b_corrupt.json" in captured.out
    assert "Total: 3 | PASS: 1 | WARN: 1 | FAIL: 0 | ERROR: 1" in captured.out
    _assert_all_seven_invariants_present(captured.out)
    assert "#1 hp_mp_reconciliation: PASS=2 WARN=0 FAIL=0" in captured.out
    assert "#7 envelope_coherence: PASS=1 WARN=1 FAIL=0" in captured.out


def test_validate_log_batch_no_match_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pattern = str(tmp_path / "missing_*.json")
    code = main(["--validate-log-batch", pattern])
    captured = capsys.readouterr()

    assert code == 1
    assert "No battle-log files matched" in captured.err


def test_validate_log_live_flag_toggles_calibration(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fixture = FIXTURES_DIR / "live_calibrated_sample.json"

    strict_code = main(["--validate-log", str(fixture)])
    strict_cap = capsys.readouterr()
    assert strict_code == 1
    assert strict_cap.err == ""
    assert "Status: FAIL" in strict_cap.out
    assert "[FAIL] #1 hp_mp_reconciliation" in strict_cap.out
    assert "[FAIL] #2 per_round_monotonicity" in strict_cap.out
    assert "[FAIL] #3 uid_roster_stability" in strict_cap.out

    live_code = main(["--validate-log", str(fixture), "--live"])
    live_cap = capsys.readouterr()
    assert live_code == 0
    assert live_cap.err == ""
    assert "Status: WARN" in live_cap.out
    assert "[WARN] #1 hp_mp_reconciliation" in live_cap.out
    assert "[WARN] #2 per_round_monotonicity" in live_cap.out
    assert "[WARN] #3 uid_roster_stability" in live_cap.out
    for inv_id, name in enumerate(CANONICAL_INVARIANTS[3:], start=4):
        assert f"[PASS] #{inv_id} {name}" in live_cap.out


def test_validate_log_batch_with_live_flag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    batch_dir = tmp_path / "live_batch"
    batch_dir.mkdir()
    shutil.copy2(FIXTURES_DIR / "valid_envelope.json", batch_dir / "valid_envelope.json")
    shutil.copy2(
        FIXTURES_DIR / "live_calibrated_sample.json",
        batch_dir / "live_calibrated_sample.json",
    )

    strict_code = main(["--validate-log-batch", str(batch_dir)])
    strict_cap = capsys.readouterr()
    assert strict_code == 1
    assert "Total: 2 | PASS: 1 | WARN: 0 | FAIL: 1 | ERROR: 0" in strict_cap.out

    live_code = main(["--validate-log-batch", str(batch_dir), "--live"])
    live_cap = capsys.readouterr()
    assert live_code == 0
    assert "Total: 2 | PASS: 1 | WARN: 1 | FAIL: 0 | ERROR: 0" in live_cap.out
