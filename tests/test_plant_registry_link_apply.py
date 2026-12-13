"""Boundaries of the #1569 batch identity-only writer."""

import csv
import hashlib
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from plant_registry_link_apply import PIN_FIELDS, apply_eligible  # noqa: E402


def original_row(tmp_path):
    manifest = ROOT / "data/methods/plant-photosynthesis-registry-cohort.tsv"
    with manifest.open() as stream:
        row = next(csv.DictReader(stream, delimiter="\t"))
    path = tmp_path / row["record_path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    original = (ROOT / row["record_path"]).read_bytes()
    # Keep this fixture usable after the actual cohort has landed.
    lines = original.decode().splitlines(keepends=True)
    marker = lines.index(f"  - protein_id: {row['protein_id']}\n")
    while any(lines[marker + 1].startswith(f"    {key}:") for key in PIN_FIELDS):
        del lines[marker + 1]
    before = "".join(lines).encode()
    path.write_bytes(before)
    row.update(status="eligible", record_sha256=hashlib.sha256(before).hexdigest(),
               pins={"uniprot_release": "2026_03", "sequence_version": 1, "sequence_sha256": "a" * 64})
    return row, path, before


def test_write_adds_only_identity_and_skips_held_or_complete(tmp_path):
    row, path, before = original_row(tmp_path)
    receipt = apply_eligible([{"status": "held"}, row, {"status": "already_linked"}], tmp_path)
    after = yaml.safe_load(path.read_bytes())
    example, = [item for item in after["canonical_examples"] if item["protein_id"] == row["protein_id"]]
    assert {k: example.pop(k) for k in PIN_FIELDS} == row["pins"]
    assert after == yaml.safe_load(before)
    assert receipt["count"] == 1
    assert receipt["rows"][0]["record_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()


def test_stale_record_or_duplicate_prevents_earlier_writes(tmp_path):
    row, path, before = original_row(tmp_path)
    with pytest.raises(ValueError, match="repeated record"):
        apply_eligible([row, row], tmp_path)
    assert path.read_bytes() == before
    path.write_bytes(before + b"\n")
    with pytest.raises(ValueError, match="changed after verification"):
        apply_eligible([row], tmp_path)
    assert path.read_bytes() == before + b"\n"
