"""The Attenix plugin: menu, toolbar and the commands that open, calculate and check a study."""

from __future__ import annotations

import configparser
import os
from typing import Optional

from qgis.core import Qgis, QgsApplication, QgsProject, QgsSettings, QgsVectorLayer
from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QFileDialog, QInputDialog, QMenu, QMessageBox, QPushButton

from . import cli as clis
from . import i18n, layers
from . import study as studies
from .check_dock import CheckDock
from .dialogs import CalculateDialog, ContoursDialog, ResultsDialog, SettingsDialog
from .i18n import tr
from .tasks import CalculateTask, CheckTask, ContoursTask, contours_path, log

try:  # Qt 6 moved QAction to QtGui
    from qgis.PyQt.QtGui import QAction
except ImportError:  # pragma: no cover - Qt 5
    from qgis.PyQt.QtWidgets import QAction

SETTINGS_CLI_PATH = "attenix/cliPath"
SETTINGS_LAST_FOLDER = "attenix/lastFolder"
PLUGIN_DIR = os.path.dirname(__file__)


def plugin_version() -> str:
    parser = configparser.ConfigParser()
    parser.read(os.path.join(PLUGIN_DIR, "metadata.txt"), encoding="utf-8")
    return parser.get("general", "version", fallback="?")


def icon(name: str) -> QIcon:
    return QIcon(os.path.join(PLUGIN_DIR, "icons", name))


