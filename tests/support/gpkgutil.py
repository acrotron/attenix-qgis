"""Minimal GeoPackages written with sqlite3 alone: test studies, results and contours (no GDAL or QGIS needed).

Enough of the GeoPackage format (OGC 12-128r18) for GDAL and QGIS to open the files: the three core tables, the
standard geometry blob (header and ISO WKB with Z) and the application id.
"""

from __future__ import annotations

import os
import sqlite3
import struct

RD_NEW_WKT = (
    'PROJCS["Amersfoort / RD New",GEOGCS["Amersfoort",DATUM["Amersfoort",SPHEROID["Bessel 1841",6377397.155,'
    '299.1528128,AUTHORITY["EPSG","7004"]],TOWGS84[565.2369,50.0087,465.658,-0.406857,0.350733,-1.87035,4.0812],'
    'AUTHORITY["EPSG","6289"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,'
    'AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","4289"]],PROJECTION["Oblique_Stereographic"],'
    'PARAMETER["latitude_of_origin",52.1561605555556],PARAMETER["central_meridian",5.38763888888889],'
    'PARAMETER["scale_factor",0.9999079],PARAMETER["false_easting",155000],PARAMETER["false_northing",463000],'
    'UNIT["metre",1,AUTHORITY["EPSG","9001"]],AXIS["Easting",EAST],AXIS["Northing",NORTH],'
    'AUTHORITY["EPSG","28992"]]'
)

_WKB_TYPES = {"POINT": 1001, "LINESTRING": 1002, "POLYGON": 1003, "MULTILINESTRING": 1005, "MULTIPOLYGON": 1006}


def _coords(points) -> bytes:
    return b"".join(struct.pack("<ddd", float(x), float(y), float(z)) for x, y, z in points)


def point(x, y, z=0.0) -> bytes:
    return struct.pack("<BI", 1, 1001) + _coords([(x, y, z)])


def linestring(points) -> bytes:
    return struct.pack("<BII", 1, 1002, len(points)) + _coords(points)


def polygon(ring) -> bytes:
    ring = list(ring)
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    return struct.pack("<BII", 1, 1003, 1) + struct.pack("<I", len(ring)) + _coords(ring)


def multipolygon(rings) -> bytes:
    return struct.pack("<BII", 1, 1006, len(rings)) + b"".join(polygon(r) for r in rings)


def multilinestring(lines) -> bytes:
    return struct.pack("<BII", 1, 1005, len(lines)) + b"".join(linestring(l) for l in lines)


def blob(wkb: bytes, srs_id: int = 28992) -> bytes:
    """A GeoPackage geometry: header without envelope (little endian), then the WKB."""
    return b"GP" + bytes([0, 0b00000001]) + struct.pack("<i", srs_id) + wkb


def square(x, y, size, z=0.0):
    return [(x, y, z), (x + size, y, z), (x + size, y + size, z), (x, y + size, z), (x, y, z)]


