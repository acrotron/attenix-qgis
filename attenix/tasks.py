"""Background tasks that run the command-line tool: calculate, check and contours."""

from __future__ import annotations

import json
import os
import re
import tempfile
from typing import Callable, Optional

from qgis.core import Qgis, QgsMessageLog, QgsTask

from . import cli as clis
from . import study as studies
from .i18n import tr
from .process import Progress, Runner, parse_line

LOG_TAG = "Attenix"
_RUN_LINE = re.compile(r"^run\s+(.+)$")


def log(message: str, level=Qgis.MessageLevel.Info) -> None:
    QgsMessageLog.logMessage(message, LOG_TAG, level)


class CliTask(QgsTask):
    """Runs one command of the tool in the background; ``on_done(task, ok)`` is called in the main thread."""

    needs = ()  # the capabilities the command needs

    def __init__(self, description: str, cli: clis.Cli, arguments: list, cwd: Optional[str] = None,
                 on_done: Optional[Callable] = None):
        super().__init__(description, QgsTask.Flag.CanCancel)
        self.cli = cli
        self.arguments = [str(a) for a in arguments]
        self.cwd = cwd
        self.on_done = on_done
        self.returncode: Optional[int] = None
        self.error: Optional[str] = None
        self.too_old = False
        self.messages: list = []
        self.stdout: list = []
        self.runner: Optional[Runner] = None
        self.cancel_file: Optional[str] = None

    # Worker thread -------------------------------------------------------------------------------------------------
    def run(self) -> bool:
        try:
            if self.needs:
                capabilities = clis.capabilities(self.cli)
                if not all(getattr(capabilities, name) for name in self.needs):
                    self.too_old = True
                    return False
            self.prepare()
            log(" ".join(self.cli.args(*self.arguments)))
            self.runner = Runner(self.cli.args(*self.arguments), cwd=self.cwd, on_stdout=self.handle_stdout,
                                 on_stderr=self.handle_stderr, is_cancelled=self.isCanceled,
                                 cancel_file=self.cancel_file)
            try:
                self.returncode = self.runner.run()
            finally:
                self.cleanup()
            if self.returncode is None:
                self.error = self.runner.error
                return False
            return self.succeeded()
        except Exception as error:  # noqa: BLE001 - a task must not raise into QGIS's task manager
            self.error = f"{type(error).__name__}: {error}"
            return False

    def prepare(self) -> None:
        """For subclasses: the last preparations in the worker thread, before the tool starts."""

    def cleanup(self) -> None:
        if self.cancel_file:
            try:
                os.remove(self.cancel_file)
            except OSError:
                pass

    def handle_stdout(self, line: str) -> None:
        self.stdout.append(line)

    def handle_stderr(self, line: str) -> None:
        event = parse_line(line)
        if event is None:
            if line.strip():
                self.messages.append(line)
                log(line)
            return
        self.handle_event(event)

    def handle_event(self, event: dict) -> None:
        if event.get("type") == "warning":
            message = str(event.get("message") or "")
            self.messages.append(message)
            log(message, Qgis.MessageLevel.Warning)

    def succeeded(self) -> bool:
        return self.returncode == 0

    # Main thread ---------------------------------------------------------------------------------------------------
    def finished(self, result: bool) -> None:
        if self.on_done is not None:
            self.on_done(self, result)

    def failure_text(self) -> str:
        """What went wrong, for a message: the tool's last messages or the error that kept it from starting."""
        if self.too_old:
            return tr("The installed Attenix is too old for this plugin: update Attenix Studio.")
        if self.error:
            return self.error
        lines = [m for m in self.messages if m.strip()]
        if self.returncode == 4:
            # The CLI's exit code when the study's methods (editions) are not installed or cannot be used together.
            detail = " ".join(lines[-2:]) if lines else tr("they are not installed.")
            return tr("Attenix cannot work with the calculation methods of this study: {0} Install them with Attenix "
                      "Studio, or choose other methods for the study in Studio.").format(detail)
        if lines:
            return "\n".join(lines[-3:])
        if self.returncode is not None:
            return tr("The Attenix command-line tool stopped with exit code {0}.").format(self.returncode)
        return tr("The Attenix command-line tool could not be run.")


