"""Apply the strict census to a plant trait and its registry references for #1604, 2026-12-12."""

import hashlib
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validate_uniprot_grounding import SEQUENCE_RE, _validate_qualified_example  # noqa: E402


def _typed_snapshot(example):
    """Reject numeric aliases such as true for sequence version 1."""
    return (all(key not in example or (type(example[key]) is int and example[key] > 0)
                for key in ("sequence_length", "sequence_version"))
            and ("reviewed" not in example or type(example["reviewed"]) is bool))


def sequence_backed(record, path, references):
    """Use the strict canonical gap census from #1569, across every example of the trait."""
    backed = False
    for index, example in enumerate(record.get("canonical_examples") or []):
        protein = example.get("protein_id")
        reference = references.get(protein)
        sequence = example.get("sequence")
        if not _typed_snapshot(example):
            if example.get("qualification_status") == "QUALIFIED":
                raise ValueError(f"{path}: invalid qualified example {index}: malformed sequence metadata")
            continue
        if (isinstance(sequence, str) and SEQUENCE_RE.fullmatch(sequence)
                and ("sequence_length" not in example or example["sequence_length"] == len(sequence))
                and ("sequence_sha256" not in example
                     or example["sequence_sha256"] == hashlib.sha256(sequence.encode("ascii")).hexdigest())):
            backed = True
        if example.get("qualification_status") == "QUALIFIED":
            findings = _validate_qualified_example(example, record=record, reference=reference,
                                                   file=str(path), example_index=index)
            if findings:
                raise ValueError(f"{path}: invalid qualified example {index}: {findings[0].code}")
            identity = {"qualification_status": "QUALIFIED", "trait_id": record["identifier"],
                        "protein_id": protein, "sequence_sha256": reference["sequence_sha256"]}
            if any(not isinstance(occ, dict) or any(occ.get(k) != v for k, v in identity.items())
                   for occ in example["trait_occurrences"]):
                raise ValueError(f"{path}: qualified occurrence identity mismatch in example {index}")
            backed = True
        elif (reference and _typed_snapshot(reference) and all(example.get(k) == reference[k]
                                for k in ("uniprot_release", "sequence_sha256", "sequence_length"))
              and ("sequence_version" not in example or example["sequence_version"] == reference.get("sequence_version"))
              and ("sequence" not in example or sequence == reference["sequence"])):
            backed = True
    return backed
