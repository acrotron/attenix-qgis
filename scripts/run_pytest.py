"""Starts pytest inside QGIS's Python, with pytest taken from ATTENIX_PYTEST_LIBS (QGIS's start script empties
PYTHONPATH, and pytest is never installed into QGIS itself)."""

import os
import sys

libs = os.environ.get("ATTENIX_PYTEST_LIBS")
if libs:
    sys.path.insert(0, libs)

import pytest  # noqa: E402

sys.exit(pytest.main(sys.argv[1:]))
