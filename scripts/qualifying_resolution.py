"""Authenticate the two original, unadjudicated PDXK resolver generations (#858)."""

import csv
from datetime import date
import hashlib
import io
import json
import re
from pathlib import Path

from pdxk_registered_approvals import REGISTERED_APPROVALS


# These are complete native resolved.jsonl images, each containing one 2026_04 row.
# Neither a binding's claimed digest nor the file name establishes this trust anchor.
NATIVE_RESOLUTION_SHA256 = "12c850a59411a05c91a20487f7badfd577f07a3de259dca14bc0d56d45d98732"
RELEASED_NATIVE_RESOLUTION = Path(__file__).resolve().parents[1] / (
    "data/grounding_snapshots/pdxk-4en4/reviewed-native/resolved.jsonl"
)
PUBLIC_RESOLUTION_SHA256 = "ac362573a2e7fd401581441bf483b600dfe7ac8bbf84b2e9fb212736e784e3f2"

BINDING_V1_FIELDS = frozenset(
    {
        "schema_version",
        "evidence_id",
        "candidate_id",
        "trait_id",
        "record_path",
        "record_sha256",
        "content_gate_projection",
        "content_gate_digest",
    }
)
SELECTED_FIELDS = frozenset(
    {"selected_candidate_id", "selected_resolution_digest", "selected_approval"}
)


APPROVAL_DIGEST_FIELDS = frozenset({"ledger_sha256", "row_sha256"})
_DECISION_FIELDS = frozenset({"decision", "reviewer", "reviewed_at"})
_SHA256 = re.compile(r"[0-9a-f]{64}")


def validate_approval_commitment(value: dict) -> None:
    """The durable binding contains two hashes and no reviewable source material."""
    if (
        not isinstance(value, dict)
        or set(value) != APPROVAL_DIGEST_FIELDS
        or not all(isinstance(pin, str) and _SHA256.fullmatch(pin) for pin in value.values())
    ):
        raise ValueError(
            "selected approval must contain only whole-ledger and canonical-row SHA-256 values"
        )


def _registered_approval(selected):
    registration = REGISTERED_APPROVALS.get(
        (selected["candidate_id"], selected["resolution_digest"])
    )
    if registration is not None:
        if (
            not isinstance(registration, dict)
            or set(registration) != _DECISION_FIELDS | APPROVAL_DIGEST_FIELDS
            or registration["decision"] != "APPROVED"
            or not isinstance(registration["reviewer"], str)
            or not registration["reviewer"].strip()
            or not isinstance(registration["reviewed_at"], str)
            or date.fromisoformat(registration["reviewed_at"]).isoformat()
            != registration["reviewed_at"]
        ):
            raise ValueError("invalid independently registered PDXK approval decision")
        validate_approval_commitment({key: registration[key] for key in APPROVAL_DIGEST_FIELDS})
    return registration


def _read_approval(raw: bytes, sha256: str) -> dict:
    from ground_uniprot_examples import _REVIEW_COLUMNS, _REVIEW_RESIDUE_COLUMNS

    if hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError("selected approval ledger SHA-256 does not match its independent pin")
    try:
        rows = list(
            csv.DictReader(
                io.StringIO(raw.decode("utf-8"), newline=""), delimiter="\t", strict=True
            )
        )
    except csv.Error as exc:
        raise ValueError(f"invalid selected approval TSV: {exc}") from exc
    if len(rows) != 1:
        raise ValueError("selected PDXK approval requires exactly one original review row")
    (row,) = rows
    columns = set(_REVIEW_COLUMNS)
    if set(row) not in (columns, columns - _REVIEW_RESIDUE_COLUMNS) or any(v is None for v in row.values()):
        raise ValueError("selected approval ledger lacks the complete native review row")
    return row


def _verified_approval(raw, sha256, row, selected):
    from ground_uniprot_examples import _value_digest
    from pdxk_fixture_promotion import verify_review

    verify_review(selected, row, raw)
    receipt = {"ledger_sha256": sha256, "row_sha256": _value_digest(row)}
    registration = _registered_approval(selected)
    if registration is not None and registration != {
        **receipt,
        **{key: row[key] for key in _DECISION_FIELDS},
    }:
        raise ValueError(
            "explicit approval differs from the independently registered PDXK decision"
        )
    return receipt


def selected_approval_receipt(
    path: Path | None, sha256: str | None, selected: dict, *, native_ledger: Path | None = None
) -> dict:
    """Verify an explicit approval and its pin, or replay the independently registered decision."""
    from ground_uniprot_examples import _canonical_json

    # Both selected generations use this exact canonical JSONL serialization.
    generation = hashlib.sha256((_canonical_json(selected) + "\n").encode()).hexdigest()
    if generation not in (NATIVE_RESOLUTION_SHA256, PUBLIC_RESOLUTION_SHA256):
        raise ValueError("selected approval does not identify a trusted original PDXK resolution")
    if (path is None) != (sha256 is None):
        raise ValueError(
            "selected approval ledger and independent SHA-256 must be supplied together"
        )
    if path is None:
        registration = _registered_approval(selected)
        if registration is None:
            raise ValueError(
                "original selected PDXK approval requires an independently pinned approved ledger"
            )
        # The authorized register attests these hashes for this exact selection.
        # The original TSV, including any private notes, need not be reproduced.
        return {key: registration[key] for key in APPROVAL_DIGEST_FIELDS}
    raw = path.read_bytes()
    row = _read_approval(raw, sha256)
    if native_ledger is not None and row["candidate_id"] != selected["candidate_id"]:
        # The caller validating a public row may also have a native installed row.
        # Authenticate its explicit review before replaying the public registration.
        from pdxk_public_site import PROVIDER_SOURCE

        if selected["grounding_evidence"]["provider_source"] != PROVIDER_SOURCE:
            raise ValueError("native approval override may only accompany a public binding")
        other = _pinned_resolution(native_ledger, NATIVE_RESOLUTION_SHA256)
        _verified_approval(raw, sha256, row, other)
        return selected_approval_receipt(None, None, selected)
    return _verified_approval(raw, sha256, row, selected)


