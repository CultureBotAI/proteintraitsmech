"""Check the public control projection of the release-pinned ENO2 registry row."""

import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from adhoc import project_enolase_control_reference as source  # noqa: E402
from validate_uniprot_grounding import validate_protein_reference  # noqa: E402


def test_committed_eno2_row_preserves_the_verified_source_bytes():
    bundle = ROOT / "data/methods/enolase-eno2-reference"
    path = bundle / "protein_registry.jsonl"
    raw = path.read_bytes()
    row = json.loads(raw)
    provenance = json.loads((bundle / "provenance.json").read_bytes())
    # Complete JSON from an offline replay of the original network-002 generation (#1464).
    normalized = json.dumps(provenance, separators=(",", ":"), sort_keys=True) + "\n"
    assert hashlib.sha256(normalized.encode("utf-8")).hexdigest() == (
        "424532cf0463b3a6c84cf477ce76b871450091d1212a30c371a3c652d3ebb624"
    )
    assert validate_protein_reference(row, path=path, line=1) == []
    assert hashlib.sha256(raw).hexdigest() == provenance["projected_registry_sha256"]
    assert provenance["projected_registry_sha256"] == (
        "fe351fae6409cad672556a887719b0b7e25a5e98059493131b3cf222ce704d44"
    )
    assert provenance["fetch_receipt_sha256"] == source.FETCH_RECEIPT_SHA256
    for key in ("protein_id", "uniprot_release", "sequence_version", "sequence_sha256"):
        assert row[key] == provenance[key]


def test_projection_binds_the_selected_row_and_its_response(tmp_path, monkeypatch):
    eno2 = (ROOT / "data/methods/enolase-eno2-reference/protein_registry.jsonl").read_bytes()
    row = json.loads(eno2)
    other = dict(row, protein_id="UniProtKB:P00001", protein_label="Fixture protein")
    other_line = (json.dumps(other, separators=(",", ":"), sort_keys=True) + "\n").encode()
    registry = other_line + eno2
    registry_sha = hashlib.sha256(registry).hexdigest()
    plan_sha, receipt_sha, response_sha = "a" * 64, "b" * 64, "c" * 64
    verified = SimpleNamespace(
        protein_registry_jsonl_bytes=registry,
        output_sha256s={"protein_registry": registry_sha},
        request_plan_sha256=plan_sha,
        receipt_sha256=receipt_sha,
        request_plan={
            "requests": [
                {"request_id": "first", "protein_ids": [other["protein_id"]]},
                {"request_id": "second", "protein_ids": [row["protein_id"]]},
            ]
        },
        receipt={
            "batch_id": "test-generation",
            "acquisition_mode": "UNIPROT_REST",
            "response_rows": [
                {
                    "request_id": "first",
                    "response_body_sha256": "d" * 64,
                    "response_body_sha256_basis": "HTTP_RESPONSE_BODY_BYTES",
                },
                {
                    "request_id": "second",
                    "response_body_sha256": response_sha,
                    "response_body_sha256_basis": "HTTP_RESPONSE_BODY_BYTES",
                },
            ],
        },
    )
    plan, receipt, output = (tmp_path / name for name in ("plan", "receipt", "output"))

    def verify(*, receipt_path, request_plan_path):
        assert (receipt_path, request_plan_path) == (receipt, plan)
        return verified

    monkeypatch.setattr(source, "verify_fetch_receipt", verify)
    monkeypatch.setattr(source, "FETCH_RECEIPT_SHA256", receipt_sha)
    source.project_control(plan, receipt, output)

    assert (output / "protein_registry.jsonl").read_bytes() == eno2
    assert json.loads((output / "provenance.json").read_bytes()) == {
        "schema_version": 1,
        "protein_id": "UniProtKB:P09104",
        "uniprot_release": row["uniprot_release"],
        "sequence_version": row["sequence_version"],
        "sequence_sha256": row["sequence_sha256"],
        "acquisition_mode": "UNIPROT_REST",
        "source_batch": "test-generation",
        "request_plan_sha256": plan_sha,
        "fetch_receipt_sha256": receipt_sha,
        "response_body_sha256": response_sha,
        "response_body_sha256_basis": "HTTP_RESPONSE_BODY_BYTES",
        "source_registry_sha256": registry_sha,
        "source_registry_line": 2,
        "projected_registry_sha256": hashlib.sha256(eno2).hexdigest(),
    }


def test_different_valid_fetch_generation_cannot_supply_control(tmp_path, monkeypatch):
    monkeypatch.setattr(
        source, "verify_fetch_receipt", lambda **_: SimpleNamespace(receipt_sha256="0" * 64)
    )
    output = tmp_path / "control"
    with pytest.raises(ValueError, match="existing-example-network-002"):
        source.project_control(tmp_path / "plan", tmp_path / "receipt", output)
    assert not output.exists()
