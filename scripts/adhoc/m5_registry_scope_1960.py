"""PTM #1960, 2026-12-28. Reconcile the old 73 projections with the new exclusion screen.

Use the original checkout with -B and --dry-run. Supply the original --round
directory, --profiles and --continuation (the parent of lead and continuation).
Keep stdout private. Inspect plan, then one, then supply the saved control and
its SHA-256 for all. No approvals, trait writes, or new candidates.
"""

import argparse
import json
from pathlib import Path
import sys

import yaml

import m5_registry_round_install as original
import m5_registry_tail_20261228 as tail
from m5_registry_batch_qa import check, digest, equal_json, serialized

a, d, q, io = tail.a, tail.d, tail.q, tail.io
QA = "50f6461b6a4809ddd84fccd439a93903aef9d706779476d88a6223b8adf44b76"
MANIFEST = "94f5c38f233d3bfb301f34828d3a5fb7e7c850327464453068118909e71ea57d"
SELECTOR = "e77f96dbbcc66b43a7ad502d7caba868bd7ad1523f8b6e96d2930b24a4db1427"


def record_blocked(old, path, doc):
    return tail.restricted(old, [path, doc["label"], doc.get("definition", ""),
                                 doc.get("description", ""), doc.get("synonyms", [])])


def source_blocked(old, entry, label, profile):
    annotations = [line[5:].strip() for line in entry.decode().splitlines()
                   if line.startswith(("DE   ", "CC   ", "GN   ", "KW   ", "DR   GO;"))]
    return tail.restricted(old, [" ".join(annotations), label, profile])


def reconcile(old, row, sources, blocked):
    refs, _, profiles, dat, _ = sources
    pid = row["protein_id"]
    info = q.identity(pid, sources)[0]
    check(equal_json(row["added_fields"], {k: info[k] for k in q.PIN_FIELDS}), "source pins changed")
    before, _ = original.image(tail.BASE, row, refs)
    reasons = []
    if record_blocked(old, row["record_path"], yaml.safe_load(before)):
        reasons.append("record")
    if source_blocked(old, dat[pid], refs[pid]["protein_label"], profiles[pid][0]["name"]):
        reasons.append("source")
    if pid in blocked:
        reasons.append("prior_hold")
    return {"row_sha256": digest(serialized(row)), "holds": reasons}


def assess(args):
    check(io.revision("HEAD") == tail.BASE and sys.dont_write_bytecode, "use the frozen base and -B")
    io.pinned(Path(tail.__file__).resolve(), SELECTOR)
    root, extra = args.round.resolve(), args.continuation.resolve()
    work = root.parent
    check(root == work / tail.ROUND, "wrong archive")
    io.pinned(extra / "lead/batch-qa.md", QA)
    receipts = io.verify_manifest(extra / "continuation/receipts", MANIFEST)
    batch = json.loads(receipts["batch.json"])
    check(receipts["batch.json"] == receipts["batch-repeat.json"]
          and batch["control_sha256"] == digest(receipts["control.json"]), "tail replay drift")
    sealed = tail.archives(work)
    rows = original.inputs(root)
    by_visit = {r["position"]: r for r in sealed.batch["rows"]}
    carrier, = [r["protein_id"] for r in batch["skipped"]
                if r["position"] == 109 and r["reason"] == "excluded_source"]
    check([r["position"] for r in sealed.batch["rows"] if r["protein_id"] == carrier] == [95, 97]
          and not any(r["protein_id"] == carrier for r in batch["rows"]), "carrier overlap changed")
    blocked = {pid for pid, note in sealed.batch["role_notes"].items() if note["decision"] == "hold"}
    blocked.update(r["protein_id"] for r in batch["skipped"]
                   if r["reason"] in {"excluded_source", "retained_subject_hold", "retained_role_hold"})
    first = by_visit[95]["rank"] - 1
    check(first == 44 and rows[first]["protein_id"] == carrier, "wrong control")
    catalog = json.loads(io.pinned(work / a.CATALOG, d.CATALOG))
    config = {"inputs": {"dat": str(work / a.DAT), "fasta": catalog["local_path"],
                         "profiles": str(args.profiles.resolve())}}
    check(all(Path(v).is_file() for v in config["inputs"].values()), "missing source")
    common = dict(base=tail.BASE, qa=QA, selector=SELECTOR, manifest=MANIFEST,
                  script=digest(io.read(Path(__file__).resolve())), sources=q.HASHES,
                  selection=digest(serialized(rows)), control_rank=first + 1, writes=0, approvals=0)
    if args.stage == "plan":
        return serialized(dict(common, stage="plan", count=len(rows)))
    expected = io.pinned(args.control, args.control_sha256) if args.stage == "all" else None
    ids = {carrier} if args.stage == "one" else {r["protein_id"] for r in rows}
    paths, _, indexes = a._sources(work, config, tail.BASE)
    sources = (*indexes, q.dat_index(paths["dat"], ids), q.fasta_index(paths["fasta"], ids))

    def visit(i):
        return dict(rank=i + 1, **reconcile(sealed.old, rows[i], sources, blocked))

    control = visit(first)
    check({"source", "prior_hold"} <= set(control["holds"]), "failed to recover known hold")
    raw = serialized(dict(common, stage="one", rows=[control]))
    if args.stage == "one":
        return raw
    check(raw == expected, "control drift before expansion")
    decisions = [control if i == first else visit(i) for i in range(len(rows))]
    held = [r["rank"] for r in decisions if r["holds"]]
    check({45, 46} <= set(held), "lost cross-round hold")
    return serialized(dict(common, stage="all", control_sha256=digest(raw), rows=decisions,
                           held=held, remaining=len(rows) - len(held)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["plan", "one", "all"])
    parser.add_argument("--dry-run", action="store_true", required=True)
    for key in ("round", "continuation", "profiles"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--control", type=Path)
    parser.add_argument("--control-sha256")
    args = parser.parse_args()
    check((args.control and args.control_sha256) if args.stage == "all" else
          args.control is None and args.control_sha256 is None, "wrong control arguments")
    sys.stdout.buffer.write(assess(args))


if __name__ == "__main__":
    main()
