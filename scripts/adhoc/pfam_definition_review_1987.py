"""Recheck #1987-era Pfam attribution flags using PTM's own formatter, 2026-12-30.

Pass a sealed private metadata control or full receipt on stdin. Output is
aggregate attribution and overlap counts only. No protein data are required.
Run plan, then check with the control before checking the full receipt.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import yaml

from review_slots_1987 import BASE, git, require

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from enrich_pfam_definitions import borrowed_source  # noqa: E402


SIZES = {
    # Original control and full audit.
    "ebf4924a51dfe8adc4e2a8f6d5296feeaf856252e53a291b65e2015fb64b9ef6": 1,
    "9449eda5abd461b4920e98d063d8fa4f18aaf2229c408ab988586c8138221e74": 57,
    # The #1989 replay changed the plan and decision pins. The rows are identical.
    "dcba1f897b1c6b40f06b39f9419fb258d2d984a9b200ef4dee1e332a89f64f9e": 1,
    "db859a60e64a9a4065466a41f107cc7c3667e6cb7abab27fe9f36a3da9c9413e": 57,
}


def attribution(doc):
    """Check the credited source and its matching cross-reference, never the biology."""
    if not doc.get("license") or not (doc.get("definition") or "").strip():
        return "incomplete"
    source = doc.get("definition_source")
    if source == "Pfam":
        return "pfam"
    pfam = doc["identifier"].removeprefix("Pfam:")
    for link in doc.get("mapped_xrefs", []):
        match = re.fullmatch(r"InterPro:(IPR[0-9]{6})", link.get("object", ""))
        if not match or link.get("mapping_source") != "pfam2interpro":
            continue
        for api, kind in ((False, "interpro_abstract"), (True, "interpro_description")):
            if source == yaml.safe_load(borrowed_source(match[1], pfam, api)):
                return kind
    return "unresolved"


def audit(payload, plan):
    n = SIZES.get(sha256(payload).hexdigest())
    require(n is not None, "expected the reviewed metadata receipt")
    require(git("rev-parse", "HEAD").decode().strip() == BASE, "checkout differs from #1987")
    rows = json.loads(payload)["rows"]
    require(len({r["path"] for r in rows}) == len(rows) == n, "receipt scope")
    if plan:
        return {"expected": n, "records_read": 0}
    counts, flags, shared, overlap = Counter(), Counter(), Counter(), Counter()
    for row in rows:
        raw = git("show", BASE + ":" + row["path"])
        require(sha256(raw).hexdigest() == row["record_sha256"], "different record")
        doc = yaml.safe_load(raw)
        require(not doc.get("canonical_examples") and row["reference_pairs"] == 1, "scope drift")
        kind = attribution(doc)
        counts[kind] += 1
        if "record_provenance" in row["metadata_gaps"]:
            flags[kind] += 1
        if row["shared_reference"]:
            shared[kind] += 1
        if any(row["intersections"].values()):
            overlap[kind] += 1
    return dict(records_read=n, attribution=counts, flagged=flags, shared_reference=shared,
                outside_intersections=overlap)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("stage", choices=("plan", "check"))
    print(json.dumps(audit(sys.stdin.buffer.read(), parser.parse_args().stage == "plan"), sort_keys=True))
