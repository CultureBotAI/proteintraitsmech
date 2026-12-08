"""Verify the original PDXK curator decision for #858 and PR #1415 (2026-12-08).

Inputs are the native resolved JSONL, private approved TSV and its independent
SHA-256. Output is JSON containing only the public registration fields.
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from qualifying_resolution import (  # noqa: E402
    NATIVE_RESOLUTION_SHA256,
    _pinned_resolution,
    _read_approval,
    selected_approval_receipt,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolved", required=True, type=Path)
    parser.add_argument("--approved", required=True, type=Path)
    parser.add_argument("--approved-sha256", required=True)
    args = parser.parse_args()

    try:
        selected = _pinned_resolution(args.resolved, NATIVE_RESOLUTION_SHA256)
        receipt = selected_approval_receipt(args.approved, args.approved_sha256, selected)
        # Authenticate this read against the same pin before exposing decision metadata.
        row = _read_approval(args.approved.read_bytes(), args.approved_sha256)
        registration = {
            "candidate_id": selected["candidate_id"],
            "resolution_digest": selected["resolution_digest"],
            "reviewer": row["reviewer"],
            "reviewed_at": row["reviewed_at"],
            "decision": row["decision"],
            "ledger_sha256": receipt["ledger_sha256"],
            "row_sha256": receipt["row_sha256"],
        }
    except Exception:
        # Parser and verifier exceptions can include private source values.
        print("Native PDXK approval verification failed.", file=sys.stderr)
        return 1

    print(json.dumps(registration, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
