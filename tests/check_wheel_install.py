"""Offline installation/structure gate for already-built pure-Python wheels.

Requires Python 3.12+ and its existing pip. Installs only supplied local wheels
into a fresh temporary target, no dependencies, no DAW/MIDI/network calls.
"""
from __future__ import annotations

import argparse
import base64
import csv
from email.parser import BytesParser
from hashlib import sha256
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "piapro_mcp"
ENTRY = "piapro-mcp"


def validate_wheel(path: Path, package: str, project: dict):
    def canonical(value):
        return re.sub(r"[-_.]+", "-", value).lower()

    with zipfile.ZipFile(path) as wheel:
        names = wheel.namelist()
        if len(names) != len(set(names)) or any(
            PurePosixPath(p).is_absolute() or ".." in PurePosixPath(p).parts or chr(92) in p for p in names
        ):
            raise ValueError("Unsafe or duplicate wheel member")
        if wheel.testzip() is not None:
            raise ValueError("Wheel CRC check failed")
        metadata = [p for p in names if p.endswith(".dist-info/METADATA")]
        if len(metadata) != 1:
            raise ValueError("Expected exactly one METADATA")
        info = metadata[0].rsplit("/", 1)[0]
        meta = BytesParser().parsebytes(wheel.read(metadata[0]))
        if canonical(meta["Name"]) != canonical(project["name"]) or meta["Version"] != project["version"]:
            raise ValueError("Wheel does not match the review package/version")
        if meta["Requires-Python"] != project["requires-python"]:
            raise ValueError("Wheel interpreter contract differs from pyproject")
        dependency_names = lambda values: {canonical(re.match(r"[A-Za-z0-9_.-]+", v).group()) for v in values}
        if dependency_names(meta.get_all("Requires-Dist", [])) != dependency_names(project["dependencies"]):
            raise ValueError("Wheel dependency metadata differs from pyproject")
        descriptor = BytesParser().parsebytes(wheel.read(info + "/WHEEL"))
        if descriptor["Root-Is-Purelib"] != "true" or "py3-none-any" not in descriptor.get_all("Tag", []):
            raise ValueError("Expected a pure-Python wheel")
        rows = list(csv.reader(io.StringIO(wheel.read(info + "/RECORD").decode())))
        if len(rows) != len(names) or set(names) != {x[0] for x in rows}:
            raise ValueError("Wheel RECORD coverage differs")
        for name_in_wheel, digest, size in rows:
            if name_in_wheel == info + "/RECORD":
                if digest or size:
                    raise ValueError("Unexpected RECORD self digest")
                continue
            data = wheel.read(name_in_wheel)
            expected = base64.urlsafe_b64encode(sha256(data).digest()).decode().rstrip("=")
            if digest != "sha256=" + expected or size != str(len(data)):
                raise ValueError("Wheel RECORD integrity mismatch")
        if package + "/server.py" not in names:
            raise ValueError("Missing declared MCP server module")
        return {"name": meta["Name"], "version": meta["Version"],
                "requires_python": meta["Requires-Python"], "files": len(rows),
                "sha256": sha256(path.read_bytes()).hexdigest()}


# Executed from a fresh target, not from a source checkout; explicit stubs
# replace absent external adapter dependencies only for pure-function smoke.
INSTALLED_SMOKE = r"""
from pathlib import Path
import hashlib, importlib.metadata as md, sys, types
root = Path(sys.argv[1])
sys.path.insert(0, str(root))
assert all(compile(p.read_bytes(), str(p), 'exec') is not None for p in root.rglob('*.py'))
for name in ('mcp','mcp.server','mcp.server.mcpserver','mcp.server.mcpserver.exceptions','mido'):
    sys.modules[name] = types.ModuleType(name)
sys.modules['mcp.server.mcpserver.exceptions'].ToolError = RuntimeError
from cubase_mcp import storage, windows as cubase_windows
import cubase_mcp
assert Path(cubase_mcp.__file__).resolve().is_relative_to(root)
assert storage.digest(b'synthetic package fixture') == hashlib.sha256(b'synthetic package fixture').hexdigest()
assert cubase_windows.is_cubase_executable('Cubase 16.exe')
assert not cubase_windows.is_cubase_executable('Unrelated.exe')
for p in ('assets/LocalStudio_CubasePiaproMCP.js','assets/windows_ocr.ps1'):
    assert (Path(cubase_mcp.__file__).parent/p).is_file()
from piapro_mcp import note_selection
import piapro_mcp
assert Path(piapro_mcp.__file__).resolve().is_relative_to(root)
# Opaque synthetic logical IDs only; no pitches, timing, score, media or music.
snapshot = {'notes': [{'id':'fixture-a','track_index':0,'part_index':0,'note_index':0}],
            'parts': [{'track_index':0,'part_index':0,'note_count':1}]}
assert note_selection.resolve(snapshot, {'note_ids':['fixture-a']}) == ['fixture-a']
assert (Path(piapro_mcp.__file__).parent/'assets/blank.vsqx').is_file()

distributions = {d.metadata['Name']:d for d in md.distributions(path=[root])}
entry = distributions['piapro-mcp'].entry_points
assert any(e.name == 'piapro-mcp' and e.value == 'piapro_mcp.server:main' and e.group == 'console_scripts' for e in entry)
print('INSTALLED_SOURCE_SMOKE_PASS; actual MCP server/DAW launch NOT RUN (no runtime deps)')
"""


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("wheel", type=Path)
    p.add_argument("--cubase-wheel", type=Path, required=True, help="paired local Cubase wheel")
    args = p.parse_args(argv)
    if sys.version_info < (3, 12):
        p.error("Use a supported Python 3.12+ interpreter")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    expected = validate_wheel(args.wheel.resolve(strict=True), PACKAGE, project)
    wheels = [args.wheel.resolve(strict=True)]
    bundled = tomllib.loads((ROOT / "cubase-mcp/pyproject.toml").read_text(encoding="utf-8"))["project"]
    cubase = validate_wheel(args.cubase_wheel.resolve(strict=True), "cubase_mcp", bundled)
    wheels.insert(0, args.cubase_wheel.resolve(strict=True))
    with tempfile.TemporaryDirectory(prefix="mcp-wheel-smoke-") as temp:
        target = Path(temp) / "target"
        subprocess.run([sys.executable, "-B", "-m", "pip", "--isolated",
                        "--disable-pip-version-check", "install", "--no-index",
                        "--no-deps", "--no-cache-dir", "--no-compile",
                        "--target", str(target), *map(str, wheels)], cwd=temp, check=True)
        subprocess.run([sys.executable, "-I", "-B", "-c", INSTALLED_SMOKE, str(target)],
                       cwd=temp, check=True)
    print(json.dumps({"wheel": expected, "runtime": "NOT_RUN", "install": "NO_DEPS_TEMP_TARGET"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
