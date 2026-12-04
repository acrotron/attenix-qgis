"""The plugin's dialogs: what to calculate, which run and indicator to show, contours, settings."""

from __future__ import annotations

import os
from typing import Optional

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from . import cli as clis
from . import study as studies
from .i18n import tr

RUN_ROLE = Qt.ItemDataRole.UserRole


def state_text(state: str) -> str:
    return {
        "complete": tr("complete"),
        "incomplete": tr("incomplete"),
        "running": tr("running"),
        "cancelled": tr("cancelled"),
        "failed": tr("failed"),
    }.get(state.lower(), state)


def run_label(run: studies.Run) -> str:
    parts = [run.id, state_text(run.state)]
    if run.variant:
        parts.append(run.variant)
    return " · ".join(parts)


def run_details(run: studies.Run) -> str:
    lines = [tr("State: {0}").format(state_text(run.state))]
    if run.started:
        lines.append(tr("Started: {0}").format(run.started))
    if run.ended:
        lines.append(tr("Ended: {0}").format(run.ended))
    lines.append(tr("Variant: {0}").format(run.variant) if run.variant else tr("Variant: none (the study itself)"))
    if run.editions:
        lines.append(tr("Methods: {0}").format(", ".join(run.editions)))
    if run.record.get("partial"):
        lines.append(tr("Calculated: {0}").format(run.record["partial"]))
    if run.reason:
        lines.append(tr("Reason: {0}").format(run.reason))
    lines.append(tr("Licence: {0}").format(run.licence or tr("not recorded")))
    return "\n".join(lines)


class CalculateDialog(QDialog):
    """Chooses what to calculate: the study itself or one of its variants."""

    def __init__(self, study: str, parent=None, selected_variant: Optional[str] = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Calculate"))
        self.study = study
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.target = QComboBox(self)
        self.target.addItem(tr("The study itself"), None)
        for name in studies.variants(study):
            self.target.addItem(tr("Variant: {0}").format(name), name)
        if selected_variant:
            index = self.target.findData(selected_variant)
            if index >= 0:
                self.target.setCurrentIndex(index)
        form.addRow(tr("Study"), QLabel(os.path.basename(study), self))
        form.addRow(tr("Calculate"), self.target)
        layout.addLayout(form)
        note = QLabel(tr("The calculation runs in the background in the Attenix engine; its results are kept in "
                         "the study's runs folder, where Attenix Studio shows them too."), self)
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Calculate"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @property
    def variant(self) -> Optional[str]:
        return self.target.currentData()


class ResultsDialog(QDialog):
    """Chooses a run (newest first) and an indicator to show."""

    def __init__(self, study: str, parent=None, run_id: Optional[str] = None, title: Optional[str] = None,
                 grids_only: bool = False):
        super().__init__(parent)
        self.setWindowTitle(title or tr("Show results"))
        self.study = study
        self.grids_only = grids_only
        self.resize(560, 420)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("Calculations of {0}, newest first").format(os.path.basename(study)), self))
        self.runs = QListWidget(self)
        layout.addWidget(self.runs, 1)
        self.details = QLabel(self)
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.details)
        self.form = QFormLayout()
        self.indicator = QComboBox(self)
        self.form.addRow(tr("Indicator"), self.indicator)
        layout.addLayout(self.form)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
                                        self)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Show"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self._runs_by_id = {}
        for run in studies.list_runs(study):
            if grids_only and not (run.has_results and studies.grid_heights(run.results)):
                continue
            item = QListWidgetItem(run_label(run))
            item.setData(RUN_ROLE, run.id)
            if not run.has_results:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                item.setToolTip(tr("This calculation has no results."))
            self._runs_by_id[run.id] = run
            self.runs.addItem(item)
        self.runs.currentItemChanged.connect(self._run_changed)
        self._select(run_id)

    def _select(self, run_id: Optional[str]) -> None:
        for row in range(self.runs.count()):
            item = self.runs.item(row)
            run = self._runs_by_id.get(item.data(RUN_ROLE))
            if run is None or not run.has_results:
                continue
            if run_id is None or run.id == run_id:
                self.runs.setCurrentRow(row)
                return
        self._run_changed(None, None)

    def _run_changed(self, current, _previous) -> None:
        run = self.run
        self.indicator.clear()
        if run is None:
            self.details.setText(tr("There are no calculations with results yet."))
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
            return
        self.details.setText(run_details(run))
        table = "grid_results" if self.grids_only else "receiver_results"
        indicators = studies.result_indicators(run.results, table)
        if not indicators and not self.grids_only:
            indicators = studies.result_indicators(run.results, "grid_results")
        for indicator in indicators:
            self.indicator.addItem(indicator, indicator)
        default = studies.default_indicator(indicators)
        if default:
            self.indicator.setCurrentIndex(self.indicator.findData(default))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(run.has_results and bool(indicators))
        self.run_selected(run)

    def run_selected(self, run: studies.Run) -> None:
        """For subclasses: the run changed."""

    @property
    def run(self) -> Optional[studies.Run]:
        item = self.runs.currentItem()
        if item is None:
            return None
        return self._runs_by_id.get(item.data(RUN_ROLE))

    @property
    def chosen_indicator(self) -> Optional[str]:
        return self.indicator.currentData()


