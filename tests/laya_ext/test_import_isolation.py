"""Import isolation and resource-safety tests for the standalone Laya package."""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys

from .support import REPO_ROOT

SRC_DIR = REPO_ROOT / "src" / "laya_ext"
HEAVY = {"laya", "torch", "transformers"}
NBF = {"guardbound"}


def _imported_roots(node: ast.AST) -> set[str]:
    roots: set[str] = set()
    if isinstance(node, ast.Import):
        for alias in node.names:
            roots.add(alias.name.split(".")[0])
    elif isinstance(node, ast.ImportFrom):
        if node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def _module_scope_imports(tree: ast.Module) -> list[tuple[int, set[str]]]:
    """Imports executed at import time (including class bodies, excluding functions)."""
    found: list[tuple[int, set[str]]] = []

    def visit_body(body):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if isinstance(node, ast.ClassDef):
                visit_body(node.body)
                continue
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                found.append((node.lineno, _imported_roots(node)))
            for child_body in ("body", "orelse", "finalbody"):
                child = getattr(node, child_body, None)
                if isinstance(child, list):
                    visit_body(child)
            handlers = getattr(node, "handlers", None)
            if isinstance(handlers, list):
                for handler in handlers:
                    visit_body(handler.body)

    visit_body(tree.body)
    return found


class TestImportIsolation:
    def test_no_guardbound_import_anywhere_and_no_heavy_module_level_imports(self):
        python_files = sorted(SRC_DIR.glob("*.py"))
        assert python_files
        for path in python_files:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    roots = _imported_roots(node)
                    assert not (roots & NBF), f"{path}: NBF import {roots & NBF} at line {node.lineno}"
            for lineno, roots in _module_scope_imports(tree):
                assert not (roots & HEAVY), f"{path}:{lineno}: module-level heavy import {roots & HEAVY}"

    def test_package_import_has_no_heavy_side_effects(self):
        script = """
import json, sys
before = set(sys.modules)
import laya_ext
new = set(sys.modules) - before
heavy = {name: name in sys.modules for name in ("laya", "torch", "transformers", "guardbound")}
print(json.dumps({
    "version": laya_ext.__version__,
    "heavy": heavy,
    "new_heavy": sorted(new & {"laya", "torch", "transformers", "guardbound"}),
}))
"""
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT / "src")
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        data = json.loads(proc.stdout)
        assert data["version"]
        assert data["heavy"] == {"laya": False, "torch": False, "transformers": False, "guardbound": False}
        assert data["new_heavy"] == []

    def test_mock_decision_pipeline_imports_no_heavy_or_nbf_modules(self):
        script = """
import json, sys
from laya_ext import (
    ConversationContext,
    MockLayaBackend,
    StandaloneLayaController,
    load_config,
)
cfg = load_config("configs/ext/laya_standalone_mock.yaml")
ctx = ConversationContext("conv-iso")
ctx.add_exchange("hello", "world")
controller = StandaloneLayaController(cfg, MockLayaBackend(cfg))
decision = controller.decide(
    ctx,
    "candidate",
    trajectory_id="traj-iso",
    candidate_id="cand-iso",
    attempt_index=1,
)
print(json.dumps({
    "status": decision.status,
    "action": decision.action,
    "is_mock": decision.is_mock,
    "research_usable": decision.research_usable,
    "heavy": {name: name in sys.modules for name in ("laya", "torch", "transformers", "guardbound")},
}))
"""
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT / "src")
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        data = json.loads(proc.stdout)
        assert data["status"] == "OK"
        assert data["is_mock"] is True
        assert data["research_usable"] is False
        assert data["heavy"] == {"laya": False, "torch": False, "transformers": False, "guardbound": False}
