"""The dock panel that lists the problems of the study check; a click zooms to the object and selects it."""

from __future__ import annotations

import os
from typing import Callable, Optional

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QStandardItem, QStandardItemModel
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QDockWidget,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from . import layers
from .i18n import tr

PROBLEM_ROLE = Qt.ItemDataRole.UserRole
SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


def severity_text(severity: str) -> str:
    return {"error": tr("Error"), "warning": tr("Warning"), "info": tr("Information")}.get(severity, severity)


def summary_text(report: dict) -> str:
    problems = report.get("problems") or []
    errors = sum(1 for p in problems if p.get("severity") == "error")
    warnings = sum(1 for p in problems if p.get("severity") == "warning")
    others = len(problems) - errors - warnings
    if not problems:
        return tr("No problems found.")
    parts = []
    if errors:
        parts.append(tr("{0} error(s)").format(errors))
    if warnings:
        parts.append(tr("{0} warning(s)").format(warnings))
    if others:
        parts.append(tr("{0} note(s)").format(others))
    return ", ".join(parts)


class CheckDock(QDockWidget):
    """Problems of the study check: severity, layer, object, attribute, message."""

    recheckRequested = pyqtSignal(str)

    def __init__(self, iface, parent=None, open_study: Optional[Callable[[str], None]] = None):
        super().__init__(tr("Attenix: study check"), parent)
        self.setObjectName("AttenixCheckDock")
        self.iface = iface
        self.open_study = open_study
        self.study: Optional[str] = None

        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 4, 4, 4)
        header = QHBoxLayout()
        self.summary = QLabel(tr("Run Attenix ▸ Check study to list the problems of a study."), body)
        self.summary.setWordWrap(True)
        header.addWidget(self.summary, 1)
        self.recheck = QPushButton(tr("Check again"), body)
        self.recheck.setEnabled(False)
        self.recheck.clicked.connect(self._recheck)
        header.addWidget(self.recheck)
        layout.addLayout(header)

        self.model = QStandardItemModel(0, 5, body)
        self.model.setHorizontalHeaderLabels([tr("Severity"), tr("Layer"), tr("Object"), tr("Attribute"),
                                              tr("Message")])
        self.view = QTreeView(body)
        self.view.setModel(self.model)
        self.view.setRootIsDecorated(False)
        self.view.setAlternatingRowColors(True)
        self.view.setUniformRowHeights(True)
        self.view.setWordWrap(True)
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.clicked.connect(self.show_problem)
        self.view.activated.connect(self.show_problem)
        layout.addWidget(self.view, 1)
        self.setWidget(body)

    def _recheck(self):
        if self.study:
            self.recheckRequested.emit(self.study)

    def set_report(self, study: str, report: dict) -> None:
        self.study = study
        self.recheck.setEnabled(True)
        self.model.removeRows(0, self.model.rowCount())
        problems = sorted(report.get("problems") or [],
                          key=lambda p: SEVERITY_ORDER.get(str(p.get("severity")), 3))
        icons = {"error": "/mIconCritical.svg", "warning": "/mIconWarning.svg", "info": "/mIconInfo.svg"}
        for problem in problems:
            severity = str(problem.get("severity") or "")
            table = problem.get("layer")
            fid = problem.get("fid")
            severity_item = QStandardItem(severity_text(severity))
            if severity in icons:
                severity_item.setIcon(QgsApplication.getThemeIcon(icons[severity]))
            severity_item.setData(problem, PROBLEM_ROLE)
            if problem.get("code"):
                severity_item.setToolTip(str(problem.get("code")))
            layer_item = QStandardItem(layers.layer_name(table) if table else tr("(study)"))
            object_item = QStandardItem(self._object_text(study, table, fid, problem))
            attribute_item = QStandardItem(str(problem.get("attribute") or ""))
            message_item = QStandardItem(str(problem.get("message") or ""))
            message_item.setToolTip(str(problem.get("message") or ""))
            self.model.appendRow([severity_item, layer_item, object_item, attribute_item, message_item])
        title = os.path.splitext(os.path.basename(study))[0]
        self.summary.setText(f"{title}: {summary_text(report)}")
        for column in range(4):
            self.view.resizeColumnToContents(column)

    def _object_text(self, study: str, table, fid, problem: Optional[dict] = None) -> str:
        """The object as people know it: its name and id from the report (engine), else from its layer, else its fid."""
        problem = problem or {}
        name, identifier = problem.get("name"), problem.get("id")
        if name and identifier:
            return f"{name} ({identifier})"
        if name or identifier:
            return str(name or identifier)
        if fid is None or table is None:
            return ""
        layer = layers.find_layer(study, str(table))
        if layer is not None:
            feature = layer.getFeature(int(fid))
            if feature.isValid():
                for name in ("name", "id"):
                    if layer.fields().indexOf(name) >= 0:
                        value = feature[name]
                        if value not in (None, "") and str(value) != "NULL":
                            return str(value)
        return f"#{fid}"

    def problem_at(self, row: int) -> Optional[dict]:
        item = self.model.item(row, 0)
        return item.data(PROBLEM_ROLE) if item is not None else None

    def show_problem(self, index) -> bool:
        """Zooms to the problem's object and selects it, opening the study's layers when they are not in the project."""
        problem = self.problem_at(index.row())
        if not problem or not self.study:
            return False
        table, fid = problem.get("layer"), problem.get("fid")
        if table is None or fid is None:
            return False
        layer = layers.find_layer(self.study, str(table))
        if layer is None and self.open_study is not None:
            self.open_study(self.study)
            layer = layers.find_layer(self.study, str(table))
        if layer is None:
            return False
        if self.iface is not None:
            self.iface.setActiveLayer(layer)
        canvas = self.iface.mapCanvas() if self.iface is not None else None
        return layers.zoom_to_feature(canvas, layer, int(fid))
