"""Architecture guardrails for the post-refactor package layout.

These tests describe import direction, not runtime behaviour: they fail fast
when a change re-couples the HTTP server into modules that must stay usable
without it (tools, tests, workers and scenario modules).
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"

# Lower layer -> upper layer. Each entry may import entries before it only.
RUNTIME_LAYERS = (
    "app.runtime.registry",
    "app.runtime.context",
    "app.runtime.confirm",
    "app.runtime.runner",
    "app.server",
)

# Leaf packages must remain importable without app.server / app.runtime.
LEAF_PACKAGES = ("devices", "cards", "domain", "infra", "scenarios")


def imported_modules(path: Path) -> set[str]:
    """Return absolute app.* modules imported anywhere in *path*."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "app" or alias.name.startswith("app."):
                    found.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "app" or node.module.startswith("app."):
                found.add(node.module)
    return found


class ArchitectureTest(unittest.TestCase):
    def test_leaf_packages_do_not_import_runtime_or_server(self):
        violations: list[str] = []
        for package in LEAF_PACKAGES:
            for path in sorted((APP / package).rglob("*.py")):
                for module in imported_modules(path):
                    is_server = module == "app.server" or module.startswith("app.server.")
                    is_runtime = module == "app.runtime" or module.startswith("app.runtime.")
                    if is_server or is_runtime:
                        violations.append(f"{path.relative_to(ROOT)} -> {module}")
        self.assertEqual(violations, [], "leaf packages must not import runtime/server")

    def test_runtime_layers_only_import_lower_layers(self):
        violations: list[str] = []
        for index, layer in enumerate(RUNTIME_LAYERS):
            path = ROOT / (layer.replace(".", "/") + ".py")
            for module in sorted(imported_modules(path)):
                for pos, target in enumerate(RUNTIME_LAYERS):
                    if module == target or module.startswith(target + "."):
                        if pos >= index:
                            violations.append(f"{path.name} ({layer}) -> {module}")
                        break
        self.assertEqual(violations, [], "runtime dependency direction must stay acyclic")

    def test_package_init_files_have_no_imports(self):
        violations: list[str] = []
        for path in sorted(APP.rglob("__init__.py")):
            if imported_modules(path):
                violations.append(str(path.relative_to(ROOT)))
        self.assertEqual(violations, [], "package __init__ files must stay import-free")


if __name__ == "__main__":
    unittest.main()
