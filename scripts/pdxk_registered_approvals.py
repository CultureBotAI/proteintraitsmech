"""Independently approved PDXK decision metadata for the original selected resolutions."""

# Key by (selected candidate ID, resolution digest). Register only decision
# APPROVED, reviewer, reviewed_at and the verified ledger_sha256 and row_sha256.
# Free-text notes and provider-derived reviewer columns stay in the original TSV.
REGISTERED_APPROVALS: dict[tuple[str, str], dict[str, str]] = {}
