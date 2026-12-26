"""Coverage regression checks for the public Pfam tables after #1869, 2026-12-23."""

import csv
import io
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from adhoc import audit_pfam_isa_coverage as ledger  # noqa: E402


def test_published_coverage():
    result = ledger.audit()
    assert result["tables_revision"] == result["traits_revision"]
    assert set(result["cohorts"]) == set(ledger.EXAMPLES) <= set(ledger.CATALOGUES)
    assert result["cohorts"]["human-mouse"] == {"selections": 212, "traits": 106}
    metrics = result["coverage"]
    assert metrics["traits"] == 402
    assert metrics["selected_occurrences"] == metrics["distinct_protein_trait_pairs"] == 508
    assert metrics["distinct_proteins"] == 455
    assert metrics["missing_taxon_rows"] == metrics["missing_sequence_sha256_rows"] == 40
    # Current canonical coverage may grow independently of the immutable tables.
    assert metrics["traits_with_canonical_examples"] + metrics["traits_without_canonical_examples"] == 402


def test_control_and_plan():
    result = ledger.audit("HEAD", control=True)
    assert result["coverage"]["traits"] == result["coverage"]["selected_occurrences"] == 1
    assert result["coverage"]["missing_sequence_sha256_rows"] == 1
    plan = ledger.audit("HEAD", control=True, plan=True)
    assert plan["cohorts"] == result["cohorts"]
    assert "coverage" not in plan


def test_tampered_example_bytes(monkeypatch):
    original = ledger.inputs._git_blob

    def tamper(repo, revision, path):
        raw = original(repo, revision, path)
        return raw + b"\n" if path.endswith("examples.tsv") else raw

    monkeypatch.setattr(ledger.inputs, "_git_blob", tamper)
    with pytest.raises(ValueError, match="digest"):
        ledger.audit(control=True)


@pytest.mark.parametrize("field,value", [
    ("model_accession", "PF00001.1"),
    ("target_taxon_id", "NCBITaxon:10090"),
    ("taxon_id", "NCBITaxon:10090"),
    ("protein_id", "UniProtKB:INVALID"),
    ("trait_id", "Pfam:PF00001"),
    ("sequence_sha256", ""),
    ("evidence_class", "DISCOVERY"),
    ("uniprot_release", "2026_03"),
    ("occurrence_id", ""),
    ("alignment_from", "0"),
    ("hmm_to", "999999"),
])
def test_corrupt_paired_selection(field, value):
    raw = ledger.inputs._git_blob(ROOT, "HEAD", "data/methods/human-mouse-pfam-examples.tsv")
    rows = list(csv.DictReader(io.StringIO(raw.decode("ascii")), delimiter="\t"))[:2]
    model = rows[0]["model_accession"]
    group = {model: ledger.inputs.PAIRED_MODELS[model]}
    ledger.check_rows("human-mouse", group, rows)
    rows[0][field] = value
    with pytest.raises(ValueError):
        ledger.check_rows("human-mouse", group, rows)


@pytest.mark.parametrize("field,error", [
    ("occurrence_id", "duplicate occurrence"),
    ("protein_id", "duplicate selected protein"),
])
def test_reused_identity(monkeypatch, field, error):
    check = ledger.check_rows

    def reuse(name, models, rows):
        check(name, models, rows)
        if name == "human-mouse":
            rows[1][field] = rows[0][field]

    monkeypatch.setattr(ledger, "check_rows", reuse)
    with pytest.raises(ValueError, match=error):
        ledger.tables("HEAD", False)


@pytest.mark.parametrize("broken", [{}, {"protein_id": "UniProtKB:OTHER"}, {"protein_id": 1}])
def test_bad_canonical_accession_cannot_supply_coverage(broken):
    models, rows, _ = ledger.tables("HEAD", True)
    model, raw = next(ledger.read_traits("HEAD", models))
    record = yaml.safe_load(raw)
    record["canonical_examples"] = [{"protein_id": rows[0]["protein_id"]}, broken]
    with pytest.raises(ValueError, match="invalid canonical protein_id"):
        ledger.summarize(models, rows, [(model, yaml.safe_dump(record).encode())])


def test_changed_canonical_record_and_exact_overlap():
    models, rows, _ = ledger.tables("HEAD", True)
    model, raw = next(ledger.read_traits("HEAD", models))
    record = yaml.safe_load(raw)
    record["canonical_examples"] = [{"protein_id": rows[0]["protein_id"] + "-2"}]
    stats = ledger.summarize(models, rows, [(model, yaml.safe_dump(record).encode())])
    assert stats["traits_with_canonical_examples"] == stats["traits_changed_since_catalogue"] == 1
    assert stats["pairs_in_canonical_examples"] == stats["traits_without_canonical_examples"] == 0
    record["canonical_examples"].append({"protein_id": rows[0]["protein_id"]})
    stats = ledger.summarize(models, rows, [(model, yaml.safe_dump(record).encode())])
    assert stats["traits_with_canonical_examples"] == stats["pairs_in_canonical_examples"] == 1
    record["identifier"] = "Pfam:PF00001"
    with pytest.raises(ValueError, match="identity"):
        ledger.summarize(models, rows, [(model, yaml.safe_dump(record).encode())])
    with pytest.raises(ValueError, match="missing trait"):
        ledger.summarize(models, rows, [])
