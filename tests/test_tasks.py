"""The background tasks with the fake command-line tool, run by QGIS's task manager."""

import json
import os

from qgis.core import QgsApplication, QgsTask

from attenix import study as studies
from attenix.tasks import CalculateTask, CheckTask, ContoursTask, contours_path
from conftest import add_run, command_log, wait_until


def run_task(task, cancel_when=None, timeout=60.0):
    """Runs the task in the task manager; returns (ok, progress values seen)."""
    done = {}
    seen = []
    task.on_done = lambda t, ok: done.setdefault("ok", ok)
    task.progressChanged.connect(seen.append)
    QgsApplication.taskManager().addTask(task)
    cancelled = False

    def finished():
        nonlocal cancelled
        if cancel_when is not None and not cancelled and cancel_when(seen):
            task.cancel()
            cancelled = True
        return "ok" in done

    assert wait_until(finished, timeout), "the task did not finish"
    return done["ok"], seen


def test_calculate_reports_progress_and_the_run(fake_cli, study, tmp_path):
    task = CalculateTask(fake_cli, study)
    ok, seen = run_task(task)
    assert ok, task.failure_text()
    assert task.state == "completed"
    assert seen and max(seen) == 100.0
    assert seen == sorted(seen), "the progress never goes back"
    run = studies.read_run(task.run_folder)
    assert run.state == "Complete" and run.has_results
    assert task.run_id == run.id
    assert "plan: full, 3 receivers in 1 work unit" in task.messages
    [call] = command_log(tmp_path, "calculate")
    assert call[:4] == ["calculate", study, "--progress-format", "jsonl"]
    assert call[4] == "--cancel-file" and not os.path.exists(call[5]), "a new cancel file per run, removed after"
    assert "--no-progress" not in call


def test_calculate_a_variant(fake_cli, study, tmp_path):
    task = CalculateTask(fake_cli, study, "With screen")
    ok, _ = run_task(task)
    assert ok
    assert studies.read_run(task.run_folder).variant == "With screen"
    [call] = command_log(tmp_path, "calculate")
    assert call[:6] == ["calculate", study, "--variant", "With screen", "--progress-format", "jsonl"]


def test_an_old_tool_is_reported_as_too_old(fake_cli, study, monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_ATTENIX_OLD", "1")
    task = CalculateTask(fake_cli, study)
    ok, _ = run_task(task)
    assert not ok and task.too_old
    assert "too old" in task.failure_text()
    assert command_log(tmp_path, "calculate") == []


def test_a_failed_calculation(fake_cli, study, monkeypatch):
    monkeypatch.setenv("FAKE_ATTENIX_FAIL", "1")
    task = CalculateTask(fake_cli, study)
    ok, _ = run_task(task)
    assert not ok
    assert task.state == "failed"
    assert "fake failure" in task.failure_text()


def test_a_refused_run_has_no_folder(fake_cli, study, monkeypatch):
    monkeypatch.setenv("FAKE_ATTENIX_REFUSE", "1")
    task = CalculateTask(fake_cli, study)
    ok, _ = run_task(task)
    assert not ok
    assert task.run_event == {"type": "run", "id": None, "folder": None, "state": "failed"}
    assert task.run_folder is None and task.run_id is None
    assert "refused" in task.failure_text()
    assert studies.list_runs(study) == []


def test_missing_methods_are_explained(fake_cli, study, monkeypatch):
    monkeypatch.setenv("FAKE_ATTENIX_NO_EDITIONS", "1")
    for task in (CalculateTask(fake_cli, study), CheckTask(fake_cli, study)):
        ok, _ = run_task(task)
        assert not ok and task.returncode == 4
        text = task.failure_text()
        assert text.startswith("Attenix cannot work with the calculation methods of this study:")
        assert "nl-omgr-ive@2026-07" in text


def test_check_a_variant_with_the_study_settings(fake_cli, study, tmp_path):
    variant = studies.variant_path(study, "With screen")
    task = CheckTask(fake_cli, variant)
    ok, _ = run_task(task)
    assert ok
    assert command_log(tmp_path, "check-study") == [
        ["check-study", os.path.abspath(study), "--format", "json", "--variant", "With screen"]]
    assert task.report["study"] == os.path.abspath(variant)


def test_cancel_stops_the_calculation_and_keeps_the_run(fake_cli, study, monkeypatch):
    monkeypatch.setenv("FAKE_ATTENIX_WAIT_FOR_STOP", "1")
    monkeypatch.setenv("FAKE_ATTENIX_DELAY", "0.05")
    task = CalculateTask(fake_cli, study)
    ok, seen = run_task(task, cancel_when=lambda seen: any(value > 35 for value in seen))
    assert not ok
    assert task.status() == QgsTask.TaskStatus.Terminated or task.isCanceled()
    assert task.state == "cancelled"
    assert task.runner.stop_requests == 1 and not task.runner.killed
    assert not task.runner.used_cancel_file, "Ctrl+Break first; the cancel file is the fallback"
    assert studies.read_run(task.run_folder).state == "Incomplete"


def test_check_reads_the_report(fake_cli, study, tmp_path):
    task = CheckTask(fake_cli, study)
    ok, _ = run_task(task)
    assert ok, task.failure_text()
    assert task.returncode == 3, "exit code of invalid input when there is an error"
    assert task.report["format"] == "attenix-check/1"
    assert [p["severity"] for p in task.report["problems"]] == ["error", "warning", "info"]
    assert command_log(tmp_path, "check-study") == [["check-study", study, "--format", "json"]]


def test_check_with_a_tool_that_gives_no_report(fake_cli, study, tmp_path, monkeypatch):
    problems = tmp_path / "problems.json"
    problems.write_text("not json", encoding="utf-8")
    monkeypatch.setenv("FAKE_ATTENIX_CHECK", str(problems))
    task = CheckTask(fake_cli, study)
    ok, _ = run_task(task)
    assert not ok
    assert task.report is None
    assert task.failure_text()


def test_contours(fake_cli, study, tmp_path):
    add_run(study, "20261204-101500")
    run = studies.list_runs(study)[0]
    out = contours_path(run, "G1", "Lden", "envelope")
    assert out == os.path.join(run.folder, "contours", "G1-Lden-envelope.gpkg")
    task = ContoursTask(fake_cli, study, run, "G1", "Lden", "envelope", "end", out)
    ok, _ = run_task(task)
    assert ok, task.failure_text()
    assert os.path.isfile(out)
    assert contours_path(run, "G1", "Lden", "envelope").endswith("G1-Lden-envelope-2.gpkg")
    [call] = command_log(tmp_path, "contours")
    assert call == ["contours", run.results, run.input, "--grid", "G1", "--indicator", "Lden", "--height",
                    "envelope", "--levels", "end", "--out", out]


def test_a_tool_that_cannot_start(study, tmp_path):
    from attenix.cli import Cli

    missing = str(tmp_path / "missing.exe")
    task = CheckTask(Cli(missing, "settings", (missing,)), study)
    task.needs = ()
    ok, _ = run_task(task)
    assert not ok
    assert task.failure_text()


def test_unknown_lines_are_kept_as_messages(fake_cli, study):
    task = CalculateTask(fake_cli, study)
    task.handle_stderr("plain message")
    task.handle_stderr(json.dumps({"type": "warning", "message": "a warning"}))
    task.handle_stderr(json.dumps({"type": "something-new", "message": "ignored"}))
    assert task.messages == ["plain message", "a warning"]
