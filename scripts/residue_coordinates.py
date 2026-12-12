"""1-based UniProt feature coordinates shared by the frame and its consumers."""

from __future__ import annotations

FRAME_FEATURE_SCHEMA = 2


def supported_frame_feature_schema(meta: dict) -> bool:
    """Unmarked v1 uses triples. V2 can mix retained triples and explicit bond rows."""
    version = meta.get("feature_schema_version", 1)
    return type(version) is int and version in (1, FRAME_FEATURE_SCHEMA)


def is_disulfide(feature_type: str | None) -> bool:
    """Recognize the UniProt JSON label, flat-file keyword or routed category."""
    return feature_type in ("Disulfide bond", "DISULFID", "STRUCT_DISULFIDE")


def feature_coordinates(start: int, end: int, disulfide: bool) -> dict:
    """Project validated bounds, retaining both partners in one bond feature."""
    if disulfide:
        return {"residue_positions": [start] if start == end else [start, end]}
    return {"start": start, "end": end}


def bounds_error(start, end, sequence_length: int | None) -> str | None:
    """Explain why 1-based inclusive bounds cannot be used on this sequence."""
    if type(start) is not int or type(end) is not int:
        return "both bounds must be integers"
    if start < 1 or end < 1:
        return "both bounds must be positive"
    if start > end:
        return "reversed bounds"
    if sequence_length is not None and end > sequence_length:
        return f"end exceeds sequence length {sequence_length}"
    return None


def exact_location(location: dict, sequence_length: int | None = None) -> tuple[int, int] | None:
    """Read exact coordinates on the canonical sequence from a UniProt JSON feature."""
    if not isinstance(location, dict) or location.get("sequence") is not None:
        return None
    start, end = location.get("start"), location.get("end")
    if not all(isinstance(bound, dict) and bound.get("modifier", "EXACT") == "EXACT"
               for bound in (start, end)):
        return None
    first, last = start.get("value"), end.get("value")
    return (first, last) if bounds_error(first, last, sequence_length) is None else None


def frame_feature(row, sequence_length: int | None = None) -> dict | None:
    """Decode a new bond row or a historical [start, end, category] feature.

    Old disulfide triples preserve the pair, though the original frame did not
    retain UniProt's location modifiers. Decoding never confers source evidence.
    """
    if isinstance(row, list) and len(row) >= 3:
        # The inventory reader accepts trailing columns after the category.
        start, end, category = row[:3]
    elif isinstance(row, dict) and row.get("trait_category") == "STRUCT_DISULFIDE":
        positions = row.get("residue_positions")
        if not isinstance(positions, list) or len(positions) not in (1, 2):
            return None
        start, end, category = positions[0], positions[-1], row["trait_category"]
    else:
        return None
    if not isinstance(category, str) or bounds_error(start, end, sequence_length):
        return None
    return {"trait_category": category, **feature_coordinates(start, end, is_disulfide(category))}
