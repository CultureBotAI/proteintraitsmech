"""Release identity and prior-occurrence regressions for the photosystem panel (#1600, #1601)."""

import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from adhoc import verify_photosystem_isa_panel as panel  # noqa: E402
from pfam_isa_occurrence import make_occurrence  # noqa: E402
from test_pfam_isa_occurrence import FIELDS  # noqa: E402


@pytest.fixture
def full_plan():
    # These digests and counts are from the frozen all-accessions selector manifest.
    census = {"entries": 575748, "residues": 209017843, "taxa": 14919, "fragments": 9308}
    outputs = {
        "fragments.tsv": "5b3dcf61e80d0f51ac6a0b19f382611bfa1f9592b92aba3cdfe7a1bff300b21c",
        "protein_registry.jsonl": "81fb9b0cb13ff6cef11c0e463357d1dea50b9658f142e955c98fbb8c4932e85f",
        "targets.fasta": "67b78c483cbc6c1b126413e900529c0ddfa957457ede933b6a8a910f4e619bb2",
    }
    return {
        "release": "2026_03", "targets": range(census["entries"]),
        "fasta_sha256": outputs["targets.fasta"], "registry": {"registry_sha256": outputs["protein_registry.jsonl"]},
        "collection": {
            "algorithm": "all-accessions-sorted-v1", "seed": None, "release": "2026_03",
            "source_scope": "release", "complete_input": True, "requested_entries": census["entries"],
            "input_sha256": "a9c3496aa727e61d25d9e1291c9ba28d2c2ad19c0e26569dc083d53ec4169536",
            "outputs": outputs, "source": census, "cohort": {**census, "shortest": 2, "longest": 35213},
            "manifest_sha256": panel.FULL_MANIFEST_SHA256,
        },
    }


def test_full_panel_accepts_exact_release_projection(full_plan):
    panel.check_full_collection(full_plan)


def test_full_panel_rejects_unbound_cohort_of_original_size(full_plan):
    del full_plan["collection"]
    with pytest.raises(ValueError, match="frozen Swiss-Prot"):
        panel.check_full_collection(full_plan)


def test_full_verifier_requires_manifest_even_with_expected_panel_size(tmp_path, full_plan):
    with panel.CONTROL_TABLE.open() as stream:
        accessions = [row["model_accession"] for row in csv.DictReader(stream, delimiter="\t")]
    del full_plan["collection"]
    # The collection must be checked before reading individual targets or partitions.
    full_plan["targets"] = [None] * len(full_plan["targets"])
    full_plan["models"] = [{"model_accession": acc} for acc in accessions]
    manifest = {"partitions": {acc: {} for acc in accessions}}
    (tmp_path / "plan.json").write_text(json.dumps(full_plan))
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="frozen Swiss-Prot 2026_03 collection manifest"):
        panel.verify(tmp_path, "full", [])


@pytest.mark.parametrize(("field", "value"), [
    ("manifest_sha256", "1" * 64), ("source_scope", "control"), ("complete_input", False),
    ("algorithm", "taxon-round-robin-sha256-v1"), ("input_sha256", "2" * 64),
])
def test_full_panel_rejects_different_collection(full_plan, field, value):
    full_plan["collection"][field] = value
    with pytest.raises(ValueError, match="frozen"):
        panel.check_full_collection(full_plan)


@pytest.mark.parametrize("field", ["registry", "fasta_sha256"])
def test_full_panel_rejects_another_scan_input_with_copied_collection(full_plan, field):
    full_plan[field] = {"registry_sha256": "3" * 64} if field == "registry" else "3" * 64
    with pytest.raises(ValueError, match="FASTA and registry"):
        panel.check_full_collection(full_plan)


@pytest.fixture
def canary(tmp_path):
    with panel.CONTROL_TABLE.open() as stream:
        control = next(r for r in csv.DictReader(stream, delimiter="\t") if r["model_accession"] == "PF07465.19")
    return write_canary(tmp_path, control)


def write_canary(tmp_path, control):
    protein = control["protein_id"]
    model = control["model_accession"]
    occurrence = make_occurrence(**(FIELDS | {
        "trait_id": "Pfam:" + model.split(".")[0], "model_accession": model, "protein_id": protein,
        "sequence_version": int(control["sequence_version"]), "sequence_length": int(control["sequence_length"]),
        "sequence_sha256": control["sequence_sha256"], "start": int(control["alignment_from"]),
        "end": int(control["alignment_to"]),
    }))
    target = {**control, "reviewed": True}
    mapping = {k: occurrence[k] for k in ("model_accession", "model_sha256", "mapping_sha256")}
    if model == "PF08041.17":
        mapping["trait_sha256"] = panel.PETM_TRAIT_SHA256
    plan = {"targets": [target], "release": "2026_03", "models": [mapping]}
    manifest = {"run_id": "synthetic-canary", "partitions": {model: {"occurrences": 1}}, "totals": {"occurrences": 1}}
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / model).mkdir()
    evidence = {"occurrence_id": occurrence["occurrence_id"], "native": {k: control[k] for k in panel.NATIVE_FIELDS},
                "sequence_ga": float(control["sequence_ga"]), "domain_ga": float(control["domain_ga"])}
    index = {"partition": model, "line": 1, **{k: occurrence[k] for k in ("trait_id", "protein_id", "occurrence_id")}}
    for name, row in [(f"{model}/occurrences", occurrence), (f"{model}/evidence", evidence), ("index", index)]:
        (tmp_path / f"{name}.jsonl.gz").write_bytes(gzip.compress((json.dumps(row) + "\n").encode()))
    return tmp_path


