"""Rehearse the three installed O00764 examples on a private, release-specific copy."""

import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import ground_uniprot_examples as grounding  # noqa: E402
import grounding_registry_layout as layout  # noqa: E402
import stage_pdxk_site_canary as stage  # noqa: E402
from uniprot_record_content_gate import RecordContentGate, SourceConfig  # noqa: E402

TARGET = Path("data/traits/structure/metal_site/metal-binding-site.yaml")
EXISTING = (
    "ug-evidence:104649c1068f6288a583f9bb8840cb7cc121267c9786ecea9faef74df1489604",
    "ug-evidence:ca35351f3084c4827fc583b5131f23463bac48441b97a1f966b2b0f305999475",
)
EVIDENCE = "occurrence_evidence.jsonl.d"
BINDINGS = "qualified_record_bindings.jsonl.d"


def installed_row(name, evidence_id):
    shard = REPO / "data/grounding" / name / layout.shard_name(evidence_id)
    with shard.open() as handle:
        (row,) = (r for line in handle if (r := json.loads(line))["evidence_id"] == evidence_id)
    return row


def write_shards(directory, name, rows):
    path = directory / name
    text = "".join(layout.canonical_line(r) for r in sorted(rows, key=lambda r: r["evidence_id"]))
    for target, raw in layout.plan_sharded_write(path, text):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)


