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
    """Return app.* modules imported anywhere in *path* (relative imports resolved)."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    package_parts = list(path.relative_to(ROOT).with_suffix("").parts[:-1])
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "app" or alias.name.startswith("app."):
                    found.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                keep = len(package_parts) - (node.level - 1)
                base = ".".join(package_parts[:keep] + ([p for p in module.split(".") if p] if module else []))
                module = base
                if not node.module:
                    # `from . import sibling` imports sibling submodules.
                    for alias in node.names:
                        if alias.name != "*":
                            found.add(f"{base}.{alias.name}" if base else alias.name)
            if module == "app" or module.startswith("app."):
                found.add(module)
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

    def test_catalog_only_depends_on_factories_and_leaf_packages(self):
        """Scenario data modules must stay independent of the runtime facade.

        Keep app.runtime.catalog a one-way source of declarative data:
        only factories.py is shared between catalog modules, and no catalog
        module may reach back into registry/context/server. This prevents a
        circular import and keeps snapshot tests runnable without a server.
        """
        violations: list[str] = []
        catalog = APP / "runtime" / "catalog"
        for path in sorted(catalog.glob("*.py")):
            for module in sorted(imported_modules(path)):
                is_internal = module.startswith("app.runtime.catalog.")
                if is_internal:
                    if module != "app.runtime.catalog.factories":
                        violations.append(f"{path.name} -> {module} (only factories is shared)")
                elif module == "app.runtime" or module.startswith("app.runtime.") or module == "app.server" or module.startswith("app.server."):
                    violations.append(f"{path.name} -> {module} (runtime/server facade is forbidden)")
        self.assertEqual(violations, [])

    def test_p0_pure_modules_have_no_app_imports(self):
        """Capability catalog and ledger must stay pure stdlib policy modules."""
        violations: list[str] = []
        for name in ("state_ledger.py", "capabilities.py"):
            path = APP / "devices" / name
            for module in sorted(imported_modules(path)):
                violations.append(f"{path.relative_to(ROOT)} -> {module}")
        self.assertEqual(violations, [], "pure policy modules must not import app.*")

    def test_device_trace_only_uses_phone_ctl_leaf(self):
        """The trace proxy may reuse phone_ctl value types, but no higher layer."""
        path = APP / "devices" / "device_trace.py"
        allowed = {"app.devices.phone_ctl"}
        violations = sorted(m for m in imported_modules(path) if m not in allowed)
        self.assertEqual(violations, [], "device_trace may only import app.devices.phone_ctl")

    def test_webapi_mixins_only_depend_downwards(self):
        """HTTP route mixins must not re-couple to the server facade or each other.

        Reads only need context; writes additionally drive runs and look up the
        registry. Shared HTTP helpers stay in the thin, app_log-only ResponseMixin.
        """
        violations: list[str] = []
        runtime_allowed = {
            "http_io.py": set(),
            "reads.py": {"app.runtime.context"},
            "writes.py": {"app.runtime.context", "app.runtime.runner", "app.runtime.registry"},
        }
        for name, allowed_runtime in runtime_allowed.items():
            path = APP / "webapi" / name
            for module in sorted(imported_modules(path)):
                if module == "app.server" or module.startswith("app.server."):
                    violations.append(f"{name} -> {module} (cannot import server facade)")
                elif module == "app.webapi" or module.startswith("app.webapi."):
                    violations.append(f"{name} -> {module} (mixins must stay independent)")
                elif module == "app.runtime" or module.startswith("app.runtime."):
                    if module not in allowed_runtime:
                        violations.append(f"{name} -> {module} (unexpected runtime dependency)")
                elif name == "http_io.py" and module != "app.infra.app_log":
                    violations.append(f"{name} -> {module} (ResponseMixin may only log via app_log)")
        self.assertEqual(violations, [], "webapi dependency direction must stay acyclic")


if __name__ == "__main__":
    unittest.main()
