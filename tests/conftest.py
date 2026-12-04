"""Test set-up: a headless QGIS with a scratch profile, test studies, and the fake ``attenix``.

The user's own QGIS profile is never touched: ``QGIS_CUSTOM_CONFIG_PATH`` points to a scratch folder before QGIS
starts (``scripts/test.cmd`` sets it under E:\\attenix\\temp on the development PC; otherwise a temporary folder).
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUPPORT = os.path.join(ROOT, "tests", "support")
FAKE_CLI = os.path.join(SUPPORT, "fake_attenix.py")
for path in (ROOT, SUPPORT, os.path.join(ROOT, "scripts")):
    if path not in sys.path:
        sys.path.insert(0, path)

if not os.environ.get("QGIS_CUSTOM_CONFIG_PATH"):
    os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="attenix-qgis-profile-")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from qgis.core import QgsApplication, QgsProject, QgsSettings  # noqa: E402
from qgis.testing import start_app  # noqa: E402

QGIS_APP = start_app()

import gpkgutil  # noqa: E402


@pytest.fixture
def project():
    """The project, emptied after the test (a clear takes seconds with TEMP on a slow drive, so only once)."""
    instance = QgsProject.instance()
    yield instance
    instance.clear()


@pytest.fixture
def study(tmp_path):
    """A study with a variant ``With screen`` (``<study>.variants/With screen.gpkg``)."""
    path = str(tmp_path / "district.gpkg")
    gpkgutil.make_study(path)
    variants = tmp_path / "district.variants"
    variants.mkdir()
    gpkgutil.make_study(str(variants / "With screen.gpkg"), with_screen=True)
    return path


def add_run(study_path: str, run_id: str, state: str = "Complete", variant=None, results: bool = True,
            grids: bool = True) -> str:
    folder = os.path.join(os.path.splitext(study_path)[0] + ".runs", run_id)
    os.makedirs(folder, exist_ok=True)
    record = {"state": state, "started": "2026-12-04T10:15:00+01:00", "ended": "2026-12-04T10:16:00+01:00",
              "format": 2, "edition": "nl-omgr-ive@2026-07", "editions": ["nl-omgr-ive@2026-07"], "reason": None}
    if variant:
        record["variant"] = variant
    import json

    with open(os.path.join(folder, "run.json"), "w", encoding="utf-8") as handle:
        json.dump(record, handle)
    shutil.copyfile(study_path, os.path.join(folder, "input.gpkg"))
    if results:
        gpkgutil.make_results(os.path.join(folder, "results.gpkg"), grids=grids)
    return folder


@pytest.fixture
def fake_cli(monkeypatch, tmp_path):
    """The fake tool as the plugin's configured command-line tool; its command lines are logged."""
    from attenix import cli as clis

    log = tmp_path / "fake-attenix.log"
    monkeypatch.setenv("FAKE_ATTENIX_LOG", str(log))
    for name in ("FAKE_ATTENIX_OLD", "FAKE_ATTENIX_FAIL", "FAKE_ATTENIX_WAIT_FOR_STOP", "FAKE_ATTENIX_CHECK",
                 "FAKE_ATTENIX_LICENCE", "FAKE_ATTENIX_STEPS", "FAKE_ATTENIX_DELAY"):
        monkeypatch.delenv(name, raising=False)
    clis._capabilities_cache.clear()
    settings = QgsSettings()
    settings.setValue("attenix/cliPath", FAKE_CLI)
    yield clis.make_cli(FAKE_CLI, "settings")
    settings.remove("attenix/cliPath")
    clis._capabilities_cache.clear()


def command_log(tmp_path, command=None) -> list:
    """The command lines the fake tool was run with (without the help texts the plugin asks for)."""
    import json

    path = tmp_path / "fake-attenix.log"
    if not path.exists():
        return []
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [line for line in lines if "--help" not in line and (command is None or line[:1] == [command])]


def wait_until(condition, timeout: float = 60.0) -> bool:
    """Processes Qt events until ``condition()`` holds; returns whether it did before the timeout."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QgsApplication.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return condition()
