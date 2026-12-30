"""PTM M5 after #1987, 2026-12-30. Synthetic wording, hold, readback and release tests.

Use focused pytest with Python -B. No archived records or network inputs.
"""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import m5_pfam_earlier_1987 as review  # noqa: E402


def option(pid, disposition="source_verified"):
    return dict(protein_id=pid, taxon_id="fake", disposition=disposition,
                reasons=[] if disposition == "source_verified" else ["missing_function_context"])


def group(rank, *options):
    return dict(rank=rank, record_path=f"example/family/fake/{rank}.yaml", options=list(options))


def test_held_and_ambiguous_carriers():
    rows = [group(1, option("x"), option("y", "held")), group(2, option("x")),
            group(3, option("y")), group(4, option("z")), group(5, option("z"))]
    counts = review.accounting(rows)
    assert counts["outcomes"] == {"ambiguous": 1, "held": 2, "review_only": 2}
    assert counts["source_options"] == {"held": 1, "source_verified": 5}
    assert counts["review_only_carriers"] == 1 and counts["fully_supported_traits"] == 4
    assert counts["options"] == 6 and counts["carriers"] == 3
    with pytest.raises(ValueError):
        review.accounting([group(1, option("p", "unknown"))])


@pytest.mark.parametrize("fault", ["none", "newer", "drop", "reorder", "change", "avoided", "snapshot"])
def test_historical(monkeypatch, fault):
    taxon = review.pilot.d.TAXA[0]
    refs = {f"UniProtKB:FAKE{n}": dict(reviewed=True, uniprot_release=review.q.RELEASE,
                                      taxon_id=taxon, label=n) for n in (1, 2)}
    monkeypatch.setattr(review.cdd.frozen, "name_group",
                        lambda ref: "current" if fault == "newer" and ref["label"] == 1 else "earlier")
    core = dict(source="Pfam", path="synthetic.yaml", trait_id="fake", blob="abc")
    options = [[p, n, taxon] for n, p in enumerate(refs, 1)]
    matches = [dict(protein_id=p, number=n, profile=True, stored=True) for p, n, _ in options]
    lead = dict(core, route="source_review", name="earlier", options=options, support=2, taxa=1)
    gap, limits = dict(core, matches=matches), SimpleNamespace(historical=set())
    if fault == "none":
        review.historical(lead, gap, refs, limits)
        return
    if fault == "drop":
        options.pop()
        lead["support"] = 1
    if fault == "reorder":
        options.reverse()
    if fault == "change":
        options[1][1] += 1
    if fault == "avoided":
        limits.historical.add(options[0][0])
    if fault == "snapshot":
        matches[1]["stored"] = False
    with pytest.raises(ValueError):
        review.historical(lead, gap, refs, limits)


def test_control_gate_and_balance(monkeypatch):
    rows = [group(1, option("a"), option("b")), group(2, option("c")), group(3, option("d"))]
    state = SimpleNamespace(plan=b"plan", groups=rows, first=rows[1])
    calls = []

    def visit(args, state, subset):
        calls.append([r["rank"] for r in subset])
        return subset

    monkeypatch.setattr(review.prior, "visit", visit)
    args = SimpleNamespace(stage="control", qa_sha256=None)
    one = review.execute(args, state)
    assert calls == [[2]] and json.loads(one)["pending"] == 2
    assert review.execute(args, state) == one
    args.stage = "full"
    with pytest.raises(ValueError):
        review.execute(args, state, one)
    args.qa_sha256 = "a" * 64
    full = review.execute(args, state, one)
    assert json.loads(full)["rows"] == rows
    assert calls == [[2], [2], [1, 3]]
    args.stage = "full-repeat"
    assert review.execute(args, state, one) == full
    assert calls[-1] == [1, 3]
    assert json.loads(review.verification(full))["verified_sha256"] == review.digest(full)
    with pytest.raises(ValueError, match="summary"):
        review.readback(args, state, full.replace(b'"writes": 0', b'"writes": 1'), one)


def test_pass_is_specific():
    plan, control = "a" * 64, "b" * 64
    note = f"PASS pfam {plan} {control}\n".encode()
    review.release(note, plan, control)
    for other in (b"", b"NOT " + note, note + b"HOLD\n", note * 2, note.replace(b"pfam", b"inventory"),
                  note.replace(plan.encode(), control.encode()), note.replace(control.encode(), plan.encode())):
        with pytest.raises(ValueError):
            review.release(other, plan, control)
