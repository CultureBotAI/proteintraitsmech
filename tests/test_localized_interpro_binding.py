"""Verify installed flat and grouped InterPro provider entries against their coordinates (#1417)."""

import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ground_uniprot_examples as ground  # noqa: E402
import grounding_registry_layout as layout  # noqa: E402
import validate_uniprot_grounding as validator  # noqa: E402

DATA = ROOT / "data/grounding"
CDD = "ug-evidence:ca35351f3084c4827fc583b5131f23463bac48441b97a1f966b2b0f305999475"
GROUPED = "ug-evidence:00066feb4726385307698e232b974bab3d399ad14332fa9d6fa48a35dd321215"


def installed_rows(identifier):
    def row(registry):
        shard = DATA / registry / layout.shard_name(identifier)
        with shard.open() as handle:
            return next(
                r for line in handle if (r := json.loads(line))["evidence_id"] == identifier
            )

    evidence = row("occurrence_evidence.jsonl.d")
    binding = row("qualified_record_bindings.jsonl.d")
    with (DATA / "protein_registry.jsonl").open() as handle:
        reference = next(
            r for line in handle if (r := json.loads(line))["protein_id"] == evidence["protein_id"]
        )
    return evidence, binding, reference


@pytest.mark.parametrize("start", [6, 7])
def test_real_cdd_domain_requires_original_interpro_entry(tmp_path, monkeypatch, start):
    evidence, binding, reference = installed_rows(CDD)
    record_path = Path(binding["record_path"])
    original = (ROOT / record_path).read_text()
    assert evidence["intervals"] == [{"start": 6, "end": 272}]
    assert evidence["provider_entry_sha256"] == ground._value_digest(evidence["intervals"])

    evidence["intervals"][0]["start"] = start
    evidence["evidence_id"] = validator.compute_evidence_id(evidence)
    record = yaml.safe_load(original)
    (occurrence,) = (
        item
        for example in record["canonical_examples"]
        for item in example.get("trait_occurrences", [])
        if item["source_evidence_id"] == CDD
    )
    occurrence.update(intervals=evidence["intervals"], source_evidence_id=evidence["evidence_id"])
    path = tmp_path / record_path
    path.parent.mkdir(parents=True)
    path.write_text(original if start == 6 else yaml.safe_dump(record, sort_keys=False))

    candidate_id = ground.derive_candidate_id(
        dict(evidence, uniprot_release=reference["uniprot_release"])
    )
    binding["content_gate_projection"]["candidate"].update(
        candidate_id=candidate_id, intervals=evidence["intervals"]
    )
    binding.update(
        evidence_id=evidence["evidence_id"],
        candidate_id=candidate_id,
        content_gate_digest=ground._value_digest(binding["content_gate_projection"]),
        record_sha256=ground._text_digest(path.read_text()),
    )
    registries = tmp_path / "data/grounding"
    for name, row in (
        ("occurrence_evidence.jsonl.d", evidence),
        ("qualified_record_bindings.jsonl.d", binding),
    ):
        ledger = registries / name
        for part, raw in layout.plan_sharded_write(ledger, layout.canonical_line(row)):
            part.parent.mkdir(exist_ok=True, parents=True)
            part.write_bytes(raw)
    (registries / "protein_registry.jsonl").write_text(layout.canonical_line(reference))
    cli = tmp_path / "scripts/validate_uniprot_grounding.py"
    cli.parent.mkdir()
    shutil.copyfile(ROOT / "scripts" / cli.name, cli)
    report = tmp_path / "findings.tsv"
    result = subprocess.run(
        [sys.executable, "-B", str(cli), "--out", str(report)],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(ROOT / "scripts")},
        capture_output=True,
        text=True,
    )
    assert result.returncode == (0 if start == 6 else 1), result.stderr
    with report.open() as handle:
        findings = list(csv.DictReader(handle, delimiter="\t"))
    monkeypatch.setattr(ground, "REPO_ROOT", tmp_path)
    args = (
        {evidence["evidence_id"]: binding},
        {evidence["evidence_id"]: evidence},
        {reference["protein_id"]: reference},
        tmp_path / "data/traits",
    )
    if start == 6:
        assert not findings
        assert CDD in ground._load_bound_durable_records(*args)[2]
    else:
        assert [finding["code"] for finding in findings] == ["binding_candidate_identity_mismatch"]
        assert "native InterPro provider entry" in findings[0]["message"]
        with pytest.raises(ground.GroundingError, match="native InterPro provider entry"):
            ground._load_bound_durable_records(*args)


def test_grouped_interpro_location_uses_its_protein_and_source_trait():
    evidence, binding, reference = installed_rows(GROUPED)
    proteins = {reference["protein_id"]: reference}
    assert (
        ground._durable_gate_candidate(binding, evidence, proteins)
        == binding["content_gate_projection"]["candidate"]
    )

    # A different source signature can cover exactly the same residues.
    evidence["interpro_location_id"] = ground.derive_interpro_location_id(
        reference["protein_id"], "CDD:cd01173", evidence["intervals"]
    )
    evidence["evidence_id"] = binding["evidence_id"] = validator.compute_evidence_id(evidence)
    binding["candidate_id"] = ground.derive_candidate_id(
        dict(evidence, uniprot_release=reference["uniprot_release"])
    )
    with pytest.raises(ground.GroundingError, match="InterPro location"):
        ground._durable_gate_candidate(binding, evidence, proteins)
