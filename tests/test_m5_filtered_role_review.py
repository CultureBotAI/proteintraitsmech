"""PTM #1902, 2026-12-26. Offline review and replay using only invented fixtures."""

from copy import deepcopy
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import m5_filtered_role_review as audit  # noqa: E402

TRAIT = "CDD:cd99000001"
PID = "UniProtKB:MOCK1"
PAIR = TRAIT, PID
NAME = "Synthetic module amber"
TAXON = audit.historical.TAXA[0]
PATH = "data/traits/sequence/domain/cdd/synthetic-cd99000001.yaml"
MISSED = "Mediates vesicular exchange at the synthetic amber compartment."
MATCH = "Mediates vesicle exchange at the synthetic amber compartment."
KEYS = ("dat", "profiles", "registry", "fasta")


def make_case(*functions, skip=None, dr=None, preceding=0, flags="", trait=TRAIT, pid=PID):
    """Construct source indexes in memory. All residues are placeholder symbols."""
    accession = pid.split(":")[1]
    description = [f"DE   RecName: Full={NAME};", "DE   AltName: Full=Amber test unit;"]
    if flags:
        description.append(f"DE   Flags: {flags};")
    comments = []
    for n, block in enumerate(functions):
        if n:
            comments.append("CC   -!- SUBUNIT: Dummy context between blocks.")
        first, *rest = block.splitlines()
        comments.append("CC   -!- FUNCTION: " + first)
        comments.extend("CC       " + line for line in rest)
    namespace, local = trait.split(":")
    residues = "X" * 6
    lines = ["ID   MOCK_YEAST Reviewed; 6 AA.", f"AC   {accession};", "DT   04-JAN-2001, sequence version 1.",
             *description, f"OX   NCBI_TaxID={TAXON.split(':')[1]};", *comments,
             *(dr if dr is not None else [f"DR   {namespace}; {local}; Amber."]),
             "SQ   SEQUENCE   6 AA; fake;", "     " + residues, "//"]
    raw = ("\n".join(lines) + "\n").encode()
    labels = {"sequence_length": 6, "reviewed": True, "taxon_id": TAXON,
              "taxon_label": "Synthetic yeast", "protein_label": NAME}
    classes = [f"CDD:cd{i:08d}" for i in range(preceding)] + [trait]
    profile = {"traits": classes, "axes": {trait: "SEQUENCE"}, "taxon": TAXON,
               "accession": pid, "length": 6, "name": NAME, "taxon_label": labels["taxon_label"],
               "reviewed": True}
    ref = {**labels, "protein_id": pid, "sequence": residues, "sequence_version": 1,
           "sequence_sha256": audit.digest(residues.encode()), "uniprot_release": audit.q.RELEASE}
    fasta = [f">sp|{accession}|MOCK_YEAST Amber OX={TAXON.split(':')[1]} SV=1\n".encode(),
             (residues + "\n").encode()]
    sources = ({pid: ref}, {pid: (2, audit.digest(audit.q.serialized(ref)))},
               {pid: (profile, 3, audit.digest(audit.q.serialized(profile)))}, {pid: raw}, {pid: fasta})
    example = {**labels, "source": "SWISSPROT_PROFILE", "protein_id": pid, "fetched_at": "2009-02-03",
               "family_classifications": classes[:audit.q._MAX_CLASSIFICATIONS]}
    doc = {"identifier": trait, "label": "Amber unit", "trait_axis": "SEQUENCE",
           "canonical_examples": [example]}
    record = audit.q.serialized(doc)
    oid = hashlib.sha1(b"blob %d\0" % len(record) + record, usedforsecurity=False).hexdigest()
    path = f"data/traits/sequence/domain/{namespace.lower()}/synthetic-{local.lower()}.yaml"
    visit = audit.Visit(trait, pid, 2, path, oid, "a" * 40)
    pair = trait, pid
    history = audit.History({pair: 2}, frozenset({pair}), frozenset(), frozenset(),
                            {} if skip is None else {pair: skip}, frozenset(), frozenset(), "e" * 64)
    return dict(visit=visit, history=history, record_bytes=record, sources=sources,
                source_sha256={key: audit.digest(key.encode()) for key in KEYS})


def packet(*args, **kwargs):
    return audit.build_packet(**make_case(*args, **kwargs))


def decision(item, *assessments, verdict="hold"):
    responses = iter(["other Invented name gives no role",
                      *(a + " Review of this entire block" for a in assessments),
                      verdict + " Reviewed the complete functional context"])
    display = io.StringIO()
    result = audit.review(item, lambda: next(responses), display)
    return result, display.getvalue()


