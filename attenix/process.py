"""Running the command-line tool as a process: its output line by line, its progress, and stopping it.

The process runs with ``subprocess`` from a QgsTask's worker thread (not QProcess): two reader threads pass the lines
of standard output and standard error to the task's loop, which also watches for Cancel. On Windows the process starts
in a process group of its own without a console window, so that Cancel can send it Ctrl+Break, which the command-line
tool handles as Ctrl+C (its InterruptHandler: the first stops the calculation and keeps what was finished, a second
stops at once). Elsewhere Cancel sends SIGINT. ``request_stop`` is the one place that knows how the engine is asked
to stop; when it cannot send Ctrl+Break, the runner creates the file the tool was given with ``--cancel-file``, which
stops it the same way.
"""

from __future__ import annotations

import json
import os
import queue
import signal
import subprocess
import threading
import time
from typing import Callable, Optional

from .cli import CREATE_NEW_PROCESS_GROUP, CREATE_NO_WINDOW, python_executable

# Seconds after the first stop request before a second one (stop at once), and after that before the process is ended.
SECOND_STOP_AFTER = 60.0
KILL_AFTER = 15.0

_CTRL_BREAK_HELPER = r"""
import ctypes, sys
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
pid = int(sys.argv[1])
kernel32.FreeConsole()
if not kernel32.AttachConsole(pid):
    sys.exit(2)
kernel32.SetConsoleCtrlHandler(None, True)
sent = kernel32.GenerateConsoleCtrlEvent(1, pid)  # CTRL_BREAK_EVENT to the process group of the tool
kernel32.FreeConsole()
sys.exit(0 if sent else 3)
"""


def start(command: list, cwd: Optional[str] = None) -> subprocess.Popen:
    """Starts the tool with its output piped; on Windows in a process group of its own, without a window."""
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    return subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, **kwargs)


def request_stop(process: subprocess.Popen) -> bool:
    """Asks the tool to stop as Ctrl+C does: Ctrl+Break on Windows, SIGINT elsewhere. Returns whether it was sent.

    Windows sends a console control event only to a process that shares the sender's console, which QGIS does not
    have; a short helper process attaches to the tool's console and sends Ctrl+Break to the tool's process group, so
    QGIS itself is never attached to a console or reached by the event.
    """
    if process.poll() is not None:
        return False
    if os.name == "nt":
        python = python_executable()
        if python is None:
            return False
        # Not -I or -E: QGIS's Python on Windows finds its standard library through PYTHONHOME.
        try:
            helper = subprocess.run([python, "-s", "-c", _CTRL_BREAK_HELPER, str(process.pid)],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    creationflags=CREATE_NO_WINDOW, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return False
        return helper.returncode == 0
    try:
        process.send_signal(signal.SIGINT)
        return True
    except OSError:
        return False


def parse_line(line: str) -> Optional[dict]:
    """A JSON object of the progress format, or None for an ordinary message (a line that does not start with ``{``)."""
    text = line.strip()
    if not text.startswith("{"):
        return None
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) and isinstance(value.get("type"), str) else None


class Progress:
    """Turns the progress lines of a calculation into one percentage that never goes back.

    The engine's stages (preparing, receivers, grid, writing) share the bar in order; the grids get half of the
    calculation's part when the study has grids. A stage the plugin does not know (stages may grow) keeps the part of
    the stage before it, and only its message is shown. A total of 0 means the amount is not known yet.
    """

    def __init__(self, grids: bool = False):
        self.percent = 0.0
        self.stage: Optional[str] = None
        self.message: Optional[str] = None
        self.bands = {
            "preparing": (0.0, 5.0),
            "receivers": (5.0, 50.0) if grids else (5.0, 95.0),
            "grid": (50.0, 95.0) if grids else (95.0, 95.0),
            "writing": (95.0, 100.0),
        }
        self._band = self.bands["preparing"]

    def update(self, event: dict) -> float:
        stage = event.get("stage")
        if isinstance(stage, str):
            self.stage = stage
            if stage in self.bands:
                self._band = self.bands[stage]
        message = event.get("message")
        if isinstance(message, str) and message:
            self.message = message
        done, total = event.get("done"), event.get("total")
        low, high = self._band
        if isinstance(done, (int, float)) and isinstance(total, (int, float)) and total > 0:
            fraction = min(max(done / total, 0.0), 1.0)
            value = low + (high - low) * fraction
        else:
            value = low
        self.percent = max(self.percent, min(value, 100.0))
        return self.percent


