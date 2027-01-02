"""Check the six fixed fields and optional response headers from fetch_source.py."""

_REQUIRED = {"bytes", "destination", "fetched_at", "requested_url", "resolved_url", "sha256"}
_HEADERS = {"content_type", "etag", "last_modified"}


def valid_receipt_fields(receipt: object) -> bool:
    if not isinstance(receipt, dict) or not _REQUIRED <= receipt.keys() <= _REQUIRED | _HEADERS:
        return False
    return all(isinstance(receipt[key], str) and receipt[key].strip()
               for key in _HEADERS.intersection(receipt))
