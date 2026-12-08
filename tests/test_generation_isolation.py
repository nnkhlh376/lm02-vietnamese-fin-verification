"""Gold-isolation boundary for src/generation/ (PROJECT_CONTEXT section 4, anti-leak invariant).

Static checks, so they hold for every module added to the package later:
1. same token scan as the CI step "Verifier/generator không đọc gold";
2. no import of evaluation code or of the gold generator;
3. no reference to gold/label storage paths.
Runtime anti-leak tests on the real input builder belong to issue #14.
"""

import ast
import re
from pathlib import Path

import pytest

GEN_DIR = Path(__file__).resolve().parents[1] / "src" / "generation"
MODULES = sorted(GEN_DIR.rglob("*.py"))

CI_GOLD_PATTERN = re.compile(r"qa_gold|gold_verdict|gold_answer|error_types")
EXTRA_GOLD_PATTERN = re.compile(r"gold_formula|gold_evidence|labels\.jsonl|u_stress|data/gold|data/labels")
FORBIDDEN_IMPORT_PREFIXES = ("src.eval", "src.evaluation", "src.data.generate_gold_qa")


def test_generation_package_exists():
    assert {p.name for p in MODULES} >= {"__init__.py", "model_client.py", "mock_client.py"}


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


def test_ci_pattern_matches_what_ci_greps():
    """Guard against the local scan drifting from .github/workflows/ci.yml."""
    ci = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
    assert CI_GOLD_PATTERN.pattern in ci
    assert "src/generation" in ci
