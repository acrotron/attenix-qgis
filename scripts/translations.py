"""Translations of the plugin: collect its strings into the .ts file and compile .ts files to .qm.

    python scripts/translations.py update     # adds new tr("…") strings of attenix/*.py to attenix/i18n/*.ts
    python scripts/translations.py compile    # writes attenix/i18n/*.qm (also done by scripts/package.py)
    python scripts/translations.py check      # fails when a string has no translation

The plugin translates with ``tr(text)`` in one context, ``Attenix`` (``attenix/i18n.py``). Qt's ``lrelease`` is not
needed: ``write_qm`` writes the binary .qm format that ``QTranslator`` reads (magic, hash table, messages), which the
tests load with ``QTranslator`` to check it.
"""

from __future__ import annotations

import ast
import struct
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "attenix"
I18N = PACKAGE / "i18n"
CONTEXT = "Attenix"
LANGUAGES = ("nl",)

QM_MAGIC = bytes([0x3C, 0xB8, 0x64, 0x18, 0xCA, 0xEF, 0x9C, 0x95, 0xCD, 0x21, 0x1C, 0xBF, 0x60, 0xA1, 0xBD, 0xDD])
TAG_HASHES, TAG_MESSAGES, TAG_CONTEXTS, TAG_LANGUAGE = 0x42, 0x69, 0x2F, 0xA7
TAG_END, TAG_TRANSLATION, TAG_SOURCE_TEXT, TAG_CONTEXT, TAG_COMMENT = 1, 3, 6, 7, 8


def collect_strings(package: Path = PACKAGE) -> list:
    """The literal strings passed to ``tr(...)`` in the package, in order of first use."""
    found = []
    for path in sorted(package.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            function = node.func
            name = function.id if isinstance(function, ast.Name) else getattr(function, "attr", None)
            if name != "tr":
                continue
            argument = node.args[0]
            if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                if argument.value not in found:
                    found.append(argument.value)
    return found


def read_ts(path: Path) -> dict:
    """``{source: (translation, finished)}`` of the context ``Attenix`` of a .ts file."""
    if not path.exists():
        return {}
    root = ElementTree.parse(path).getroot()
    messages = {}
    for context in root.iter("context"):
        if (context.findtext("name") or "") != CONTEXT:
            continue
        for message in context.iter("message"):
            source = message.findtext("source") or ""
            translation = message.find("translation")
            text = translation.text if translation is not None and translation.text else ""
            finished = translation is not None and translation.get("type") not in ("unfinished", "obsolete",
                                                                                     "vanished")
            messages[source] = (text, finished)
    return messages


def write_ts(path: Path, language: str, sources: list, existing: dict) -> None:
    root = ElementTree.Element("TS", {"version": "2.1", "language": language, "sourcelanguage": "en"})
    context = ElementTree.SubElement(root, "context")
    ElementTree.SubElement(context, "name").text = CONTEXT
    for source in sources:
        message = ElementTree.SubElement(context, "message")
        ElementTree.SubElement(message, "source").text = source
        text, finished = existing.get(source, ("", False))
        translation = ElementTree.SubElement(message, "translation")
        translation.text = text
        if not finished or not text:
            translation.set("type", "unfinished")
    ElementTree.indent(root)
    body = ElementTree.tostring(root, encoding="unicode")
    path.write_text('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n' + body + "\n", encoding="utf-8",
                    newline="\n")


def elf_hash(data: bytes) -> int:
    """Qt's elfHash of a message's source text and comment."""
    h = 0
    for byte in data:
        h = ((h << 4) + byte) & 0xFFFFFFFF
        g = h & 0xF0000000
        if g:
            h ^= g >> 24
        h &= ~g & 0xFFFFFFFF
    return h or 1


def _field(tag: int, data: bytes) -> bytes:
    return struct.pack(">BI", tag, len(data)) + data


def write_qm(path: Path, messages: dict, language: str) -> int:
    """Writes the finished translations as a .qm file that QTranslator reads; returns the number of messages."""
    entries = []
    for source, translation in messages.items():
        if not translation:
            continue
        entries.append((elf_hash(source.encode("utf-8")), source, translation))
    entries.sort(key=lambda e: (e[0], e[1]))
    blob = bytearray()
    hashes = bytearray()
    for hash_value, source, translation in entries:
        offset = len(blob)
        blob += _field(TAG_TRANSLATION, translation.encode("utf-16-be"))
        blob += _field(TAG_SOURCE_TEXT, source.encode("utf-8"))
        blob += _field(TAG_CONTEXT, CONTEXT.encode("utf-8"))
        blob += bytes([TAG_END])
        hashes += struct.pack(">II", hash_value, offset)
    language_data = language.encode("utf-8")
    out = bytearray(QM_MAGIC)
    out += struct.pack(">BI", TAG_LANGUAGE, len(language_data)) + language_data
    out += struct.pack(">BI", TAG_HASHES, len(hashes)) + hashes
    out += struct.pack(">BI", TAG_MESSAGES, len(blob)) + blob
    path.write_bytes(bytes(out))
    return len(entries)


def compile_all(target: Path = I18N) -> list:
    written = []
    for language in LANGUAGES:
        messages = {source: text for source, (text, finished) in read_ts(I18N / f"attenix_{language}.ts").items()
                    if finished and text}
        qm = target / f"attenix_{language}.qm"
        target.mkdir(parents=True, exist_ok=True)
        write_qm(qm, messages, language)
        written.append(qm)
    return written


def untranslated(language: str = "nl") -> list:
    messages = read_ts(I18N / f"attenix_{language}.ts")
    return [s for s in collect_strings() if not (s in messages and messages[s][1] and messages[s][0])]


def main(argv: list) -> int:
    command = argv[1] if len(argv) > 1 else "update"
    if command == "update":
        sources = collect_strings()
        for language in LANGUAGES:
            path = I18N / f"attenix_{language}.ts"
            write_ts(path, language, sources, read_ts(path))
            print(f"{path.relative_to(ROOT)}: {len(sources)} strings, {len(untranslated(language))} untranslated")
        return 0
    if command == "compile":
        for path in compile_all():
            print(path.relative_to(ROOT))
        return 0
    if command == "check":
        missing = untranslated()
        for source in missing:
            print(f"untranslated: {source}")
        return 1 if missing else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
