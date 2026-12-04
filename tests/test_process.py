"""The process runner: progress lines, messages, and stopping the tool as Ctrl+C does."""

import os
import time

from attenix.process import Progress, Runner, parse_line


def test_parse_line_reads_json_objects_and_leaves_messages():
    assert parse_line('{"type":"progress","stage":"paths","done":1,"total":2}')["stage"] == "paths"
    assert parse_line("plan: full, 412 receivers") is None
    assert parse_line("{not json") is None
    assert parse_line('{"no":"type"}') is None
    assert parse_line("  {\"type\":\"warning\",\"message\":\"x\"}  ")["type"] == "warning"


def test_progress_follows_the_stages_and_never_goes_back():
    progress = Progress()
    # A total of 0: the amount is not known yet.
    assert progress.update({"type": "progress", "stage": "preparing", "done": 0, "total": 0}) == 0.0
    assert progress.update({"type": "progress", "stage": "preparing", "done": 0, "total": 412}) == 0.0
    assert progress.update({"type": "progress", "stage": "receivers", "done": 0, "total": 10}) == 5.0
    assert progress.update({"type": "progress", "stage": "receivers", "done": 5, "total": 10}) == 50.0
    # An unknown stage keeps the band of the stage before it; the bar does not go back.
    assert progress.update({"type": "progress", "stage": "something-new", "message": "New"}) == 50.0
    assert progress.message == "New"
    assert progress.update({"type": "progress", "stage": "preparing", "done": 0, "total": 1}) == 50.0
    assert progress.update({"type": "progress", "stage": "writing", "done": 0, "total": 0}) == 95.0
    assert progress.update({"type": "progress", "stage": "writing", "done": 1, "total": 1}) == 100.0


def test_progress_shares_the_bar_with_the_grids():
    progress = Progress(grids=True)
    assert progress.update({"type": "progress", "stage": "receivers", "done": 10, "total": 10}) == 50.0
    assert progress.update({"type": "progress", "stage": "grid", "done": 1, "total": 2}) == 72.5
    without = Progress()
    assert without.update({"type": "progress", "stage": "receivers", "done": 10, "total": 10}) == 95.0


def test_progress_ignores_bad_numbers():
    progress = Progress()
    assert progress.update({"type": "progress", "stage": "receivers", "done": "x", "total": 0}) == 5.0
    assert progress.update({"type": "progress", "stage": "receivers", "done": 50, "total": 10}) == 95.0


def test_runner_passes_lines_and_returns_the_exit_code(fake_cli, study):
    out, err = [], []
    runner = Runner(fake_cli.args("calculate", study, "--progress-format", "jsonl"), on_stdout=out.append,
                    on_stderr=err.append)
    assert runner.run() == 0
    events = [parse_line(line) for line in err]
    assert any(e and e["type"] == "progress" for e in events)
    assert events[-1]["type"] == "run" and events[-1]["state"] == "completed"
    assert any(line.startswith("run ") for line in out)
    assert "plan: full, 3 receivers in 1 work unit" in err


def test_the_cancel_file_is_the_fallback_when_ctrl_break_fails(fake_cli, study, monkeypatch, tmp_path):
    from attenix import process

    monkeypatch.setattr(process, "request_stop", lambda p: False)
    monkeypatch.setenv("FAKE_ATTENIX_WAIT_FOR_STOP", "1")
    monkeypatch.setenv("FAKE_ATTENIX_DELAY", "0.05")
    cancel_file = str(tmp_path / "cancel")
    err = []
    runner = Runner(fake_cli.args("calculate", study, "--progress-format", "jsonl", "--cancel-file", cancel_file),
                    on_stderr=err.append, is_cancelled=lambda: any('"receivers"' in line for line in err),
                    cancel_file=cancel_file)
    assert runner.run() == 130
    assert runner.used_cancel_file and not runner.killed
    assert parse_line(err[-1])["state"] == "cancelled"


def test_runner_reports_a_tool_that_does_not_start(tmp_path):
    runner = Runner([str(tmp_path / "missing-attenix")])
    assert runner.run() is None
    assert runner.error


def test_cancel_stops_the_tool_as_ctrl_c_does(fake_cli, study, monkeypatch):
    monkeypatch.setenv("FAKE_ATTENIX_WAIT_FOR_STOP", "1")
    monkeypatch.setenv("FAKE_ATTENIX_DELAY", "0.05")
    err = []
    started = time.monotonic()
    cancel_after = {"at": None}

    def is_cancelled():
        # Cancel once the calculation reports receivers.
        if cancel_after["at"] is None and any('"receivers"' in line for line in err):
            cancel_after["at"] = time.monotonic()
        return cancel_after["at"] is not None

    runner = Runner(fake_cli.args("calculate", study, "--progress-format", "jsonl"), on_stderr=err.append,
                    is_cancelled=is_cancelled)
    code = runner.run()
    assert time.monotonic() - started < 60
    assert runner.stop_requests == 1, "one interrupt: the tool finishes the work in progress and keeps it"
    assert not runner.killed
    assert code == 130
    last = parse_line(err[-1])
    assert last == {"type": "run", "id": last["id"], "folder": last["folder"], "state": "cancelled"}
    assert os.path.isfile(os.path.join(last["folder"], "results.gpkg"))


def test_a_tool_that_ignores_the_stop_is_ended(tmp_path):
    script = tmp_path / "stubborn.py"
    script.write_text(
        "import signal, sys, time\n"
        "for name in ('SIGINT', 'SIGBREAK'):\n"
        "    if hasattr(signal, name):\n"
        "        signal.signal(getattr(signal, name), signal.SIG_IGN)\n"
        "print('started', flush=True)\n"
        "time.sleep(120)\n", encoding="utf-8")
    from attenix.cli import python_executable

    out = []
    runner = Runner([python_executable(), str(script)], on_stdout=out.append, is_cancelled=lambda: bool(out),
                    second_stop_after=0.5, kill_after=0.5)
    started = time.monotonic()
    runner.run()
    assert time.monotonic() - started < 30
    assert runner.stop_requests == 2
    assert runner.killed