@pytest.mark.parametrize("description,action,traffic", [
    (MISSED, True, False),
    ("SNARE required to join two vesicle membranes in a model apparatus.", False, True),
    ("A labelled cylinder captures blue parcels. It packs them into outgoing carriers.", False, False),
])
def test_filtered_descriptions_always_reach_a_reviewer(description, action, traffic):
    item = packet(description)
    old = item["context"]["historical"]
    assert old["proof"] is None and old["reason"] == "no_affirmative_housekeeping_role"
    assert old["predicates"][0]["action"] is action
    assert old["predicates"][0]["traffic"] is traffic
    assert "role_assessment" not in item
    result, display = decision(item, "direct", verdict="direct")
    assert NAME in display and "Amber test unit" in display and description in display
    assert result["role_assessment"] == "direct" and result["cohort_action"] == "none"
    assert result["historical"] == old
    assert decision(item, "unclear")[0]["role_assessment"] == "hold"


def test_all_blocks_are_visible_before_the_first_answer():
    item = packet("Directs traffic in a model.\nThe later assay contradicts this.", "Effect is indirect.")
    output = io.StringIO()
    replies = iter(["other Only a name appears here", "unclear Conflicting data in one assay",
                    "indirect The phenotype is a consequence", "hold No established direct role here"])

    def answer():
        assert "later assay" in output.getvalue() and "Effect is indirect" in output.getvalue()
        return next(replies)

    result = audit.review(item, answer, output)
    assert len(result["review"]["blocks"]) == 3
    assert result["role_assessment"] == "hold"
    assert "SUBUNIT" not in output.getvalue()
    assert "XXXXXX" not in output.getvalue() and "XXXXXX" not in json.dumps(item)
    block, second = item["context"]["functions"]
    assert (block["start"], block["end"], second["start"], second["end"]) == (7, 8, 10, 10)
    assert block["lines_sha256"] == audit.digest(block["text"].encode())
    with pytest.raises(ValueError, match="review all"):
        audit.adjudicate(item, {**result["review"], "blocks": result["review"]["blocks"][:2]})


@pytest.mark.parametrize("stance,caveat", [
    ("negative", "This unit does not sort the labelled parcels."),
    ("indirect", "The change is indirect and follows altered acidity."),
    ("tentative", "Participation in the model remains hypothetical."),
    ("cargo", "The blue object is a passenger in the carrier."),
    ("joint_requirement", "Both modules are necessary but their individual steps are unresolved."),
    ("unclear", "The observed distribution alone does not identify a step."),
])
def test_later_qualifiers_and_negative_controls_stay_held(stance, caveat):
    item = packet(MISSED, caveat)
    response, _ = decision(item, "direct", stance)
    assert response["role_assessment"] == "hold"
    assert response["review"]["blocks"][-1]["assessment"] == stance
    with pytest.raises(ValueError, match="conflicting"):
        audit.adjudicate(item, {**response["review"], "judgment": "direct"})


def test_name_or_empty_rationale_cannot_establish_direct_role():
    item = packet("The synthetic object is green.")
    response = decision(item, "other")[0]["review"]
    response["blocks"][0]["assessment"] = "direct"
    with pytest.raises(ValueError, match="direct FUNCTION"):
        audit.adjudicate(item, {**response, "judgment": "direct"})
    with pytest.raises(ValueError, match="rationale"):
        audit.adjudicate(item, {**response, "rationale": ""})
    with pytest.raises(ValueError, match="explicit"):
        audit.adjudicate(item, {**response, "judgment": "promote"})


def test_positive_historical_match_with_skip_does_not_bypass_review():
    why = "ambiguous_or_indirect_role"
    case = make_case(MATCH, skip=why)
    other = (TRAIT, "UniProtKB:MOCK2")
    case["history"] = replace(case["history"], visits={PAIR: 2, other: 3}, selected=frozenset({other}))
    item = audit.build_packet(**case)
    assert item["context"]["historical"]["proof"]
    held, _ = decision(item, "indirect")
    assert held["exclusions"]["old_skip_reason"] == why
    assert held["exclusions"]["same_trait_selected_elsewhere"]
    assert held["cohort_action"] == "none"
    case["history"] = replace(case["history"], visits={PAIR: 2, other: 1})
    with pytest.raises(ValueError, match="same-trait early stop"):
        audit.build_packet(**case)


@pytest.mark.parametrize("changes, message", [
    ({"visits": {PAIR: 3}}, "frozen visit order"),
    ({"authorized_pairs": frozenset()}, "not authorized"),
    ({"selected": frozenset({PAIR})}, "outside review"),
    ({"reservations": frozenset({(TRAIT, "UniProtKB:MOCK2")})}, "reserved trait"),
    ({"skips": {PAIR: "ambiguous_or_indirect_role"}}, "skip inconsistent"),
])
def test_no_new_selection_or_invented_skip(changes, message):
    case = make_case(MISSED)
    case["history"] = replace(case["history"], **changes)
    with pytest.raises(ValueError, match=message):
        audit.build_packet(**case)


