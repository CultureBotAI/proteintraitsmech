"""Reconcile frozen example positions on merged #1987, 2026-12-30.

Input: private inventory, priority, comparison and decisions pinned in
review_slots_1981. Output: counts for plan or private record_review.py
targets on stdout. No screening, selection, sequence reads or record writes.
"""

import argparse
import json
from pathlib import Path
import subprocess

import yaml

from review_slots_1981 import PINS, receipt, require


BASE = "3c17229e591f6ec8beaf43ab8633ade45e6719e7"
ROOT = Path(__file__).resolve().parents[2]


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def cohorts(args):
    pfam, interpro = [], []
    for row in receipt(args, "priority")["private_review_order"]:
        if row["source"] == "Pfam" and row["name"] == "earlier":
            require(row["route"] == "source_review", "unexpected Pfam route")
            pfam.append((row["trait_id"], row["blob"], row["options"]))
    pairs = zip(receipt(args, "comparison")["rows"], receipt(args, "decisions")["rows"], strict=True)
    for rank, (row, decision) in enumerate(pairs, 1):
        trait = row["slot"]["trait_id"]
        require(trait == decision["trait_id"] and rank == row["rank"] == decision["rank"],
                "InterPro order drift")
        choices = [(c["protein_id"], c["example"], c["taxon"]) for c in row["choices"]]
        require(len({taxon for _, _, taxon in choices}) == 2 and
                sorted((p, t) for p, _, t in choices) ==
                sorted((j["protein_id"], j["taxon"]) for j in decision["judgments"]),
                "different references or taxa")
        interpro.append((trait, row["inventory_blob"], choices))
    return {"Pfam": pfam, "InterPro": interpro}


def counts(rows):
    require(len(rows) == len({r[0] for r in rows}), "duplicate trait")
    options = [option for _, _, group in rows for option in group]
    return len(rows), len(options), len({o[0] for o in options})


def target(source, trait, blob, choices, entry):
    path = entry["path"]
    require(entry["source"] == source and entry["blob"] == blob
            and git("rev-parse", f"{BASE}:{path}").decode().strip() == blob,
            "changed record or source")
    record = yaml.safe_load(git("cat-file", "blob", blob))
    require(record["identifier"] == trait == entry["trait_id"], "wrong trait")
    examples = record["canonical_examples"]
    slots = []
    for pid, index, taxon in choices:
        require(type(index) is int and 1 <= index <= len(examples), "example outside record")
        require(sum(m["protein_id"] == pid and m["number"] == index and m["stored"] is True
                    and m["profile"] is True for m in entry["matches"]) == 1, "inventory slot mismatch")
        example = examples[index - 1]
        require(example["protein_id"] == pid and example["taxon_id"] == taxon, "example drift")
        slots.append(f"canonical_examples[{index - 1}] {pid} {taxon}")
    require(slots and len(set(slots)) == len(slots), "empty or duplicate slots")
    return dict(target_id=trait, path=path, selector=" | ".join(slots), kind="generated",
                label=trait, record_class="ProteinTraitRecord",
                ownership_note=f"Original {source} profile examples. Retain all alternatives. "
                               "Changes require a separately reviewed registered writer.")


def run(args):
    require(git("rev-parse", "HEAD").decode().strip() == BASE, "use a checkout of merged #1987")
    raw = receipt(args, "inventory")["rows"]
    index = {r["trait_id"]: r for r in raw}
    require(len(index) == len(raw), "duplicate inventory row")
    groups = cohorts(args)
    require(counts(groups["Pfam"]) == (20, 21, 20) and counts(groups["InterPro"]) == (60, 124, 96),
            "cohort totals drift")
    rows = groups[args.source]
    start = 1 if args.source == "Pfam" else 0
    if args.stage == "plan":
        return dict(source=args.source, control_rank=start + 1, counts=counts(rows), records_read=0)
    selected = rows[start:start + 1] if args.stage == "control" else rows
    targets = [target(args.source, trait, blob, options, index[trait]) for trait, blob, options in selected]
    require(len(set(t["path"] for t in targets)) == len(targets), "duplicate record path")
    return {"targets": targets}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", choices=("Pfam", "InterPro"))
    parser.add_argument("stage", choices=("plan", "control", "full"))
    for key in PINS:
        parser.add_argument("--" + key, type=Path, required=True)
    print(json.dumps(run(parser.parse_args()), sort_keys=True, indent=2))
