"""Regression tests for the preview boundary in #2006 (2026-12-31)."""

import csv
import io
from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import preview_archived_rhea as preview  # noqa: E402


membership = preview.membership
native = preview.native
encode = preview.encode
digest = preview.digest


def synthetic_proof(monkeypatch, rows):
    raw = encode({"rows": rows})
    monkeypatch.setitem(membership._RHEA_PREVIEWS, "control", digest(raw))
    return membership.ArchivedRheaPreview("control", raw)


def sample(tid="RHEA:10000", pid="UniProtKB:P12345"):
    return {
        "candidate": {
            "trait_id": tid, "protein_id": pid, "candidate_id": "ug-sample",
            "sequence_release": "2026_03", "sequence_sha256": "a" * 64,
        },
        "assessment": "review_reaction", "archive_binding_sha256": "b" * 64,
        "dat_record_sha256": "c" * 64, "evidence": ["ECO:0000269|PubMed:42"],
    }


def lookup(proof, **overrides):
    keys = dict(protein_id="UniProtKB:P12345", source_trait_id="RHEA:10000",
                uniprot_release="2026_03", sequence_sha256="a" * 64)
    return membership.find_exact_membership(proof, **{**keys, **overrides})


def test_receipt_and_stage_pins(monkeypatch):
    valid = synthetic_proof(monkeypatch, [sample()])
    for invalid in (
        membership.ArchivedRheaPreview("panel", valid.receipt),
        membership.ArchivedRheaPreview("control", valid.receipt + b" "),
        membership.ArchivedRheaPreview("control", bytearray(valid.receipt)),
    ):
        with pytest.raises(membership.MembershipSnapshotError):
            lookup(invalid)


@pytest.mark.parametrize("change", [
    {"protein_id": "UniProtKB:P12345-1"}, {"source_trait_id": "RHEA:10001"},
    {"source_trait_id": "GO:0047746"}, {"uniprot_release": "2026_04"},
    {"sequence_sha256": "f" * 64},
])
def test_match_requires_every_key(monkeypatch, change):
    assert lookup(synthetic_proof(monkeypatch, [sample()]), **change) is None


def test_alternatives_and_holds_are_never_offered(monkeypatch):
    ambiguous = synthetic_proof(monkeypatch, [sample(), sample(pid="UniProtKB:Q12345")])
    assert lookup(ambiguous) is None
    assert lookup(ambiguous, protein_id="UniProtKB:Q12345") is None
    for reason in ("hold_equation", "hold_reference", "hold_direction_conflict", "hold_go_qualifiers"):
        assert lookup(synthetic_proof(monkeypatch, [dict(sample(), assessment=reason)])) is None


def test_preview_is_not_serializable_as_a_rest_fact(monkeypatch, tmp_path):
    proof = synthetic_proof(monkeypatch, [sample()])
    fact = lookup(proof)
    assert membership.fact_evidence_failure(fact) is None
    assert "api_endpoint" not in fact
    assert fact["membership_id"] == membership.compute_membership_id(fact)
    path = tmp_path / "facts.jsonl"
    path.write_bytes(encode(fact))
    for action in [lambda: membership.merge_memberships([fact]),
                   lambda: membership.load_memberships(path), lambda: lookup([fact])]:
        with pytest.raises(membership.MembershipSnapshotError):
            action()
    fact["database_cross_reference"]["evidences"].clear()
    assert lookup(proof)["membership_id"] != membership.compute_membership_id(fact)
    assert lookup([]) is None


def test_archive_marker_survives_envelope_relabelling(monkeypatch):
    fact = lookup(synthetic_proof(monkeypatch, [sample()]))
    fact.update(api_endpoint=membership.UNIPROT_SEARCH, schema_version=membership.SCHEMA_VERSION)
    fact["membership_id"] = membership.compute_membership_id(fact)
    with pytest.raises(membership.MembershipSnapshotError, match="archive preview provenance"):
        membership.merge_memberships([fact])


