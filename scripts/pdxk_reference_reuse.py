"""Exact public PDXK release and selected-resolution checks for issue #821."""

from __future__ import annotations

import hashlib
import json

# SHA-256 of the canonical JSON of the installed 2026_03 O00764 registry row.
INSTALLED_REFERENCE_SHA256 = "c41bafc06f3b64245fa720c805e47249240ea4392442441af5945d695cedde25"


def is_public_claim(row: dict) -> bool:
    from pdxk_public_site import MANIFEST_SHA256, PROTEIN, PROVIDER_SOURCE, TRAIT

    return (
        row.get("provider_source") == PROVIDER_SOURCE
        or row.get("provider_entry_sha256") == MANIFEST_SHA256
        or (
            (
                row.get("mapping_method") == "UNIPROT_FEATURE"
                or row.get("evidence_source") == "UniProtKB"
            )
            and row.get("protein_id") == PROTEIN
            and TRAIT in (row.get("trait_id"), row.get("source_trait_id"))
        )
    )


def check_reference(native: dict, effective: dict) -> None:
    """Keep the official 2026_04 observation intact when installed under the pinned 03 row."""
    if native.get("uniprot_release") != "2026_04" or native.get("protein_id") != "UniProtKB:O00764":
        raise ValueError("expected the native 2026_04 human PDXK reference")
    from build_ecod_sifts_candidates import canonical_json

    encoded = canonical_json(effective)
    if canonical_json(native) == encoded:
        return
    if hashlib.sha256(encoded.encode()).hexdigest() != INSTALLED_REFERENCE_SHA256 or canonical_json(
        dict(effective, uniprot_release=native["uniprot_release"])
    ) != canonical_json(native):
        raise ValueError("PDXK release reuse requires the exact installed 2026_03 reference")


def verify_public(evidence: dict, reference: dict) -> dict:
    from pdxk_public_site import public_reference, verify_public_evidence

    native = public_reference()
    check_reference(native, reference)
    verify_public_evidence(evidence, native)
    return native


def native_reference_for(evidence: dict) -> dict:
    if is_public_claim(evidence):
        from pdxk_public_site import public_reference

        return public_reference()
    from pdxk_verified_receipt import PROVIDER_SOURCE_PREFIX

    if not str(evidence.get("provider_source") or "").startswith(PROVIDER_SOURCE_PREFIX):
        raise ValueError("expected the PDXK public feature or native MetalPDB receipt")
    from pdxk_fetch_generation import CAPTURE_DIR, _capture_bundle
    from ground_uniprot_examples import _staged_reference

    return _staged_reference(json.loads(_capture_bundle(CAPTURE_DIR)["fetched-protein.jsonl"].raw))


def verify_released_native(evidence: dict, reference: dict, ledger) -> None:
    """Match the installed row to the reviewed, byte-pinned native selection."""
    from pdxk_fixture_promotion import verify_registered_redistribution
    from qualifying_resolution import RELEASED_NATIVE_RESOLUTION, verify_selected_resolution_ledger

    if reference.get("uniprot_release") != "2026_03":
        raise ValueError("expected the installed PDXK reference for released evidence")
    native = native_reference_for(evidence)
    check_reference(native, reference)
    selected = verify_selected_resolution_ledger(
        ledger or RELEASED_NATIVE_RESOLUTION, evidence=evidence, native_reference=native
    )
    verify_registered_redistribution(selected)


def verify_private(
    evidence, reference, *, source_root, receipt_root, binding_resolution_ledger=None
):
    from pdxk_verified_receipt import verify_evidence

    native = reference
    if reference.get("uniprot_release") != "2026_04":
        if binding_resolution_ledger is None:
            raise ValueError(
                "installed PDXK reference reuse requires its selected resolution ledger"
            )
        from qualifying_resolution import verify_selected_resolution_ledger

        native = native_reference_for(evidence)
        check_reference(native, reference)
        verify_selected_resolution_ledger(
            binding_resolution_ledger, evidence=evidence, native_reference=native
        )
    verify_evidence(evidence, reference=native, source_root=source_root, receipt_root=receipt_root)
