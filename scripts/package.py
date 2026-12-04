"""Builds the plugin's zip: ``dist/attenix-<version>.zip`` with the folder ``attenix/`` at its root.

    python scripts/package.py [--version <version>] [--out <folder>]

The zip installs through QGIS's *Plugins ▸ Manage and Install Plugins ▸ Install from ZIP*, and Attenix Studio's setup
unpacks its ``attenix`` folder to ``{app}\\qgis\\attenix``. ``--version`` stamps another version into the zip's
``metadata.txt`` (the setup's version); the Dutch translation is compiled into ``i18n/attenix_nl.qm``. Runs with any
Python 3.9 or later; QGIS is not needed.
"""

from __future__ import annotations

import argparse
import configparser
import io
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "attenix"
sys.path.insert(0, str(Path(__file__).resolve().parent))

import translations  # noqa: E402

INCLUDED_SUFFIXES = {".py", ".txt", ".svg", ".png", ".qm"}


def metadata_version(text: str) -> str:
    parser = configparser.ConfigParser()
    parser.read_string(text)
    return parser.get("general", "version")


def stamp_version(text: str, version: str) -> str:
    lines = []
    for line in text.splitlines():
        lines.append(f"version={version}" if line.startswith("version=") else line)
    return "\n".join(lines) + "\n"


def build(version: str | None = None, out: Path = ROOT / "dist") -> Path:
    metadata = (PACKAGE / "metadata.txt").read_text(encoding="utf-8")
    if version:
        metadata = stamp_version(metadata, version)
    version = metadata_version(metadata)
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"attenix-{version}.zip"
    with tempfile.TemporaryDirectory(prefix="attenix-qgis-package-") as staging:
        i18n = Path(staging)
        translations.compile_all(i18n)
        files = []
        for path in sorted(PACKAGE.rglob("*")):
            relative = path.relative_to(PACKAGE)
            if not path.is_file() or "__pycache__" in relative.parts or path.suffix not in INCLUDED_SUFFIXES:
                continue
            if relative.parts[0] == "i18n" and path.suffix == ".qm":
                continue  # the compiled files of this build are used
            files.append((relative.as_posix(), path.read_bytes()))
        files = [(name, metadata.encode("utf-8") if name == "metadata.txt" else data) for name, data in files]
        for qm in sorted(i18n.glob("*.qm")):
            files.append((f"i18n/{qm.name}", qm.read_bytes()))
        files.append(("LICENSE", (ROOT / "LICENSE").read_bytes()))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in sorted(files):
                info = zipfile.ZipInfo(f"attenix/{name}", date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, data)
    target.write_bytes(buffer.getvalue())
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", help="the version to stamp into metadata.txt (default: the one there)")
    parser.add_argument("--out", type=Path, default=ROOT / "dist", help="the folder of the zip (default: dist)")
    args = parser.parse_args(argv)
    missing = translations.untranslated()
    if missing:
        print(f"warning: {len(missing)} string(s) without a Dutch translation", file=sys.stderr)
    target = build(args.version, args.out)
    print(target)
    return 0


if __name__ == "__main__":
    shutil.rmtree(PACKAGE / "__pycache__", ignore_errors=True)
    sys.exit(main())
