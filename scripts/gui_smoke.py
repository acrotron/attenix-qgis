"""A short GUI smoke test on a desktop with QGIS: the plugin deployed as Attenix Studio's setup deploys it.

    python scripts/gui_smoke.py --qgis "C:\\Program Files\\QGIS 3.44.15\\bin\\qgis-ltr-bin.exe" --scratch <scratch folder>
        [--zip dist\\attenix-<version>.zip] [--study <study.gpkg>] [--locale nl]

It unpacks the zip into ``<scratch>\\plugins\\attenix``, points ``QGIS_PLUGINPATH`` at that folder's parent and
``QGIS_CUSTOM_CONFIG_PATH`` at a scratch profile with ``[PythonPlugins] attenix=true`` written into its
``QGIS\\QGIS3.ini`` beforehand (as the setup does), starts QGIS, and lets QGIS run ``smoke_code.py`` (``--code``): it
checks that the plugin is loaded with its menu, opens the study and its newest results when given, saves a
screenshot, writes ``<scratch>\\report.json`` and closes QGIS. The user's own QGIS profile is never touched. It does
not start when the file named by ``ATTENIX_UI_TEST_LOCK`` says ``PAUSED`` (a console shared with UI tests).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = Path(os.environ["ATTENIX_UI_TEST_LOCK"]) if os.environ.get("ATTENIX_UI_TEST_LOCK") else None

SMOKE_CODE = r'''
import json, os, traceback
from qgis.PyQt.QtCore import QTimer
import qgis.core
import qgis.utils

report_path = os.environ["ATTENIX_SMOKE_REPORT"]
with open(report_path + ".started", "w", encoding="utf-8") as handle:
    handle.write("the smoke code runs")
report = {}


def finish():
    try:
        iface = qgis.utils.iface
        report["loaded"] = "attenix" in qgis.utils.plugins
        report["active"] = "attenix" in qgis.utils.active_plugins
        window = iface.mainWindow()
        report["menus"] = [a.text() for a in window.menuBar().actions()]
        plugin = qgis.utils.plugins.get("attenix")
        study = os.environ.get("ATTENIX_SMOKE_STUDY")
        if plugin is not None and study:
            from attenix import layers, study as studies
            group = plugin.open_study(study)
            report["groups"] = [child.name() for child in group.children()]
            report["layers"] = [node.layer().name() for node in group.findLayers()]
            report["about"] = plugin.about_text()
            if os.environ.get("ATTENIX_SMOKE_CALCULATE"):
                calculate(plugin, study)
                return
            runs = [run for run in studies.list_runs(study, None) if run.has_results]
            if runs:
                shown = layers.load_results(study, runs[0], "Lden")
                report["results"] = [layer.name() for layer in shown]
        show()
    except Exception:
        report["error"] = traceback.format_exc()
        write_and_quit()


def show():
    from qgis.PyQt.QtWidgets import QApplication
    QApplication.processEvents()
    qgis.utils.iface.mapCanvas().refreshAllLayers()
    QTimer.singleShot(4000, shoot)


def calculate(plugin, study):
    """As Attenix > Calculate does after its dialog: the task in QGIS's task manager, then the results."""
    from attenix.tasks import CalculateTask
    from attenix import layers
    progress = []

    def done(task, ok):
        plugin._calculated(task, ok)
        report["calculation"] = {"ok": ok, "state": task.state, "run": task.run_id, "exit": task.returncode,
                                 "progress": progress[:3] + progress[-3:]}
        report["results"] = [layer.name() for layer in layers.study_layers_in_project(study)] + [
            layer.name() for layer in qgis.core.QgsProject.instance().mapLayers().values()
            if layer.customProperty(layers.KIND_PROPERTY) == "results"]
        report["messages"] = [item.text() for item in qgis.utils.iface.messageBar().items()]
        show()

    cli = plugin.require_cli()
    task = CalculateTask(cli, study, on_done=done)
    task.progressChanged.connect(lambda value: progress.append(round(value, 1)))
    plugin.start_task(task)