class ContoursDialog(ResultsDialog):
    """Chooses the grid, height, indicator and levels of contours of a run's grid results."""

    def __init__(self, study: str, parent=None, run_id: Optional[str] = None):
        self.grid = None
        super().__init__(study, parent, run_id, title=tr("Contours"), grids_only=True)
        self.grid = QComboBox(self)
        self.height = QComboBox(self)
        self.levels = QLineEdit(self)
        self.levels.setToolTip(tr("Contour levels in dB separated by commas, or 'end' for the classes of "
                                  "strategic noise maps (Lden and Lnight)."))
        self.form.addRow(tr("Calculation grid"), self.grid)
        self.form.addRow(tr("Height"), self.height)
        self.form.addRow(tr("Contour levels"), self.levels)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Make contours"))
        self.grid.currentIndexChanged.connect(self._grid_changed)
        self.indicator.currentIndexChanged.connect(self._indicator_changed)
        if self.run is not None:
            self.run_selected(self.run)
        self._indicator_changed()

    def run_selected(self, run: studies.Run) -> None:
        if self.grid is None:
            return
        self.grid.clear()
        self._heights = studies.grid_heights(run.results)
        for grid in self._heights:
            self.grid.addItem(grid, grid)
        self._grid_changed()

    def _grid_changed(self, *_):
        if self.grid is None:
            return
        self.height.clear()
        for height in self._heights.get(self.grid.currentData(), []) if hasattr(self, "_heights") else []:
            text = tr("highest of all heights") if height == "envelope" else f"{height} m"
            self.height.addItem(text, height)

    def _indicator_changed(self, *_):
        if self.grid is None:
            return
        indicator = self.indicator.currentData()
        if indicator:
            self.levels.setText(studies.contour_levels_for(indicator))

    @property
    def chosen_grid(self) -> Optional[str]:
        return self.grid.currentData()

    @property
    def chosen_height(self) -> Optional[str]:
        return self.height.currentData()

    @property
    def chosen_levels(self) -> str:
        return self.levels.text().strip()


class SettingsDialog(QDialog):
    """The path of the Attenix command-line tool, when it is not found by itself."""

    def __init__(self, current: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Attenix settings"))
        self.resize(560, 160)
        layout = QVBoxLayout(self)
        explanation = QLabel(tr("The plugin finds the Attenix command-line tool on PATH or in Attenix Studio's "
                                "installation. Give its path here to use another one."), self)
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        row = QHBoxLayout()
        self.path = QLineEdit(current, self)
        self.path.setPlaceholderText(tr("Found by itself"))
        row.addWidget(self.path, 1)
        browse = QPushButton(tr("Browse…"), self)
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        layout.addLayout(row)
        self.found = QLabel(self)
        self.found.setWordWrap(True)
        layout.addWidget(self.found)
        self.path.textChanged.connect(self._update)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update()

    def _browse(self):
        start = os.path.dirname(self.path.text()) if self.path.text() else ""
        name = "attenix.exe (attenix.exe)" if os.name == "nt" else "attenix (attenix)"
        path, _ = QFileDialog.getOpenFileName(self, tr("Attenix command-line tool"), start, name)
        if path:
            self.path.setText(os.path.normpath(path))

    def _update(self, *_):
        found = clis.find_cli(self.path.text().strip() or None)
        if found is None:
            self.found.setText(tr("Not found."))
        else:
            self.found.setText(tr("Uses: {0}").format(found.path))

    @property
    def value(self) -> str:
        return self.path.text().strip()
