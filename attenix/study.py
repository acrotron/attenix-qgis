"""Reading an Attenix study, its variants and its runs folder (standard library only).

Formats: the engine's ``docs/formats/geopackage-schema-v1.md`` (the study GeoPackage) and
``docs/formats/runs-folder.md`` (``<study>.runs``, ``<study>.variants``).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# The groups the study's layers are shown in, in their order in the layer tree.
GROUPS = ("sources", "buildings", "terrain", "receivers", "results")

# Input layers of the schema by group; source layers are those registered in attenix_source_layers.
LAYER_GROUPS = {
    "receivers": "receivers",
    "grids": "receivers",
    "dwellings": "receivers",
    "household_sizes": "receivers",
    "education_healthcare": "receivers",
    "obstacles": "buildings",
    "screens": "buildings",
    "zones": "buildings",
    "diffractors": "buildings",
    "terrain_lines": "terrain",
    "terrain_points": "terrain",
    "ground_areas": "terrain",
}

# Order of the layers inside their group (the first drawn on top).
LAYER_ORDER = ["receivers", "grids", "dwellings", "education_healthcare", "household_sizes", "screens", "diffractors",
               "obstacles", "zones", "terrain_points", "terrain_lines", "ground_areas"]

_BAND = re.compile(r"_\d+(_\d+)?$")
_NOT_LEVEL = ("_limit", "_exceedance", "_upper_limit", "_upper_exceedance")
_RUN_STATES_WITH_RESULTS = ("complete", "incomplete")


def _connect(path: str) -> sqlite3.Connection:
    uri = Path(os.path.abspath(path)).as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=5)


def _table_names(connection) -> set:
    return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}


def read_metadata(path: str) -> Optional[dict]:
    """The ``attenix_metadata`` of a GeoPackage, or None when it has none (not an Attenix file) or cannot be read."""
    if not os.path.isfile(path):
        return None
    try:
        with closing(_connect(path)) as connection:
            if "attenix_metadata" not in _table_names(connection):
                return None
            return {str(key): str(value) for key, value in connection.execute("SELECT key, value FROM attenix_metadata")}
    except sqlite3.Error:
        return None


def in_runs_folder(path: str) -> bool:
    """Whether the file lies in a run folder (``<study>.runs/<run>/``): a run's copy or results, not a study."""
    parent = Path(os.path.abspath(path)).parent
    return parent.parent.name.lower().endswith(".runs")


def is_study(path: str) -> bool:
    """Whether the file is an Attenix study: a GeoPackage with ``attenix_metadata`` that is not a results file."""
    if not path.lower().endswith(".gpkg") or in_runs_folder(path):
        return False
    metadata = read_metadata(path)
    return metadata is not None and "manifest" not in metadata and "schema_version" in metadata


def is_results(path: str) -> bool:
    metadata = read_metadata(path)
    return metadata is not None and "manifest_sha256" in metadata


def study_of(path: str):
    """The study a file belongs to and the variant's name: ``(study, None)`` for a study, ``(study, name)`` for a variant."""
    path = os.path.abspath(path)
    folder = Path(path).parent
    if folder.name.lower().endswith(".variants"):
        study = folder.parent / (folder.name[: -len(".variants")] + ".gpkg")
        return str(study), Path(path).stem
    return path, None


def variants_folder(study: str) -> str:
    return os.path.splitext(os.path.abspath(study))[0] + ".variants"


def runs_folder(study: str) -> str:
    return os.path.splitext(os.path.abspath(study))[0] + ".runs"


def variant_path(study: str, name: str) -> str:
    return os.path.join(variants_folder(study), name + ".gpkg")


def variants(study: str) -> list:
    """The names of the study's variants (``<study>.variants/<name>.gpkg``), sorted without case."""
    folder = variants_folder(study)
    if not os.path.isdir(folder):
        return []
    names = [os.path.splitext(name)[0] for name in os.listdir(folder)
             if name.lower().endswith(".gpkg") and os.path.isfile(os.path.join(folder, name))]
    return sorted(names, key=str.casefold)