def _pinned_resolution(path: Path, expected_sha256: str) -> dict:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("original resolution ledger SHA-256 does not match a trusted generation")
    return json.loads(raw)


def binding_fields(version):
    return BINDING_V1_FIELDS | SELECTED_FIELDS if version == 2 else BINDING_V1_FIELDS


def verify_selected_resolution_ledger(
    path: Path | None, *, evidence: dict, native_reference: dict
) -> dict:
    """Return the exact selected resolution, without implying curator approval."""
    from ground_uniprot_examples import (
        _canonical_json,
        _resolution_digest,
        _value_digest,
        derive_candidate_id,
    )

    from pdxk_public_site import PROVIDER_SOURCE

    public = evidence.get("provider_source") == PROVIDER_SOURCE
    released_native = path is None and not public
    if path is None:
        path = (
            Path(__file__).resolve().parents[1] / Path(PROVIDER_SOURCE).with_name("resolved.jsonl")
            if public
            else RELEASED_NATIVE_RESOLUTION
        )
    row = _pinned_resolution(path, PUBLIC_RESOLUTION_SHA256 if public else NATIVE_RESOLUTION_SHA256)
    if (
        row["qualification_status"] != "QUALIFIED"
        or row["reasons"]
        or row["candidate_id"] != derive_candidate_id(row)
        or row["resolution_digest"] != _resolution_digest(row)
        or row["protein_reference_sha256"] != _value_digest(native_reference)
        or row["uniprot_release"] != native_reference["uniprot_release"]
        or row["protein_id"] != native_reference["protein_id"]
        or _canonical_json(row["grounding_evidence"]) != _canonical_json(evidence)
        or row["trait_occurrence"]["source_evidence_id"] != evidence["evidence_id"]
    ):
        raise ValueError(
            "original resolution ledger disagrees with the native reference or evidence"
        )
    if released_native:
        from pdxk_fixture_promotion import verify_registered_redistribution

        verify_registered_redistribution(row)
    return row


def pdxk_binding_coordinates(
    binding, evidence, reference, *, ledger, approval_ledger, approval_sha256
):
    """Recover original producer coordinates without relying on a binding projection."""
    from ground_uniprot_examples import _compress_positions
    from pdxk_reference_reuse import check_reference, is_public_claim, native_reference_for
    from pdxk_verified_receipt import PROVIDER_SOURCE_PREFIX

    public = is_public_claim(evidence)
    private = str(evidence.get("provider_source") or "").startswith(PROVIDER_SOURCE_PREFIX)
    reused = binding.get("schema_version") == 2
    if not (public or private):
        if reused:
            raise ValueError("unsupported release-reuse binding")
        return None
    native = native_reference_for(evidence)
    check_reference(native, reference)
    if (native != reference) != reused:
        raise ValueError("PDXK binding version must distinguish original and reused references")
    intervals = _compress_positions(evidence["residue_positions"])
    if reused:
        row = verify_selected_resolution_ledger(
            None if public else ledger, evidence=evidence, native_reference=native
        )
        if (
            row["candidate_id"] != binding.get("selected_candidate_id")
            or row["resolution_digest"] != binding.get("selected_resolution_digest")
            or row["intervals"] != intervals
        ):
            raise ValueError(
                "binding disagrees with the independently verified selected resolution"
            )
        receipt = selected_approval_receipt(
            approval_ledger, approval_sha256, row, native_ledger=ledger if public else None
        )
        if receipt != binding.get("selected_approval"):
            raise ValueError(
                "binding differs from the independently authenticated selected approval row"
            )
        return intervals, row.get("sifts_mapping_id")

    if public:
        from pdxk_public_site import verify_public_evidence

        verify_public_evidence(evidence, native)
        return intervals, None
    # The native SIFTS producer ID includes its original 2026_03 anchor. The later
    # portable evidence omits that mapping ID. Bind this exact known pair to the
    # actual original 2026_04 resolver generation (first SHA-256 pin above).
    from pdxk_fetch_generation import CAPTURE_DIR, PLAN, _capture_bundle
    from validate_uniprot_grounding import compute_evidence_id

    (target,) = json.loads(_capture_bundle(CAPTURE_DIR)[PLAN].raw)["target_rows"]
    if (
        evidence.get("evidence_id")
        != "ug-evidence:72fba8beed277bd3df48073abb42ede3b6c92f568f937cce29622961967af456"
        or compute_evidence_id(evidence) != evidence["evidence_id"]
        or target["candidate_ids"] != [binding.get("candidate_id")]
        or target["protein_id"] != evidence["protein_id"]
        or target["trait_ids"] != [evidence["trait_id"]]
        or target["expected_sequence_sha256"] != evidence["sequence_sha256"]
        or target["expected_sequence_release"] != reference["uniprot_release"]
    ):
        raise ValueError("unknown native PDXK evidence for original producer mapping")
    return (
        intervals,
        "metalpdb-sifts-mapping:479ad2cfd48524962c636fa8f499e933e938bb4c7f3ebbfa7fc4b5d77c789a66",
    )