class CalculateTask(CliTask):
    """``attenix calculate <study> [--variant <name>] --progress-format jsonl``: a run in the study's runs folder."""

    needs = ("progress_jsonl",)

    def __init__(self, cli: clis.Cli, study: str, variant: Optional[str] = None, on_done=None):
        arguments = ["calculate", study]
        if variant:
            arguments += ["--variant", variant]
        arguments += ["--progress-format", "jsonl"]
        title = os.path.splitext(os.path.basename(study))[0] + (f" · {variant}" if variant else "")
        super().__init__(tr("Calculating {0}").format(title), cli, arguments, cwd=os.path.dirname(study),
                         on_done=on_done)
        self.study = study
        self.variant = variant
        target = studies.variant_path(study, variant) if variant else study
        self.progress = Progress(grids=studies.feature_count(target, "grids") > 0)
        self.run_event: Optional[dict] = None
        self.run_folder: Optional[str] = None
        self._last_stage = None

    def prepare(self) -> None:
        # The cancel file is the fallback when Ctrl+Break cannot be sent (request_stop); a new path for every run.
        if clis.capabilities(self.cli).cancel_file:
            folder = tempfile.mkdtemp(prefix="attenix-qgis-")
            self.cancel_file = os.path.join(folder, "cancel")
            self.arguments += ["--cancel-file", self.cancel_file]

    def cleanup(self) -> None:
        super().cleanup()
        if self.cancel_file:
            try:
                os.rmdir(os.path.dirname(self.cancel_file))
            except OSError:
                pass

    def handle_event(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "progress":
            self.setProgress(self.progress.update(event))
            if event.get("stage") != self._last_stage:
                self._last_stage = event.get("stage")
                log(str(event.get("message") or event.get("stage") or ""))
        elif kind == "run":
            self.run_event = event
            folder = event.get("folder")
            if isinstance(folder, str) and folder:
                self.run_folder = folder
        else:
            super().handle_event(event)

    def handle_stdout(self, line: str) -> None:
        super().handle_stdout(line)
        match = _RUN_LINE.match(line.strip())
        if match and self.run_folder is None:
            self.run_folder = match.group(1).strip()

    @property
    def state(self) -> Optional[str]:
        if self.run_event and isinstance(self.run_event.get("state"), str):
            return self.run_event["state"]
        return None

    @property
    def run_id(self) -> Optional[str]:
        if self.run_event and self.run_event.get("id"):
            return str(self.run_event["id"])
        return os.path.basename(self.run_folder.rstrip("\\/")) if self.run_folder else None

    def succeeded(self) -> bool:
        if self.returncode != 0:
            return False
        return self.state in (None, "completed")


class CheckTask(CliTask):
    """``attenix check-study <study> --format json``: the problems of the study."""

    needs = ("check_study_json",)

    def __init__(self, cli: clis.Cli, study: str, on_done=None):
        # A variant is checked as the study's variant, with the study's settings (--variant).
        study_path, variant = studies.study_of(study)
        arguments = ["check-study", study_path, "--format", "json"]
        if variant and os.path.isfile(study_path):
            arguments += ["--variant", variant]
        else:
            arguments[1] = study
        super().__init__(tr("Checking {0}").format(os.path.basename(study)), cli, arguments,
                         cwd=os.path.dirname(study), on_done=on_done)
        self.study = study
        self.report: Optional[dict] = None

    def succeeded(self) -> bool:
        text = "\n".join(self.stdout).strip()
        try:
            report = json.loads(text) if text else None
        except ValueError:
            report = None
        if not isinstance(report, dict) or not str(report.get("format", "")).startswith("attenix-check/"):
            if self.returncode == 0 and not self.messages:
                self.messages.append(tr("The study check gave no report."))
            return False
        problems = report.get("problems")
        report["problems"] = [p for p in problems if isinstance(p, dict)] if isinstance(problems, list) else []
        self.report = report
        return True


class ContoursTask(CliTask):
    """``attenix contours <results> <study> --grid … --indicator … --height … --levels … --out …``."""

    def __init__(self, cli: clis.Cli, study: str, run, grid: str, indicator: str, height: str, levels: str,
                 out: str, on_done=None):
        source = run.input if os.path.isfile(run.input) else study
        arguments = ["contours", run.results, source, "--grid", grid, "--indicator", indicator, "--height", height,
                     "--levels", levels, "--out", out]
        super().__init__(tr("Contours of {0}").format(run.id), cli, arguments, cwd=run.folder, on_done=on_done)
        self.study = study
        self.run_record = run
        self.out = out
        self.grid = grid
        self.indicator = indicator
        self.height = height

    def succeeded(self) -> bool:
        return self.returncode == 0 and os.path.isfile(self.out)


def contours_path(run, grid: str, indicator: str, height: str) -> str:
    """Where contours are written: ``<run>/contours/<grid>-<indicator>-<height>.gpkg``, numbered when taken."""
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{grid}-{indicator}-{height}")
    folder = os.path.join(run.folder, "contours")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, safe + ".gpkg")
    number = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{safe}-{number}.gpkg")
        number += 1
    return path
