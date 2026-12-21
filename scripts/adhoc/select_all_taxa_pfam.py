"""Refresh the empty Pfam queue for the #1840 follow-up, 2026-12-20.

Inputs are the pinned Swiss-Prot DAT, panel ledger, Pfam archive and Git
records. Output is private candidate JSON on stdout, never ISA evidence.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adhoc import select_plant_pfam as select  # noqa: E402
from adhoc.inspect_plant_profiles import inventory  # noqa: E402
from adhoc.plant_panel_inputs import MANIFEST, accession_rows, sha  # noqa: E402
from adhoc.run_pfam_enolase_control import PFAM_SHA256, archive_digest  # noqa: E402

BASE = "094404156db784bf126e1293f8427439d083d27f"
HELD = {"PF28616": 1850, "PF30905": 1851, "PF30846": 1852}


def classify(empty, supported, matches, profiles):
    """Give each empty family or domain one disposition, in priority order."""
    candidates, reasons = {}, {}
    for acc, record in sorted(empty.items()):
        if acc in supported:
            reasons[acc] = "supported"
        elif not matches.get(acc):
            reasons[acc] = "no_verified_lead"
        elif acc not in profiles:
            reasons[acc] = "no_archive_member"
        elif profiles[acc][2] not in record["names"]:
            reasons[acc] = "name_disagrees"
        elif acc in HELD:
            reasons[acc] = "source_hold"
        else:
            proteins = sorted(set(matches[acc]))
            candidates[acc] = dict(record, proteins=proteins, model=profiles[acc][0], name=profiles[acc][2])
    counts = dict(Counter(reasons.values()))
    counts["eligible"] = len(candidates)
    counts["empty"] = len(empty)
    counts["multiple_leads"] = sum(len(c["proteins"]) > 1 for c in candidates.values())
    counts["eligible_pairs"] = sum(len(c["proteins"]) for c in candidates.values())
    return dict(counts=counts, candidates=candidates, excluded=reasons)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dat", type=Path, required=True)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--only", help="one control, including a previously supported model")
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    if args.only is not None and not re.fullmatch(r"PF[0-9]{5}", args.only):
        parser.error("expected one unversioned Pfam accession")
    raw = args.dat.read_bytes()
    manifest = (args.panel / "manifest.json").read_bytes()
    if sha(raw) != select.DAT or sha(manifest) != MANIFEST:
        raise ValueError("expected the pinned source and reference panel")
    ledger = args.panel / "accessions.tsv"
    checksum = json.loads(manifest)["sha256"]["accessions.tsv"]
    schema = yaml.safe_load(select.git("cat-file", "blob", f"{BASE}:src/proteintraitsmech/schema/isa_occurrence.yaml"))
    supported = {key.split(":")[1] for key in schema["enums"]["PfamPilotTrait"]["permissible_values"]}
    plan = dict(revision=BASE, dat_sha256=select.DAT, panel_sha256=MANIFEST, archive_sha256=PFAM_SHA256,
                supported=len(supported), only=args.only)
    if args.plan:
        if sha(ledger.read_bytes()) != checksum:
            raise ValueError("unexpected panel ledger")
        with args.archive.open("rb") as stream:
            archive_digest(stream)
        print(json.dumps(plan, sort_keys=True))
        return
    selected = {args.only.encode()} if args.only else set()
    old = select.leads(select.entries(raw), selected, "all-taxa")
    matches = select.reconcile(old, accession_rows(ledger, checksum))
    del old, raw
    empty = dict(select.traits({args.only} if args.only else None, BASE, include_unnamed=True))
    if args.only:
        supported = set()
    wanted = (empty.keys() & matches.keys()) - supported
    profiles = inventory(args.archive, wanted, require_all=False)
    result = classify(empty, supported, matches, profiles)
    if args.only and args.only not in result["candidates"]:
        raise ValueError(f"unavailable or ineligible control {args.only}")
    print(json.dumps({**plan, **result}, sort_keys=True))


if __name__ == "__main__":
    main()
