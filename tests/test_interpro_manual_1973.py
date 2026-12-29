"""PTM #1973, 2026-12-29. Synthetic aggregation, shared names and seal failures."""

from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import interpro_manual_1973 as manual  # noqa: E402


@pytest.fixture
def example():
    a = dict(protein_id="mock-a", label="Mock", taxon="X")
    b = dict(protein_id="mock-b", label="Mock", taxon="Y")
    c = dict(protein_id="mock-c", label="Widget", taxon="Y")
    rows = [dict(rank=i, slot=dict(trait_id=f"slot{i}"), category=k, choices=choices)
            for i, (k, choices) in enumerate([("A", [a, b]), ("B", [a, c]), ("B", [a, b])], 1)]
    checks = list("abcdefg")
    first = dict(rank=1, trait_id="slot1", category="A", rationale="mock", recommendation="mock",
                 judgments=[dict(s, reason="ambiguous_defer", family=None,
                                 basis="mock", comparisons=checks) for s in (a, b)])
    names = (b"1,2|Mock|ambiguous_defer|-|mock|a|b|c|d|e|f|g\n"
             b"3|Widget|different_category|-|mock|a|b|c|d|e|f|g\n")
    sets = b"2|1,3|mock pair|mock advice\n3|1,2|mock set|mock advice\n"
    return rows, first, names, sets


def test_mixed_and_reuse_across_categories(example):
    rows, first, *_ = example
    saved = deepcopy(first)
    notes = manual.decisions(*example)
    assert notes[0] == saved == first
    counts = manual.summarize(rows, notes)
    assert counts["mixed_ranks"] == [2]
    assert counts["repeated"] == {"mock-a": 3, "mock-b": 2}
    assert counts["choices"] == 6 and counts["distinct_proteins"] == 3
    assert sum(r["count"] for r in counts["unique_within_category"]) == 5
    assert sum(r["count"] for r in counts["unique_by_taxon_reason"]) == 3
    assert sum(r["count"] for r in counts["sets"]) == 3


@pytest.mark.parametrize("drift", ["extra", "duplicate", "omit", "order", "set", "label", "checks", "prior"])
def test_drift(example, drift):
    rows, first, names, sets = example
    if drift == "extra":
        names += b"4|Mock|ambiguous_defer|-|mock|a|b|c|d|e|f|g\n"
    elif drift == "duplicate":
        names *= 2
    elif drift == "omit":
        names = names.splitlines()[0]
    elif drift == "order":
        sets = sets.replace(b"1,3", b"3,1")
    elif drift == "set":
        sets = sets.splitlines()[0]
    elif drift == "label":
        names = names.replace(b"Widget", b"Changed")
    elif drift == "checks":
        names = names.replace(b"|g", b"")
    else:
        first["judgments"][0]["reason"] = "different_category"
    with pytest.raises(ValueError):
        manual.summarize(rows, manual.decisions(rows, first, names, sets))


def test_gate_before_full(tmp_path):
    args = SimpleNamespace(out=tmp_path, gate_pin=manual.digest(b"gate"))
    (tmp_path / "gate.json").write_bytes(b"gate")
    with pytest.raises(ValueError, match="singleton gate"):
        manual.assemble(args, b"other", None, None, None)
