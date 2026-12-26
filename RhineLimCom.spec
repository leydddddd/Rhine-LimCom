# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building RhineLimCom (--onedir Windows GUI bundle)."""

import os
from pathlib import Path

_NATIVE_DLL_NAMES = ("RhinesseInjector.dll", "RhinesseCore.dll", "LimbudNative.dll")

datas = [
    ("src/limbud_assist/ui/check.svg", "limbud_assist/ui"),
    ("src/limbud_assist/ui/chevron_down.svg", "limbud_assist/ui"),
    ("src/limbud_assist/ui/chevron_up.svg", "limbud_assist/ui"),
    ("data/ui_graph_map.json", "data"),
    ("data/md_events.yaml", "data"),
    ("data/md_theme_weights.yaml", "data"),
]
pathex = ["src"]
binaries = []
hiddenimports = [
    "rhinesse_loader",
    "rhinesse_loader.injector",
    "rhinesse_loader.session",
    "rhinesse_loader.cli",
    "rhinesse_loader.metadata",
    "rhinesse_loader.preflight",
    "limbud_assist.battle",
    "limbud_assist.battle.combat",
    "limbud_assist.battle.runner",
    "limbud_assist.mirror.runner",
    "limbud_assist.mirror.achievements",
    "limbud_assist.main_tasks.daily",
    "limbud_assist.main_tasks.claims",
    "limbud_assist.main_tasks.enkephalin",
]

_loader_candidates = []
_env_loader_dir = os.environ.get("RHINESSE_LOADER_DIR", "").strip()
if _env_loader_dir:
    _loader_candidates.append(Path(_env_loader_dir))
_loader_candidates.extend(
    (
        Path("..") / "RhinesseLoader",
        Path("../..") / "RhinesseLoader",
        Path("../../..") / "RhinesseLoader",
    )
)
for _cand in _loader_candidates:
    if not _cand.is_dir():
        continue
    _loader_root = _cand.resolve()
    _bundled_dlls = False
    for _bin_dir in (_loader_root / "build" / "bin", _loader_root):
        if all((_bin_dir / _dll).is_file() for _dll in _NATIVE_DLL_NAMES):
            for _dll in _NATIVE_DLL_NAMES:
                datas.append((str(_bin_dir / _dll), "."))
            _bundled_dlls = True
            break
    _loader_py = _loader_root / "python"
    if _loader_py.is_dir():
        pathex.append(str(_loader_py))
    if _bundled_dlls or _loader_py.is_dir():
        break

a = Analysis(
    ["src/limbud_assist/ui/app.py"],
    pathex=pathex,
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "_pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RhineLimCom",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="RhineLimCom",
)
