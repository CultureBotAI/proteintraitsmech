"""Check that the #1569 RuBisCO replay refuses mismatched historical examples."""

from datetime import date
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
import verify_plant_sequence_links as pilot  # noqa: E402


@pytest.mark.parametrize("change", [
    {"taxon_id": "NCBITaxon:9606"},
    {"fetched_at": "2000-01-01"},
    {"fetched_at": "2026-12-13"},
    {"qualification_status": "QUALIFIED"},
    {"features": [{"start": 1, "end": 2}]},
    {"sequence_version": 3},
])
@pytest.mark.parametrize("trait", ["InterPro:IPR024680", "InterPro:IPR036099"])
def test_unlinked_checks_reject_changed_example(change, trait):
    protein, path = pilot.PILOTS[trait]
    record = yaml.safe_load(path.read_text())
    example = next(item for item in record["canonical_examples"] if item["protein_id"] == protein)
    for field in ("uniprot_release", "sequence_sha256", "sequence_version"):
        example.pop(field, None)
    reference = example.copy()
    profile = {"traits": example["family_classifications"], "length": example["sequence_length"],
               "name": example["protein_label"], "taxon": example["taxon_id"],
               "taxon_label": example["taxon_label"], "reviewed": example["reviewed"]}
    entry = SimpleNamespace(family_curies=profile["traits"])
    date_of_version = date(2003, 1, 10)
    assert pilot.verify(record, path, "unlinked", reference, profile, entry, date_of_version)["state"] == "unlinked"
    example.update(change)
    with pytest.raises(ValueError):
        pilot.verify(record, path, "unlinked", reference, profile, entry, date_of_version)
