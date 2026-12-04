"""The plugin in a QGIS main window: menu, toolbar, and the commands with the fake command-line tool."""

import os

import pytest
from qgis.core import Qgis, QgsVectorLayer
from qgis.gui import QgsMapCanvas, QgsMessageBar
from qgis.PyQt.QtWidgets import QMainWindow

from attenix import cli as clis
from attenix import dialogs, layers
from attenix import study as studies
from attenix.plugin import AttenixPlugin, plugin_version
from conftest import add_run, wait_until


class FakeIface:
    """The parts of QgisInterface the plugin uses."""

    def __init__(self):
        self.window = QMainWindow()
        self.canvas = QgsMapCanvas(self.window)
        self.window.setCentralWidget(self.canvas)
        self.bar = QgsMessageBar(self.window)
        self.help = self.window.menuBar().addMenu("Help")
        self.active = None
        self.docks = []
        self.window.resize(800, 600)
        self.window.show()

    def mainWindow(self):
        return self.window

    def mapCanvas(self):
        return self.canvas

    def messageBar(self):
        return self.bar

    def firstRightStandardMenu(self):
        return self.help

    def addToolBar(self, name):
        return self.window.addToolBar(name)

    def addDockWidget(self, area, dock):
        self.window.addDockWidget(area, dock)
        self.docks.append(dock)

    def removeDockWidget(self, dock):
        self.window.removeDockWidget(dock)

    def activeLayer(self):
        return self.active

    def setActiveLayer(self, layer):
        self.active = layer
        return True


@pytest.fixture
def plugin(project):
    iface = FakeIface()
    instance = AttenixPlugin(iface)
    instance.initGui()
    yield instance
    instance.unload()
    iface.window.close()


def messages(plugin):
    return [(item.text(), item.level()) for item in plugin.iface.messageBar().items()]


def wait_for_tasks(plugin, timeout=60.0):
    assert wait_until(lambda: not plugin.tasks, timeout), "the plugin's tasks did not finish"


def test_menu_and_toolbar(plugin):
    bar = plugin.iface.window.menuBar()
    titles = [action.text() for action in bar.actions()]
    assert titles == ["&Attenix", "Help"], "the Attenix menu comes before Help"
    assert [a.text() for a in plugin.menu.actions() if not a.isSeparator()] == [
        "Open study…", "Calculate…", "Show results…", "Contours…", "Check study", "Settings…", "About Attenix"]
    assert [a.objectName() for a in plugin.toolbar.actions()] == [
        "attenix_open", "attenix_calculate", "attenix_results", "attenix_check"]
    assert all(not a.icon().isNull() for a in plugin.toolbar.actions())


def test_unload_removes_everything(project):
    iface = FakeIface()
    instance = AttenixPlugin(iface)
    instance.initGui()
    instance.ensure_dock()
    instance.unload()
    assert [a.text() for a in iface.window.menuBar().actions()] == ["Help"]
    assert instance.toolbar is None and instance.dock is None and instance.menu is None
    iface.window.close()


def test_calculate_opens_the_results(plugin, fake_cli, study, monkeypatch):
    monkeypatch.setattr(dialogs.CalculateDialog, "exec", lambda self: 1)
    plugin.open_study(study)
    plugin.iface.setActiveLayer(layers.find_layer(study, "receivers"))
    plugin.calculate()
    assert len(plugin.tasks) == 1
    wait_for_tasks(plugin)
    run = studies.list_runs(study)[0]
    assert run.state == "Complete"
    results = layers.subgroup(layers.find_study_group(study), "results", create=False)
    shown = [node.layer() for node in results.findLayers()]
    assert [layer.name() for layer in shown] == [f"{run.id} · Lden", f"{run.id} · Lden · grid"]
    assert (f"Calculation {run.id} is finished.", Qgis.MessageLevel.Success) in messages(plugin)


def test_calculate_a_variant_of_the_open_variant(plugin, fake_cli, study, monkeypatch):
    chosen = {}

    def accept(dialog):
        chosen["variant"] = dialog.variant
        return 1

    monkeypatch.setattr(dialogs.CalculateDialog, "exec", accept)
    variant = studies.variant_path(study, "With screen")
    plugin.open_study(variant)
    plugin.calculate()
    wait_for_tasks(plugin)
    assert chosen["variant"] == "With screen", "the open variant is chosen"
    run = studies.list_runs(study, "With screen")[0]
    group = layers.find_study_group(variant)
    shown = [node.layer().name() for node in layers.subgroup(group, "results", create=False).findLayers()]
    assert shown[0] == f"{run.id} · Lden · With screen"


def test_calculate_with_an_old_tool(plugin, fake_cli, study, monkeypatch):
    monkeypatch.setenv("FAKE_ATTENIX_OLD", "1")
    monkeypatch.setattr(dialogs.CalculateDialog, "exec", lambda self: 1)
    plugin.open_study(study)
    plugin.calculate()
    wait_for_tasks(plugin)
    text, level = messages(plugin)[-1]
    assert "too old" in text and "attenix.eu/download.html" in text and "2026.12.50.1+fake" in text
    assert level == Qgis.MessageLevel.Warning
    assert studies.list_runs(study) == []


