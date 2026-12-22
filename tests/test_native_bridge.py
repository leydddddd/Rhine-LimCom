from __future__ import annotations

import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import urllib.error

import pytest

from limbud_assist import cli
from limbud_assist.bridge import native_bridge
from limbud_assist.bridge.native_bridge import (
    CORE_DLL_NAME,
    DEFAULT_BRIDGE_URL,
    DEFAULT_PROCESS_NAME,
    INJECTOR_DLL_NAME,
    NATIVE_PLUGIN_DLL_NAME,
    VALID_DELIVERY_MODES,
    NativeAttachResult,
    detach_native_bridge,
    ensure_native_bridge_attached,
    find_rhinesse_artifacts,
    find_rhinesse_python_root,
    inspect_native_loader_status,
    is_bridge_healthy,
    parse_bridge_port,
)
from limbud_assist.config import AppConfig


class _FakeHttpResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _create_fake_loader(root: Path, *, with_core: bool = True, with_plugin: bool = True, with_python: bool = True) -> Path:
    bin_dir = root / "build" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    (bin_dir / INJECTOR_DLL_NAME).write_bytes(b"inj")
    if with_core:
        (bin_dir / CORE_DLL_NAME).write_bytes(b"core")
    if with_plugin:
        (bin_dir / NATIVE_PLUGIN_DLL_NAME).write_bytes(b"plug")
    if with_python:
        pkg_dir = root / "python" / "rhinesse_loader"
        pkg_dir.mkdir(parents=True, exist_ok=True)
        (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
    return bin_dir


def test_constants_and_parse_bridge_port() -> None:
    assert INJECTOR_DLL_NAME == "RhinesseInjector.dll"
    assert CORE_DLL_NAME == "RhinesseCore.dll"
    assert NATIVE_PLUGIN_DLL_NAME == "LimbudNative.dll"
    assert DEFAULT_BRIDGE_URL == "http://127.0.0.1:8767"
    assert DEFAULT_PROCESS_NAME == "LimbusCompany.exe"
    assert VALID_DELIVERY_MODES == ("manual_map", "standard")

    assert parse_bridge_port("http://127.0.0.1:9001") == 9001
    assert parse_bridge_port("127.0.0.1:8768/health") == 8768
    assert parse_bridge_port("http://127.0.0.1") == 8767
    assert parse_bridge_port("") == 8767
    assert parse_bridge_port("http://[::1]:bad", default=8888) == 8888


def test_artifact_and_python_discovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RHINESSE_LOADER_DIR", raising=False)
    loader_root = tmp_path / "RhinesseLoader"
    bin_dir = _create_fake_loader(loader_root)

    inj, plug = find_rhinesse_artifacts(str(loader_root))
    assert inj == (bin_dir / INJECTOR_DLL_NAME).resolve()
    assert plug == (bin_dir / NATIVE_PLUGIN_DLL_NAME).resolve()

    # Env var discovery
    monkeypatch.setenv("RHINESSE_LOADER_DIR", str(loader_root))
    inj_env, plug_env = find_rhinesse_artifacts()
    assert inj_env == (bin_dir / INJECTOR_DLL_NAME).resolve()
    assert plug_env == (bin_dir / NATIVE_PLUGIN_DLL_NAME).resolve()

    py_root = find_rhinesse_python_root()
    assert py_root == (loader_root / "python").resolve()

    status = inspect_native_loader_status(str(loader_root))
    assert status.ready is True
    assert status.missing == []
    assert status.injector_dll == (bin_dir / INJECTOR_DLL_NAME).resolve()
    assert status.core_dll == (bin_dir / CORE_DLL_NAME).resolve()
    assert status.plugin_dll == (bin_dir / NATIVE_PLUGIN_DLL_NAME).resolve()
    assert status.python_root == (loader_root / "python").resolve()
    assert status.python_package_available is True

    # Missing artifacts report cleanly
    empty_dir = tmp_path / "empty_loader"
    empty_dir.mkdir()
    monkeypatch.delenv("RHINESSE_LOADER_DIR", raising=False)
    with patch("limbud_assist.bridge.native_bridge._artifact_search_dirs", return_value=[empty_dir]), \
         patch("limbud_assist.bridge.native_bridge.find_rhinesse_python_root", return_value=None), \
         patch("limbud_assist.bridge.native_bridge.importlib.util.find_spec", return_value=None):
        assert find_rhinesse_artifacts(str(empty_dir)) == (None, None)
        missing_status = inspect_native_loader_status(str(empty_dir))
        assert missing_status.ready is False
        assert set(missing_status.missing) == {
            INJECTOR_DLL_NAME,
            CORE_DLL_NAME,
            NATIVE_PLUGIN_DLL_NAME,
            "rhinesse_loader",
        }


def test_is_bridge_healthy_formats_and_errors() -> None:
    with patch("urllib.request.urlopen", return_value=_FakeHttpResponse(b'{"status": "ok"}')):
        assert is_bridge_healthy("http://127.0.0.1:8767") is True

    with patch("urllib.request.urlopen", return_value=_FakeHttpResponse(b'{"ok": true}')):
        assert is_bridge_healthy("http://127.0.0.1:8767") is True

    with patch("urllib.request.urlopen", return_value=_FakeHttpResponse(b'{"ok": false}')):
        assert is_bridge_healthy("http://127.0.0.1:8767") is False

    with patch("urllib.request.urlopen", return_value=_FakeHttpResponse(b"not json")):
        assert is_bridge_healthy("http://127.0.0.1:8767") is False

    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("refused")):
        assert is_bridge_healthy("http://127.0.0.1:8767") is False


