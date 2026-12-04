"""Reading a study, its variants and its runs folder."""

import os

import gpkgutil
from attenix import study as studies
from conftest import add_run


def test_a_study_is_recognised(study):
    assert studies.is_study(study)
    assert studies.read_metadata(study)["crs"] == "EPSG:28992"


def test_results_and_run_copies_are_not_studies(study, tmp_path):
    folder = add_run(study, "20261204-101500")
    assert not studies.is_study(os.path.join(folder, "results.gpkg"))
    assert studies.is_results(os.path.join(folder, "results.gpkg"))
    assert not studies.is_study(os.path.join(folder, "input.gpkg")), "a run's copy of the study is not opened"


def test_a_plain_geopackage_is_not_a_study(tmp_path):
    path = str(tmp_path / "plain.gpkg")
    gpkg = gpkgutil.GeoPackage(path)
    gpkg.features("roads", "LINESTRING", [("name", "TEXT")], [])
    gpkg.close()
    assert not studies.is_study(path)
    assert studies.read_metadata(path) is None
    assert not studies.is_study(str(tmp_path / "missing.gpkg"))
    (tmp_path / "not-sqlite.gpkg").write_text("hello", encoding="utf-8")
    assert not studies.is_study(str(tmp_path / "not-sqlite.gpkg"))


def test_layers_are_grouped(study):
    layers = {layer.table: layer for layer in studies.study_layers(study)}
    assert layers["road_lanes"].group == "sources" and layers["road_lanes"].source_type == "road-lane"
    assert layers["receivers"].group == "receivers"
    assert layers["obstacles"].group == "buildings" and layers["screens"].group == "buildings"
    assert layers["ground_areas"].group == "terrain" and layers["terrain_lines"].group == "terrain"
    assert "attenix_metadata" not in layers and "attenix_source_layers" not in layers
    order = [layer.table for layer in studies.study_layers(study)]
    assert order.index("screens") < order.index("obstacles")


def test_variants(study):
    assert studies.variants(study) == ["With screen"]
    variant = studies.variant_path(study, "With screen")
    assert os.path.isfile(variant)
    assert studies.study_of(variant) == (os.path.abspath(study), "With screen")
    assert studies.study_of(study) == (os.path.abspath(study), None)


def test_runs_are_listed_newest_first_and_by_variant(study):
    add_run(study, "20261204-101500")
    add_run(study, "20261204-111500", variant="With screen")
    add_run(study, "20261204-121500", state="Failed", results=False)
    add_run(study, "20261204-111500-2", state="Incomplete")
    os.makedirs(os.path.join(studies.runs_folder(study), "cache"))
    os.makedirs(os.path.join(studies.runs_folder(study), "no-record"))
    runs = studies.list_runs(study)
    assert [r.id for r in runs] == ["20261204-121500", "20261204-111500-2", "20261204-111500", "20261204-101500"]
    assert [r.id for r in studies.list_runs(study, None)] == ["20261204-121500", "20261204-111500-2",
                                                              "20261204-101500"]
    assert [r.id for r in studies.list_runs(study, "with SCREEN")] == ["20261204-111500"]
    failed = runs[0]
    assert not failed.has_results
    assert runs[1].has_results, "an incomplete run keeps what was finished"
    assert runs[2].variant == "With screen"
    assert runs[3].editions == ["nl-omgr-ive@2026-07"]
    assert runs[3].licence is None


def test_a_format_1_variant_marker(study):
    folder = add_run(study, "20261204-101500")
    with open(os.path.join(folder, "variant"), "w", encoding="utf-8") as handle:
        handle.write("Old variant\n")
    assert studies.read_run(folder).variant == "Old variant"


def test_indicators_and_grids(study):
    folder = add_run(study, "20261204-101500")
    results = os.path.join(folder, "results.gpkg")
    assert studies.result_indicators(results) == ["Lday", "Levening", "Lnight", "Lden"]
    assert studies.result_indicators(results, "grid_results") == ["Lden", "Lnight"]
    assert studies.default_indicator(["Lday", "Lnight"]) == "Lnight"
    assert studies.default_indicator([]) is None
    assert studies.grid_heights(results) == {"G1": ["envelope", "4"]}
    assert set(studies.result_layers(results)) == {"receiver_results", "grid_results"}
    assert studies.contour_levels_for("Lden") == "end"
    assert studies.contour_levels_for("Lday") == "45,50,55,60,65,70,75"
