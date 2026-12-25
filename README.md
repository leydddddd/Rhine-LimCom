<div align="center">

### RhineLimCom

---

<div>
    <img alt="Version" src="https://img.shields.io/badge/version-0.1.0-F2B705?style=flat-square">
    <img alt="Python" src="https://img.shields.io/badge/Python-3.14%2B-3776AB?style=flat-square&logo=python&logoColor=white">
    <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6?style=flat-square">
</div>
</div>

---

### Features
- **One-Click Daily Routine**: Runs enabled daily tasks in order—Enkephalin conversion to Modules (with Lunacy refill defaulting to `0` and Enkephalin Box spending disabled by default), Mailbox, Battle Pass, and Mirror Dungeon Achievement claims (with a hard safety lock against Lunacy level purchases). Stops cleanly whenever you press the stop hotkey.
- **Standalone Auto Battle**: Automates combat on any stage you navigate to manually (Story, Luxcavation, Refraction Railway, Events, or Mirror Dungeon) in **Continuous Watch (Standby)** or **Single Battle** mode. Choose **Static Clash Selection** (`Win Rate` / `Damage`) or **Smart Battle** with Clash Guard (`Defend Hopeless` / `Pause on Fatal`), Awakening E.G.O policy (`Boss Turn-1` / `Clash Rescue` / `Both`), solo-only Round-1 defense, in-battle Abnormality choice handling, and result auto-confirmation.
- **Mirror Dungeon Automation (Normal / Hard, Floors 3 & 5)**: Runs automated backward-DP floor routing (`Events & Shops`, `Balanced`, `Combat Heavy`, or `Custom` weights) with automatic low-HP Heal/Shop overrides, pre-battle **Team Formation** reading each stage's dynamic `Total Participant` cap (`5/5`–`12/12`) and deploying available Sinners in your exact `1st–12th` priority order, Season 5 Rest Stop Shop strategy (Heal/Revive, Buy with cost reserve, Normal & Keyword Refreshes, Enhance, and Fixed-Recipe / Keyword Fusion), and Choice Event / E.G.O Gift policies.
- **Battle Log Validation, Tuning & Runtime Features**: Monitor-only by default, with a 7-invariant telemetry consistency validator, fail-closed tuning controls, offline dry-run preview, live diagnostics inspector, and flag-gated runtime adjustments (`Battle Speed`, `One-Shot Enemies`, `Clash Dominance`) consolidated in the **Battle** tab.
- **Custom Game Speed (`1.0x` – `10.0x`) & Safety Guards**: Speed up menus and battle replays over local loopback (`http://127.0.0.1:8767`) with read-only `dry_run` mode and continuous integrity-monitor safety checks.

### Direct Bridge & Transition-Aware Navigation
- **Zero-BepInEx On-Demand Attachment**: Attaches to *Limbus Company* via `RhinesseLoader` (`RhinesseInjector.dll`, `RhinesseCore.dll`, `LimbudNative.dll`) with zero files written into the Steam game directory, plus optional legacy BepInEx cleanup in Settings.
- **Transition-Aware Screen & Roster Sync**: Syncs saved teams and `1st–12th` deployment orders directly from the live game in one click, while classifying loading screens, progress bars, connecting overlays, fades, and input blockers so UI and dungeon transitions stay synchronized.

---

## Screenshots

<!-- Add an updated desktop screenshot of RhineLimCom here once captured from a live Windows session. -->
*Desktop UI preview coming soon (Limbus Yellow / Red / Black tactical glass theme across Main, Battle, Mirror Dungeon, and Settings tabs).*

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