@pytest.mark.parametrize("tokens", [
    None, [], "ECO:0000269|PubMed:22", [False], ["ECO:0000269|PubMed:0"],
    ["NOT|ECO:0000269|PubMed:2"], ["ECO:0000269|Other:32"], ["ECO:0000269|PubMed:1"] * 2,
    ["ECO:0000269|PubMed:41", "ECO:0000250|PubMed:42"],
])
def test_no_citation_is_reinterpreted_as_experimental(monkeypatch, tokens):
    with pytest.raises(membership.MembershipSnapshotError, match="citation"):
        lookup(synthetic_proof(monkeypatch, [dict(sample(), evidence=tokens)]))


def test_preview_outputs_are_new_private_and_exact(tmp_path):
    directory = tmp_path / "dry"
    files = {"preview.json": b"{}", "preview.review.tsv": b"decision\n"}
    preview.publish(directory, files)
    assert directory.stat().st_mode & 0o077 == 0
    preview.verify(directory, files)
    with pytest.raises(FileExistsError):
        preview.publish(directory, files)
    (directory / "preview.review.tsv").write_bytes(b"decision\nAPPROVE\n")
    with pytest.raises(ValueError, match="changed preview"):
        preview.verify(directory, files)


def test_real_resolver_and_semantic_replay_with_synthetic_receipt(monkeypatch, tmp_path):
    path = preview.ROOT / preview.screen.CONTROL["RHEA:19605"]
    record = yaml.safe_load(path.read_bytes())
    seq = "ACDEFGHIKLMNPQRSTVWY"
    pid = "UniProtKB:P12345"
    ref = dict(protein_id=pid, protein_label="Test reference", taxon_id="NCBITaxon:3702",
               taxon_label="Arabidopsis thaliana", reviewed=True, sequence=seq,
               sequence_version=1, sequence_length=len(seq), sequence_sha256=digest(seq.encode()),
               uniprot_release="2026_03")
    candidate = preview.archive.candidate(
        dict(trait=record["identifier"], path=str(path.relative_to(preview.ROOT)),
             source="RHEA", protein=pid, taxon=ref["taxon_id"]), record, ref)
    obs = dict(sample(), candidate=candidate, trait_sha256=digest(path.read_bytes()),
               prior_status="HOLD_RELEASE_CONFLICT")
    proof = synthetic_proof(monkeypatch, [obs])
    receipt = tmp_path / "control.json"
    receipt.write_bytes(proof.receipt)
    assert preview.choose(proof) == [obs]
    source = tmp_path / preview.SOURCE
    row = preview.resolve(obs, ref, record, proof, receipt, source)
    raw = preview.source_bytes([row], {pid: ref}, source)
    assert raw == encode(dict(ref, fragment=False))
    assert "fragment" not in ref
    with pytest.raises(ValueError, match="source reference"):
        preview.source_bytes([row], {pid: ref}, tmp_path / "unrelated.jsonl")
    with pytest.raises(ValueError, match="source reference"):
        preview.source_bytes([row], {pid: dict(ref, sequence_version=2)}, source)
    assert row["archive_review_only"]["previous_status"] == "HOLD_RELEASE_CONFLICT"
    assert row["candidate_id"] == candidate["candidate_id"]
    assert row["resolution_digest"] == native._resolution_digest(row)
    assert not record.get("canonical_examples")
    assert not row["trait_occurrence"].get("intervals")
    assert not row["trait_occurrence"].get("residue_positions")
    preview.promotion_guard([row])
    tsv = native.render_review_tsv([row], interpro={})
    review, = csv.DictReader(io.StringIO(tsv), delimiter="\t")
    assert review["decision"] == review["reviewer"] == ""
    assert set(review["review_flags"].split(";")) == {
        "ARCHIVE_PREVIEW_ONLY_NO_REST_RECEIPT", "PRIOR_HOLD_RELEASE_CONFLICT",
    }
    ordinary = {key: value for key, value in row.items() if key != "archive_review_only"}
    assert native._review_flags(ordinary) == []
    assert review["resolution_digest"] == row["resolution_digest"]
    row["grounding_evidence"]["provider_entry_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="validation failed"):
        preview.validate_projection(row, ref, record, proof, receipt)
