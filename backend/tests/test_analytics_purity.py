"""Purity checks for the analytics package.

The package must stay plain Python: no Django, no project apps, no models and
no database access.
"""

import ast
import unittest
from pathlib import Path

ANALYTICS_DIR = Path(__file__).resolve().parent.parent / "apps" / "analytics"
ALLOWED_IMPORTS = {
    "__future__",
    "collections",
    "dataclasses",
    "itertools",
    "math",
    "numpy",
    "pandas",
    "scipy",
}


class AnalyticsPurityTests(unittest.TestCase):
    def test_analytics_imports_only_math_libraries(self):
        module_files = sorted(ANALYTICS_DIR.glob("*.py"))
        self.assertGreaterEqual(len(module_files), 5)
        for path in module_files:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        # Relative import inside the analytics package.
                        continue
                    imports = [node.module or ""]
                else:
                    continue
                for name in imports:
                    root = name.split(".")[0]
                    self.assertIn(root, ALLOWED_IMPORTS, f"{path.name} imports {name}")

    def test_analytics_has_no_models_or_migrations(self):
        self.assertFalse((ANALYTICS_DIR / "models.py").exists())
        self.assertFalse((ANALYTICS_DIR / "migrations").exists())
