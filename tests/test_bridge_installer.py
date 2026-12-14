from __future__ import annotations

from pathlib import Path
import zipfile

from limbud_assist.bridge import (
    BRIDGE_DLL_NAME,
    CONFLICTING_PLUGINS,
    GAME_EXE_NAME,
    detect_game_dir,
    find_bundled_bridge_dll,
    inspect_bepinex_status,
    install_bridge_plugin,
    uninstall_bridge_plugin,
)


def _create_bepinex_zip(zip_path: Path, *, include_traversal: bool = False) -> None:
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("winhttp.dll", b"winhttp")
        zf.writestr("doorstop_config.ini", b"[General]\nenabled=true\n")
        zf.writestr("BepInEx/core/BepInEx.Core.dll", b"bepinex-core")
        if include_traversal:
            zf.writestr("../../outside.txt", b"bad")


def test_inspect_bepinex_status_detects_components_and_conflicts(tmp_path: Path) -> None:
    missing = tmp_path / "MissingGame"
    missing_status = inspect_bepinex_status(missing)
    assert missing_status.game_dir_exists is False
    assert missing_status.game_exe_found is False
    assert missing_status.bepinex_installed is False
    assert missing_status.bridge_installed is False
    assert missing_status.bridge_path is None
    assert missing_status.conflicting_timeprobe_found is False
    assert missing_status.conflicting_paths == ()

    game_dir = tmp_path / "Limbus Company"
    game_dir.mkdir()
    (game_dir / GAME_EXE_NAME).write_bytes(b"exe")
    (game_dir / "winhttp.dll").write_bytes(b"doorstop")
    core_dir = game_dir / "BepInEx" / "core"
    core_dir.mkdir(parents=True)
    (core_dir / "BepInEx.Core.dll").write_bytes(b"core")

    bridge_path = game_dir / "BepInEx" / "plugins" / "LimbudBridge" / BRIDGE_DLL_NAME
    bridge_path.parent.mkdir(parents=True)
    bridge_path.write_bytes(b"bridge")

    probe_path = game_dir / "BepInEx" / "plugins" / "LimbusTimeProbe" / "LimbusTimeProbe.dll"
    probe_path.parent.mkdir(parents=True)
    probe_path.write_bytes(b"probe")

    status = inspect_bepinex_status(game_dir)
    assert CONFLICTING_PLUGINS == ("LimbusTimeProbe",)
    assert status.game_dir_exists is True
    assert status.game_exe_found is True
    assert status.bepinex_installed is True
    assert status.plugins_dir == game_dir / "BepInEx" / "plugins"
    assert status.bridge_installed is True
    assert status.bridge_path == bridge_path
    assert status.conflicting_timeprobe_found is True
    assert status.conflicting_paths == (probe_path,)


def test_install_bridge_plugin_bootstraps_bepinex_and_disables_timeprobe(tmp_path: Path) -> None:
    game_dir = tmp_path / "Limbus Company"
    game_dir.mkdir()
    (game_dir / GAME_EXE_NAME).write_bytes(b"exe")

    probe_dll = game_dir / "BepInEx" / "plugins" / "LimbusTimeProbe" / "LimbusTimeProbe.dll"
    probe_dll.parent.mkdir(parents=True)
    probe_dll.write_bytes(b"old-probe")

    source_dll = tmp_path / "build" / BRIDGE_DLL_NAME
    source_dll.parent.mkdir(parents=True)
    source_dll.write_bytes(b"limbud-bridge-v1")

    bep_zip = tmp_path / "BepInEx-Unity.IL2CPP-win-x64.zip"
    _create_bepinex_zip(bep_zip)

    bad_zip = tmp_path / "bad.zip"
    _create_bepinex_zip(bad_zip, include_traversal=True)
    bad_res = install_bridge_plugin(game_dir, bridge_dll=source_dll, bepinex_zip=bad_zip)
    assert bad_res.ok is False
    assert not (tmp_path / "outside.txt").exists()

    res = install_bridge_plugin(game_dir, bridge_dll=source_dll, bepinex_zip=bep_zip)
    expected_dest = game_dir / "BepInEx" / "plugins" / "LimbudBridge" / BRIDGE_DLL_NAME
    expected_disabled = probe_dll.with_name("LimbusTimeProbe.dll.disabled")

    assert res.ok is True
    assert res.dest_path == expected_dest
    assert expected_dest.read_bytes() == b"limbud-bridge-v1"
    assert (game_dir / "winhttp.dll").is_file()
    assert (game_dir / "BepInEx" / "core" / "BepInEx.Core.dll").is_file()
    assert not probe_dll.exists()
    assert expected_disabled.is_file()
    assert expected_disabled in res.disabled_conflicts

    post_status = inspect_bepinex_status(game_dir)
    assert post_status.bepinex_installed is True
    assert post_status.bridge_installed is True
    assert post_status.conflicting_timeprobe_found is False