def test_ensure_native_bridge_attached_already_healthy() -> None:
    with patch("limbud_assist.bridge.native_bridge.is_bridge_healthy", return_value=True):
        res = ensure_native_bridge_attached(bridge_url="http://127.0.0.1:8767")
    assert res.ok is True
    assert res.already_attached is True
    assert res.port == 8767


def test_ensure_native_bridge_attached_invalid_mode() -> None:
    res = ensure_native_bridge_attached(delivery_mode="invalid_mode")
    assert res.ok is False
    assert "Invalid delivery mode" in res.message


def test_ensure_native_bridge_attached_missing_artifacts(tmp_path: Path) -> None:
    partial_root = tmp_path / "partial"
    _create_fake_loader(partial_root, with_core=False, with_plugin=False, with_python=False)

    with patch("limbud_assist.bridge.native_bridge.is_bridge_healthy", return_value=False), \
         patch("limbud_assist.bridge.native_bridge._artifact_search_dirs", return_value=[partial_root / "build" / "bin"]):
        res = ensure_native_bridge_attached(loader_dir=str(partial_root))
    assert res.ok is False
    assert CORE_DLL_NAME in res.message
    assert NATIVE_PLUGIN_DLL_NAME in res.message


def test_ensure_native_bridge_attached_success_and_standard_mode(tmp_path: Path) -> None:
    loader_root = tmp_path / "RhinesseLoader"
    bin_dir = _create_fake_loader(loader_root)

    fake_client = MagicMock()
    fake_client.attach.return_value = SimpleNamespace(port=8767, pid=4242, already_attached=False)

    with patch("limbud_assist.bridge.native_bridge.is_bridge_healthy", side_effect=[False, True]), \
         patch("limbud_assist.bridge.native_bridge._import_rhinesse_client", return_value=fake_client):
        res = ensure_native_bridge_attached(
            bridge_url="http://127.0.0.1:8767",
            delivery_mode="manual_map",
            loader_dir=str(loader_root),
            timeout_sec=10.0,
        )
    assert res.ok is True
    assert res.pid == 4242
    assert res.port == 8767
    assert res.already_attached is False
    fake_client.attach.assert_called_once_with(
        DEFAULT_PROCESS_NAME,
        mode="manual_map",
        port=8767,
        plugins=[str((bin_dir / NATIVE_PLUGIN_DLL_NAME).resolve())],
        wipe_headers=True,
        timeout=10.0,
        injector_dll=str((bin_dir / INJECTOR_DLL_NAME).resolve()),
    )

    fake_client.reset_mock()
    with patch("limbud_assist.bridge.native_bridge.is_bridge_healthy", side_effect=[False, True]), \
         patch("limbud_assist.bridge.native_bridge._import_rhinesse_client", return_value=fake_client):
        res_std = ensure_native_bridge_attached(
            bridge_url="http://127.0.0.1:8767",
            delivery_mode="standard",
            loader_dir=str(loader_root),
        )
    assert res_std.ok is True
    assert fake_client.attach.call_args.kwargs["wipe_headers"] is False
    assert fake_client.attach.call_args.kwargs["mode"] == "standard"


