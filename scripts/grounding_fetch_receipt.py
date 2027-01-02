"""Check grounding source files and their fetch receipts."""

import hashlib
from pathlib import Path

_REQUIRED = {"bytes", "destination", "fetched_at", "requested_url", "resolved_url", "sha256"}
_HEADERS = {"content_type", "etag", "last_modified"}


def valid_receipt_fields(receipt: object) -> bool:
    if not isinstance(receipt, dict) or not _REQUIRED <= receipt.keys() <= _REQUIRED | _HEADERS:
        return False
    return all(isinstance(receipt[key], str) and receipt[key].strip()
               for key in _HEADERS.intersection(receipt))


def file_sha256(path: Path) -> str:
    """Stream even full exports on every supported Python version."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()