class GeoPackage:
    def __init__(self, path: str, srs_id: int = 28992):
        if os.path.exists(path):
            os.remove(path)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.path = path
        self.srs_id = srs_id
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.executescript(
            """
            PRAGMA synchronous = OFF;
            PRAGMA journal_mode = MEMORY;
            BEGIN;
            PRAGMA application_id = 1196444487;
            PRAGMA user_version = 10400;
            CREATE TABLE gpkg_spatial_ref_sys (srs_name TEXT NOT NULL, srs_id INTEGER PRIMARY KEY,
              organization TEXT NOT NULL, organization_coordsys_id INTEGER NOT NULL, definition TEXT NOT NULL,
              description TEXT);
            CREATE TABLE gpkg_contents (table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL,
              identifier TEXT UNIQUE, description TEXT DEFAULT '', last_change DATETIME NOT NULL DEFAULT
              (strftime('%Y-%m-%dT%H:%M:%fZ','now')), min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE,
              srs_id INTEGER);
            CREATE TABLE gpkg_geometry_columns (table_name TEXT NOT NULL, column_name TEXT NOT NULL,
              geometry_type_name TEXT NOT NULL, srs_id INTEGER NOT NULL, z TINYINT NOT NULL, m TINYINT NOT NULL,
              CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name));
            """
        )
        self.db.executemany(
            "INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)",
            [("Undefined cartesian SRS", -1, "NONE", -1, "undefined", None),
             ("Undefined geographic SRS", 0, "NONE", 0, "undefined", None),
             ("Amersfoort / RD New", 28992, "EPSG", 28992, RD_NEW_WKT, None)])

    def metadata(self, values: dict, table: str = "attenix_metadata") -> None:
        self.db.execute(f'CREATE TABLE "{table}" (key TEXT PRIMARY KEY NOT NULL, value TEXT NOT NULL)')
        self.db.executemany(f'INSERT INTO "{table}" VALUES (?, ?)', list(values.items()))
        self.db.execute("INSERT INTO gpkg_contents (table_name, data_type, identifier) VALUES (?, 'attributes', ?)",
                        (table, table))

    def attributes(self, table: str, columns: list, rows: list, register: bool = True) -> None:
        definition = ", ".join(f'"{name}" {kind}' for name, kind in columns)
        self.db.execute(f'CREATE TABLE "{table}" (fid INTEGER PRIMARY KEY AUTOINCREMENT, {definition})')
        names = ", ".join(f'"{name}"' for name, _ in columns)
        marks = ", ".join("?" for _ in columns)
        self.db.executemany(f'INSERT INTO "{table}" ({names}) VALUES ({marks})',
                            [[row.get(name) for name, _ in columns] for row in rows])
        if register:
            self.db.execute(
                "INSERT INTO gpkg_contents (table_name, data_type, identifier) VALUES (?, 'attributes', ?)",
                (table, table))

    def features(self, table: str, geometry_type: str, columns: list, rows: list, z: int = 1) -> None:
        """``rows`` are (wkb, {column: value}) pairs; fids are 1, 2, … in their order."""
        definition = "".join(f', "{name}" {kind}' for name, kind in columns)
        self.db.execute(
            f'CREATE TABLE "{table}" (fid INTEGER PRIMARY KEY AUTOINCREMENT, geom {geometry_type}{definition})')
        names = "".join(f', "{name}"' for name, _ in columns)
        marks = "".join(", ?" for _ in columns)
        for wkb, values in rows:
            self.db.execute(f'INSERT INTO "{table}" (geom{names}) VALUES (?{marks})',
                            [blob(wkb, self.srs_id), *[values.get(name) for name, _ in columns]])
        self.db.execute("INSERT INTO gpkg_contents (table_name, data_type, identifier, srs_id) "
                        "VALUES (?, 'features', ?, ?)", (table, table, self.srs_id))
        self.db.execute("INSERT INTO gpkg_geometry_columns VALUES (?, 'geom', ?, ?, ?, 0)",
                        (table, geometry_type, self.srs_id, z))

    def close(self) -> None:
        self.db.execute("COMMIT")
        self.db.close()


RECEIVERS = [(155000.0, 463000.0, 4.0, "R1", "Receiver 1"), (155050.0, 463020.0, 4.0, "R2", None),
             (155100.0, 463040.0, 1.5, "R3", "Receiver 3")]


def make_study(path: str, with_screen: bool = False) -> str:
    """A small study of the schema: receivers, a building, a screen, ground, a terrain line and a road source."""
    gpkg = GeoPackage(path)
    gpkg.metadata({"schema_version": "1.20.0", "crs": "EPSG:28992", "ground_height": "0", "ground_factor": "0.5"})
    gpkg.features("receivers", "POINT", [("id", "TEXT NOT NULL"), ("name", "TEXT"), ("sub_layer", "INTEGER")],
                  [(point(x, y, z), {"id": rid, "name": name}) for x, y, z, rid, name in RECEIVERS])
    gpkg.features("obstacles", "POLYGON", [("id", "TEXT NOT NULL"), ("height", "REAL NOT NULL")],
                  [(polygon(square(155020, 463030, 15, 0)), {"id": "B1", "height": 9.0})])
    screens = [(linestring([(155000, 462990, 3), (155100, 462990, 3)]), {"id": "S1"})] if with_screen else []
    gpkg.features("screens", "LINESTRING", [("id", "TEXT NOT NULL"), ("profile", "TEXT")], screens)
    gpkg.features("ground_areas", "POLYGON", [("id", "TEXT NOT NULL"), ("g", "REAL NOT NULL")],
                  [(polygon(square(154900, 462900, 300, 0)), {"id": "G1", "g": 1.0})])
    gpkg.features("terrain_lines", "LINESTRING", [("id", "TEXT NOT NULL"), ("kind", "TEXT")],
                  [(linestring([(154900, 462950, 0), (155200, 462950, 0)]), {"id": "T1", "kind": "contour"})])
    gpkg.features("road_lanes", "LINESTRING",
                  [("id", "TEXT NOT NULL"), ("Q_lv_day", "REAL"), ("v_lv", "REAL"), ("surface", "REAL")],
                  [(linestring([(154950, 462980, 0.75), (155150, 462980, 0.75)]),
                    {"id": "W1", "Q_lv_day": 500, "v_lv": 50, "surface": 1})])
    gpkg.attributes("attenix_source_layers", [("table_name", "TEXT"), ("source_type", "TEXT")],
                    [{"table_name": "road_lanes", "source_type": "road-lane"}], register=True)
    gpkg.close()
    return path