def test_ensure_native_bridge_attached_timeout_and_exception(tmp_path: Path) -> None:
    loader_root = tmp_path / "RhinesseLoader"
    _create_fake_loader(loader_root)

    fake_client = MagicMock()
    fake_client.attach.return_value = SimpleNamespace(port=8767, pid=1111, already_attached=False)

    with patch("limbud_assist.bridge.native_bridge.is_bridge_healthy", return_value=False), \
         patch("limbud_assist.bridge.native_bridge._import_rhinesse_client", return_value=fake_client), \
         patch("limbud_assist.bridge.native_bridge.time.monotonic", side_effect=[0.0, 0.5, 4.0]), \
         patch("limbud_assist.bridge.native_bridge.time.sleep"):
        res_timeout = ensure_native_bridge_attached(loader_dir=str(loader_root))
    assert res_timeout.ok is False
    assert res_timeout.pid == 1111
    assert "3s" in res_timeout.message

    fake_client.attach.side_effect = RuntimeError("process not found")
    with patch("limbud_assist.bridge.native_bridge.is_bridge_healthy", return_value=False), \
         patch("limbud_assist.bridge.native_bridge._import_rhinesse_client", return_value=fake_client):
        res_err = ensure_native_bridge_attached(loader_dir=str(loader_root))
    assert res_err.ok is False
    assert "process not found" in res_err.message


def test_detach_native_bridge_success_http_error_and_unreachable() -> None:
    with patch("urllib.request.urlopen", return_value=_FakeHttpResponse(b'{"status": "unloading"}')):
        res_ok = detach_native_bridge(bridge_url="http://127.0.0.1:8767")
    assert res_ok.ok is True
    assert res_ok.port == 8767
    assert "unloading" in res_ok.message

    http_err = urllib.error.HTTPError(
        url="http://127.0.0.1:8767/core/detach",
        code=404,
        msg="Not Found",
        hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(b""),
    )
    try:
        with patch("urllib.request.urlopen", side_effect=http_err):
            res_404 = detach_native_bridge(bridge_url="http://127.0.0.1:8767")
    finally:
        http_err.close()
    assert res_404.ok is False
    assert "HTTP 404" in res_404.message

    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")):
        res_down = detach_native_bridge(bridge_url="http://127.0.0.1:8767")
    assert res_down.ok is False
    assert "unreachable" in res_down.message


def test_cli_attach_detach_and_auto_attach_in_run_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg_path = tmp_path / "missing.yaml"

    with pytest.raises(SystemExit):
        cli.main(["--help"])
    help_text = capsys.readouterr().out
    assert "--attach" in help_text
    assert "--detach" in help_text

    ok_res = NativeAttachResult(ok=True, port=8767, pid=123, already_attached=False, message="attached")
    fail_res = NativeAttachResult(ok=False, port=8767, pid=0, already_attached=False, message="failed")

    with patch("limbud_assist.cli.ensure_native_bridge_attached", return_value=ok_res) as mock_attach:
        rc = cli.main(["--config", str(cfg_path), "--attach"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["pid"] == 123
    mock_attach.assert_called_once()

    with patch("limbud_assist.cli.ensure_native_bridge_attached", return_value=fail_res):
        rc = cli.main(["--config", str(cfg_path), "--attach"])
    assert rc == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False

    with patch("limbud_assist.cli.detach_native_bridge", return_value=ok_res) as mock_detach:
        rc = cli.main(["--config", str(cfg_path), "--detach"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    mock_detach.assert_called_once()

    with patch("limbud_assist.cli.detach_native_bridge", return_value=fail_res):
        rc = cli.main(["--config", str(cfg_path), "--detach"])
    assert rc == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False

    # _run_mode aborts when live + auto_attach fails
    cfg = AppConfig()
    with patch("limbud_assist.cli.ensure_native_bridge_attached", return_value=fail_res) as mock_auto, \
         patch("limbud_assist.cli.DirectBridgeClient") as mock_client_cls:
        rc = cli._run_mode("claim", cfg, force_dry_run=False)
    assert rc == 1
    mock_auto.assert_called_once()
    mock_client_cls.assert_not_called()

    # _run_mode skips auto_attach in dry-run
    fake_runner = MagicMock()
    fake_runner.return_value.run.return_value = {"ok": True}
    with patch("limbud_assist.cli.ensure_native_bridge_attached") as mock_auto_dry, \
         patch("limbud_assist.cli.DirectBridgeClient") as mock_client_cls, \
         patch("limbud_assist.main_tasks.claims.AutoClaimRunner", fake_runner):
        rc = cli._run_mode("claim", cfg, force_dry_run=True)
    assert rc == 0
    mock_auto_dry.assert_not_called()
    mock_client_cls.assert_called_once()