def test_without_the_tool_the_user_is_told_where_to_get_it(plugin, study, monkeypatch):
    monkeypatch.setattr(clis, "find_cli", lambda *args, **kwargs: None)
    monkeypatch.setattr(dialogs.CalculateDialog, "exec", lambda self: 1)
    plugin.open_study(study)
    plugin.calculate()
    text, level = messages(plugin)[-1]
    assert "https://attenix.eu/download.html" in text and level == Qgis.MessageLevel.Warning
    assert not plugin.tasks
    assert "not found" in plugin.about_text()
    assert "Licence: free licence" in plugin.about_text()


def test_unsaved_edits_ask_first(plugin, fake_cli, study, monkeypatch):
    from qgis.PyQt.QtWidgets import QMessageBox

    asked = []
    monkeypatch.setattr(dialogs.CalculateDialog, "exec", lambda self: 1)
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *args, **kwargs: asked.append(args) or QMessageBox.StandardButton.No)
    plugin.open_study(study)
    receivers = layers.find_layer(study, "receivers")
    receivers.startEditing()
    receivers.changeAttributeValue(1, receivers.fields().indexOf("name"), "Changed")
    plugin.calculate()
    assert asked and not plugin.tasks
    receivers.rollBack()


def test_show_results_of_another_run(plugin, study, monkeypatch):
    add_run(study, "20261204-101500")
    add_run(study, "20261204-111500", state="Failed", results=False)
    chosen = {}

    def accept(dialog):
        chosen["run"] = dialog.run.id
        dialog.indicator.setCurrentIndex(dialog.indicator.findData("Lnight"))
        return 1

    monkeypatch.setattr(dialogs.ResultsDialog, "exec", accept)
    plugin.show_results(study)
    assert chosen["run"] == "20261204-101500", "the newest run with results is chosen"
    layer = layers.find_layer(os.path.join(studies.runs_folder(study), "20261204-101500", "results.gpkg"),
                              "receiver_results")
    assert layer.renderer().classAttribute() == "Lnight"


def test_contours_from_the_dialog(plugin, fake_cli, study, monkeypatch):
    add_run(study, "20261204-101500")
    monkeypatch.setattr(dialogs.ContoursDialog, "exec", lambda self: 1)
    plugin.open_study(study)
    plugin.contours()
    wait_for_tasks(plugin)
    results = layers.subgroup(layers.find_study_group(study), "results", create=False)
    names = [node.layer().name() for node in results.findLayers()]
    assert names == ["20261204-101500 · G1 · Lden · highest · contour lines",
                     "20261204-101500 · G1 · Lden · highest · contour bands"]


def test_contours_without_grid_results(plugin, fake_cli, study):
    add_run(study, "20261204-101500", grids=False)
    plugin.open_study(study)
    plugin.contours()
    assert "grid results" in messages(plugin)[-1][0]
    assert not plugin.tasks


def test_check_lists_the_problems_and_a_click_zooms(plugin, fake_cli, study):
    plugin.open_study(study)
    plugin.check(study)
    wait_for_tasks(plugin)
    dock = plugin.dock
    assert dock is not None and dock.isVisible()
    assert dock.model.rowCount() == 3
    row = [dock.model.item(0, column).text() for column in range(5)]
    assert row == ["Error", "Receivers", "R2", "name", "R2.name: the receiver has no name."]
    assert dock.model.item(1, 2).text() == "Main building (B1)"
    assert dock.model.item(2, 1).text() == "(study)"
    assert dock.summary.text() == "district: 1 error(s), 1 warning(s), 1 note(s)"
    receivers = layers.find_layer(study, "receivers")
    assert dock.show_problem(dock.model.index(0, 4))
    assert receivers.selectedFeatureIds() == [2]
    assert plugin.iface.activeLayer() is receivers
    assert plugin.iface.canvas.extent().contains(receivers.getFeature(2).geometry().boundingBox().center())
    assert not dock.show_problem(dock.model.index(2, 0)), "a problem of the whole study has no object"


def test_a_click_opens_the_study_when_its_layers_are_not_there(plugin, fake_cli, study):
    plugin.check(study)
    wait_for_tasks(plugin)
    assert layers.find_study_group(study) is None
    assert plugin.dock.show_problem(plugin.dock.model.index(1, 0))
    assert layers.find_layer(study, "obstacles").selectedFeatureIds() == [1]


def test_opening_a_study_geopackage_offers_to_open_it_as_a_study(plugin, project, study):
    plain = QgsVectorLayer(f"{study}|layername=receivers", "receivers", "ogr")
    project.addMapLayer(plain)
    plain_id = plain.id()
    assert any("is an Attenix study" in text for text, _ in messages(plugin))
    plugin._open_offered(study)
    assert layers.find_study_group(study) is not None
    assert plain_id not in project.mapLayers(), "the plain layers of the study are replaced by its groups"
    # Results files and plain GeoPackages are not offered.
    folder = add_run(study, "20261204-101500")
    project.addMapLayer(QgsVectorLayer(f"{folder}/results.gpkg|layername=receiver_results", "r", "ogr"))
    assert sum("is an Attenix study" in text for text, _ in messages(plugin)) <= 1


def test_about(plugin, fake_cli, monkeypatch):
    text = plugin.about_text()
    assert plugin_version() in text
    assert fake_cli.path in text
    assert "2026.12.50.1+fake" in text
    assert "Licence: free licence" in text
    monkeypatch.setenv("FAKE_ATTENIX_LICENCE", "Organisation licence")
    clis._capabilities_cache.clear()
    assert "Licence: Organisation licence" in plugin.about_text()


def test_classfactory():
    import attenix

    assert isinstance(attenix.classFactory(FakeIface()), AttenixPlugin)
