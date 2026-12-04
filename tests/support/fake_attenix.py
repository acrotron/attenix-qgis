"""A stand-in for the ``attenix`` command-line tool that speaks the formats the plugin reads (design, "Formats the
plugin reads"): progress as JSON lines on standard error, the check report as JSON, a run in the runs folder, and
contours. Its behaviour is set with environment variables:

- ``FAKE_ATTENIX_OLD=1``: a tool from before the plugin's formats (no ``--progress-format``, no ``check-study``).
- ``FAKE_ATTENIX_STEPS`` / ``FAKE_ATTENIX_DELAY``: progress steps of the receivers and the seconds per step.
- ``FAKE_ATTENIX_WAIT_FOR_STOP=1``: the calculation runs until it is interrupted (Ctrl+Break, Ctrl+C or SIGINT).
- ``FAKE_ATTENIX_FAIL=1``: the calculation fails; ``FAKE_ATTENIX_REFUSE=1``: the input is refused and the run removed.
- ``FAKE_ATTENIX_NO_EDITIONS=1``: the study's editions are not installed (exit code 4).
- ``FAKE_ATTENIX_CHECK``: a JSON file with the problems the check reports.
- ``FAKE_ATTENIX_LOG``: a file to which every command line is appended as a JSON line.
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
import signal
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gpkgutil  # noqa: E402

VERSION = "2026.12.50.1+fake"
interrupts = 0


def on_interrupt(signum, frame):
    global interrupts
    interrupts += 1
    emit({"type": "warning", "message": "stopping: finishing the work in progress"})
    if interrupts >= 2:
        sys.exit(130)


def emit(event: dict) -> None:
    sys.stderr.write(json.dumps(event) + "\n")
    sys.stderr.flush()


def env(name: str, default=None):
    return os.environ.get(name, default)


def usage_error(text: str) -> int:
    sys.stderr.write(text + "\n")
    return 2


def help_text(command: str) -> int:
    old = env("FAKE_ATTENIX_OLD") == "1"
    if command == "calculate":
        print("Usage:\n  attenix calculate <scene> [options]\n\nOptions:\n  --variant <variant>\n  --no-progress")
        if not old:
            print("  --progress-format <format>  text or jsonl (one JSON object per line for programs)")
            print("  --cancel-file <path>  Stops the calculation as one Ctrl+C does when this file exists")
        return 0
    if command == "check-study":
        if old:
            return usage_error("Unrecognized command or argument 'check-study'.")
        print("Usage:\n  attenix check-study <study> [options]\n\nOptions:\n  --variant <name>\n  --format <format>")
        return 0
    if command == "licence":
        if env("FAKE_ATTENIX_LICENCE"):
            print("Usage:\n  attenix licence show [options]\n\nOptions:\n  --format <text|json>")
            return 0
        return usage_error("Unrecognized command or argument 'licence'.")
    print("Usage:\n  attenix [command] [options]\n\nCommands:\n  calculate\n  contours")
    if not old:
        print("  check-study")
    return 0


def option(args: list, name: str, default=None):
    if name in args:
        index = args.index(name)
        if index + 1 < len(args):
            return args[index + 1]
    return default


def receivers_of(study: str) -> list:
    """The receivers of a study (x, y, z, id) read from its geometry blobs."""
    import struct

    connection = sqlite3.connect(study)
    rows = []
    for geom, rid in connection.execute("SELECT geom, id FROM receivers ORDER BY fid"):
        x, y, z = struct.unpack("<ddd", bytes(geom)[8 + 5:8 + 29])
        rows.append((x, y, z, rid, None))
    connection.close()
    return rows


def write_record(folder: str, record: dict) -> None:
    with open(os.path.join(folder, "run.json"), "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)


def calculate(args: list) -> int:
    if env("FAKE_ATTENIX_OLD") == "1" and "--progress-format" in args:
        return usage_error("Unrecognized command or argument '--progress-format'.")
    if option(args, "--progress-format") != "jsonl":
        return usage_error("this fake supports --progress-format jsonl only")
    study = os.path.abspath(args[0])
    variant = option(args, "--variant")
    source = study
    if variant:
        source = os.path.join(os.path.splitext(study)[0] + ".variants", variant + ".gpkg")
    if env("FAKE_ATTENIX_NO_EDITIONS") == "1":
        sys.stderr.write("attenix: No version of the study's edition nl-omgr-ive@2026-07 is installed.\n")
        emit({"type": "run", "id": None, "folder": None, "state": "failed"})
        return 4
    if not os.path.isfile(source):
        sys.stderr.write(f"attenix: the study '{source}' does not exist.\n")
        emit({"type": "run", "id": None, "folder": None, "state": "failed"})
        return 3
    cancel_file = option(args, "--cancel-file")
    if cancel_file:
        import threading

        def watch():
            while not os.path.exists(cancel_file):
                time.sleep(0.25)
            on_interrupt(None, None)

        threading.Thread(target=watch, daemon=True).start()
    runs = os.path.splitext(study)[0] + ".runs"
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_id, number = stamp, 2
    while os.path.exists(os.path.join(runs, run_id)):
        run_id = f"{stamp}-{number}"
        number += 1
    folder = os.path.join(runs, run_id)
    os.makedirs(folder)
    record = {"state": "Running", "started": datetime.datetime.now().astimezone().isoformat(), "ended": None,
              "format": 2, "edition": "nl-omgr-ive@2026-07", "editions": ["nl-omgr-ive@2026-07"],
              "source": os.path.relpath(source, os.path.dirname(study)).replace("\\", "/"), "reason": None}
    if variant:
        record["variant"] = variant
    write_record(folder, record)
    print("module nl-omgr-ive@2026-07/1.5.5 (newest installed of the study's edition)", flush=True)
    emit({"type": "progress", "stage": "preparing", "done": 0, "total": 0, "message": "reading the study"})
    shutil.copyfile(source, os.path.join(folder, "input.gpkg"))
    if env("FAKE_ATTENIX_REFUSE") == "1":
        shutil.rmtree(folder)
        sys.stderr.write("error receivers R1: the receiver lies inside building B1\n")
        sys.stderr.write("attenix: the input was refused: 1 error\n")
        emit({"type": "run", "id": None, "folder": None, "state": "failed"})
        return 3
    sys.stderr.write("plan: full, 3 receivers in 1 work unit\n")
    emit({"type": "progress", "stage": "preparing", "done": 0, "total": 3,
          "message": "plan: full, 3 receivers in 1 work unit"})
    steps = int(env("FAKE_ATTENIX_STEPS", "4"))
    delay = float(env("FAKE_ATTENIX_DELAY", "0.01"))
    wait = env("FAKE_ATTENIX_WAIT_FOR_STOP") == "1"
    done = 0
    while True:
        if interrupts:
            break
        if not wait and done >= steps:
            break
        done = min(done + 1, steps) if not wait else (done + 1) % (steps + 1)
        emit({"type": "progress", "stage": "receivers", "done": done, "total": steps,
              "message": f"Receivers {done} of {steps}"})
        emit({"type": "progress", "stage": "future-stage", "message": "A stage the plugin does not know"})
        time.sleep(delay)
    if env("FAKE_ATTENIX_FAIL") == "1":
        record.update(state="Failed", ended=datetime.datetime.now().astimezone().isoformat(),
                      reason="The calculation stopped with an unexpected error: fake failure")
        write_record(folder, record)
        sys.stderr.write("attenix: the calculation failed: fake failure\n")
        emit({"type": "run", "id": run_id, "folder": folder, "state": "failed"})
        return 1
    emit({"type": "progress", "stage": "writing", "done": 0, "total": 0, "message": "writing the results"})
    gpkgutil.make_results(os.path.join(folder, "results.gpkg"), receivers_of(source),
                          offset=-3.0 if variant else 0.0)
    state = "Incomplete" if interrupts else "Complete"
    record.update(state=state, ended=datetime.datetime.now().astimezone().isoformat(), kind="full",
                  reason="cancelled: 0 work unit(s) finished" if interrupts else None)
    write_record(folder, record)
    print(f"results {os.path.join(folder, 'results.gpkg')}")
    print(f"run {folder}", flush=True)
    emit({"type": "run", "id": run_id, "folder": folder, "state": "cancelled" if interrupts else "completed"})
    return 130 if interrupts else 0


def check_study(args: list) -> int:
    if env("FAKE_ATTENIX_OLD") == "1":
        return usage_error("Unrecognized command or argument 'check-study'.")
    if option(args, "--format") != "json":
        return usage_error("this fake supports --format json only")
    study = os.path.abspath(args[0])
    if option(args, "--variant"):
        study = os.path.join(os.path.splitext(study)[0] + ".variants", option(args, "--variant") + ".gpkg")
    if env("FAKE_ATTENIX_NO_EDITIONS") == "1":
        sys.stderr.write("attenix: No version of the study's edition nl-omgr-ive@2026-07 is installed.\n")
        return 4
    path = env("FAKE_ATTENIX_CHECK")
    if path:
        with open(path, encoding="utf-8") as handle:
            problems = json.load(handle)
    else:
        problems = [
            {"severity": "error", "code": "attributes.missing", "category": "attributes", "layer": "receivers",
             "fid": 2, "attribute": "name", "message": "R2.name: the receiver has no name.", "id": "R2",
             "name": None},
            {"severity": "warning", "code": "geometry.near", "category": "geometry", "layer": "obstacles", "fid": 1,
             "attribute": None, "message": "Main building (B1): lies close to receiver R2.", "id": "B1",
             "name": "Main building"},
            {"severity": "info", "code": "settings.default-edition", "category": "settings", "layer": None,
             "fid": None, "attribute": None, "message": "The study has no settings; the default edition is used.",
             "id": None, "name": None},
        ]
    report = {"format": "attenix-check/1", "study": study,
              "errors": sum(1 for p in problems if p["severity"] == "error"),
              "warnings": sum(1 for p in problems if p["severity"] == "warning"), "problems": problems}
    print(json.dumps(report, indent=2))
    return 3 if report["errors"] else 0


def contours(args: list) -> int:
    results, study = args[0], args[1]
    out = option(args, "--out")
    grid, indicator = option(args, "--grid"), option(args, "--indicator", "Lden")
    height = option(args, "--height", "envelope")
    if not (os.path.isfile(results) and os.path.isfile(study)):
        sys.stderr.write("attenix: the results or the study cannot be read.\n")
        return 3
    gpkgutil.make_contours(out, grid, indicator, height)
    print(f"contours {out}: 1 line(s) at 1 level(s), 2 band(s)")
    return 0


def main(argv: list) -> int:
    if os.name == "nt":
        signal.signal(signal.SIGBREAK, on_interrupt)
    signal.signal(signal.SIGINT, on_interrupt)
    log = env("FAKE_ATTENIX_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(argv) + "\n")
    if not argv or argv[0] in ("--help", "-h"):
        return help_text("")
    if argv[0] == "--version":
        print(VERSION)
        return 0
    command, args = argv[0], argv[1:]
    if "--help" in args:
        return help_text(command)
    if command == "calculate":
        return calculate(args)
    if command == "check-study":
        return check_study(args)
    if command == "contours":
        return contours(args)
    if command == "licence" and env("FAKE_ATTENIX_LICENCE") and args[:1] == ["show"]:
        print(json.dumps({"summary": env("FAKE_ATTENIX_LICENCE")}))
        return 0
    return usage_error(f"Unrecognized command or argument '{command}'.")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
