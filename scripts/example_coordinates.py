"""Derive example coordinate availability from validated record-specific evidence."""

from collections.abc import Iterator, Mapping


def localized_occurrences(example: Mapping, trait_id: str) -> Iterator[Mapping]:
    """Ignore generic protein features and claims for another trait or carrier.

    The grounding validator separately checks bounds, frame, identity and evidence.
    Never infer a span from the protein length, even for a qualified association.
    """
    protein = example.get("protein_id")
    occurrences = example.get("trait_occurrences")
    if (example.get("qualification_status") != "QUALIFIED" or not trait_id
            or not protein or not isinstance(occurrences, list)):
        return
    for occ in occurrences:
        if (isinstance(occ, Mapping) and occ.get("qualification_status") == "QUALIFIED"
                and occ.get("trait_id") == trait_id and occ.get("protein_id") == protein
                and occ.get("scope") == "LOCALIZED"
                and (occ.get("intervals") or occ.get("residue_positions"))):
            yield occ


def coordinate_status(example: Mapping, trait_id: str) -> str:
    """Summarize available locations without trusting the optional stored label."""
    if any(localized_occurrences(example, trait_id)):
        return "WITH_COORDINATES"
    return "WITHOUT_COORDINATES"