def feature_count(path: str, table: str) -> int:
    """The number of rows of a table, 0 when the file or table is not there."""
    try:
        with closing(_connect(path)) as connection:
            if table not in _table_names(connection):
                return 0
            return int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
    except sqlite3.Error:
        return 0


@dataclass(frozen=True)
class StudyLayer:
    table: str
    group: str
    source_type: Optional[str] = None


def study_layers(path: str) -> list:
    """The feature layers of a study with their group, in layer-tree order; attribute tables are left out."""
    with closing(_connect(path)) as connection:
        tables = _table_names(connection)
        features = [row[0] for row in connection.execute(
            "SELECT table_name FROM gpkg_contents WHERE data_type = 'features' ORDER BY table_name")]
        sources = {}
        if "attenix_source_layers" in tables:
            sources = {row[0]: row[1] for row in connection.execute(
                "SELECT table_name, source_type FROM attenix_source_layers")}
    layers = []
    for table in features:
        if table in sources:
            layers.append(StudyLayer(table, "sources", sources[table]))
        elif table in LAYER_GROUPS:
            layers.append(StudyLayer(table, LAYER_GROUPS[table]))
        elif table in ("contour_lines", "contour_bands", "attention_area", "receiver_results", "grid_results"):
            layers.append(StudyLayer(table, "results"))
        else:
            layers.append(StudyLayer(table, "other"))

    def order(layer: StudyLayer):
        position = LAYER_ORDER.index(layer.table) if layer.table in LAYER_ORDER else len(LAYER_ORDER)
        return (position, layer.table.casefold())

    return sorted(layers, key=order)


def unregistered_default_styles(path: str) -> dict:
    """The default styles of a ``layer_styles`` table that is not registered in ``gpkg_contents``, by table.

    QGIS (through GDAL) reads ``layer_styles`` only when the table is registered as an attributes table in
    ``gpkg_contents``, as QGIS registers it itself; a table written without that registration is read here, so that
    the study's styles still apply. ``styleName`` ``attenix`` wins over another default style of the same table.
    """
    try:
        with closing(_connect(path)) as connection:
            if "layer_styles" not in _table_names(connection):
                return {}
            registered = connection.execute(
                "SELECT 1 FROM gpkg_contents WHERE table_name = 'layer_styles'").fetchone()
            if registered:
                return {}
            styles = {}
            for table, name, qml in connection.execute(
                    "SELECT f_table_name, styleName, styleQML FROM layer_styles "
                    "WHERE useAsDefault = 1 AND styleQML IS NOT NULL ORDER BY update_time"):
                if table not in styles or name == "attenix":
                    styles[table] = (name, qml)
            return {table: qml for table, (_, qml) in styles.items()}
    except sqlite3.Error:
        return {}


@dataclass
class Run:
    """A run of the study's runs folder, as its ``run.json`` records it."""

    id: str
    folder: str
    state: str
    variant: Optional[str] = None
    started: Optional[str] = None
    ended: Optional[str] = None
    reason: Optional[str] = None
    record: dict = field(default_factory=dict)

    @property
    def results(self) -> str:
        return os.path.join(self.folder, "results.gpkg")

    @property
    def input(self) -> str:
        return os.path.join(self.folder, "input.gpkg")

    @property
    def has_results(self) -> bool:
        return self.state.lower() in _RUN_STATES_WITH_RESULTS and os.path.isfile(self.results)

    @property
    def derived(self) -> bool:
        return isinstance(self.record.get("derivation"), dict)

    @property
    def editions(self) -> list:
        editions = self.record.get("editions")
        if isinstance(editions, list):
            return [str(e) for e in editions]
        edition = self.record.get("edition")
        return [e for e in str(edition).split(",") if e] if edition else []

    @property
    def licence(self) -> Optional[str]:
        """The run's licence, when the engine records one (a later engine version; not in run.json yet)."""
        value = self.record.get("licence") or self.record.get("license")
        if isinstance(value, dict):
            value = value.get("summary") or value.get("name")
        return str(value) if value else None


