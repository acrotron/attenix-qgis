"""End to end with the real ``attenix`` command-line tool (optional; skipped unless configured).

    set ATTENIX_E2E_CLI=<path of attenix.exe>       a CLI with --progress-format jsonl and check-study
    set ATTENIX_E2E_STUDY=<path of a study.gpkg>    a study it can calculate, e.g. Studio's nijmegen-oost example
    set ATTENIX_HOME=<home with the modules>        when the CLI does not carry its modules itself
    scripts\\test.cmd tests\\test_e2e_real_cli.py

The study is copied (with its variants, without its runs) into the test's folder; a small grid is added for contours,
and its QGIS styles are refreshed with ``attenix study styles``. Then, as the plugin does: open it, calculate a run and
cancel it, calculate in full with progress, show the results and switch the indicator, check the study, and draw
contours.
"""

import os
import shutil
import sqlite3
import struct

import pytest
from qgis.core import QgsGraduatedSymbolRenderer

import gpkgutil
from attenix import cli as clis
from attenix import layers
from attenix import study as studies
from attenix.tasks import CalculateTask, CheckTask, ContoursTask, contours_path
from test_tasks import run_task

CLI = os.environ.get("ATTENIX_E2E_CLI")
STUDY = os.environ.get("ATTENIX_E2E_STUDY")
pytestmark = pytest.mark.skipif(not (CLI and STUDY and os.path.isfile(CLI) and os.path.isfile(STUDY)),
                                reason="ATTENIX_E2E_CLI and ATTENIX_E2E_STUDY are not set")


def add_grid(path: str) -> None:
    """A free grid of 300 m by 300 m around the receivers' middle, 30 m spacing, at 4 m."""
    connection = sqlite3.connect(path)
    xs, ys = [], []
    for (geom,) in connection.execute("SELECT geom FROM receivers"):
        blob = bytes(geom)
        flags = blob[3]
        envelope = (0, 32, 48, 48, 64)[(flags >> 1) & 0x07]
        _, _, x, y = struct.unpack("<BIdd", blob[8 + envelope:8 + envelope + 21])
        xs.append(x)
        ys.append(y)
    x, y = sum(xs) / len(xs), sum(ys) / len(ys)
    ring = gpkgutil.square(x - 150, y - 150, 300, 0)
    wkb = struct.pack("<BII", 1, 3, 1) + struct.pack("<I", len(ring)) + b"".join(
        struct.pack("<dd", px, py) for px, py, _ in ring)
    connection.execute(
        'CREATE TABLE grids (fid INTEGER PRIMARY KEY AUTOINCREMENT, geom POLYGON, id TEXT NOT NULL, '
        'profile TEXT NOT NULL, finest_spacing REAL, coarser_levels INTEGER, heights TEXT, name TEXT)')
    connection.execute("INSERT INTO grids (geom, id, profile, finest_spacing, coarser_levels, heights, name) "
                       "VALUES (?, 'g1', 'free', 30, 0, '4', 'Test grid')", (gpkgutil.blob(wkb),))
    connection.execute("INSERT INTO gpkg_contents (table_name, data_type, identifier, srs_id) "
                       "VALUES ('grids', 'features', 'grids', 28992)")
    connection.execute("INSERT INTO gpkg_geometry_columns VALUES ('grids', 'geom', 'POLYGON', 28992, 0, 0)")
    connection.commit()
    connection.close()


@pytest.fixture
def real_cli(monkeypatch):
    clis._capabilities_cache.clear()
    found = clis.make_cli(CLI, "settings")
    capabilities = clis.capabilities(found)
    assert capabilities.progress_jsonl and capabilities.check_study_json, "this CLI lacks the plugin's formats"
    return found


@pytest.fixture
def real_study(tmp_path, real_cli):
    target = tmp_path / os.path.basename(STUDY)
    shutil.copyfile(STUDY, target)
    variants = os.path.splitext(STUDY)[0] + ".variants"
    if os.path.isdir(variants):
        shutil.copytree(variants, os.path.splitext(str(target))[0] + ".variants")
    add_grid(str(target))
    code, out, err = clis.run_quick(real_cli, "study", "styles", str(target), timeout=120)
    assert code == 0, err
    return str(target)


def test_the_plugin_with_the_real_cli(project, real_cli, real_study):
    # Open: the engine's styles apply by themselves.
    group, _ = layers.open_study(real_study, project)
    receivers = layers.find_layer(real_study, "receivers", project)
    assert receivers.customProperty(layers.KIND_PROPERTY) == "input"
    lines = layers.find_layer(real_study, "terrain_lines", project)
    kind = lines.editorWidgetSetup(lines.fields().indexOf("kind"))
    assert kind.type() == "ValueMap", "the study's style brings the value lists"

    # Cancel a run: Ctrl+Break, the run keeps what was finished.
    cancelled = CalculateTask(real_cli, real_study)
    ok, seen = run_task(cancelled, cancel_when=lambda seen: any(value > 5 for value in seen), timeout=600)
    assert not ok
    assert cancelled.state == "cancelled", cancelled.messages[-5:]
    assert cancelled.returncode == 130
    assert cancelled.runner.stop_requests == 1 and not cancelled.runner.killed
    assert studies.read_run(cancelled.run_folder).state in ("Incomplete", "Cancelled")

    # Calculate in full with progress.
    task = CalculateTask(real_cli, real_study)
    ok, seen = run_task(task, timeout=900)
    assert ok, task.failure_text()
    assert task.state == "completed" and task.returncode == 0
    assert seen == sorted(seen) and seen[-1] == 100.0
    run = studies.read_run(task.run_folder)
    assert run.has_results and run.id == task.run_id

    # Results: the engine's graduated style on Lden, then Lnight keeps it with its labels.
    [shown, grid] = layers.load_results(real_study, run, "Lden", project)
    renderer = shown.renderer()
    assert isinstance(renderer, QgsGraduatedSymbolRenderer)
    assert renderer.classAttribute() == "Lden" and len(renderer.ranges()) == 11
    [lnight, _] = layers.load_results(real_study, run, "Lnight", project)
    renderer = lnight.renderer()
    assert renderer.classAttribute() == "Lnight" and len(renderer.ranges()) == 11
    if lnight.labeling() is not None:
        assert '"Lden"' not in lnight.labeling().settings().fieldName

    # Check: the engine's report.
    check = CheckTask(real_cli, real_study)
    ok, _ = run_task(check, timeout=300)
    assert ok, check.failure_text()
    assert check.report["format"] == "attenix-check/1"
    assert os.path.normcase(check.report["study"]) == os.path.normcase(os.path.abspath(real_study))

    # Contours of the grid.
    heights = studies.grid_heights(run.results)
    assert "g1" in heights
    out = contours_path(run, "g1", "Lden", heights["g1"][-1])
    contours = ContoursTask(real_cli, real_study, run, "g1", "Lden", heights["g1"][-1], "45,50,55,60", out)
    ok, _ = run_task(contours, timeout=300)
    assert ok, contours.failure_text()
    added = layers.load_contours(real_study, out, f"{run.id} · g1 · Lden", project)
    assert added and added[0].featureCount() > 0
