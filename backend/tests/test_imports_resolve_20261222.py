"""Every `from edusync… import name` resolves, including the ones written inside a function (22/12/2026: the platform
dashboard imported a helper from its old place inside the route, so the staging screen answered 500 while every test
passed). A moved name must be imported from its new home everywhere."""
import ast
import importlib
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src/edusync"


def test_every_edusync_import_resolves():
    broken = []
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("edusync")):
                continue
            module = importlib.import_module(node.module)
            for alias in node.names:
                if alias.name == "*" or hasattr(module, alias.name):
                    continue
                try:
                    importlib.import_module(f"{node.module}.{alias.name}")
                except ImportError:
                    broken.append(f"{path.relative_to(SRC)}:{node.lineno} {node.module}.{alias.name}")
    assert not broken, broken