def test_historical_wording_match_does_not_authorize_an_invented_skip():
    with pytest.raises(ValueError, match="unknown historical skip"):
        audit.build_packet(**make_case(MATCH, skip="unverified"))


def test_coverage_membership_and_cap_are_separate_from_role():
    case = make_case(MISSED, preceding=audit.q._MAX_CLASSIFICATIONS, dr=["DR   Pfam; cd99000001; Amber."])
    case["history"] = replace(case["history"], asserted_traits=frozenset({TRAIT}),
                              bound_paths=frozenset({PATH}), reservations=frozenset({("CDD:cd0", PID)}))
    item = audit.build_packet(**case)
    result, _ = decision(item, "direct", verdict="direct")
    assert result["role_assessment"] == "direct" and result["cohort_action"] == "none"
    assert result["snapshot"]["issues"] == ["outside_stored_cap"]
    assert result["snapshot"]["classification_rank"] == result["snapshot"]["cap"] + 1
    assert result["membership"] == {"unique_dr": False, "in_sequence_profile": True}
    assert result["exclusions"]["shared_reserved_protein"]
    assert result["exclusions"]["assertion"] and result["exclusions"]["binding"]


def test_dr_is_exact_by_namespace_identifier_and_cardinality():
    line = "DR   CDD; cd99000001; Amber."
    item = packet(MISSED, dr=["DR   CDD; cd990000010; Other.", line])
    assert item["membership"]["unique_dr"]
    span, = item["context"]["cross_references"]
    assert span["start"] == 9 and span["lines_sha256"] == audit.digest((line + "\n").encode())
    assert not packet(MISSED, dr=[line, line])["membership"]["unique_dr"]
    assert packet(MISSED, trait="InterPro:IPR99999999")["membership"]["unique_dr"]


def test_ineligible_entry_and_missing_evidence_fail_closed():
    with pytest.raises(ValueError, match="excluded"):
        packet(MISSED, flags="Fragment")
    with pytest.raises(ValueError, match="excluded"):
        packet(MISSED, "A viral context lies outside this review.")
    with pytest.raises(ValueError, match="missing FUNCTION"):
        packet()
    with pytest.raises(ValueError, match="unaccounted"):
        packet(MATCH)
    case = make_case(MISSED)
    with pytest.raises(ValueError, match="record blob drift"):
        audit.build_packet(**{**case, "record_bytes": case["record_bytes"] + b" "})
    case["sources"][4][PID][-1] = b"??????\n"
    with pytest.raises(ValueError, match="source integrity"):
        audit.build_packet(**case)


def test_replay_binds_unquoted_lines_entry_record_sources_and_response():
    item = packet(MISSED)
    saved = audit.q.serialized(decision(item, "direct", verdict="direct")[0])
    assert audit.replay(packet(MISSED), saved) == saved
    for key in ("record_sha256", "source_sha256", "identity", "manifest_sha256", "position"):
        with pytest.raises(ValueError, match="binding mismatch"):
            audit.replay({**item, key: "changed"}, saved)
    case = make_case(MISSED)
    case["sources"][3][PID] = case["sources"][3][PID].replace(b"SQ   SEQUENCE", b"KW   Synthetic.\nSQ   SEQUENCE")
    with pytest.raises(ValueError, match="binding mismatch"):
        audit.replay(audit.build_packet(**case), saved)
    with pytest.raises(ValueError, match="binding mismatch"):
        audit.replay(packet(MISSED, "A late caveat is important."), saved)
    with pytest.raises(ValueError, match="receipt differs"):
        audit.replay(item, saved + b"\n")
    stale = deepcopy(item)
    stale["context"]["functions"][0]["text"] += "Extra text"
    with pytest.raises(ValueError, match="span mismatch"):
        audit.replay(stale, saved)


def test_cli_replays_only_the_sealed_pair(tmp_path, monkeypatch, capsys):
    source = tmp_path / "synthetic.json"
    receipt = tmp_path / "response.json"
    raw = audit.q.serialized(packet(MISSED))
    source.write_bytes(raw)
    args = [str(source), "--sha256", audit.digest(raw)]
    inputs = iter(["other The name offers no action", "direct The module mediates exchange here",
                   "direct The block assigns exchange to this module"])
    monkeypatch.setattr("builtins.input", lambda: next(inputs))
    reviewed = audit.main(["review", *args])
    assert MISSED in capsys.readouterr().err
    receipt.write_bytes(reviewed)
    replay = ["replay", *args, "--receipt", str(receipt), "--receipt-sha256", audit.digest(reviewed)]
    assert audit.main(replay) == reviewed
    receipt.write_bytes(reviewed.replace(b"direct", b"indirect"))
    with pytest.raises(ValueError, match="input digest"):
        audit.main(replay)
    source.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="input digest"):
        audit.main(["review", *args])