class AttenixPlugin:
    """Menu Attenix and its toolbar; every calculation runs in the Attenix command-line tool."""

    def __init__(self, iface):
        self.iface = iface
        self.actions: dict = {}
        self.menu: Optional[QMenu] = None
        self.toolbar = None
        self.dock: Optional[CheckDock] = None
        self.tasks: list = []
        self._offered: set = set()
        self._offers: dict = {}
        self._connected = False

    # Set-up --------------------------------------------------------------------------------------------------------
    def initGui(self):
        i18n.install()
        window = self.iface.mainWindow()
        self.menu = QMenu(tr("&Attenix"), window)
        self.menu.setObjectName("AttenixMenu")
        specs = [
            ("open", "open.svg", tr("Open study…"), self.open_study_dialog, True),
            ("calculate", "calculate.svg", tr("Calculate…"), self.calculate, True),
            ("results", "results.svg", tr("Show results…"), self.show_results, True),
            ("contours", "contours.svg", tr("Contours…"), self.contours, False),
            ("check", "check.svg", tr("Check study"), self.check, True),
            (None, None, None, None, False),
            ("settings", None, tr("Settings…"), self.settings, False),
            ("about", "attenix.svg", tr("About Attenix"), self.about, False),
        ]
        self.toolbar = self.iface.addToolBar(tr("Attenix"))
        self.toolbar.setObjectName("AttenixToolbar")
        for name, icon_name, text, callback, on_toolbar in specs:
            if name is None:
                self.menu.addSeparator()
                continue
            action = QAction(icon(icon_name) if icon_name else QIcon(), text, window)
            action.setObjectName(f"attenix_{name}")
            action.triggered.connect(lambda checked=False, cb=callback: cb())
            self.menu.addAction(action)
            if on_toolbar:
                self.toolbar.addAction(action)
            self.actions[name] = action
        menu_bar = window.menuBar()
        before = None
        try:
            before = self.iface.firstRightStandardMenu().menuAction()
        except Exception:  # noqa: BLE001 - an interface without the Help menu
            before = None
        if before is not None:
            menu_bar.insertMenu(before, self.menu)
        else:
            menu_bar.addMenu(self.menu)
        QgsProject.instance().layersAdded.connect(self._layers_added)
        self._connected = True
        log(tr("Attenix plugin {0} loaded").format(plugin_version()))

    def unload(self):
        if self._connected:
            try:
                QgsProject.instance().layersAdded.disconnect(self._layers_added)
            except (TypeError, RuntimeError):
                pass
            self._connected = False
        if self.menu is not None:
            self.iface.mainWindow().menuBar().removeAction(self.menu.menuAction())
            self.menu.deleteLater()
            self.menu = None
        if self.toolbar is not None:
            self.iface.mainWindow().removeToolBar(self.toolbar)
            self.toolbar.deleteLater()
            self.toolbar = None
        if self.dock is not None:
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        self.actions.clear()
        i18n.remove()

    # Messages ------------------------------------------------------------------------------------------------------
    def message(self, text: str, level=Qgis.MessageLevel.Info, buttons=(), duration: int = 0):
        bar = self.iface.messageBar()
        item = bar.createMessage(tr("Attenix"), text)
        for label, callback in buttons:
            button = QPushButton(label, item)
            button.clicked.connect(lambda checked=False, cb=callback: cb())
            item.layout().addWidget(button)
        bar.pushWidget(item, level, duration)
        return item

    def cli_not_found(self):
        self.message(tr("The Attenix command-line tool was not found. Install Attenix Studio from "
                        "<a href=\"{0}\">attenix.eu/download.html</a>, or give the tool's path in the settings.")
                     .format(clis.DOWNLOAD_URL), Qgis.MessageLevel.Warning, [(tr("Settings…"), self.settings)])

    def cli_too_old(self, cli: clis.Cli):
        found = clis.version(cli) or "?"
        self.message(tr("The installed Attenix ({0}) is too old for this plugin. Install the newest Attenix Studio "
                        "from <a href=\"{1}\">attenix.eu/download.html</a>.").format(found, clis.DOWNLOAD_URL),
                     Qgis.MessageLevel.Warning)

    # The command-line tool -----------------------------------------------------------------------------------------
    @staticmethod
    def cli_override() -> str:
        return str(QgsSettings().value(SETTINGS_CLI_PATH, "") or "")

    def find_cli(self) -> Optional[clis.Cli]:
        return clis.find_cli(self.cli_override() or None)

    def require_cli(self) -> Optional[clis.Cli]:
        found = self.find_cli()
        if found is None:
            self.cli_not_found()
        return found

    def start_task(self, task) -> None:
        self.tasks.append(task)
        QgsApplication.taskManager().addTask(task)

    def _task_done(self, task) -> None:
        if task in self.tasks:
            self.tasks.remove(task)

    # Studies -------------------------------------------------------------------------------------------------------
    def choose_study_file(self) -> Optional[str]:
        settings = QgsSettings()
        folder = str(settings.value(SETTINGS_LAST_FOLDER, "") or "")
        path, _ = QFileDialog.getOpenFileName(self.iface.mainWindow(), tr("Open Attenix study"), folder,
                                              tr("Attenix study (*.gpkg)"))
        if not path:
            return None
        settings.setValue(SETTINGS_LAST_FOLDER, os.path.dirname(path))
        if not studies.is_study(path):
            self.message(tr("{0} is not an Attenix study: it has no table attenix_metadata, or it holds the "
                            "results of a calculation.").format(os.path.basename(path)), Qgis.MessageLevel.Warning,
                         duration=10)
            return None
        return os.path.abspath(path)

    def open_study_dialog(self) -> None:
        path = self.choose_study_file()
        if path:
            self.open_study(path)

    def open_study(self, path: str):
        group, added = layers.open_study(path)
        if added:
            self._zoom_to_group(group)
            log(tr("Opened study {0}").format(path))
        return group

    def _zoom_to_group(self, group) -> None:
        canvas = self.iface.mapCanvas()
        if canvas is None:
            return
        extent = None
        for node in group.findLayers():
            layer = node.layer()
            if layer is None or not layer.isValid() or layer.featureCount() == 0:
                continue
            layer_extent = canvas.mapSettings().layerExtentToOutputExtent(layer, layer.extent())
            if extent is None:
                extent = layer_extent
            else:
                extent.combineExtentWith(layer_extent)
        if extent is not None and not extent.isEmpty():
            extent.scale(1.05)
            canvas.setExtent(extent)
            canvas.refresh()

    def current_study(self, ask: bool = True) -> Optional[str]:
        """The study to work on: the active layer's, the one open study, a choice among several, or a file chosen."""
        layer = self.iface.activeLayer()
        if layer is not None and layer.customProperty(layers.STUDY_PROPERTY):
            return str(layer.customProperty(layers.STUDY_PROPERTY))
        groups = layers.study_groups()
        if len(groups) == 1:
            return groups[0][1]
        if len(groups) > 1:
            titles = [group.name() for group, _ in groups]
            title, ok = QInputDialog.getItem(self.iface.mainWindow(), tr("Attenix"), tr("Study"), titles, 0, False)
            if not ok:
                return None
            return groups[titles.index(title)][1]
        if not ask:
            return None
        path = self.choose_study_file()
        if path:
            self.open_study(path)
        return path

    def _layers_added(self, added) -> None:
        """Offers to open a GeoPackage the user added as an Attenix study."""
        for layer in added:
            if not isinstance(layer, QgsVectorLayer) or layer.customProperty(layers.KIND_PROPERTY):
                continue
            if layer.providerType() != "ogr":
                continue
            path = layers.layer_file(layer)
            if not path or not path.lower().endswith(".gpkg"):
                continue
            path_key = layers.key(path)
            if path_key in self._offered or layers.find_study_group(path) is not None:
                continue
            if not studies.is_study(path):
                continue
            self._offered.add(path_key)
            self._offers[path_key] = self.message(tr("{0} is an Attenix study. Open it with its layers grouped and styled?")
                         .format(os.path.basename(path)), Qgis.MessageLevel.Info,
                         [(tr("Open as Attenix study"), lambda p=path: self._open_offered(p))], duration=30)

    def _open_offered(self, path: str) -> None:
        project = QgsProject.instance()
        plain = [layer.id() for layer in project.mapLayers().values()
                 if isinstance(layer, QgsVectorLayer) and not layer.customProperty(layers.KIND_PROPERTY)
                 and layers.key(layers.layer_file(layer) or "") == layers.key(path)]
        if plain:
            project.removeMapLayers(plain)
        self.open_study(path)
        item = self._offers.pop(layers.key(path), None)
        if item is not None:
            try:
                self.iface.messageBar().popWidget(item)
            except RuntimeError:  # the message was closed already
                pass

    # Calculate -----------------------------------------------------------------------------------------------------
    def calculate(self) -> None:
        path = self.current_study()
        if not path:
            return
        study, variant = studies.study_of(path)
        if not os.path.isfile(study):
            study, variant = path, None
        dialog = CalculateDialog(study, self.iface.mainWindow(), variant)
        if not dialog.exec():
            return
        cli = self.require_cli()
        if cli is None:
            return
        target = studies.variant_path(study, dialog.variant) if dialog.variant else study
        if layers.unsaved_edits(target):
            answer = QMessageBox.question(
                self.iface.mainWindow(), tr("Attenix"),
                tr("Some layers of the study have edits that are not saved. The calculation uses the study as it "
                   "is saved. Calculate anyway?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        task = CalculateTask(cli, study, dialog.variant, on_done=self._calculated)
        self.start_task(task)

    def _calculated(self, task: CalculateTask, ok: bool) -> None:
        self._task_done(task)
        if task.too_old:
            self.cli_too_old(task.cli)
            return
        run = studies.read_run(task.run_folder) if task.run_folder else None
        if ok and run is not None and run.has_results:
            indicator = studies.default_indicator(studies.result_indicators(run.results))
            if indicator:
                layers.load_results(self.results_target(task.study, run), run, indicator)
            self.message(tr("Calculation {0} is finished.").format(run.id), Qgis.MessageLevel.Success,
                         [(tr("Other run or indicator…"), lambda r=run.id, s=task.study: self.show_results(s, r))],
                         duration=15)
            return
        if task.isCanceled() or task.state == "cancelled":
            text = tr("The calculation was stopped.")
            if run is not None and run.has_results:
                text += " " + tr("What was finished is kept in calculation {0}.").format(run.id)
            self.message(text, Qgis.MessageLevel.Info, duration=15)
            return
        self.message(tr("The calculation failed: {0}").format(task.failure_text()), Qgis.MessageLevel.Critical)

    @staticmethod
    def results_target(study: str, run: studies.Run) -> str:
        """The group a run's results go into: its variant's when the variant is open, else the study's."""
        if run.variant:
            variant = studies.variant_path(study, run.variant)
            if layers.find_study_group(variant) is not None:
                return variant
        return study

    # Results -------------------------------------------------------------------------------------------------------
    def show_results(self, path: Optional[str] = None, run_id: Optional[str] = None) -> None:
        path = path or self.current_study()
        if not path:
            return
        study, _ = studies.study_of(path)
        if not os.path.isfile(study):
            study = path
        dialog = ResultsDialog(study, self.iface.mainWindow(), run_id)
        if not dialog.exec():
            return
        run, indicator = dialog.run, dialog.chosen_indicator
        if run is None or not indicator:
            return
        layers.load_results(self.results_target(study, run), run, indicator)

    def contours(self) -> None:
        path = self.current_study()
        if not path:
            return
        study, _ = studies.study_of(path)
        if not os.path.isfile(study):
            study = path
        dialog = ContoursDialog(study, self.iface.mainWindow())
        if dialog.run is None:
            self.message(tr("No calculation of this study has grid results to draw contours from."),
                         Qgis.MessageLevel.Info, duration=10)
            return
        if not dialog.exec():
            return
        run = dialog.run
        if run is None or not dialog.chosen_grid or not dialog.chosen_indicator or not dialog.chosen_height:
            return
        cli = self.require_cli()
        if cli is None:
            return
        out = contours_path(run, dialog.chosen_grid, dialog.chosen_indicator, dialog.chosen_height)
        task = ContoursTask(cli, study, run, dialog.chosen_grid, dialog.chosen_indicator, dialog.chosen_height,
                            dialog.chosen_levels or "end", out, on_done=self._contoured)
        self.start_task(task)

    def _contoured(self, task: ContoursTask, ok: bool) -> None:
        self._task_done(task)
        if not ok:
            self.message(tr("The contours could not be made: {0}").format(task.failure_text()),
                         Qgis.MessageLevel.Critical)
            return
        height = tr("highest") if task.height == "envelope" else f"{task.height} m"
        title = f"{task.run_record.id} · {task.grid} · {task.indicator} · {height}"
        layers.load_contours(self.results_target(task.study, task.run_record), task.out, title)

    # Check ---------------------------------------------------------------------------------------------------------
    def check(self, path: Optional[str] = None) -> None:
        path = path or self.current_study()
        if not path:
            return
        cli = self.require_cli()
        if cli is None:
            return
        task = CheckTask(cli, path, on_done=self._checked)
        self.start_task(task)

    def ensure_dock(self) -> CheckDock:
        if self.dock is None:
            self.dock = CheckDock(self.iface, self.iface.mainWindow(), open_study=self.open_study)
            self.dock.recheckRequested.connect(self.check)
            self.iface.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.dock)
        self.dock.show()
        self.dock.raise_()
        return self.dock

    def _checked(self, task: CheckTask, ok: bool) -> None:
        self._task_done(task)
        if task.too_old:
            self.cli_too_old(task.cli)
            return
        if not ok or task.report is None:
            self.message(tr("The study could not be checked: {0}").format(task.failure_text()),
                         Qgis.MessageLevel.Critical)
            return
        self.ensure_dock().set_report(task.study, task.report)

    # Settings and About --------------------------------------------------------------------------------------------
    def settings(self) -> None:
        dialog = SettingsDialog(self.cli_override(), self.iface.mainWindow())
        if dialog.exec():
            QgsSettings().setValue(SETTINGS_CLI_PATH, dialog.value)

    def about_text(self) -> str:
        found = self.find_cli()
        lines = [f"<b>{tr('Attenix for QGIS')}</b> {plugin_version()}",
                 tr("Opens, calculates and checks Attenix noise studies. The plugin never calculates itself: it "
                    "runs the Attenix command-line tool."),
                 ""]
        if found is None:
            lines.append(tr("Command-line tool: not found. Install Attenix Studio from "
                            "<a href=\"{0}\">attenix.eu/download.html</a>.").format(clis.DOWNLOAD_URL))
            lines.append(tr("Licence: free licence"))
        else:
            sources = {"settings": tr("from the settings"), "path": tr("on PATH"),
                       "studio": tr("from Attenix Studio")}
            lines.append(tr("Command-line tool: {0} ({1})").format(found.path, sources.get(found.source, "")))
            lines.append(tr("Version: {0}").format(clis.version(found) or tr("unknown")))
            lines.append(tr("Licence: {0}").format(clis.licence_summary(found) or tr("free licence")))
        lines += ["", tr("Plugin licence: GPL-2.0-or-later. The Attenix engine and command-line tool are separate "
                         "programs under their own licence."),
                  "<a href=\"https://attenix.eu\">attenix.eu</a>"]
        return "<br>".join(lines)

    def about(self) -> None:
        QCoreApplication.processEvents()
        box = QMessageBox(self.iface.mainWindow())
        box.setWindowTitle(tr("About Attenix"))
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(self.about_text())
        box.setIconPixmap(icon("attenix.svg").pixmap(48, 48))
        box.exec()
