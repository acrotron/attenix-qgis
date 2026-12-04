"""Translations: English source strings, Dutch from ``i18n/attenix_nl.qm``, following QGIS's locale."""

from __future__ import annotations

import os
from typing import Optional

from qgis.PyQt.QtCore import QCoreApplication, QTranslator

CONTEXT = "Attenix"
I18N_DIR = os.path.join(os.path.dirname(__file__), "i18n")
_translator: Optional[QTranslator] = None


def tr(text: str) -> str:
    """Translates ``text`` in the plugin's one context; ``scripts/translations.py`` collects these calls."""
    return QCoreApplication.translate(CONTEXT, text)


def qgis_locale() -> str:
    try:
        from qgis.core import QgsApplication
        locale = QgsApplication.locale() or ""
    except Exception:  # noqa: BLE001 - outside QGIS
        locale = ""
    return locale


def translation_file(locale: str) -> Optional[str]:
    for candidate in (locale, locale.split("_")[0]):
        if not candidate:
            continue
        path = os.path.join(I18N_DIR, f"attenix_{candidate}.qm")
        if os.path.isfile(path):
            return path
    return None


def install(locale: Optional[str] = None) -> Optional[str]:
    """Installs the translator for QGIS's locale (or ``locale``); returns the file used, or None for English."""
    global _translator
    remove()
    path = translation_file(locale if locale is not None else qgis_locale())
    if path is None:
        return None
    translator = QTranslator()
    if not translator.load(path):
        return None
    QCoreApplication.installTranslator(translator)
    _translator = translator
    return path


def remove() -> None:
    global _translator
    if _translator is not None:
        QCoreApplication.removeTranslator(_translator)
        _translator = None
