"""PTM #1971, 2026-12-29. Synthetic tests for offline prioritization and no change to eligibility."""

from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import triage_registry_leads_1971 as triage  # noqa: E402

YEAST, PLANT = triage.selector.d.TAXA
A, B, C = ("UniProtKB:" + x for x in "ABC")
LIMITS = SimpleNamespace(closed=set(), paths=set(), avoid=set())


def ref(label="Ribosomal protein S1", taxon=YEAST):
    return dict(protein_label=label, taxon_id=taxon, reviewed=True, uniprot_release="2026_03")


def row(pid=A, acc="IPR000001", source="InterPro", folder="sequence/domain"):
    return dict(source=source, trait_id=source + ":" + acc, blob="foo",
                path=f"data/traits/{folder}/{source.lower()}/mock-{acc.lower()}.yaml",
                matches=[dict(protein_id=pid, number=1, profile=True, stored=True)])


def test_exclusions_and_same_example():
    refs = {A: ref(), B: ref(), C: ref()}
    prior = [dict(protein_id=B, trait_id="InterPro:IPR000002")]
    rows = [row(), row(A, "IPR000002"), row(B, "IPR000003"), row(C, "IPR000004")]
    rows[0]["matches"] *= 2
    limits = SimpleNamespace(closed=set(), paths=set(), avoid={C})
    assert list(triage.remaining(rows, refs, limits, prior)) == [(rows[0], {A: 1})]
    rows[0]["matches"] = [dict(rows[0]["matches"][0], profile=False),
                          dict(rows[0]["matches"][1], stored=False)]
    assert not list(triage.remaining(rows, refs, limits, prior))


@pytest.mark.parametrize("change", [dict(reviewed=False), dict(taxon_id="other"), dict(uniprot_release="2026_04")])
def test_frozen_registry(change):
    assert not list(triage.remaining([row()], {A: {**ref(), **change}}, LIMITS, []))


def test_closure_duplicate_and_bound():
    one = row()
    limits = SimpleNamespace(closed={one["trait_id"]}, avoid=set(), paths=set())
    assert not list(triage.remaining([one], {A: ref()}, limits, []))
    with pytest.raises(ValueError, match="duplicate"):
        list(triage.remaining([one, one], {A: ref()}, LIMITS, []))
    limits = SimpleNamespace(closed=set(), avoid=set(), paths={one["path"]})
    with pytest.raises(ValueError, match="qualified"):
        list(triage.remaining([one], {A: ref()}, limits, []))


def test_interpro_priority_is_required_and_scope_preserved():
    one = row()
    refs = {A: ref("Protein Z")}
    assert triage.selector.propose([one], refs, {A: (1, "x")}, LIMITS)[0] == []
    result = triage.evaluate(one, {A: 1}, refs)
    assert result["route"] == "vocabulary" and "options" not in result
    for out in [row(folder="sequence/conservation"), row(acc="IPR42"), row(acc="pf1", source="CDD")]:
        assert triage.evaluate(out, {A: 1}, {A: ref()}) == {"source": out["source"], "route": "category"}
    assert triage.evaluate(dict(one, path=one["path"].replace("mock", "putative")), {A: 1},
                           {A: ref()})["route"] == "path"


@pytest.mark.parametrize("word", ["fragment", "predicted", "putative", "uncharacterized"])
def test_restricted_or_uncertain_cannot_fall_back(word):
    result = triage.evaluate(row(), {A: 1}, {A: ref("Ribosomal protein S1 " + word)})
    assert result == {"source": "InterPro", "route": "label"}


def test_earlier_names_use_same_taxon_condition():
    assert triage.name_group(ref("Photosystem I", YEAST)) == "unmatched"
    assert triage.name_group(ref("Photosystem I", PLANT)) == "earlier"


def test_best_tier_does_not_borrow_support():
    refs = {A: ref(), B: ref("Protein Q", PLANT), C: ref("Photosystem I", PLANT)}
    result = triage.evaluate(row(), {B: 1, C: 2, A: 3}, refs)
    assert result["support"] == result["taxa"] == 1 and result["options"] == [(A, 3, YEAST)]
    assert result["name"] == "current"


def test_review_order_and_shared_proteins():
    refs = {A: ref(), B: ref(taxon=PLANT), C: ref("Protein Q")}
    rows = [
        triage.evaluate(row(A, "PF12345", "Pfam"), {A: 1, B: 2}, refs),
        triage.evaluate(row(A, "cd1", "CDD"), {A: 1}, refs),
        triage.evaluate(row(A, "cd2", "CDD"), {A: 1}, refs),
        triage.evaluate(row(B, "cd3", "CDD"), {B: 1}, refs),
        triage.evaluate(row(C), {C: 1}, refs),
    ]
    result = triage.summarize(rows)
    assert result == triage.summarize(rows[::-1])
    assert [r["trait_id"] for r in result["private_review_order"]] == [
        "CDD:cd3", "CDD:cd1", "CDD:cd2", "Pfam:PF12345"]
    assert result["summary"]["prioritized"] == dict(traits=4, multiple=1, both_taxa=1, pairs=5, proteins=2)
    assert result["vocabulary_order"] == [rows[-1]]
    assert sum(result["summary"]["totals"].values()) == 5


def test_wrong_pin_stops_before_selector_replay(monkeypatch, tmp_path):
    one = row(A, "cd99999999", "CDD")
    choice = tmp_path / "choice"
    choice.write_text(one["trait_id"] + "\n")
    monkeypatch.setattr(triage, "read_inputs", lambda lane: ([one], {A: ref()}, {}, LIMITS, []))
    monkeypatch.setattr(triage, "EXPECTED", {"CDD": 1})
    monkeypatch.setattr(triage.selector, "propose", lambda *a: pytest.fail("unexpected replay"))
    with pytest.raises(ValueError, match="control drift"):
        triage.audit(None, "full", "0" * 64, choice)
    choice.write_text("CDD:cd88888888")
    with pytest.raises(ValueError, match="outside"):
        triage.audit(None, "control", None, choice)


@pytest.mark.parametrize("text", ["", "CDD:cd", "CDD:cd1\nCDD:cd2", "InterPro:IPR000000"])
def test_private_control_requires_one_id(tmp_path, text):
    choice = tmp_path / "choice"
    choice.write_text(text)
    with pytest.raises(ValueError, match="private CDD"):
        triage.control_id(choice)


def test_reuse_tie_break_includes_other_sources():
    refs = {A: ref(), B: ref()}
    results = [triage.evaluate(row(A, "cd1", "CDD"), {A: 1}, refs),
               triage.evaluate(row(B, "cd2", "CDD"), {B: 1}, refs),
               triage.evaluate(row(A, "PF12345", "Pfam"), {A: 1}, refs)]
    assert triage.summarize(results)["private_review_order"][0]["trait_id"] == "CDD:cd2"
