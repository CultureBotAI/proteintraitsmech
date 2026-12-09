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
    assert validate_protein_reference(row, path=path, line=1) == []
    assert hashlib.sha256(raw).hexdigest() == provenance["projected_registry_sha256"]
    assert provenance["projected_registry_sha256"] == (
        "fe351fae6409cad672556a887719b0b7e25a5e98059493131b3cf222ce704d44"
    )
    assert provenance["fetch_receipt_sha256"] == source.FETCH_RECEIPT_SHA256
    for key in ("protein_id", "uniprot_release", "sequence_version", "sequence_sha256"):
        assert row[key] == provenance[key]


def test_different_valid_fetch_generation_cannot_supply_control(tmp_path, monkeypatch):
    monkeypatch.setattr(
        source, "verify_fetch_receipt", lambda **_: SimpleNamespace(receipt_sha256="0" * 64)
    )
    output = tmp_path / "control"
    with pytest.raises(ValueError, match="existing-example-network-002"):
        source.project_control(tmp_path / "plan", tmp_path / "receipt", output)
    assert not output.exists()
