# LimbudAssist

Direct Bridge–first Windows desktop assistant for *Limbus Company* (Python 3.14 + PySide6 + BepInEx 6 IL2CPP loopback plugin).

## Safety Defaults
- **Direct Bridge First:** Reads live state and dispatches background-safe uGUI/`UIButton` actions over `http://127.0.0.1:8767` (with read-only `dry_run` mode supported).
- **Zero Accidental Paid Actions:** `lunacy_refill_limit` defaults to `0` (clamped to `[0, 3]`) and `allow_enkephalin_box` defaults to `false`.
- **v1 Scope Boundaries:** Mirror Dungeon supports Normal/Hard Floors 3 and 5, Clash Safety Guard (`off`, `pause_on_fatal`, `defend_hopeless`), and `system_only` / `aggressive` / `off` fusion modes.

## Development Quickstart

```powershell
pytest -W error
```