def test_uninstall_bridge_plugin_removes_only_limbud_bridge(tmp_path: Path) -> None:
    game_dir = tmp_path / "Limbus Company"
    plugins = game_dir / "BepInEx" / "plugins"
    bridge_dll = plugins / "LimbudBridge" / BRIDGE_DLL_NAME
    other_dll = plugins / "OtherPlugin" / "OtherPlugin.dll"
    disabled_probe = plugins / "LimbusTimeProbe" / "LimbusTimeProbe.dll.disabled"

    bridge_dll.parent.mkdir(parents=True)
    other_dll.parent.mkdir(parents=True)
    disabled_probe.parent.mkdir(parents=True)
    bridge_dll.write_bytes(b"bridge")
    other_dll.write_bytes(b"other")
    disabled_probe.write_bytes(b"probe")

    res = uninstall_bridge_plugin(game_dir)
    assert res.ok is True
    assert not bridge_dll.exists()
    assert other_dll.is_file()
    assert disabled_probe.is_file()


def test_detect_game_dir_and_find_bundled_bridge_dll(tmp_path: Path) -> None:
    fake_game = tmp_path / "CustomSteam" / "Limbus Company"
    fake_game.mkdir(parents=True)
    (fake_game / GAME_EXE_NAME).write_bytes(b"exe")

    assert detect_game_dir(extra_candidates=[tmp_path / "Nope", fake_game]) == fake_game

    repo_like = tmp_path / "repo"
    debug_dll = repo_like / "bridge_plugin" / "bin" / "Debug" / "net6.0" / BRIDGE_DLL_NAME
    release_dll = repo_like / "bridge_plugin" / "bin" / "Release" / "net6.0" / BRIDGE_DLL_NAME
    debug_dll.parent.mkdir(parents=True)
    debug_dll.write_bytes(b"debug")
    assert find_bundled_bridge_dll(search_roots=[repo_like]) == debug_dll

    release_dll.parent.mkdir(parents=True)
    release_dll.write_bytes(b"release")
    assert find_bundled_bridge_dll(search_roots=[repo_like]) == release_dll


def test_install_error_paths_and_existing_bepinex_update(tmp_path: Path) -> None:
    missing_dir = tmp_path / "DoesNotExist"
    assert install_bridge_plugin(missing_dir).ok is False

    game_dir = tmp_path / "Limbus Company"
    game_dir.mkdir()
    assert install_bridge_plugin(game_dir, bridge_dll=tmp_path / "missing.dll").ok is False

    source_dll = tmp_path / BRIDGE_DLL_NAME
    source_dll.write_bytes(b"bridge-v2")
    assert install_bridge_plugin(game_dir, bridge_dll=source_dll, auto_install_bepinex=False).ok is False

    # Install into an existing BepInEx installation without zip
    (game_dir / "doorstop_config.ini").write_text("[General]\n", encoding="utf-8")
    core_dir = game_dir / "BepInEx" / "core"
    core_dir.mkdir(parents=True)
    (core_dir / "BepInEx.Core.dll").write_bytes(b"core")
    flat_probe = game_dir / "BepInEx" / "plugins" / "LimbusTimeProbe.dll"
    flat_probe.parent.mkdir(parents=True)
    flat_probe.write_bytes(b"flat-probe")

    res = install_bridge_plugin(game_dir, bridge_dll=source_dll)
    assert res.ok is True
    assert not flat_probe.exists()
    assert flat_probe.with_name("LimbusTimeProbe.dll.disabled").is_file()
    assert res.dest_path == game_dir / "BepInEx" / "plugins" / "LimbudBridge" / BRIDGE_DLL_NAME
    assert res.dest_path.read_bytes() == b"bridge-v2"
