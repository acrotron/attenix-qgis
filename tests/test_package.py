"""The plugin's metadata, translations and zip."""

import configparser
import os
import re
import zipfile

from qgis.PyQt.QtCore import QCoreApplication, QTranslator

import package
import translations
from attenix import i18n
from conftest import ROOT


def metadata():
    parser = configparser.ConfigParser()
    parser.read(os.path.join(ROOT, "attenix", "metadata.txt"), encoding="utf-8")
    return parser["general"]


def test_metadata():
    general = metadata()
    assert general["name"] == "Attenix"
    assert general["qgisMinimumVersion"] == "3.40"
    assert general["qgisMaximumVersion"] == "4.99"
    assert general["supportsQt6"] == "True"
    assert general["author"] == "Acrotron"
    assert general["email"] == "info@attenix.eu"
    assert general["homepage"] == "https://attenix.eu"
    assert general["license"] == "GPL-2.0-or-later"
    assert general["experimental"] == "True"
    assert re.fullmatch(r"\d+(\.\d+)+", general["version"])
    assert os.path.isfile(os.path.join(ROOT, "attenix", general["icon"]))


def test_every_string_has_a_dutch_translation():
    assert translations.untranslated("nl") == []


def test_the_compiled_translation_is_read_by_qt(tmp_path):
    [qm] = translations.compile_all(tmp_path)
    translator = QTranslator()
    assert translator.load(str(qm))
    QCoreApplication.installTranslator(translator)
    try:
        def translate(text):
            return QCoreApplication.translate("Attenix", text)

        assert translate("Calculate…") == "Berekenen…"
        assert translate("Receivers") == "Waarneempunten"
        assert translate("Check study") == "Onderzoek controleren"
        assert translate("Run Attenix ▸ Check study to list the problems of a study.").startswith("Kies Attenix ▸")
        assert translate("Calculation {0} is finished.") == "Berekening {0} is klaar."
        assert translate("A string without a translation") == "A string without a translation"
    finally:
        QCoreApplication.removeTranslator(translator)


def test_the_plugin_follows_the_locale(tmp_path, monkeypatch):
    translations.compile_all(tmp_path)
    monkeypatch.setattr(i18n, "I18N_DIR", str(tmp_path))
    try:
        assert i18n.install("nl_NL")
        assert i18n.tr("Sources") == "Bronnen"
        assert i18n.tr("Buildings and screens") == "Gebouwen en schermen"
        assert i18n.tr("Open study…") == "Onderzoek openen…"
        assert i18n.install("en_GB") is None
        assert i18n.tr("Sources") == "Sources"
    finally:
        i18n.remove()


def test_dutch_uses_the_attenix_terms():
    messages = {source: text for source, (text, _) in translations.read_ts(translations.I18N / "attenix_nl.ts").items()}
    assert messages["Study"] == "Onderzoek"
    assert messages["Indicator"] == "Dosismaat"
    assert "rekenkern" in messages["The calculation runs in the background in the Attenix engine; its results are "
                                   "kept in the study's runs folder, where Attenix Studio shows them too."]
    for source, text in messages.items():
        assert text.count("{0}") == source.count("{0}") and text.count("{1}") == source.count("{1}"), source


def test_the_zip(tmp_path):
    target = package.build(out=tmp_path)
    version = metadata()["version"]
    assert target.name == f"attenix-{version}.zip"
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
        assert all(name.startswith("attenix/") for name in names)
        for required in ("attenix/__init__.py", "attenix/metadata.txt", "attenix/plugin.py", "attenix/LICENSE",
                         "attenix/i18n/attenix_nl.qm", "attenix/icons/attenix.svg"):
            assert required in names
        assert not [name for name in names if "__pycache__" in name or name.endswith((".pyc", ".ts"))]
    stamped = package.build("2026.12.50.1", tmp_path)
    with zipfile.ZipFile(stamped) as archive:
        assert "version=2026.12.50.1" in archive.read("attenix/metadata.txt").decode("utf-8")
    assert stamped.name == "attenix-2026.12.50.1.zip"
