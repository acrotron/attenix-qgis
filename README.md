# Attenix for QGIS

A QGIS plugin to open, calculate and check [Attenix](https://attenix.eu) noise studies in QGIS. It is installed with
Attenix Studio and uses the Attenix command-line tool that comes with it; the plugin itself never calculates.

- Design and scope of version 1: [docs/design.md](docs/design.md)
- User guide: [English](docs/user-guide.md), [Nederlands](docs/user-guide.nl.md)
- Changes: [CHANGELOG.md](CHANGELOG.md)
- Licence: GPL-2.0-or-later ([LICENSE](LICENSE)). The Attenix engine and command-line tool are separate programs under
  their own licence.

Status: version 1 ships with Attenix Studio 2026.12.51.1b (14 December 2026), which installs the plugin stamped with
the studio's version (2026.12.51.1); QGIS lists it as experimental.

## Layout

| Path | What |
|---|---|
| `attenix/` | The plugin (its folder name is the plugin's id): `plugin.py` (menu, toolbar, commands), `cli.py` (finding the command-line tool), `process.py` (running it, progress, Cancel), `tasks.py` (the background tasks), `study.py` (study, variants, runs folder), `layers.py` (groups, styles, results, contours), `check_dock.py`, `dialogs.py`, `i18n/` (Dutch translation) |
| `tests/` | pytest with headless PyQGIS; `tests/support/fake_attenix.py` stands in for the command-line tool and `tests/support/gpkgutil.py` writes small test GeoPackages |
| `scripts/` | `package.py` (the zip), `translations.py` (update, compile and check the translation), `test.cmd` (the tests with QGIS LTR on Windows), `gui_smoke.py` (a short check in a real QGIS) |

## Developing

Tests run in QGIS's own Python. On Windows, with the QGIS LTR folder in `ATTENIX_QGIS_ROOT` (for example
`C:\Program Files\QGIS 3.44.15`):

```bat
"%ATTENIX_QGIS_ROOT%\bin\python-qgis-ltr.bat" -m pip install --target "%TEMP%\attenix-qgis-pytest" pytest
scripts\test.cmd
```

`scripts\test.cmd` points `QGIS_CUSTOM_CONFIG_PATH` at a scratch folder, so the tests never touch your QGIS profile.
On Linux, in the `qgis/qgis` image as CI does: `QT_QPA_PLATFORM=offscreen python3 -m pytest`.

`tests/test_e2e_real_cli.py` runs the plugin against a real `attenix` (open, cancel a run, calculate, results and
indicator, check, contours) when `ATTENIX_E2E_CLI` (the CLI) and `ATTENIX_E2E_STUDY` (a study it can calculate, such as
Studio's nijmegen-oost example) are set, with `ATTENIX_HOME` when the CLI does not carry its modules; otherwise it is
skipped. `scripts/gui_smoke.py --cli <attenix.exe> --calculate` does the same in a real QGIS window.

Translations: every user-facing text goes through `tr("…")` (`attenix/i18n.py`). After changing texts run
`python scripts/translations.py update`, translate the new entries in `attenix/i18n/attenix_nl.ts` (natural Dutch with
Attenix's terms: onderzoek, berekening, waarneempunten, bronnen, rekenkern, variant, controleren), and
`python scripts/translations.py check`. The `.qm` file is compiled by `scripts/package.py`; Qt's tools are not needed.

The zip: `python scripts/package.py [--version <version>]` writes `dist/attenix-<version>.zip`, for *Plugins ▸ Manage
and Install Plugins ▸ Install from ZIP* and for Attenix Studio's setup (which unpacks its `attenix` folder to
`{app}\qgis\attenix`).
