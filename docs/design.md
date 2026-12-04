# Attenix for QGIS: design of version 1

Status: version 1, agreed on 4 December 2026.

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
difference map of two runs, and imports of GeoPackages made by other noise tools in QGIS.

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
| Progress | `--progress-format jsonl`: one JSON object per line on standard error (`{"type":"progress","stage":…,"done":n,"total":m}`, then `{"type":"run","id":…,"folder":…,"state":…}`) | Attenix 2026.12.50.1 |
| Cancel | Ctrl+Break / SIGINT ends the run as on Ctrl+C (`InterruptHandler`); `--cancel-file <path>` as well | exists; Ctrl+Break from QGIS tested; cancel file since Attenix 2026.12.50.1 |
| Results | `<study>.runs/<run>/run.json` and `results.gpkg` (docs: formats/runs-folder.md, geopackage-schema-v1.md) | exists |
| Contours | `attenix contours …` | exists |
| Check | `attenix check-study <study.gpkg> [--variant <name>] --format json` (the rule set of Studio's *Check study*) | Attenix 2026.12.50.1 |
| Styles | the `layer_styles` table of the study, written by the engine for every layer it knows; `attenix study styles <study.gpkg>` adds or refreshes them in an existing study | Attenix 2026.12.50.1 (Studio writes them on save: to do) |
| Licence | `attenix licence show --format json` (a later engine version) | later; until then the plugin shows "free licence" |

### Formats the plugin reads (as implemented in Attenix 2026.12.50.1)

**Progress** (`attenix calculate … --progress-format jsonl`; also `recalculate`): standard error carries one JSON
object per line, flushed per line, in ASCII; lines that do not start with `{` are ordinary messages and are shown as
they are. Standard output, results and exit codes are as without the option.

```json
{"type":"progress","stage":"preparing","done":0,"total":0,"message":"reading the study"}
{"type":"progress","stage":"preparing","done":0,"total":412,"message":"plan: full, 412 receivers in 4 work units"}
{"type":"progress","stage":"receivers","done":391,"total":412,"message":"calculating: 391 of 412 receivers (94.9 %), …"}
{"type":"progress","stage":"grid","done":2140,"total":6659,"message":"grid kaart: level 2 of 3 (20 m), 2140 of 6659 points (32.1 %), …"}
{"type":"progress","stage":"writing","done":0,"total":0,"message":"writing the results"}
{"type":"warning","message":"…"}
{"type":"run","id":"20261204-100219","folder":"E:\work\district.runs\20261204-100219","state":"completed"}
```

- `stage` is `preparing`, `receivers`, `grid` or `writing`, in that order; values may grow (a reader shows an unknown
  stage by its `message`). `total` 0 means the amount is not known yet. Progress lines come at most once a second.
- The `run` line comes last and once, also after an error message and from a second Ctrl+C. `state` follows the exit
  code: `completed` (0), `cancelled` (130), `failed` (any other). `id` and `folder` are `null` with `--out`, and when a
  run whose input was refused was removed.
- `--no-progress` suppresses every JSON line, the `run` line included: the plugin never passes it.
- The plugin shows the stages on one bar: preparing 0–5 %, receivers 5–95 % (5–50 % when the study has grids, the grids
  50–95 %), writing 95–100 %; the bar never goes back.

**Cancel:** the plugin sends Ctrl+Break (see *Technical notes*); the CLI stops as on one Ctrl+C (finished work kept,
run `Incomplete`, exit 130). `--cancel-file <path>` stops it in the same way when the file exists (looked for every
250 ms, and at the start; a new path for every run): the plugin passes it when the CLI offers it and creates the file
only when Ctrl+Break could not be sent.

**Check** (`attenix check-study <study.gpkg> [--variant <name>] --format json`, on standard output; indented over
several lines, so the whole output is one JSON value):

```json
{
  "format": "attenix-check/1",
  "study": "E:\work\district.gpkg",
  "errors": 1,
  "warnings": 0,
  "problems": [
    {"severity": "error", "code": "attributes.missing", "category": "attributes", "layer": "obstacles", "fid": 3,
     "attribute": "height", "message": "b3.height: …", "id": "b3", "name": null}
  ]
}
```

`severity` is `error`, `warning` or `info`. `layer`, `fid`, `attribute`, `id` and `name` are `null` for a problem that
has none, such as one about the whole study. Exit code 0 without errors, 3 with errors, 4 when the study's editions are
not installed (no JSON then; the plugin says that the study's calculation methods are not installed). A variant is
checked with `--variant`, with its study's settings.

**Styles:** QGIS's table `layer_styles` (`id`, `f_table_catalog`, `f_table_schema`, `f_table_name`,
`f_geometry_column`, `styleName`, `styleQML`, `styleSLD`, `useAsDefault`, `description`, `owner`, `ui`,
`update_time`), registered in `gpkg_contents` as an attributes table, one default style per layer named `attenix`, with
the renderer, labels and edit form (aliases, value maps, constraints). QGIS applies them itself when it opens a layer.
The engine writes them for a study's layers (`attenix study styles <study.gpkg>`, and the commands that write a
study's layers) and for `receiver_results` and `grid_results` of every run's `results.gpkg`: graduated on `Lden` in the
11 classes of DIN 45682 Table B.1, with the level as label from 1:2 500 (`round("Lden", 1)`). When the user chooses
another indicator, the plugin keeps that style and changes only its attribute (and the label's column). A style a user
saved under another name is never touched.

## Working with Studio on the same study

A GeoPackage must have one writer at a time. Rules:

- **Studio's lock file:** while Attenix Studio has a study open, it holds `<study>.gpkg.studio.lock` next to it, a
  hidden file kept open with read sharing only, holding JSON `{"format":"attenix-studio-lock/1","program","version",
  "user","computer","processId","opened"}`. To test it, open the file for writing: a sharing violation means Studio
  holds the study; a file that opens means it was left behind and counts for nothing.
- The plugin warns before it writes (an edit session or a calculation) when Studio holds the study, naming the user and
  computer from the lock file (to do).
- Studio compares the study's state when its window is activated and offers *Read again* when another program changed
  it.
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
  engine registers it so (since Attenix 2026.12.50.1). A table without that registration is read by the plugin itself as a fallback.
- **Languages:** Dutch and English, following QGIS's locale, with Qt `.ts` translations.
- **Tests:** pytest with `qgis.testing` headless (`python-qgis-ltr.bat` locally; the `qgis/qgis` container in CI), and
  a fake `attenix` (a small script) for the process tests; end-to-end tests with the real CLI where it is installed.
- **Repository:** open source under GPL-2.0-or-later.