def test_split_context_uses_every_block_without_combining_keywords():
    item = packet("Required for a blue light assay.", "The reporter is enclosed in vesicles.")
    diagnostic = item["context"]["historical"]["predicates"]
    assert [(d["action"], d["traffic"]) for d in diagnostic] == [(True, False), (False, True)]
    response, _ = decision(item, "other", "cargo")
    assert response["role_assessment"] == "hold"
    swapped = deepcopy(response["review"])
    swapped["blocks"][1:] = reversed(swapped["blocks"][1:])
    with pytest.raises(ValueError, match="reviewed span"):
        audit.adjudicate(item, swapped)


def test_preserve_skip_even_after_direct_role_assessment():
    case = make_case(MATCH, skip="missing_or_ambiguous_DAT_membership", dr=[])
    before = deepcopy(case)
    item = audit.build_packet(**case)
    answer, _ = decision(item, "direct", verdict="direct")
    assert answer["exclusions"]["old_skip_reason"] == "missing_or_ambiguous_DAT_membership"
    assert not answer["membership"]["unique_dr"]
    assert answer["cohort_action"] == "none"
    assert before == case


def test_wrong_namespace_or_record_path_is_rejected():
    case = make_case(MISSED)
    case["visit"] = replace(case["visit"], record_path=PATH.replace("/cdd/", "/interpro/"))
    with pytest.raises(ValueError, match="invalid record path"):
        audit.build_packet(**case)


def test_no_review_on_incomplete_description_or_wrong_source_taxon():
    case = make_case(MISSED)
    case["sources"][2][PID][0]["taxon"] = "NCBITaxon:0"
    with pytest.raises(ValueError, match="carrier out of scope"):
        audit.build_packet(**case)
    case = make_case(MISSED)
    case["sources"][3][PID] = case["sources"][3][PID].replace(MISSED.encode(), b"")
    with pytest.raises(ValueError, match="missing FUNCTION"):
        audit.build_packet(**case)


def test_ai_provenance_cannot_be_relabelled_or_promoted():
    item = packet(MISSED)
    result = decision(item, "direct", verdict="direct")[0]
    assert result["reviewer_kind"] == result["review"]["reviewer_kind"] == "ai"
    assert result["provenance"] == "ai_research_assessment"
    assert result["human_decision_sha256"] is None
    assert result["status"] == "provisional" and result["promotions"] == 0
    for change in ({"reviewer_kind": "human"}, {"promotions": 1}, {"status": "approved"},
                   {"curator_approval": True}, {"provenance": "supplied_human_decision"}):
        with pytest.raises(ValueError, match="receipt differs"):
            audit.replay(item, audit.q.serialized({**result, **change}))
    for kind in ("human", "curator", None):
        with pytest.raises(ValueError, match="reviewer kind"):
            audit.adjudicate(item, {**result["review"], "reviewer_kind": kind})


def test_explicit_decision_requires_separate_evidence_on_import_and_replay(tmp_path):
    item = packet(MISSED)
    raw = audit.q.serialized(item)
    answer = decision(item, "tentative")[0]["review"]
    # This is a fabricated external decision for testing the import format only.
    external = audit.q.serialized({"kind": "explicit_human_decision",
                                   "review": {**answer, "reviewer_kind": "human"}})
    source, decision_path, receipt = (tmp_path / name for name in ("packet", "decision", "receipt"))
    source.write_bytes(raw)
    decision_path.write_bytes(external)
    args = [str(source), "--sha256", audit.digest(raw)]
    evidence = ["--human-decision", str(decision_path), "--human-sha256", audit.digest(external)]
    saved = audit.main(["import-human", *args, *evidence])
    result = json.loads(saved)
    assert result["reviewer_kind"] == "human" and result["human_decision_sha256"] == audit.digest(external)
    assert result["status"] == "provisional" and result["promotions"] == 0
    assert result["role_assessment"] == "hold" and result["cohort_action"] == "none"
    receipt.write_bytes(saved)
    replay = ["replay", *args, "--receipt", str(receipt), "--receipt-sha256", audit.digest(saved)]
    assert audit.main([*replay, *evidence]) == saved
    with pytest.raises(ValueError, match="reviewer kind"):
        audit.main(replay)
    with pytest.raises(ValueError, match="cannot import"):
        audit.main(["review", *args, *evidence])
    with pytest.raises(ValueError, match="supplied human decision differs"):
        audit.replay(item, saved, human_decision=raw, human_sha256=audit.digest(raw))
    with pytest.raises(ValueError, match="digest mismatch"):
        audit.import_human(item, external, audit.digest(raw))
