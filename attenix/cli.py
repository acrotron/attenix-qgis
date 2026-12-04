"""Locating the Attenix command-line tool and asking it what it can do.

The plugin never calculates: every calculation, check and contour runs in the ``attenix`` command-line tool, which
comes with Attenix Studio's setup. This module finds it (a path set in the plugin's settings, else ``attenix`` on
``PATH``, else the ``cli`` folder of Attenix Studio's installation, found through the registry) and asks it for its
version and for the options this plugin needs. It uses the standard library only, so the tests run it without QGIS.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

DOWNLOAD_URL = "https://attenix.eu/download.html"

# Attenix Studio's Inno Setup AppId (attenix-studio installer/attenix-studio.iss); Inno Setup names the uninstall key
# after it with the suffix "_is1".
STUDIO_APP_ID = "{7C4E5A2B-9D1F-4E8A-B3C6-2D5E8F1A4B7C}"
STUDIO_DISPLAY_NAME = "Attenix Studio"
_UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"

# Windows process creation flags.
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000


@dataclass(frozen=True)
class Cli:
    """A located command-line tool: its path, where it was found, and the command that starts it."""

    path: str
    source: str  # "settings", "path" or "studio"
    command: tuple = field(default=())

    def args(self, *arguments: str) -> list:
        """The full command line for ``attenix <arguments>``."""
        return [*self.command, *arguments]


@dataclass(frozen=True)
class Capabilities:
    """What the located tool supports of the formats this plugin reads (design, "Formats the plugin reads")."""

    progress_jsonl: bool = False
    check_study_json: bool = False
    licence: bool = False
    cancel_file: bool = False

    @property
    def complete(self) -> bool:
        return self.progress_jsonl and self.check_study_json


def python_executable() -> Optional[str]:
    """A Python interpreter that runs a script outside QGIS's own process.

    Inside QGIS on Windows ``sys.executable`` is QGIS itself, so the interpreter is looked for next to the standard
    library as well.
    """
    candidates = []
    exe = sys.executable or ""
    if os.path.basename(exe).lower().startswith("python"):
        candidates.append(exe)
    for prefix in (sys.exec_prefix, sys.base_exec_prefix):
        if os.name == "nt":
            candidates.append(os.path.join(prefix, "python.exe"))
            candidates.append(os.path.join(prefix, "python3.exe"))
        else:
            candidates.append(os.path.join(prefix, "bin", "python3"))
    for name in ("python3", "python"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def command_for(path: str) -> tuple:
    """The command that runs the tool at ``path``; a ``.py`` file (a stand-in for tests) runs with Python."""
    if path.lower().endswith(".py"):
        python = python_executable() or "python"
        return (python, path)
    return (path,)


def make_cli(path: str, source: str) -> Cli:
    return Cli(path=os.path.abspath(path), source=source, command=command_for(os.path.abspath(path)))


def studio_install_locations() -> list:
    """The install folders of Attenix Studio from the registry (current user first, then the machine)."""
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:  # pragma: no cover - Windows always has it
        return []

    found = []
    hives = [(winreg.HKEY_CURRENT_USER, 0), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
             (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY)]

    def read_location(key) -> Optional[str]:
        try:
            value, _ = winreg.QueryValueEx(key, "InstallLocation")
            return str(value) if value else None
        except OSError:
            return None

    for hive, view in hives:
        try:
            root = winreg.OpenKey(hive, _UNINSTALL, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with root:
            # The setup's own key first, then any entry named Attenix Studio (another AppId, an older setup).
            try:
                with winreg.OpenKey(root, STUDIO_APP_ID + "_is1") as key:
                    location = read_location(key)
                    if location:
                        found.append(location)
            except OSError:
                pass
            index = 0
            while True:
                try:
                    name = winreg.EnumKey(root, index)
                except OSError:
                    break
                index += 1
                try:
                    with winreg.OpenKey(root, name) as key:
                        try:
                            display, _ = winreg.QueryValueEx(key, "DisplayName")
                        except OSError:
                            continue
                        if str(display).strip().lower() == STUDIO_DISPLAY_NAME.lower():
                            location = read_location(key)
                            if location:
                                found.append(location)
                except OSError:
                    continue
    unique = []
    for location in found:
        if location not in unique:
            unique.append(location)
    return unique


def _executable_name() -> str:
    return "attenix.exe" if os.name == "nt" else "attenix"


def find_cli(override: Optional[str] = None,
             which: Callable[[str], Optional[str]] = shutil.which,
             studio_locations: Callable[[], Iterable[str]] = studio_install_locations) -> Optional[Cli]:
    """Finds the command-line tool: the settings' path, else ``attenix`` on PATH, else Attenix Studio's ``cli`` folder."""
    if override:
        override = os.path.expandvars(os.path.expanduser(override.strip().strip('"')))
        if os.path.isdir(override):
            candidate = os.path.join(override, _executable_name())
            if os.path.isfile(candidate):
                return make_cli(candidate, "settings")
        elif os.path.isfile(override):
            return make_cli(override, "settings")
    on_path = which("attenix")
    if on_path and os.path.isfile(on_path):
        return make_cli(on_path, "path")
    for location in studio_locations():
        for candidate in (os.path.join(location, "cli", _executable_name()), os.path.join(location, _executable_name())):
            if os.path.isfile(candidate):
                return make_cli(candidate, "studio")
    return None


def run_quick(cli: Cli, *arguments: str, timeout: float = 30.0):
    """Runs a short command of the tool and returns (exit code, standard output, standard error)."""
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    try:
        completed = subprocess.run(cli.args(*arguments), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, timeout=timeout, **kwargs)
    except (OSError, subprocess.SubprocessError) as error:
        return None, "", str(error)
    return (completed.returncode, completed.stdout.decode("utf-8", "replace"),
            completed.stderr.decode("utf-8", "replace"))


def version(cli: Cli) -> Optional[str]:
    """The tool's version (``attenix --version``), or None when it does not answer."""
    code, out, _ = run_quick(cli, "--version")
    if code != 0:
        return None
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    return lines[0] if lines else None


