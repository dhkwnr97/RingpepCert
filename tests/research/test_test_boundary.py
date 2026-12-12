"""Tripwire for forbidden data sources on the development path."""

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.research
ROOT = Path(__file__).resolve().parents[2]


def test_no_mixed_tables_or_reproducibility_imports():
    for root in [ROOT / "src/ringpepcert/research", ROOT / "scripts/research"]:
        for source in root.rglob("*.py"):
            if source.name in {"test_lock.py", "p4_evaluate_test.py"}:
                continue
            code = source.read_text(encoding="utf-8")
            forbidden = [
                "g3_candidate_pairs",
                "g3_pair_shards/",
                "g2_recall",
                "g3_ceiling_comparisons",
                "g3_candidate_masks",
                "peptide_rmsd_results",
                "RMSD_results",
                'g3_pair_shards"',
            ]
            if source.name != "label_reproducibility.py":
                forbidden.append("g5_comparison_tables")
            assert not any(token in code for token in forbidden), source
            if source.name in {
                "label_reproducibility.py",
                "p3_modelfree.py",
                "p3_redo_dev.py",
                "p3_redo_references.py",
            }:
                continue
            for node in ast.walk(ast.parse(code)):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
                    assert not any("label_reproducibility" in name for name in names), source
