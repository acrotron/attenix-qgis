# Attenix for QGIS: design of version 1

Status: agreed scope (product owner, 4 December 2026: "yes, the right scope, start as proposed"). Tracking issue:
acrotron/attenix-studio#191.

## Purpose

Many municipalities and consultancies do their GIS work in QGIS. An Attenix study is a GeoPackage, so QGIS can open it
already, but without styling and without a way to calculate. This plugin is a thin window in QGIS onto the same study
and the same engine as Attenix Studio:

- it **never calculates itself**: it calls the installed `attenix` command-line tool, which comes with Studio's setup;
- it **never rebuilds Studio**: Studio stays the full workbench; the plugin hands over to Studio and back;
- it is **open source** (GPL-2.0-or-later, as QGIS plugins must be); the engine stays a separate, closed program that
  the plugin runs as a process.

## Version 1 scope

1. **Open a study.** Recognise an Attenix study GeoPackage (its `attenix_metadata` table), add its layers to the
   project in groups (Sources, Buildings and screens, Ground and terrain, Receivers, Results), each with the style the
   study carries in its `layer_styles` table (written by the engine; see *Engine contract*). Edit forms with value lists
   come with those styles, so editing in QGIS keeps the schema's values. Menu: *Attenix ▸ Open study…*, and opening a
   GeoPackage that is a study offers it.
2. **Calculate.** Calculate the open study, or one of its variants, in the background (a `QgsTask`) with progress in
   QGIS's task manager and Cancel. Then load the new run's results (`<study>.runs/<run>/results.gpkg`): the receiver
   levels styled by the legend scale, with a choice of indicator (Lden, Lnight, …) and of run. Contours through
   `attenix contours` when asked.
3. **Check.** Run the study check and list the problems in a dock panel (severity, layer, object, message); a click
   zooms to and selects the object.
4. **Licence.** Show the licence the CLI reports (*Attenix ▸ About*), and the run's licence in its run details.

Later (not version 1): hand-over buttons to and from Studio at the same map view (the plugin side of *Open in QGIS*),
Processing algorithms wrapping the CLI's import and export commands, contributions per source at a clicked receiver, a
difference map of two runs, and an import of QdB GeoPackages.

## Deployment (tested 4 December 2026 with QGIS 3.44.15 LTR)

The plugin ships **with Attenix Studio's setup**, at the version that matches the engine in that setup:

- **Files:** the setup installs the plugin folder to `{app}\qgis\attenix` (the folder name is the plugin's id,
  `attenix`).
- **Plugin path:** the setup adds `{app}\qgis` to the user's environment variable `QGIS_PLUGINPATH` (appending with `;`
  to a value that is there, never replacing it; removed again on uninstall) and broadcasts the change. Any QGIS
  installed now or later, in any profile, finds the plugin there.
- **Switched on:** QGIS lists a plugin it finds but does not load it until `[PythonPlugins] attenix=true` is in the
  profile's `QGIS\QGIS3.ini`. The setup writes that line into every existing profile under
  `%APPDATA%\QGIS\QGIS3\profiles\*\QGIS\QGIS3.ini` (adding the section when missing, changing nothing else).
  Studio checks at start-up for profiles that do not have the line yet (QGIS installed or a profile made after the
  setup) and adds it, with one notice. It never sets `false` back to `true`: a user who switched the plugin off keeps it
  off.
- **Tested cases** (with `QGIS_CUSTOM_CONFIG_PATH` pointing to a scratch folder, a probe plugin on `QGIS_PLUGINPATH`):
  | Case | Result |
  |---|---|
  | QGIS never started; only `QGIS3.ini` with the line written beforehand | loaded at QGIS's first start; QGIS kept the line |
  | plugin path set, no line | not loaded, and QGIS writes no line itself |
  | line added to a profile QGIS has used | loaded |
  | line added while QGIS runs | survives QGIS closing |
- **Without Studio:** the plugin can also be installed from a zip (*Plugins ▸ Install from ZIP*); it then asks for the
  `attenix` command-line tool, found on `PATH` or through Studio's installation. A release on plugins.qgis.org is
  possible later.

## Engine contract (the `attenix` command line)

The plugin uses only documented commands and files. What version 1 needs:

| Need | Command or file | State |
|---|---|---|
| Locate the CLI | `attenix --version` on `PATH`, else Studio's install folder (registry, `InstallLocation`) | exists |
| Calculate | `attenix calculate <study.gpkg> [--variant <name>]` writes a run into `<study>.runs/` | exists |
| Progress | `--progress-format jsonl`: one JSON object per line on standard error (`{"type":"progress","stage":…,"done":n,"total":m}`, then `{"type":"run","id":…,"folder":…,"state":…}`) | **to add** (engine) |
| Cancel | Ctrl+Break / SIGINT ends the run as cancelled (`InterruptHandler`) | exists; check from a GUI process on Windows |
| Results | `<study>.runs/<run>/run.json` and `results.gpkg` (docs: formats/runs-folder.md, geopackage-schema-v1.md) | exists |
| Contours | `attenix contours …` | exists |
| Check | `attenix check-study <study.gpkg> --format json` (the rule set of Studio's *Check study*) | **to add** (engine) |
| Styles | the `layer_styles` table of the study, written by the engine for every layer it knows; `attenix study styles <study.gpkg>` adds or refreshes them in an existing study | **to add** (engine; Studio writes them on save) |
| Licence | `attenix licence show --format json` (attenix#443) | later; until then the plugin shows "free licence" |

### Formats the plugin reads (agreed for version 1)

**Progress** (`attenix calculate … --progress-format jsonl`): standard error carries one JSON object per line; lines that
do not start with `{` are ordinary messages and are shown as they are.

```json
{"type":"progress","stage":"preparing|paths|receivers|grid|writing","done":1200,"total":5400,"message":"Receivers 1 200 of 5 400"}
{"type":"warning","message":"…"}
{"type":"run","id":"20261204-101500","folder":"E:\work\district.runs\20261204-101500","state":"completed|cancelled|failed"}
```

The `run` line comes last, once; `stage` values may grow (a reader shows an unknown stage by its `message`). The exit
code follows the CLI's existing codes.

**Check** (`attenix check-study <study.gpkg> --format json`, on standard output):

```json
{"format":"attenix-check/1","study":"E:\work\district.gpkg","errors":1,"warnings":2,
 "problems":[{"severity":"error|warning|info","code":"…","category":"…","layer":"roads","fid":12,"attribute":"surface","message":"…"}]}
```

`layer`, `fid` and `attribute` are null when a problem is about the whole study. The exit code is 0 when there is no
error, and the CLI's code for invalid input when there is one.

**Styles:** the GeoPackage extension table `layer_styles` as QGIS reads and writes it (`f_table_catalog`,
`f_table_schema`, `f_table_name`, `f_geometry_column`, `styleName`, `styleQML`, `styleSLD`, `useAsDefault`,
`description`, `owner`, `ui`, `update_time`), one default style per layer, `styleName` `attenix`, with the renderer, the
labels and the edit widgets (value maps from the schema's code lists, constraints for required values). The engine
writes them for the study's layers (`attenix study styles`, and when a study is created) and for `results.gpkg` when a
run writes it. A style a user saved under another name is never touched.

## Working with Studio on the same study

A GeoPackage must have one writer at a time. Rules:

- The plugin warns before it writes (an edit session or a calculation) when Studio has the study open: Studio's lock
  file of the study (to be documented with Studio's *Open in QGIS*).
- Studio re-reads a study that another program changed when its window is activated (Studio's existing behaviour to
  be confirmed; otherwise added with *Open in QGIS*).
- Runs are written only by the engine, which takes the run lock (runs-folder.md, *Locks*).

## Technical notes

- **QGIS versions:** 3.40 LTR and later, and QGIS 4 (Qt 6): import Qt only through `qgis.PyQt`, no Qt5-only enums.
- **Pure Python, no extra packages:** QGIS ships its own Python; the plugin uses the standard library and PyQGIS.
- **Processes:** the CLI runs inside a `QgsTask`, reading the JSON lines as they come. Version 1 uses Python's
  `subprocess` in the task's thread rather than `QProcess`: it starts the CLI on Windows in a process group of its own
  without a console window (`CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW`), which `QProcess` does not offer from
  Python, needs no event loop in the worker thread, and is the same under Qt 5 and Qt 6.
- **Cancel:** the first Cancel sends the CLI Ctrl+Break (Windows: a short helper process attaches to the CLI's console
  and sends `CTRL_BREAK_EVENT` to its process group, so QGIS itself is never attached to a console) or SIGINT
  (elsewhere); the CLI handles it as Ctrl+C and keeps what was finished (run `Incomplete`). Tested on 4 December 2026
  with `attenix calculate` 0.5.0 on a study: stopped within a second, exit code 130. After 60 s without an end a second
  interrupt stops it at once; 15 s later the process is ended. All of it is in `attenix/process.py` (`request_stop`).
- **Styles:** QGIS applies a layer's default style from `layer_styles` only when that table is registered in
  `gpkg_contents` (data type `attributes`), as QGIS registers it itself (tested 4 December 2026 with QGIS 3.44); the
  engine should register it so. A table without that registration is read by the plugin itself as a fallback.
- **Languages:** Dutch and English, following QGIS's locale, with Qt `.ts` translations.
- **Tests:** pytest with `qgis.testing` headless (`python-qgis-ltr.bat` locally; the `qgis/qgis` container in CI), and
  a fake `attenix` (a small script) for the process tests; end-to-end tests with the real CLI where it is installed.
- **Repository:** private until the first release, then public (product owner, 4 December 2026: "we can create a
  separate repository for it that is open-source").
