"""Verify the strict #1604 census through the plant cohort selector entry point."""

import hashlib
import json
from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import select_plant_photosynthesis_registry_cohort as selector  # noqa: E402


ACCESSION = "UniProtKB:P56775"
DIGEST = hashlib.sha256(b"MFK").hexdigest()
TRAIT = "InterPro:IPR036099"
PATH = "data/traits/sequence/homologous_superfamily/interpro/cytochrome-b6-f-subunit-ipr036099.yaml"
REFERENCE = {"protein_id": ACCESSION, "uniprot_release": "2026_03", "sequence": "MFK",
             "sequence_length": 3, "sequence_sha256": DIGEST, "sequence_version": 1}


def select_with(monkeypatch, fields):
    carrier = {"protein_id": ACCESSION, "taxon_id": "NCBITaxon:3702", "source": "SWISSPROT_PROFILE"}
    record = {"identifier": TRAIT, "canonical_examples": [dict(carrier, **fields)]}

    def frozen_git(*args):
        if args[0] == "ls-tree":
            return PATH.encode()
        if args[-1].endswith("protein_registry.jsonl"):
            return json.dumps(REFERENCE).encode()
        assert args[-1] == f"{selector.BASE}:{PATH}"
        return yaml.safe_dump(record).encode()

    monkeypatch.setattr(selector, "git_output", frozen_git)
    return selector.select()


@pytest.mark.parametrize(("fields", "backed"), [
    ({"sequence": "MFK"}, True),
    ({"sequence": "123"}, False),
    ({"sequence": "MFK", "sequence_length": 30}, False),
    ({"sequence": "MFK", "sequence_sha256": "0" * 64}, False),
    ({"uniprot_release": "2026_03", "sequence_sha256": DIGEST, "sequence_length": 3}, True),
    ({"uniprot_release": "2026_03", "sequence_sha256": DIGEST, "sequence_version": 1, "sequence_length": 4}, False),
    ({"uniprot_release": "2026_03", "sequence_sha256": DIGEST, "sequence_version": 2, "sequence_length": 3}, False),
])
def test_selector_classifies_coverage(monkeypatch, fields, backed):
    rows, counts = select_with(monkeypatch, fields)
    assert counts["already_sequence_backed"] == int(backed)
    assert rows == ([] if backed else [(TRAIT, ACCESSION, PATH)])


def test_qualified_declaration_requires_valid_occurrence(monkeypatch):
    with pytest.raises(ValueError, match="invalid qualified example"):
        select_with(monkeypatch, {"qualification_status": "QUALIFIED"})
