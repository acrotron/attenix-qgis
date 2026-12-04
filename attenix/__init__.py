"""Attenix for QGIS: open, calculate and check Attenix noise studies.

Copyright (C) 2026 Acrotron. This program is free software: you can redistribute it and/or modify it under the terms
of the GNU General Public License as published by the Free Software Foundation, either version 2 of the License, or
(at your option) any later version. The Attenix engine and command-line tool that the plugin runs are separate
programs under their own licence.
"""


def classFactory(iface):  # noqa: N802 - QGIS's name
    from .plugin import AttenixPlugin

    return AttenixPlugin(iface)
