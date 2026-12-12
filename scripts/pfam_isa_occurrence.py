"""Construct and check content-addressed Pfam ISA occurrences on canonical targets."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

from jsonschema.validators import validator_for
from linkml.generators.jsonschemagen import JsonSchemaGenerator

from validate_sfld_hmmsearch_receipt import value_sha256


SCHEMA = Path(__file__).resolve().parents[1] / "src/proteintraitsmech/schema/isa_occurrence.yaml"


@lru_cache(maxsize=1)
def _validator():
    """Compile the closed LinkML contract once per scanner process."""
    schema = json.loads(JsonSchemaGenerator(
        str(SCHEMA), not_closed=False, include_null=False
    ).serialize())
    cls = validator_for(schema)
    cls.check_schema(schema)
    return cls(schema)


def _occurrence_id(payload: dict) -> str:
    return "ptm-isa:" + value_sha256(payload)


def validate_occurrence(row: dict) -> None:
    """Validate a normalized row. Source bindings are replayed by the scan verifier."""
    error = next(_validator().iter_errors(row), None)
    if error is not None:
        raise ValueError(f"ISA occurrence {error.json_path}: {error.message}")

    # JSON Schema considers 1.0 an integer. Sequence versions and coordinates in
    # persisted JSON use integer tokens, as do the release manifest and domain table.
    start = row["intervals"][0]["start"]
    end = row["intervals"][0]["end"]
    length = row["sequence_length"]
    if any(type(n) is not int for n in (start, end, length, row["sequence_version"])):
        raise ValueError("ISA occurrence requires integer coordinates, length and sequence_version")
    if not 1 <= start <= end <= length:
        raise ValueError(f"ISA target alignment {start}..{end} exceeds ordered bounds 1..{length}")
    if row["trait_id"] != "Pfam:" + row["model_accession"].split(".")[0]:
        raise ValueError("ISA trait_id differs from the query model")
    if any(isinstance(value, str) and value.endswith("\n") for value in row.values()):
        # JSON Schema's '$' also matches just before a terminal newline.
        raise ValueError("ISA identity fields must not include a trailing newline")
    payload = {key: value for key, value in row.items() if key != "occurrence_id"}
    if row["occurrence_id"] != _occurrence_id(payload):
        raise ValueError("ISA occurrence_id differs from the canonical identity digest")


def make_occurrence(
    *,
    trait_id: str,
    mapping_sha256: str,
    model_accession: str,
    model_sha256: str,
    protein_id: str,
    uniprot_release: str,
    sequence_version: int,
    sequence_sha256: str,
    sequence_length: int,
    start: int,
    end: int,
) -> dict:
    """Build one occurrence per native alignment, including separate partial spans of a family model."""
    payload = {
        "evidence_class": "ISA",
        "trait_id": trait_id,
        "mapping_sha256": mapping_sha256,
        "model_accession": model_accession,
        "model_sha256": model_sha256,
        "protein_id": protein_id,
        "uniprot_release": uniprot_release,
        "sequence_version": sequence_version,
        "sequence_sha256": sequence_sha256,
        "sequence_length": sequence_length,
        "coordinate_frame": "UNIPROT_CANONICAL",
        "intervals": [{"start": start, "end": end}],
    }
    row = {"occurrence_id": _occurrence_id(payload), **payload}
    validate_occurrence(row)
    return row