@pytest.mark.skipif(
    not os.environ.get("PDXK_NATIVE_SOURCE_ROOT"), reason="private PDXK inputs required"
)
def test_bound_installed_release_combinations(tmp_path, monkeypatch, pdxk_preinstallation_record):
    checkout = tmp_path.resolve() / "private-checkout"
    sources = Path(os.environ["PDXK_NATIVE_SOURCE_ROOT"]).absolute()
    receipts = checkout / "private-receipts"
    receipts.mkdir(parents=True)
    evidence = [installed_row(EVIDENCE, key) for key in EXISTING]
    bindings = [installed_row(BINDINGS, key) for key in EXISTING]
    assert {r["trait_id"] for r in evidence} == {"PANTHER:PTHR10534", "CDD:cd01173"}
    assert {r["evidence_source"] for r in evidence} == {"InterPro"}
    old_traits = [Path(b["record_path"]) for b in bindings]
    for relpath in old_traits:
        path = checkout / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / relpath, path)
    target = checkout / TARGET
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(pdxk_preinstallation_record)

    stage_path = checkout / "reports/uniprot-grounding/pdxk-site-canary"
    monkeypatch.setattr(stage, "STAGE", stage_path)
    monkeypatch.setattr(grounding, "REPO_ROOT", checkout)
    monkeypatch.setattr(grounding, "DEFAULT_TRAITS", checkout / "data/traits")
    monkeypatch.setattr(stage.fetch, "REPO_ROOT", checkout)
    monkeypatch.setattr(stage.fetch, "DEFAULT_OUT_DIR", stage_path.parent)
    assert (
        stage.main(
            ["--evidence-dir", str(sources), "--pdxk-receipt-root", str(receipts), "--apply"]
        )
        == 0
    )
    row = json.loads((stage_path / "resolved.jsonl").read_bytes())
    new_evidence = json.loads((stage_path / "qualified-evidence.jsonl").read_bytes())
    new_ref = json.loads((stage_path / "qualified-proteins.jsonl").read_bytes())
    assert row["qualification_status"] == "QUALIFIED"
    assert row["trait_occurrence"]["source_evidence_id"] == new_evidence["evidence_id"]
    stage_path.rename(checkout / "completed-stage")

    with (REPO / "data/grounding/protein_registry.jsonl").open() as handle:
        (old_ref,) = (
            r for line in handle if (r := json.loads(line))["protein_id"] == stage.PROTEIN
        )
    assert (old_ref["uniprot_release"], new_ref["uniprot_release"]) == ("2026_03", "2026_04")
    assert old_ref["sequence_sha256"] == new_ref["sequence_sha256"]

    # Exercise the normal example, content-gate projection, and binding constructors only on copies.
    prior_text = target.read_text()
    prior = yaml.safe_load(prior_text)
    installed, changed = grounding._install_example(prior, row)
    assert changed
    rendered = grounding._replace_examples_block(prior_text, installed)
    target.write_text(rendered)
    (representation,) = yaml.safe_load(rendered)["structural_geometry_representations"]
    assert representation == yaml.safe_load(prior_text)["structural_geometry_representations"][0]
    assert representation["structure_ref"] == "PDB:2CBA"
    assert row["trait_occurrence"]["structure_id"] == "PDB:4en4"
    config = SourceConfig()
    projection, findings = grounding._content_gate_projection(
        RecordContentGate([installed], config), installed, row, config
    )
    assert not [finding for finding in findings if finding.severity == grounding.CONTENT_GATE_HARD]
    new_binding = grounding._qualified_record_binding(
        evidence_id=new_evidence["evidence_id"],
        candidate_id=row["candidate_id"],
        trait_id=row["trait_id"],
        record_path=target,
        record_sha256=grounding._text_digest(rendered),
        content_gate_projection=projection,
    )

    for name, erows, brows in [
        ("old", evidence, bindings),
        ("new", [new_evidence], [new_binding]),
        ("combined", [*evidence, new_evidence], [*bindings, new_binding]),
    ]:
        write_shards(checkout / name, EVIDENCE, erows)
        write_shards(checkout / name, BINDINGS, brows)
    for name, rows in [("old", [old_ref]), ("new", [new_ref]), ("mixed", [old_ref, new_ref])]:
        (checkout / (name + ".jsonl")).write_text("".join(layout.canonical_line(r) for r in rows))

    # Its root is resolved from __file__. The copied CLI verifies bindings against the copied
    # installed YAML and obtains shared Python dependencies through the original scripts path.
    validator = checkout / "scripts/validate_uniprot_grounding.py"
    validator.parent.mkdir()
    shutil.copyfile(REPO / "scripts/validate_uniprot_grounding.py", validator)
    commands = {}

    def validate(name, traits, generation, references, *, roots=False):
        report = checkout / (name + ".tsv")
        args = [
            sys.executable,
            str(validator),
            *map(str, traits),
            "--registry",
            references + ".jsonl",
            "--evidence-registry",
            str(Path(generation) / EVIDENCE),
            "--qualified-record-bindings",
            str(Path(generation) / BINDINGS),
            "--out",
            str(report),
        ]
        if roots:
            args.extend(["--pdxk-source-root", str(sources), "--pdxk-receipt-root", str(receipts)])
        result = subprocess.run(
            args,
            cwd=checkout,
            env={**os.environ, "PYTHONPATH": str(REPO / "scripts")},
            capture_output=True,
            text=True,
            check=False,
        )
        assert report.is_file(), result.stderr
        with report.open() as handle:
            findings = list(csv.DictReader(handle, delimiter="\t"))
        commands[name] = {
            "argv": args,
            "cwd": str(checkout),
            "returncode": result.returncode,
            "findings": findings,
            "stderr": result.stderr,
        }
        (checkout / "commands.json").write_text(json.dumps(commands, indent=2) + "\n")
        assert result.returncode == bool(findings), result.stderr
        return findings

    assert not validate("existing-two", old_traits, "old", "old")
    assert not validate("receipt-only", [TARGET], "new", "new", roots=True)
    no_roots = validate("receipt-without-roots", [TARGET], "new", "new")
    assert {f["code"] for f in no_roots} == {
        "metalpdb_provider_receipt_required",
        "binding_extra_evidence",
        "binding_unknown_evidence_id",
        "unknown_source_evidence",
    }
    all_traits = [*old_traits, TARGET]
    previous = validate("combined-old-reference", all_traits, "combined", "old", roots=True)
    assert {f["code"] for f in previous} == {
        "metalpdb_provider_receipt_required",
        "binding_extra_evidence",
        "binding_unknown_evidence_id",
        "unknown_source_evidence",
        "uniprot_release_mismatch",
    }
    current = validate("combined-new-reference", all_traits, "combined", "new", roots=True)
    # Moving the old occurrences to the newer registry invalidates each original
    # release-dependent candidate ID as well as the occurrence's UniProt release.
    assert sorted((f["trait_id"], f["code"]) for f in current) == [
        (trait, code)
        for trait in ("CDD:cd01173", "PANTHER:PTHR10534")
        for code in ("binding_candidate_identity_mismatch", "uniprot_release_mismatch")
    ]
    mixed = validate("combined-duplicate-reference", all_traits, "combined", "mixed", roots=True)
    assert {f["code"] for f in mixed} == {f["code"] for f in previous} | {"duplicate_registry_key"}
    for record in old_traits:
        assert (checkout / record).read_bytes() == (REPO / record).read_bytes()