class Runner:
    """Runs one command of the tool to its end, passing every line on and stopping it when asked."""

    def __init__(self, command: list, cwd: Optional[str] = None,
                 on_stdout: Optional[Callable[[str], None]] = None,
                 on_stderr: Optional[Callable[[str], None]] = None,
                 is_cancelled: Callable[[], bool] = lambda: False,
                 second_stop_after: float = SECOND_STOP_AFTER, kill_after: float = KILL_AFTER,
                 cancel_file: Optional[str] = None):
        self.command = command
        self.cwd = cwd
        self.on_stdout = on_stdout or (lambda line: None)
        self.on_stderr = on_stderr or (lambda line: None)
        self.is_cancelled = is_cancelled
        self.second_stop_after = second_stop_after
        self.kill_after = kill_after
        self.cancel_file = cancel_file  # given to the tool with --cancel-file: the fallback when Ctrl+Break fails
        self.used_cancel_file = False
        self.stdout_lines: list = []
        self.stderr_lines: list = []
        self.stop_requests = 0
        self.killed = False
        self.returncode: Optional[int] = None
        self.error: Optional[str] = None

    def run(self) -> Optional[int]:
        """Runs the command; returns its exit code, or None when it could not be started (``error`` says why)."""
        try:
            process = start(self.command, self.cwd)
        except OSError as error:
            self.error = str(error)
            return None
        lines: queue.Queue = queue.Queue()

        def pump(stream, name):
            try:
                for raw in iter(stream.readline, b""):
                    lines.put((name, raw.decode("utf-8", "replace").rstrip("\r\n")))
            finally:
                lines.put((name, None))

        readers = [threading.Thread(target=pump, args=(process.stdout, "out"), daemon=True),
                   threading.Thread(target=pump, args=(process.stderr, "err"), daemon=True)]
        for reader in readers:
            reader.start()
        open_streams = 2
        stopped_at = None
        ended_at = None
        while True:
            try:
                name, line = lines.get(timeout=0.1)
            except queue.Empty:
                name, line = None, None
            if name is not None:
                if line is None:
                    open_streams -= 1
                elif name == "out":
                    self.stdout_lines.append(line)
                    self.on_stdout(line)
                else:
                    self.stderr_lines.append(line)
                    self.on_stderr(line)
            if process.poll() is not None:
                if open_streams == 0:
                    break
                # The process has ended; its pipes close once any child that inherited them has ended too.
                if ended_at is None:
                    ended_at = time.monotonic()
                elif name is None and time.monotonic() - ended_at > 5.0:
                    break
                continue
            if self.is_cancelled():
                now = time.monotonic()
                if stopped_at is None:
                    stopped_at = now
                    self.stop_requests += 1
                    if not request_stop(process) and not self._touch_cancel_file():
                        self._kill(process)
                elif self.stop_requests == 1 and now - stopped_at > self.second_stop_after:
                    self.stop_requests += 1
                    if not request_stop(process):
                        self._kill(process)
                elif not self.killed and now - stopped_at > self.second_stop_after + self.kill_after:
                    self._kill(process)
        for reader in readers:
            reader.join(timeout=1.0)
        self.returncode = process.wait()
        return self.returncode

    def _touch_cancel_file(self) -> bool:
        if not self.cancel_file:
            return False
        try:
            with open(self.cancel_file, "w", encoding="utf-8") as handle:
                handle.write("cancel\n")
        except OSError:
            return False
        self.used_cancel_file = True
        return True

    def _kill(self, process):
        if process.poll() is None:
            try:
                process.kill()
            except OSError:
                pass
        self.killed = True
