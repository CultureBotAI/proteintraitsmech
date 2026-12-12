"""Contract tests for the independent table of sequence-inferred Pfam domains."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pfam_isa_occurrence import make_occurrence, validate_occurrence  # noqa: E402


# Artificial manifest and model digests for shape and identity tests.
FIELDS = {
    "trait_id": "Pfam:PF00113", "model_accession": "PF00113.29", "model_sha256": "1" * 64,
    "mapping_sha256": "2" * 64, "protein_id": "UniProtKB:P00001", "uniprot_release": "2026_03",
    "sequence_version": 2, "sequence_length": 50, "sequence_sha256": "3" * 64,
    "start": 2, "end": 9,
}


def test_pfam_occurrence_is_content_addressed_and_replayable():
    first = make_occurrence(**FIELDS)
    payload = {key: value for key, value in first.items() if key != "occurrence_id"}
    encoded = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    assert first["occurrence_id"] == "ptm-isa:" + hashlib.sha256(encoded).hexdigest()
    assert first["evidence_class"] == "ISA"
    assert first["coordinate_frame"] == "UNIPROT_CANONICAL"
    assert first["intervals"] == [{"start": 2, "end": 9}]
    assert first == make_occurrence(**dict(reversed(list(FIELDS.items()))))
    validate_occurrence(json.loads(json.dumps(first)))


@pytest.mark.parametrize("change", [
    {"protein_id": "UniProtKB:P00002"},   # identical sequence, distinct accession
    {"sequence_sha256": "4" * 64}, {"sequence_version": 3}, {"uniprot_release": "2026_04"},
    {"mapping_sha256": "5" * 64}, {"model_accession": "PF00113.30"}, {"model_sha256": "6" * 64},
    {"start": 32, "end": 39},  # separate copy of the same aligned domain
])
def test_changed_source_identity_or_copy_has_its_own_occurrence(change):
    assert make_occurrence(**(FIELDS | change))["occurrence_id"] != make_occurrence(**FIELDS)["occurrence_id"]


@pytest.mark.parametrize("change", [
    {"start": 9, "end": 2}, {"start": 0}, {"end": 51}, {"start": 2.0}, {"end": True},
    {"sequence_length": 50.0}, {"sequence_version": False}, {"protein_id": "UniProtKB:P00001-2"},
    {"model_accession": "PF00113"}, {"trait_id": "Pfam:PF03952"}, {"trait_id": "Pfam:PF00001"},
    {"sequence_sha256": "z" * 64}, {"mapping_sha256": "3" * 64 + "\n"},
])
def test_invalid_coordinates_and_method_identity_fail_closed(change):
    with pytest.raises(ValueError):
        make_occurrence(**(FIELDS | change))


@pytest.mark.parametrize("change", [
    {"run_id": "unbound"}, {"model_sha256": "9" * 64}, {"evidence_class": "EXP"},
    {"intervals": [{"start": 2, "end": 9, "site": "claimed"}]}, {"intervals": []},
    {"intervals": [{"start": 2, "end": 9}, {"start": 32, "end": 39}]},
])
def test_persisted_row_checks_closed_schema_and_replays_identity(change):
    row = deepcopy(make_occurrence(**FIELDS))
    row.update(change)
    with pytest.raises(ValueError):
        validate_occurrence(row)
