"""Evaluator: auto-label, audit sample and metrics (issue #12, GOLD_POLICY v0.5).

Only evaluation code reads gold and labels. This package must not import
src.verifiers or src.generation: gold-side computation stays independent of the
verifiers it scores (GOLD_POLICY section 3).
"""

__version__ = "0.1"