@pytest.mark.parametrize(("artifact", "field", "replacement", "error"), [
    ("index", "line", 2, "occurrence/evidence/index mismatch"),
    ("evidence", "occurrence_id", "ptm-isa:" + "0" * 64, "occurrence/evidence/index mismatch"),
    ("evidence", "sequence_ga", 99.0, "independent sequence or HMMER control"),
    ("evidence", "domain_ga", 99.0, "independent sequence or HMMER control"),
    ("native", "domain_score_bits", "42.4", "independent sequence or HMMER control"),
    ("native", "envelope_from", "3", "independent sequence or HMMER control"),
])
def test_canary_rejects_corrupt_index_or_evidence(canary, artifact, field, replacement, error):
    path = canary / ("index.jsonl.gz" if artifact == "index" else "PF07465.19/evidence.jsonl.gz")
    row, = panel.read_rows(path)
    target = row["native"] if artifact == "native" else row
    assert target[field] != replacement
    target[field] = replacement
    path.write_bytes(gzip.compress((json.dumps(row) + "\n").encode()))
    with pytest.raises(ValueError, match=error):
        panel.verify(canary, "canary", [])


def test_petm_canary_compares_only_its_control_against_multi_target_reference(tmp_path, monkeypatch):
    with panel.PETM_TABLE.open() as stream:
        control, = csv.DictReader(stream, delimiter="\t")
    result = write_canary(tmp_path, control)
    reference = tmp_path / "comparison.json"
    # Put a second, synthetic protein first so selecting the first target cannot pass.
    reference.write_text(json.dumps({"targets": {
        "P00001": {"provider_locations": [{"start": 2, "end": 9}]},
        "Q42496": {"sequence_version": 1, "sequence_length": 99, "sequence_sha256": control["sequence_sha256"],
                   "provider_locations": [{"start": 64, "end": 91}]},
    }}))
    monkeypatch.setattr(panel, "PETM_REFERENCE_SHA256", hashlib.sha256(reference.read_bytes()).hexdigest())
    summary = panel.verify(result, "canary", [], petm_reference=reference)
    assert summary["petm_comparison"] == {
        "source_intervals": 1, "exact_intervals": 1, "missing_intervals": [], "additional_intervals": [],
    }


def test_canary_accepts_unbound_singleton_and_counts_plain_and_native_priors_once(canary):
    row = make_occurrence(**FIELDS)
    raw = (json.dumps(row) + "\n").encode()
    plain = canary / "prior.jsonl"
    native = canary / "prior.jsonl.gz"
    plain.write_bytes(raw)
    native.write_bytes(gzip.compress(raw))
    expected = {"occurrences": 2, "protein_trait_pairs": 2, "unique_proteins": 2, "traits": 2}
    for prior in [[plain], [native], [plain, native]]:
        totals = panel.verify(canary, "canary", prior)
        assert totals["including_prior"] == expected
        assert totals["new_traits_vs_prior"] == ["Pfam:PF07465"]


def test_rejects_other_release_in_native_prior(canary):
    path = canary / "other.jsonl.gz"
    row = make_occurrence(**(FIELDS | {"uniprot_release": "2026_04"}))
    path.write_bytes(gzip.compress((json.dumps(row) + "\n").encode()))
    with pytest.raises(ValueError, match="prior occurrence release"):
        panel.verify(canary, "canary", [path])


def test_rejects_prior_with_spliced_occurrence_identity(canary):
    path = canary / "invalid.jsonl"
    row = make_occurrence(**FIELDS)
    row["protein_id"] = "UniProtKB:P00002"
    path.write_text(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="identity digest"):
        panel.verify(canary, "canary", [path])


def test_petm_reference_compares_sequence_and_alignment_not_envelope(tmp_path, monkeypatch):
    with panel.PETM_TABLE.open() as stream:
        control, = csv.DictReader(stream, delimiter="\t")
    fields = FIELDS | {
        "trait_id": "Pfam:PF08041", "model_accession": control["model_accession"],
        "protein_id": "UniProtKB:Q42496", "sequence_version": 1, "sequence_length": 99,
        "sequence_sha256": control["sequence_sha256"], "start": 64, "end": 91,
    }
    source = {key: fields[key] for key in ("sequence_version", "sequence_length", "sequence_sha256")}
    source["provider_locations"] = [{"start": 64, "end": 91}]
    ref = tmp_path / "comparison.json"
    ref.write_text(json.dumps({"targets": {"Q42496": source}}))
    model = {"trait_sha256": panel.PETM_TRAIT_SHA256, "model_sha256": fields["model_sha256"],
             "mapping_sha256": fields["mapping_sha256"]}
    plan = {"models": [model], "release": "2026_03"}
    hit = make_occurrence(**fields)
    with pytest.raises(ValueError, match="frozen reviewed"):
        panel.compare_petm(ref, "canary", plan, [hit])
    monkeypatch.setattr(panel, "PETM_REFERENCE_SHA256", hashlib.sha256(ref.read_bytes()).hexdigest())
    assert panel.compare_petm(ref, "canary", plan, [hit])["exact_intervals"] == 1
    wider = make_occurrence(**(fields | {"start": 61, "end": 92}))
    result = panel.compare_petm(ref, "full", plan, [wider])
    assert result["missing_intervals"] == [("UniProtKB:Q42496", 64, 91)]
    assert result["additional_intervals"] == [("UniProtKB:Q42496", 61, 92)]
    other_sequence = make_occurrence(**(fields | {"sequence_version": 2}))
    with pytest.raises(ValueError, match="source sequence"):
        panel.compare_petm(ref, "full", plan, [other_sequence])
    model["trait_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="corrected PetM"):
        panel.compare_petm(ref, "full", plan, [hit])
