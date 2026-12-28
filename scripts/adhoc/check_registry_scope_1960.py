"""PTM #1960, 2026-12-28. Cross-check original, scoped and continuation receipts.

Use --round and --reconciliation as for m5_registry_round_install.py.
Print aggregate audit counts to stdout. No writes or release decisions.
"""

import argparse
import json
from pathlib import Path

import m5_registry_round_install as original
from m5_registry_batch_qa import check, digest, serialized


def counts(rows):
    return dict(traits=len(rows), proteins=len({r["protein_id"] for r in rows}),
                siblings=sum(r["unchanged_siblings"] for r in rows))


def audit(reviewed, kept, extra):
    check(kept == [r for i, r in enumerate(reviewed, 1) if i not in original.HELD], "wrong subset")
    withheld = [reviewed[i - 1] for i in original.HELD]
    retained = kept + extra
    all_rows = reviewed + extra
    original.io.check_unique(all_rows, [])
    check({r["protein_id"] for r in withheld}.isdisjoint(r["protein_id"] for r in retained),
          "held carrier reused")
    return dict(original=counts(reviewed), withheld=counts(withheld), remaining=counts(kept),
                continuation=counts(extra), combined=counts(retained), scope="historic_preview_only",
                writes=0, approvals=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", type=Path, required=True)
    parser.add_argument("--reconciliation", type=Path, required=True)
    args = parser.parse_args()
    root = args.reconciliation.resolve()
    original_rows = original.inputs(args.round.resolve())
    remaining = original.screened(args)
    receipts = original.io.verify_manifest(root / "continuation/receipts",
                                            original.SCOPE["continuation/receipts/SHA256SUMS"])
    batch = json.loads(receipts["batch.json"])
    check(batch["writes"] == batch["approvals"] == batch["promotions"] == 0
          and len(batch["rows"]) == 37 and len(batch["skipped"]) == 38, "tail scope drift")
    result = audit(original_rows, remaining, batch["rows"])
    inspected = json.loads(original.io.read(root / "screened-all.json"))
    check(inspected == dict(mode="inspection_only", base=original.PREVIEW, writes=0,
                            checked=len(remaining), carriers=result["remaining"]["proteins"],
                            siblings=result["remaining"]["siblings"],
                            selection_sha256=digest(serialized(remaining))), "inspection drift")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
