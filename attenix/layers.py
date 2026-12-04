"""The study's layers in the QGIS project: groups, styles, results and contours."""

from __future__ import annotations

import os
from typing import Optional

from qgis.core import (
    QgsGraduatedSymbolRenderer,
    QgsLayerTreeGroup,
    QgsPalLayerSettings,
    QgsProject,
    QgsProviderRegistry,
    QgsRendererRange,
    QgsSymbol,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtXml import QDomDocument

from . import study as studies
from .i18n import tr

STUDY_PROPERTY = "attenix/study"
GROUP_PROPERTY = "attenix/group"
KIND_PROPERTY = "attenix/kind"  # input, results, contours
TABLE_PROPERTY = "attenix/table"
RUN_PROPERTY = "attenix/run"
INDICATOR_PROPERTY = "attenix/indicator"

# The general colour scale of DIN 45682:2020-04 (Table B.1), as Attenix Studio's NoiseScale.General: 5 dB classes from
# "up to 35 dB" to "over 80 dB", each class including its upper bound.
NOISE_BOUNDS = (35, 40, 45, 50, 55, 60, 65, 70, 75, 80)
NOISE_COLOURS = ((160, 186, 191), (171, 193, 204), (184, 214, 209), (206, 228, 204), (226, 242, 191),
                 (243, 198, 131), (232, 126, 77), (205, 70, 62), (161, 26, 77), (117, 8, 92), (67, 10, 74))


def key(path: str) -> str:
    """A file path in the form used to compare paths."""
    return os.path.normcase(os.path.abspath(path))


def group_name(group: str) -> str:
    names = {
        "sources": tr("Sources"),
        "buildings": tr("Buildings and screens"),
        "terrain": tr("Ground and terrain"),
        "receivers": tr("Receivers"),
        "results": tr("Results"),
        "other": tr("Other layers"),
    }
    return names.get(group, group)


def layer_name(table: str) -> str:
    names = {
        "receivers": tr("Receivers"),
        "grids": tr("Calculation grids"),
        "dwellings": tr("Dwellings"),
        "household_sizes": tr("Household sizes"),
        "education_healthcare": tr("Education and healthcare"),
        "obstacles": tr("Buildings"),
        "screens": tr("Screens"),
        "zones": tr("Attenuation zones"),
        "diffractors": tr("Diffractors"),
        "terrain_lines": tr("Height lines"),
        "terrain_points": tr("Height points"),
        "ground_areas": tr("Ground areas"),
    }
    return names.get(table, table)


def study_title(path: str) -> str:
    study, variant = studies.study_of(path)
    title = os.path.splitext(os.path.basename(study))[0]
    return f"{title} · {variant}" if variant else title


def _source_of(layer) -> dict:
    try:
        return QgsProviderRegistry.instance().decodeUri(layer.providerType(), layer.source())
    except Exception:  # noqa: BLE001
        return {}


def layer_file(layer) -> Optional[str]:
    path = _source_of(layer).get("path")
    return path or None


def layer_table(layer) -> Optional[str]:
    return _source_of(layer).get("layerName") or None


def study_groups(project: Optional[QgsProject] = None) -> list:
    """The study groups in the layer tree, as (group, study path)."""
    project = project or QgsProject.instance()
    found = []

    def walk(group):
        for child in group.children():
            if isinstance(child, QgsLayerTreeGroup):
                path = child.customProperty(STUDY_PROPERTY)
                if path:
                    found.append((child, str(path)))
                else:
                    walk(child)

    walk(project.layerTreeRoot())
    return found


def find_study_group(path: str, project: Optional[QgsProject] = None) -> Optional[QgsLayerTreeGroup]:
    for group, study_path in study_groups(project):
        if key(study_path) == key(path):
            return group
    return None


def subgroup(study_group: QgsLayerTreeGroup, name: str, create: bool = True) -> Optional[QgsLayerTreeGroup]:
    for child in study_group.children():
        if isinstance(child, QgsLayerTreeGroup) and child.customProperty(GROUP_PROPERTY) == name:
            return child
    if not create:
        return None
    position = 0
    for child in study_group.children():
        if isinstance(child, QgsLayerTreeGroup) and child.customProperty(GROUP_PROPERTY) in studies.GROUPS:
            if studies.GROUPS.index(child.customProperty(GROUP_PROPERTY)) < (
                    studies.GROUPS.index(name) if name in studies.GROUPS else len(studies.GROUPS)):
                position += 1
    created = study_group.insertGroup(position, group_name(name))
    created.setCustomProperty(GROUP_PROPERTY, name)
    return created


def open_study(path: str, project: Optional[QgsProject] = None):
    """Adds the study's layers in their groups, each with its default style from the study; returns (group, added).

    A study that is open already is not added again: its group is returned with ``added`` False. QGIS applies the
    default style of each layer from the GeoPackage's ``layer_styles`` table when it creates the layer.
    """
    project = project or QgsProject.instance()
    path = os.path.abspath(path)
    existing = find_study_group(path, project)
    if existing is not None:
        return existing, False
    root = project.layerTreeRoot()
    group = root.insertGroup(0, study_title(path))
    group.setCustomProperty(STUDY_PROPERTY, path)
    for name in studies.GROUPS:
        subgroup(group, name)
    fallback_styles = studies.unregistered_default_styles(path)
    for item in studies.study_layers(path):
        layer = QgsVectorLayer(f"{path}|layername={item.table}", layer_name(item.table), "ogr")
        if not layer.isValid():
            continue
        if item.table in fallback_styles:
            apply_qml(layer, fallback_styles[item.table])
        layer.setCustomProperty(STUDY_PROPERTY, path)
        layer.setCustomProperty(KIND_PROPERTY, "input")
        layer.setCustomProperty(TABLE_PROPERTY, item.table)
        project.addMapLayer(layer, False)
        subgroup(group, item.group).addLayer(layer)
    for child in list(group.children()):
        if (isinstance(child, QgsLayerTreeGroup) and not child.children()
                and child.customProperty(GROUP_PROPERTY) != "results"):
            group.removeChildNode(child)
    return group, True


def apply_qml(layer: QgsVectorLayer, qml: str) -> bool:
    document = QDomDocument()
    if not document.setContent(qml):
        return False
    ok, _ = layer.importNamedStyle(document)
    return bool(ok)


def study_layers_in_project(path: str, project: Optional[QgsProject] = None) -> list:
    project = project or QgsProject.instance()
    wanted = key(path)
    return [layer for layer in project.mapLayers().values()
            if isinstance(layer, QgsVectorLayer) and layer.customProperty(KIND_PROPERTY) == "input"
            and key(str(layer.customProperty(STUDY_PROPERTY) or "")) == wanted]


def unsaved_edits(path: str, project: Optional[QgsProject] = None) -> list:
    """The study's layers with edits that are not saved yet."""
    return [layer for layer in study_layers_in_project(path, project) if layer.isEditable() and layer.isModified()]


def find_layer(path: str, table: str, project: Optional[QgsProject] = None) -> Optional[QgsVectorLayer]:
    """The project's layer of ``table`` in the GeoPackage ``path`` (one the plugin added first)."""
    project = project or QgsProject.instance()
    wanted = key(path)
    fallback = None
    for layer in project.mapLayers().values():
        if not isinstance(layer, QgsVectorLayer):
            continue
        file_path = layer_file(layer)
        if not file_path or key(file_path) != wanted or layer_table(layer) != table:
            continue
        if layer.customProperty(KIND_PROPERTY) == "input":
            return layer
        fallback = fallback or layer
    return fallback


def noise_renderer(attribute: str, layer: QgsVectorLayer, closed_lower: bool = False) -> QgsGraduatedSymbolRenderer:
    """A graduated renderer of ``attribute`` in the general colour scale of DIN 45682 (Attenix Studio's default)."""
    ranges = []
    bounds = [-1000.0, *[float(b) for b in NOISE_BOUNDS], 1000.0]
    for index, colour in enumerate(NOISE_COLOURS):
        lower, upper = bounds[index], bounds[index + 1]
        symbol = QgsSymbol.defaultSymbol(layer.geometryType())
        symbol.setColor(QColor(*colour))
        if index == 0:
            label = tr("up to {0} dB").format(NOISE_BOUNDS[0])
        elif index == len(NOISE_COLOURS) - 1:
            label = tr("over {0} dB").format(NOISE_BOUNDS[-1])
        else:
            label = f"{NOISE_BOUNDS[index - 1]}–{NOISE_BOUNDS[index]} dB"
        ranges.append(QgsRendererRange(lower, upper, symbol, label))
    expression = f'"{attribute}" + 0.0001' if closed_lower else attribute
    return QgsGraduatedSymbolRenderer(expression, ranges)


def apply_indicator(layer: QgsVectorLayer, indicator: str) -> None:
    """Shows ``indicator``: the results file's own graduated style (classes, colours, labels) pointed at it when there
    is one, else the general colour scale. A label of the previous level column follows the indicator too."""
    renderer = layer.renderer()
    if isinstance(renderer, QgsGraduatedSymbolRenderer) and renderer.ranges():
        previous = renderer.classAttribute()
        renderer.setClassAttribute(indicator)
    else:
        previous = None
        layer.setRenderer(noise_renderer(indicator, layer))
    if previous and previous != indicator:
        relabel(layer, previous, indicator)
    layer.setCustomProperty(INDICATOR_PROPERTY, indicator)
    layer.triggerRepaint()


def relabel(layer: QgsVectorLayer, previous: str, indicator: str) -> bool:
    """Points a simple labelling of the column ``previous`` (a field or an expression with "previous") at ``indicator``."""
    labeling = layer.labeling()
    if not isinstance(labeling, QgsVectorLayerSimpleLabeling):
        return False
    settings = QgsPalLayerSettings(labeling.settings())
    field = settings.fieldName or ""
    if settings.isExpression:
        changed = field.replace(f'"{previous}"', f'"{indicator}"')
    else:
        changed = indicator if field == previous else field
    if changed == field:
        return False
    settings.fieldName = changed
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    return True


def ensure_study_group(path: str, project: Optional[QgsProject] = None) -> QgsLayerTreeGroup:
    group, _ = open_study(path, project)
    return group


def load_results(path: str, run, indicator: str, project: Optional[QgsProject] = None) -> list:
    """Adds the receiver (and grid) results of ``run`` showing ``indicator`` to the study's Results group."""
    project = project or QgsProject.instance()
    group = ensure_study_group(path, project)
    results_group = subgroup(group, "results")
    added = []
    tables = [t for t in ("receiver_results", "grid_results") if t in studies.result_layers(run.results)]
    for table in reversed(tables):
        existing = _result_layer(project, run, table, indicator)
        if existing is not None:
            added.append(existing)
            continue
        name = f"{run.id} · {indicator}"
        if table == "grid_results":
            name = f"{name} · {tr('grid')}"
        if run.variant:
            name = f"{name} · {run.variant}"
        layer = QgsVectorLayer(f"{run.results}|layername={table}", name, "ogr")
        if not layer.isValid():
            continue
        layer.setCustomProperty(STUDY_PROPERTY, os.path.abspath(path))
        layer.setCustomProperty(KIND_PROPERTY, "results")
        layer.setCustomProperty(TABLE_PROPERTY, table)
        layer.setCustomProperty(RUN_PROPERTY, run.id)
        apply_indicator(layer, indicator)
        project.addMapLayer(layer, False)
        results_group.insertLayer(0, layer)
        added.append(layer)
    return list(reversed(added))


def _result_layer(project, run, table, indicator):
    for layer in project.mapLayers().values():
        if (isinstance(layer, QgsVectorLayer) and layer.customProperty(KIND_PROPERTY) == "results"
                and layer.customProperty(RUN_PROPERTY) == run.id and layer.customProperty(TABLE_PROPERTY) == table
                and layer.customProperty(INDICATOR_PROPERTY) == indicator
                and key(layer_file(layer) or "") == key(run.results)):
            return layer
    return None


def load_contours(path: str, contours_file: str, title: str, project: Optional[QgsProject] = None) -> list:
    """Adds the contour bands, lines and attention area of a contours file to the study's Results group."""
    project = project or QgsProject.instance()
    group = ensure_study_group(path, project)
    results_group = subgroup(group, "results")
    names = {"contour_bands": tr("contour bands"), "contour_lines": tr("contour lines"),
             "attention_area": tr("attention area")}
    added = []
    for table in ("contour_bands", "attention_area", "contour_lines"):
        if table not in studies.result_layers(contours_file):
            continue
        layer = QgsVectorLayer(f"{contours_file}|layername={table}", f"{title} · {names[table]}", "ogr")
        if not layer.isValid() or layer.featureCount() == 0:
            continue
        layer.setCustomProperty(STUDY_PROPERTY, os.path.abspath(path))
        layer.setCustomProperty(KIND_PROPERTY, "contours")
        layer.setCustomProperty(TABLE_PROPERTY, table)
        if table == "contour_bands" and not isinstance(layer.renderer(), QgsGraduatedSymbolRenderer):
            layer.setRenderer(noise_renderer("lower", layer, closed_lower=True))
            layer.setOpacity(0.75)
        project.addMapLayer(layer, False)
        results_group.insertLayer(0, layer)
        added.append(layer)
    return added


def zoom_to_feature(canvas, layer: QgsVectorLayer, fid: int) -> bool:
    """Selects the feature, zooms the map to it and flashes it; returns whether the feature exists."""
    feature = layer.getFeature(fid)
    if not feature.isValid():
        return False
    layer.selectByIds([fid])
    if canvas is not None and feature.hasGeometry():
        # The object with some of its surroundings (a study's CRS is metric): at least 100 m around a point.
        box = feature.geometry().boundingBox()
        margin = max(100.0 if box.width() == 0 and box.height() == 0 else 0.0, 0.25 * max(box.width(), box.height()),
                     20.0)
        box.grow(margin)
        canvas.setExtent(canvas.mapSettings().layerExtentToOutputExtent(layer, box))
        canvas.flashFeatureIds(layer, [fid])
        canvas.refresh()
    return True