def make_results(path: str, receivers=RECEIVERS, offset: float = 0.0, grids: bool = True) -> str:
    """A results file of a run: receiver_results with levels per receiver, and grid_results."""
    gpkg = GeoPackage(path)
    gpkg.metadata({"schema_version": "1.20.0", "crs": "EPSG:28992", "manifest_sha256": "0" * 64,
                   "manifest": "{}"})
    rows = []
    for index, (x, y, z, rid, _) in enumerate(receivers):
        level = 48.0 + 7.5 * index + offset
        rows.append((point(x, y, z), {"id": rid, "height": z, "Lday": level, "Levening": level - 3,
                                      "Lnight": level - 8, "Lden": level + 1, "Lden_63": level - 20,
                                      "Lden_limit": 53.0, "Lden_exceedance": level - 52}))
    gpkg.features("receiver_results", "POINT",
                  [("id", "TEXT NOT NULL"), ("height", "REAL"), ("Lday", "REAL"), ("Levening", "REAL"),
                   ("Lnight", "REAL"), ("Lden", "REAL"), ("Lden_63", "REAL"), ("Lden_limit", "REAL"),
                   ("Lden_exceedance", "REAL")], rows)
    if grids:
        grid_rows = []
        for i in range(4):
            for j in range(4):
                for height in ("4", "envelope"):
                    level = 50 + 2.5 * (i + j)
                    grid_rows.append((point(154950 + 50 * i, 462950 + 50 * j, 0),
                                      {"grid": "G1", "i": i, "j": j, "height": height, "level": 0, "spacing": 50.0,
                                       "Lden": level, "Lnight": level - 9}))
        gpkg.features("grid_results", "POINT",
                      [("grid", "TEXT NOT NULL"), ("i", "INTEGER NOT NULL"), ("j", "INTEGER NOT NULL"),
                       ("height", "TEXT"), ("level", "INTEGER NOT NULL"), ("spacing", "REAL NOT NULL"),
                       ("Lden", "REAL"), ("Lnight", "REAL")], grid_rows, z=0)
    gpkg.close()
    return path


def make_contours(path: str, grid: str, indicator: str, height: str) -> str:
    gpkg = GeoPackage(path)
    gpkg.metadata({"schema_version": "1.20.0", "crs": "EPSG:28992", "source_manifest_sha256": "0" * 64})
    bands = [(multipolygon([square(154950, 462950, 150, 55)]),
              {"grid": grid, "grid_name": grid, "indicator": indicator, "height": height, "lower": 55.0,
               "upper": 60.0, "class": None}),
             (multipolygon([square(155000, 463000, 50, 60)]),
              {"grid": grid, "grid_name": grid, "indicator": indicator, "height": height, "lower": 60.0,
               "upper": None, "class": None})]
    gpkg.features("contour_bands", "MULTIPOLYGON",
                  [("grid", "TEXT"), ("grid_name", "TEXT"), ("indicator", "TEXT"), ("height", "TEXT"),
                   ("lower", "REAL"), ("upper", "REAL"), ("class", "TEXT")], bands)
    lines = [(multilinestring([[(154950, 462950, 55), (155100, 463100, 55)]]),
              {"grid": grid, "grid_name": grid, "indicator": indicator, "height": height, "level": 55.0})]
    gpkg.features("contour_lines", "MULTILINESTRING",
                  [("grid", "TEXT"), ("grid_name", "TEXT"), ("indicator", "TEXT"), ("height", "TEXT"),
                   ("level", "REAL")], lines)
    gpkg.close()
    return path
