<div align="center">

### RhineLimCom

---

<div>
    <img alt="Version" src="https://img.shields.io/badge/version-0.1.0-F2B705?style=flat-square">
    <img alt="Python" src="https://img.shields.io/badge/Python-3.14%2B-3776AB?style=flat-square&logo=python&logoColor=white">
    <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6?style=flat-square">
    <a href="https://ko-fi.com/leyddddd"><img alt="Ko-fi" src="https://img.shields.io/badge/Ko--fi-Support%20Me-FF5E5B?style=flat-square&logo=ko-fi&logoColor=white"></a>
</div>
</div>

---

### Features
- **Daily Routine** — Runs your enabled daily tasks in order and stops safely when you press the stop hotkey.
- **Auto Battle** — Battles any stage you choose with configurable clash, E.G.O, and result handling.
- **Mirror Dungeon** — Automates Normal and Hard runs with route, team, shop, and event choices.
- **Battle Tools** — Checks battle logs and provides diagnostics and optional gameplay tuning: one-shot kill, recover hp, god mode.
- **Game Speed** — Speeds up menus and battles with built-in safety checks.

### Direct Bridge & Transition-Aware Navigation
- **Native Bridge** — Connects to the game without installing BepInEx or changing the game folder.
- **Screen & Roster Sync** — Keeps teams, deployment order, and menus synchronized with the live game.

---

## Screenshots

<img width="1225" height="775" alt="image" src="https://github.com/user-attachments/assets/b0eb09c4-88b5-4264-9d36-703fabc1dc83" />

---

## Quick Start

### Run from Source

**Requirements:** Windows 10 / 11 (64-bit) and Python `3.14+`

```powershell
git clone https://github.com/leydddddd/Rhine-LimCom.git
cd Rhine-LimCom

pip install --no-deps --no-build-isolation -e .

# Launch the Desktop App
limbud-assist-ui
```

1. Open **Settings → Native Bridge Loader** and click **Attach Native Bridge** (or enable **Auto-Attach**; click **Detach Native Bridge** when done). Direct Bridge attaches on demand with zero BepInEx and zero files written to the game directory.
2. Launch **Limbus Company** and start **Daily Routine**, **Auto Battle**, or **Mirror Dungeon** from the Desktop UI.

*(CLI mode is also available via `limbud-assist --health`, `limbud-assist --dry-run --mode mirror`, or `limbud-assist --mode battle`. Running Direct Bridge from source requires the 3 `RhinesseLoader` native DLLs — `RhinesseInjector.dll`, `RhinesseCore.dll`, and `LimbudNative.dll` — in `../RhinesseLoader/build/bin` or configured via **Settings → Native Bridge Loader → Loader Directory**. Use **Settings → Legacy BepInEx Installer** only if you need to clean up an older BepInEx install.)*

### Default Hotkeys
- **`F8`** — Pause / Resume
- **`F9`** — Stop cleanly

*(All settings and hotkeys can be customized in the Desktop UI or in [`config.yaml`](config.yaml).)*

### Running Tests

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
pytest -W error
```

---

## Milestones & Roadmap

- [x] **Direct Bridge Loopback & Zero-BepInEx `RhinesseLoader` Integration**
- [x] **Transition-Aware Navigation Graph & Live Account / Roster Sync**
- [x] **Mirror Dungeon Floor Routing, Pre-Battle `1st–12th` Formation & Season 5 Shop Automation**
- [x] **Standalone Auto Battle, Battle Log Tuning, Runtime Features & Diagnostics Tab**
- [ ] **Luxcavation (EXP & Thread) Farming Automation**
- [ ] **Refraction Railway Automation**
- [ ] **Story & Event Stage Farming**
- [ ] **Custom Workflow Builder & Portable Release Packaging**

---

## Acknowledgements

Built with the help of great open-source projects:

- [PySide6](https://doc.qt.io/qtforpython-6/) — Desktop interface
- [PyYAML](https://pyyaml.org/) & [Requests](https://requests.readthedocs.io/) — Configuration and local loopback bridge client
- [nlohmann/json](https://github.com/nlohmann/json) & [MinHook](https://github.com/TsudaKageyu/minhook) — Native bridge serialization and runtime hooks
- [BepInEx](https://github.com/BepInEx/BepInEx) — Legacy plugin framework (optional cleanup compatibility for older installs; Direct Bridge now uses zero-BepInEx `RhinesseLoader`)

---

## Disclaimer

This project is open-source and intended for personal and educational use only. Everything runs locally on your machine. You are responsible for complying with the game's Terms of Service and assume all risks associated with using automation tools or plugins.

---

If you find this project helpful, feel free to leave a ⭐ Star on GitHub, report bugs in Issues, or open a pull request!