_capabilities_cache: dict = {}


def _stamp(path: str):
    try:
        stat = os.stat(path)
        return (path, stat.st_mtime_ns, stat.st_size)
    except OSError:
        return (path, None, None)


def capabilities(cli: Cli) -> Capabilities:
    """Asks the tool (its help texts) which of the plugin's formats it supports; remembered per file."""
    key = _stamp(cli.path)
    cached = _capabilities_cache.get(key)
    if cached is not None:
        return cached
    code, out, err = run_quick(cli, "calculate", "--help")
    progress = code == 0 and "--progress-format" in out
    cancel_file = code == 0 and "--cancel-file" in out
    code, out, err = run_quick(cli, "check-study", "--help")
    check = code == 0 and "--format" in out
    code, out, err = run_quick(cli, "licence", "show", "--help")
    licence = code == 0 and "--format" in out
    result = Capabilities(progress_jsonl=progress, check_study_json=check, licence=licence, cancel_file=cancel_file)
    _capabilities_cache[key] = result
    return result


def licence_summary(cli: Optional[Cli], caps: Optional[Capabilities] = None) -> Optional[str]:
    """The licence the tool reports (``attenix licence show --format json``), or None until it reports one.

    The format of that command is not settled yet (a later engine version); a ``summary`` or ``name`` field is shown when there
    is one.
    """
    if cli is None:
        return None
    caps = caps or capabilities(cli)
    if not caps.licence:
        return None
    code, out, _ = run_quick(cli, "licence", "show", "--format", "json")
    if code != 0:
        return None
    try:
        data = json.loads(out)
    except ValueError:
        return None
    if isinstance(data, dict):
        for name in ("summary", "name", "kind", "licence", "license"):
            value = data.get(name)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None
