"""Locating the command-line tool and asking it what it supports."""

import os

from attenix import cli as clis
from conftest import FAKE_CLI


def touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return str(path)


def exe_name():
    return "attenix.exe" if os.name == "nt" else "attenix"


def test_the_settings_path_comes_first(tmp_path):
    own = touch(tmp_path / "own" / exe_name())
    on_path = touch(tmp_path / "path" / exe_name())
    found = clis.find_cli(own, which=lambda name: on_path, studio_locations=lambda: [])
    assert found.path == os.path.abspath(own)
    assert found.source == "settings"


def test_a_folder_in_the_settings_finds_the_tool_in_it(tmp_path):
    touch(tmp_path / "own" / exe_name())
    found = clis.find_cli(str(tmp_path / "own"), which=lambda name: None, studio_locations=lambda: [])
    assert found.source == "settings"
    assert os.path.basename(found.path) == exe_name()


def test_path_comes_before_studio(tmp_path):
    on_path = touch(tmp_path / "path" / exe_name())
    touch(tmp_path / "studio" / "cli" / exe_name())
    found = clis.find_cli(None, which=lambda name: on_path if name == "attenix" else None,
                          studio_locations=lambda: [str(tmp_path / "studio")])
    assert found.source == "path"


def test_studio_cli_folder_from_the_registry(tmp_path):
    touch(tmp_path / "studio" / "cli" / exe_name())
    found = clis.find_cli("", which=lambda name: None, studio_locations=lambda: [str(tmp_path / "studio")])
    assert found.source == "studio"
    assert found.path == os.path.abspath(str(tmp_path / "studio" / "cli" / exe_name()))


def test_a_missing_settings_path_falls_back(tmp_path):
    on_path = touch(tmp_path / "path" / exe_name())
    found = clis.find_cli(str(tmp_path / "nothing" / exe_name()), which=lambda name: on_path,
                          studio_locations=lambda: [])
    assert found.source == "path"


def test_not_found(tmp_path):
    assert clis.find_cli(None, which=lambda name: None, studio_locations=lambda: [str(tmp_path)]) is None


def test_studio_install_locations_reads_the_registry_without_failing():
    locations = clis.studio_install_locations()
    assert isinstance(locations, list)


def test_a_python_script_runs_with_python():
    found = clis.make_cli(FAKE_CLI, "settings")
    assert found.command[-1] == os.path.abspath(FAKE_CLI)
    assert os.path.basename(found.command[0]).lower().startswith("python")


def test_version_and_capabilities_of_the_fake(fake_cli):
    assert clis.version(fake_cli) == "2026.12.50.1+fake"
    capabilities = clis.capabilities(fake_cli)
    assert capabilities.progress_jsonl and capabilities.check_study_json and capabilities.complete
    assert not capabilities.licence


def test_an_old_tool_lacks_the_formats(fake_cli, monkeypatch):
    monkeypatch.setenv("FAKE_ATTENIX_OLD", "1")
    capabilities = clis.capabilities(fake_cli)
    assert not capabilities.progress_jsonl
    assert not capabilities.check_study_json
    assert not capabilities.complete


def test_licence_is_none_until_the_tool_reports_one(fake_cli, monkeypatch):
    assert clis.licence_summary(fake_cli) is None
    monkeypatch.setenv("FAKE_ATTENIX_LICENCE", "Organisation licence of Example BV, until 2027-12-31")
    clis._capabilities_cache.clear()
    assert clis.licence_summary(fake_cli) == "Organisation licence of Example BV, until 2027-12-31"


def test_a_tool_that_does_not_start(tmp_path):
    broken = clis.Cli(path=str(tmp_path / "missing.exe"), source="settings", command=(str(tmp_path / "missing.exe"),))
    assert clis.version(broken) is None
    code, _, error = clis.run_quick(broken, "--version")
    assert code is None and error