def read_run(folder: str) -> Optional[Run]:
    record_path = os.path.join(folder, "run.json")
    try:
        with open(record_path, "rb") as handle:
            record = json.loads(handle.read().decode("utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    variant = record.get("variant")
    if variant is None:
        # Studio marked a variant's run with a file "variant" before format 2.
        marker = os.path.join(folder, "variant")
        if os.path.isfile(marker):
            try:
                with open(marker, encoding="utf-8-sig") as handle:
                    variant = handle.read().strip() or None
            except OSError:
                variant = None
    return Run(id=os.path.basename(folder), folder=folder, state=str(record.get("state") or "Unknown"),
               variant=variant, started=record.get("started"), ended=record.get("ended"),
               reason=record.get("reason"), record=record)


ALL = object()


def list_runs(study: str, variant=ALL) -> list:
    """The runs of the study, newest first (by folder name); only one variant's (None: the study's own) when given."""
    folder = runs_folder(study)
    if not os.path.isdir(folder):
        return []
    runs = []
    for name in os.listdir(folder):
        if name in ("cache", "queue"):
            continue
        run_folder = os.path.join(folder, name)
        if not os.path.isdir(run_folder):
            continue
        run = read_run(run_folder)
        if run is None:
            continue
        if variant is not ALL:
            if variant is None and run.variant is not None:
                continue
            if variant is not None and (run.variant or "").casefold() != variant.casefold():
                continue
        runs.append(run)
    return sorted(runs, key=lambda r: r.id, reverse=True)


def _columns(connection, table: str) -> list:
    return [(row[1], (row[2] or "").upper()) for row in connection.execute(f'PRAGMA table_info("{table}")')]


def result_indicators(results: str, table: str = "receiver_results") -> list:
    """The level columns of a results layer (Lden, Lnight, …) without bands, limits and exceedances."""
    try:
        with closing(_connect(results)) as connection:
            if table not in _table_names(connection):
                return []
            names = []
            for name, kind in _columns(connection, table):
                if kind not in ("REAL", "DOUBLE", "FLOAT"):
                    continue
                if not name.startswith("L") or _BAND.search(name) or name.endswith(_NOT_LEVEL):
                    continue
                names.append(name)
            return names
    except sqlite3.Error:
        return []


def result_layers(results: str) -> list:
    """The feature layers of a results file (receiver_results, grid_results)."""
    try:
        with closing(_connect(results)) as connection:
            return [row[0] for row in connection.execute(
                "SELECT table_name FROM gpkg_contents WHERE data_type = 'features' ORDER BY table_name")]
    except sqlite3.Error:
        return []


def grid_heights(results: str) -> dict:
    """The grids of a results file with their heights (``envelope`` first when there is one)."""
    try:
        with closing(_connect(results)) as connection:
            if "grid_results" not in _table_names(connection):
                return {}
            grids: dict = {}
            for grid, height in connection.execute(
                    "SELECT DISTINCT grid, height FROM grid_results WHERE height IS NOT NULL ORDER BY grid"):
                grids.setdefault(str(grid), []).append(str(height))
    except sqlite3.Error:
        return {}

    def order(value: str):
        if value == "envelope":
            return (0, 0.0)
        try:
            return (1, float(value))
        except ValueError:
            return (2, 0.0)

    return {grid: sorted(set(heights), key=order) for grid, heights in grids.items()}


def default_indicator(indicators: list) -> Optional[str]:
    for preferred in ("Lden", "Lnight", "Lday"):
        if preferred in indicators:
            return preferred
    return indicators[0] if indicators else None


def contour_levels_for(indicator: str) -> str:
    """The default contour levels: the END classes for Lden and Lnight, else 5 dB steps."""
    if indicator in ("Lden", "Lnight"):
        return "end"
    return "45,50,55,60,65,70,75"
