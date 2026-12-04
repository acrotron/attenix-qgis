"""The study's layers in the project: groups, default styles from layer_styles, results and contours."""

import os
import sqlite3

import pytest
from qgis.core import (
    QgsApplication,
    QgsEditorWidgetSetup,
    QgsGraduatedSymbolRenderer,
    QgsLayerTreeGroup,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtXml import QDomDocument

import gpkgutil
from attenix import layers
from attenix import study as studies
from conftest import add_run

STYLE_COLOUR = "#123456"


def save_default_style(layer):
    """Saves the layer's style as its default in its GeoPackage's layer_styles, as QGIS does."""
    if hasattr(layer, "saveStyleToDatabaseV2"):
        layer.saveStyleToDatabaseV2("attenix", "Attenix", True, "")
    else:
        layer.saveStyleToDatabase("attenix", "Attenix", True, "")


def group_names(group):
    return [child.name() for child in group.children() if isinstance(child, QgsLayerTreeGroup)]


def styled_receivers_qml(study: str) -> str:
    """The QML of a receivers style with a colour and a value map, as the engine would write into layer_styles."""
    layer = QgsVectorLayer(f"{study}|layername=receivers", "receivers", "ogr")
    assert layer.isValid()
    renderer = QgsSingleSymbolRenderer.defaultRenderer(layer.geometryType())
    renderer.symbol().setColor(QColor(STYLE_COLOUR))
    layer.setRenderer(renderer)
    index = layer.fields().indexOf("name")
    layer.setEditorWidgetSetup(index, QgsEditorWidgetSetup("ValueMap", {"map": [{"Receiver one": "Receiver 1"}]}))
    document = QDomDocument()
    error = layer.exportNamedStyle(document)
    assert not error
    return document.toString()


def write_layer_styles(study: str, qml: str, register: bool) -> None:
    """A ``layer_styles`` table written with SQL alone (as a program other than QGIS writes it)."""
    connection = sqlite3.connect(study)
    connection.execute(
        "CREATE TABLE layer_styles (id INTEGER PRIMARY KEY AUTOINCREMENT, f_table_catalog TEXT(256), "
        "f_table_schema TEXT(256), f_table_name TEXT(256), f_geometry_column TEXT(256), styleName TEXT(30), "
        "styleQML TEXT, styleSLD TEXT, useAsDefault BOOLEAN, description TEXT, owner TEXT(30), ui TEXT(30), "
        "update_time DATETIME DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))")
    connection.execute(
        "INSERT INTO layer_styles (f_table_catalog, f_table_schema, f_table_name, f_geometry_column, styleName, "
        "styleQML, styleSLD, useAsDefault, description, owner, ui) VALUES ('', '', 'receivers', 'geom', 'attenix', "
        "?, '', 1, 'Attenix', '', NULL)", (qml,))
    if register:
        connection.execute("INSERT INTO gpkg_contents (table_name, data_type, identifier) "
                           "VALUES ('layer_styles', 'attributes', 'layer_styles')")
    connection.commit()
    connection.close()


def test_open_study_adds_the_layers_in_groups(project, study):
    group, added = layers.open_study(study, project)
    assert added
    assert group.name() == "district"
    assert group.customProperty(layers.STUDY_PROPERTY) == os.path.abspath(study)
    assert group_names(group) == ["Sources", "Buildings and screens", "Ground and terrain", "Receivers", "Results"]
    sources = layers.subgroup(group, "sources", create=False)
    assert [n.layer().name() for n in sources.findLayers()] == ["road_lanes"]
    buildings = layers.subgroup(group, "buildings", create=False)
    assert [n.layer().name() for n in buildings.findLayers()] == ["Screens", "Buildings"]
    receivers = layers.find_layer(study, "receivers", project)
    assert receivers.featureCount() == 3
    assert receivers.customProperty(layers.KIND_PROPERTY) == "input"
    # Opening it again adds nothing.
    again, added_again = layers.open_study(study, project)
    assert again is group and not added_again
    assert len(project.mapLayers()) == 6


def test_a_variant_opens_in_its_own_group(project, study):
    variant = studies.variant_path(study, "With screen")
    group, _ = layers.open_study(variant, project)
    assert group.name() == "district · With screen"
    assert layers.find_layer(variant, "screens", project).featureCount() == 1


@pytest.mark.parametrize("writer", ["qgis", "sql-registered", "sql-unregistered"])
def test_the_default_style_comes_from_the_study(project, study, writer):
    """QGIS applies a layer's default style from the GeoPackage's layer_styles when the layer is created."""
    if writer == "qgis":
        layer = QgsVectorLayer(f"{study}|layername=receivers", "receivers", "ogr")
        document = QDomDocument()
        document.setContent(styled_receivers_qml(study))
        layer.importNamedStyle(document)
        save_default_style(layer)
        del layer
    else:
        write_layer_styles(study, styled_receivers_qml(study), register=writer == "sql-registered")
    layers.open_study(study, project)
    receivers = layers.find_layer(study, "receivers", project)
    assert receivers.renderer().symbol().color().name() == STYLE_COLOUR
    setup = receivers.editorWidgetSetup(receivers.fields().indexOf("name"))
    assert setup.type() == "ValueMap", "edit forms come with the style"
    other = layers.find_layer(study, "obstacles", project)
    assert other.renderer().symbol().color().name() != STYLE_COLOUR


def test_results_show_the_chosen_indicator_in_the_noise_scale(project, study):
    add_run(study, "20261204-101500")
    run = studies.list_runs(study)[0]
    added = layers.load_results(study, run, "Lnight", project)
    assert [layer.customProperty(layers.TABLE_PROPERTY) for layer in added] == ["receiver_results", "grid_results"]
    receivers = added[0]
    assert receivers.name() == "20261204-101500 · Lnight"
    renderer = receivers.renderer()
    assert isinstance(renderer, QgsGraduatedSymbolRenderer)
    assert renderer.classAttribute() == "Lnight"
    ranges = renderer.ranges()  # copies: keep them while their symbols are used
    assert len(ranges) == 11
    assert ranges[5].lowerValue() == 55 and ranges[5].upperValue() == 60
    assert ranges[5].symbol().color().name() == "#f3c683"
    group = layers.find_study_group(study, project)
    results = layers.subgroup(group, "results", create=False)
    assert [n.layer() for n in results.findLayers()] == added
    # The same run and indicator again: the layer is reused.
    assert layers.load_results(study, run, "Lnight", project)[0] is receivers
    # Another indicator: a layer of its own.
    lden = layers.load_results(study, run, "Lden", project)[0]
    assert lden is not receivers and lden.renderer().classAttribute() == "Lden"


def test_a_graduated_style_of_the_results_file_is_kept(project, study):
    folder = add_run(study, "20261204-101500", grids=False)
    results = os.path.join(folder, "results.gpkg")
    layer = QgsVectorLayer(f"{results}|layername=receiver_results", "r", "ogr")
    renderer = layers.noise_renderer("Lden", layer)
    ranges = renderer.ranges()
    symbol = ranges[0].symbol().clone()
    symbol.setColor(QColor("#010203"))
    renderer.updateRangeSymbol(0, symbol)
    layer.setRenderer(renderer)
    save_default_style(layer)
    del layer
    run = studies.list_runs(study)[0]
    shown = layers.load_results(study, run, "Lday", project)
    assert len(shown) == 1
    renderer = shown[0].renderer()
    assert renderer.classAttribute() == "Lday"
    ranges = renderer.ranges()
    assert ranges[0].symbol().color().name() == "#010203"


def test_switching_the_indicator_keeps_the_style_and_moves_its_labels(project, study):
    from qgis.core import QgsPalLayerSettings, QgsVectorLayerSimpleLabeling

    folder = add_run(study, "20261204-101500", grids=False)
    results = os.path.join(folder, "results.gpkg")
    layer = QgsVectorLayer(f"{results}|layername=receiver_results", "r", "ogr")
    layer.setRenderer(layers.noise_renderer("Lden", layer))
    settings = QgsPalLayerSettings()
    settings.fieldName = 'round("Lden", 1)'
    settings.isExpression = True
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    layer.setLabelsEnabled(True)
    save_default_style(layer)
    del layer
    run = studies.list_runs(study)[0]
    [shown] = layers.load_results(study, run, "Lnight", project)
    assert shown.renderer().classAttribute() == "Lnight"
    assert shown.labeling().settings().fieldName == 'round("Lnight", 1)'
    assert shown.labelsEnabled()


def test_contours_are_added_to_the_results(project, study, tmp_path):
    path = gpkgutil.make_contours(str(tmp_path / "contours.gpkg"), "G1", "Lden", "envelope")
    added = layers.load_contours(study, path, "20261204-101500 · G1 · Lden", project)
    assert [layer.customProperty(layers.TABLE_PROPERTY) for layer in added] == ["contour_bands", "contour_lines"]
    bands = added[0]
    assert isinstance(bands.renderer(), QgsGraduatedSymbolRenderer)
    assert bands.name() == "20261204-101500 · G1 · Lden · contour bands"


def test_unsaved_edits_are_found(project, study):
    layers.open_study(study, project)
    receivers = layers.find_layer(study, "receivers", project)
    assert layers.unsaved_edits(study, project) == []
    receivers.startEditing()
    receivers.changeAttributeValue(1, receivers.fields().indexOf("name"), "Changed")
    assert layers.unsaved_edits(study, project) == [receivers]
    receivers.rollBack()


def test_zoom_to_feature_selects_it(project, study):
    from qgis.gui import QgsMapCanvas

    layers.open_study(study, project)
    receivers = layers.find_layer(study, "receivers", project)
    canvas = QgsMapCanvas()
    canvas.setDestinationCrs(receivers.crs())
    canvas.setLayers(list(project.mapLayers().values()))
    canvas.resize(400, 300)
    canvas.show()
    QgsApplication.processEvents()
    assert layers.zoom_to_feature(canvas, receivers, 2)
    QgsApplication.processEvents()
    assert receivers.selectedFeatureIds() == [2]
    assert canvas.extent().contains(receivers.getFeature(2).geometry().boundingBox().center())
    assert not layers.zoom_to_feature(canvas, receivers, 99)
