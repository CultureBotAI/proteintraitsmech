"""Offline checks of the read-only multi-organism pilot for #1569, 2026-12-23."""

import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import preview_registry_cohort as review  # noqa: E402

PID = "UniProtKB:P12345"
TRAIT = "InterPro:IPR012345"
TAXON = "NCBITaxon:559292"
REF = dict(protein_id=PID, protein_label="Actin", taxon_id=TAXON, taxon_label="Yeast", reviewed=True,
           sequence="MAA", sequence_length=3, sequence_sha256=sha256(b"MAA").hexdigest(), sequence_version=1,
           uniprot_release="2026_03")
PROFILE = dict(accession=PID, traits=[TRAIT], taxon=TAXON, taxon_label="Yeast", name="Actin", reviewed=True, length=3)
EXAMPLE = dict(protein_id=PID, protein_label="Actin", taxon_id=TAXON, taxon_label="Yeast", reviewed=True,
               sequence_length=3, source="SWISSPROT_PROFILE", fetched_at="2026-07-01", family_classifications=[TRAIT])
DAT = b"""ID   ACT_YEAST               Reviewed;         3 AA.
AC   P12345;
DT   23-MAR-2000, sequence version 1.
DE   RecName: Full=Actin;
OX   NCBI_TaxID=559292;
DR   InterPro; IPR012345; Actin;
SQ   SEQUENCE   3 AA;  100 MW;  TEST CRC64;
     MAA"""


def record(*examples):
    obj = {"identifier": TRAIT, "trait_axis": "SEQUENCE"}
    if examples:
        obj["canonical_examples"] = list(examples)
    return TRAIT, "record.yaml", yaml.safe_dump(obj).encode()


def choose(*examples):
    return review.select([record(*examples)], {TRAIT: {PID}}, {PID: REF}, 1)


def evaluate(example=EXAMPLE, dat=DAT, fasta=("MAA", 1)):
    return review.evaluate(choose(example), {PID: (REF, 1, "a" * 64)}, {PID: (PROFILE, 2, "b" * 64)},
                           None if dat is None else {PID: dat}, {PID: fasta})[0]


def test_independent_fasta_verification(tmp_path):
    path = tmp_path / "canonical.fa.gz"
    path.write_bytes(gzip.compress(b">sp|P12345|ACT_YEAST OX=559292 SV=1\nMAA\n"))
    digest = sha256(path.read_bytes()).hexdigest()
    assert review.canonical_fasta(path, {PID}, digest, taxa={PID: TAXON}) == {PID: ("MAA", 1)}
    with pytest.raises(ValueError, match="taxonomy"):
        review.canonical_fasta(path, {PID}, digest)
    for conflict in (None, ("MAA", 2), ("MAQ", 1)):
        assert evaluate(fasta=conflict)["status"] == "held"
    with pytest.raises(ValueError, match="DAT and FASTA"):
        review.preview("HEAD", None, path, 1)


def test_membership_disagreement_stays_visible():
    assert evaluate(dict(EXAMPLE, family_classifications=[]))["missing_membership"] == ["historical_example"]
    assert evaluate(dat=DAT.replace(b"IPR012345", b"IPR012346"))["missing_membership"] == ["release"]


def test_exact_capped_classification_is_still_a_hold():
    earlier = [f"InterPro:IPR{i:06d}" for i in range(12)]
    example = dict(EXAMPLE, family_classifications=earlier, note=f"observed carrier of {TRAIT} (rank 1)")
    profile = dict(PROFILE, traits=[TRAIT, "GO:0000001", *earlier, TRAIT])
    row, = review.evaluate(choose(example), {PID: (REF, 1, "a")}, {PID: (profile, 1, "b")},
                           {PID: DAT}, {PID: ("MAA", 1)})
    assert row["status"] == "held" and row["matches_capped_list"] and row["note_names_trait"]
    other = dict(example, family_classifications=earlier[::-1], note=f"carrier of {TRAIT}0 (rank 2)")
    assert review.classification_evidence(TRAIT, other, profile) == {
        "matches_capped_list": False, "note_names_trait": False,
    }


def test_cross_species_preview_and_historical_default():
    assert evaluate(dat=None)["status"] == "planned"
    verified = evaluate()
    assert verified["status"] == "verified_identity" and verified["taxon_id"] == TAXON
    assert "sequence" not in verified and "sequence_sha256" in verified
    assert verified["record_sha256"] == sha256(record(EXAMPLE)[2]).hexdigest()
    assert isinstance(review.sources._resolve(PID, (REF, 1, "a"), (PROFILE, 2, "b"), DAT), str)


@pytest.mark.parametrize("change", [
    {"family_classifications": []}, {"sequence_version": True}, {"fetched_at": "2026-10-01"},
    {"features": []}, {"taxon_id": "NCBITaxon:3702"}, {"qualification_status": "OTHER"},
])
def test_hold_inconsistent_legacy_example(change):
    assert evaluate(dict(EXAMPLE, **change))["status"] == "held"


def test_identity_or_membership_mismatch_is_held():
    for changed in (DAT.replace(b"559292", b"3702"), DAT.replace(b"MAA", b"MAB"),
                    DAT.replace(b"IPR012345", b"IPR012346"), "secondary-only Swiss-Prot accession"):
        assert evaluate(dat=changed)["status"] == "held"


def test_no_unsupported_or_already_covered_candidate():
    assert not choose()
    assert not choose(EXAMPLE, EXAMPLE)
    assert not choose(dict(EXAMPLE, source="UNIPROTKB_API"))
    assert not choose(dict(EXAMPLE, **REF))
    assert not choose(EXAMPLE, {"protein_id": "UniProtKB:P99999", "sequence": "MAA"})
    with pytest.raises(ValueError, match="incorrect record identity"):
        review.select([(TRAIT, "record.yaml", b"identifier: other\n")], {}, {}, 1)


def test_registry_digest_and_unique_reference(monkeypatch):
    raw = json.dumps(REF).encode() + b"\n"
    with pytest.raises(ValueError, match="snapshot"):
        review.registry(raw)
    monkeypatch.setattr(review.sources, "REGISTRY_HASH", sha256(raw + raw).hexdigest())
    with pytest.raises(ValueError, match="duplicate"):
        review.registry(raw + raw)


@pytest.mark.parametrize("limit", [0, 1001])
def test_bound_checked_before_io(limit):
    with pytest.raises(ValueError, match="limit"):
        review.preview("HEAD", None, None, limit)
