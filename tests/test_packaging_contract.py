"""Static dependency contract for the source-backed distributable, no package imports."""
import ast
from pathlib import Path
import re
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "piapro_mcp"
OWNED = ["piapro_mcp"]
MODULE_TO_DIST = {"cubase_mcp":"cubase-mcp","construct_typed":"construct-typing"}
DYNAMIC = []


def undeclared(root, package, owned, mapping, dynamic):
    imports = set()
    for source in (root / "src" / package).rglob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                imports.add(node.module.split(".")[0])
    external = imports - sys.stdlib_module_names - set(owned)
    target = {mapping.get(name, name) for name in external} | set(dynamic)
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    deps = data["project"]["dependencies"]

    def canonical(name):
        return re.sub(r"[-_.]+", "-", name).lower()

    declared = {canonical(re.match(r"[A-Za-z0-9_.-]+", dep).group()) for dep in deps}
    return {canonical(name) for name in target} - declared


class PackagingContract(unittest.TestCase):
    def test_every_direct_runtime_import_has_declared_distribution(self):
        self.assertFalse(undeclared(ROOT, PACKAGE, OWNED, MODULE_TO_DIST, DYNAMIC),
                         "Direct runtime imports must be declared even if development lock files include them.")

    def test_bundled_cubase_install_has_its_own_runtime_dependencies(self):
        # README explicitly supports installing the bundled Cubase package alone.
        windows = {name: "pywin32" for name in ("win32api","win32gui","win32process","win32ui")}
        self.assertFalse(undeclared(ROOT / "cubase-mcp", "cubase_mcp",
                                   {"cubase_mcp", "cubasetools"}, windows,
                                   {"python-rtmidi", "tzdata"}))