def shoot():
    try:
        image = os.environ["ATTENIX_SMOKE_SCREENSHOT"]
        report["screenshot"] = qgis.utils.iface.mainWindow().grab().save(image)
    except Exception:
        report["error"] = traceback.format_exc()
    write_and_quit()


def write_and_quit():
    with open(report_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    from qgis.core import QgsProject
    QgsProject.instance().setDirty(False)  # no question to save the project
    qgis.utils.iface.actionExit().trigger()


def wait_for_window():
    iface = qgis.utils.iface
    ready = iface is not None and iface.mainWindow() is not None and iface.mainWindow().isVisible()
    if ready and "attenix" in qgis.utils.plugins:
        QTimer.singleShot(3000, finish)
    else:
        QTimer.singleShot(1000, wait_for_window)


QTimer.singleShot(1000, wait_for_window)
'''


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--qgis", required=True, help="the QGIS executable (qgis-ltr-bin.exe)")
    parser.add_argument("--scratch", required=True, type=Path, help="a scratch folder for the profile and plugin")
    parser.add_argument("--zip", type=Path, help="the plugin zip (default: the newest in dist)")
    parser.add_argument("--study", help="a study to open")
    parser.add_argument("--locale", default="en", help="QGIS's locale for the run (en, nl)")
    parser.add_argument("--cli", help="the attenix command-line tool to set in the plugin's settings")
    parser.add_argument("--calculate", action="store_true", help="calculate the study and show the results")
    parser.add_argument("--timeout", type=float, default=180.0)
    args = parser.parse_args(argv)

    if LOCK is not None and LOCK.exists() and "PAUSED" in LOCK.read_text(encoding="utf-8", errors="replace"):
        print("ui-test.lock says PAUSED: no GUI programs now")
        return 3
    archive = args.zip or max((ROOT / "dist").glob("attenix-*.zip"), key=lambda p: p.stat().st_mtime)
    scratch = args.scratch.resolve()
    if scratch.exists():
        shutil.rmtree(scratch)
    plugins = scratch / "plugins"
    profile = scratch / "profile"
    with zipfile.ZipFile(archive) as zipped:
        zipped.extractall(plugins)
    ini = profile / "profiles" / "default" / "QGIS" / "QGIS3.ini"
    ini.parent.mkdir(parents=True)
    ini.write_text(f"[PythonPlugins]\nattenix=true\n\n[locale]\noverrideFlag=true\nuserLocale={args.locale}\n"
                   "\n[qgis]\nshowTips=false\nwarnOldProjectVersion=false\n"
                   + (f"\n[attenix]\ncliPath={Path(args.cli).as_posix()}\n" if args.cli else ""), encoding="utf-8")
    # QGIS runs the code given with --code once it has started; the code waits for the plugin and the main window.
    code = scratch / "smoke_code.py"
    code.write_text(SMOKE_CODE, encoding="utf-8")
    report = scratch / "report.json"
    environment = dict(os.environ)
    # TEMP stays the user's: with TEMP on the slow scratch drive QGIS hung at start (4 December 2026).
    environment.update({
        "QGIS_CUSTOM_CONFIG_PATH": str(profile),
        "QGIS_PLUGINPATH": str(plugins),
        "ATTENIX_SMOKE_REPORT": str(report),
        "ATTENIX_SMOKE_SCREENSHOT": str(scratch / "screenshot.png"),
    })
    if args.study:
        environment["ATTENIX_SMOKE_STUDY"] = os.path.abspath(args.study)
    if args.calculate:
        environment["ATTENIX_SMOKE_CALCULATE"] = "1"
    started = time.monotonic()
    process = subprocess.Popen([args.qgis, "--noversioncheck", "--nologo", "--code", str(code)], env=environment)
    try:
        process.wait(timeout=args.timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        print("QGIS did not close in time and was ended")
    print(f"QGIS ran {time.monotonic() - started:.0f} s, exit code {process.returncode}")
    if not report.exists():
        print("no report: the smoke code did not run")
        return 1
    result = json.loads(report.read_text(encoding="utf-8"))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    ok = result.get("loaded") and "error" not in result and any("Attenix" in m for m in result.get("menus", []))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
