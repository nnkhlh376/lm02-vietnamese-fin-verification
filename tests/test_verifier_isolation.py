"""Gold-isolation boundary for src/verifiers/ (PROJECT_CONTEXT section 4, anti-leak invariant).

Static checks that hold for every verifier module added later: the CI token scan, no
import of evaluation code or of the gold generator, no gold/label storage paths.
Runtime anti-leak tests for B2 are in tests/test_calculation.py.
"""

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VER_DIR = ROOT / "src" / "verifiers"
MODULES = sorted(VER_DIR.rglob("*.py"))

CI_GOLD_PATTERN = re.compile(r"qa_gold|gold_verdict|gold_answer|error_types")
EXTRA_GOLD_PATTERN = re.compile(r"gold_formula|gold_evidence|labels\.jsonl|u_stress|data/gold|data/labels")
FORBIDDEN_IMPORT_PREFIXES = ("src.eval", "src.evaluation", "src.data.generate_gold_qa")


def test_verifier_package_exists():
    assert {p.name for p in MODULES} >= {"__init__.py", "calculation.py"}


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_gold_tokens(path):
    text = path.read_text(encoding="utf-8")
    assert not CI_GOLD_PATTERN.search(text), "token matched by the CI gold check"
    assert not EXTRA_GOLD_PATTERN.search(text)


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_evaluation_imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    bad = [m for m in imported if m.startswith(FORBIDDEN_IMPORT_PREFIXES)]
    assert not bad, bad


def test_no_eval_or_exec_in_verifiers():
    for path in MODULES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        assert not calls & {"eval", "exec", "compile", "__import__"}, path.name


def test_ci_scans_verifiers():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert CI_GOLD_PATTERN.pattern in ci
    assert "src/verifiers" in ci
