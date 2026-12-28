"""PTM #1947 follow-up, 2026-12-28. Audit missing FUNCTION skips without promotion.

Inputs are the frozen M5 #1945 v2 receipts and Swiss-Prot 2026_03 sources.
Output is a private identity-only JSON receipt. No record or registry writes.
Use plan, then control, then batch with a separately verified control digest.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import m5_registry_component_install as landed
from m5_registry_batch_qa import ROOT, check, digest, equal_json, serialized

p, q, install = landed.preview, landed.q, landed.install
d, adapter = p.d, p.adapter
BASE = "cc1aeae667ecb61096c04082c27e85dffc1f8261"
TREE = "831861dc62026b1c4e62d7cdfa82d2e6fd9d24d3"
MISSING = "missing_function_context"
CAP = "outside_stored_cap"


def checkpoint():
    check(Path.cwd() == ROOT and install.revision("HEAD") == BASE
          and install.revision("HEAD^{tree}") == TREE, "use the frozen checkout")
    check(not q.git("diff", "--name-only", BASE, "--", "src", "scripts", "data", "conf"),
          "tracked input drift")
    check(install.revision(f"{BASE}:data/grounding") == install.revision(f"{d.BASE}:data/grounding")
          and q._MAX_CLASSIFICATIONS == 12, "grounding or cap drift")
    return digest(install.read(Path(__file__).resolve()))


def selected(batch, groups):
    """Use the original order and only the first failure recorded in the pinned ledger."""
    order = list(groups)
    check(digest(serialized(list(groups.items()))) == batch["order_sha256"], "shortlist drift")
    result = []
    seen = {r["trait_id"] for r in batch["rows"]}
    for row in batch["skipped"]:
        pos, trait = row["position"], row["trait_id"]
        check(type(pos) is int and 1 <= pos <= len(order) and order[pos - 1] == trait
              and trait not in seen, "bad or overlapping skip")
        seen.add(trait)
        if row["reason"] == MISSING:
            result.append((pos, trait, groups[trait]))
    check(seen == set(groups) and result, "incomplete partition")
    return result


def carrier(ids, examples):
    stored = [ex["protein_id"] for ex in examples]
    pid = next((key for key in ids if key in stored), None)
    check(pid and stored.count(pid) == 1, "missing or duplicate first carrier")
    return pid


def entry_check(raw, trait):
    """An empty or malformed FUNCTION field is different from an absent field."""
    lines = raw.splitlines()
    check(lines and lines[0].startswith(b"ID   ") and lines[-1] == b"//"
          and sum(x.startswith(b"ID   ") for x in lines) == lines.count(b"//") == 1,
          "incomplete entry")
    check(p.source_reason(raw) == MISSING and not re.search(
        rb"^CC\s+-!-\s*FUNCTION\b", raw, re.M | re.I), "not a missing-only context")
    prefix = b"DR   " + trait.replace(":", "; ").encode() + b";"
    hits = [n for n, line in enumerate(lines, 1) if line.startswith(prefix)]
    check(len(hits) == 1, "ambiguous or absent cross-reference")
    return hits[0]


def inspect(item, records, sources, bound):
    pos, trait, ids = item
    path, oid, raw, doc = records(trait)
    check(path not in bound and not d.EXCLUDE.search(path) and not d.EXCLUDE.search(doc["label"]),
          "excluded record")
    refs, _, profiles, dat, _ = sources
    pid = carrier(ids, doc["canonical_examples"])
    before = d.coverage(doc, path, refs)
    check(not any(before[k] for k in ("linked", "strict", "qualified")), "coverage changed")
    line = entry_check(dat[pid], trait)
    identity, changed, _, classes = q.identity(pid, sources)
    snap = p.pre.review._snapshot(SimpleNamespace(trait_id=trait, protein_id=pid),
                                  doc, refs, profiles[pid][0], changed, classes)
    check(snap["issues"] in ([], [CAP]), "unexpected snapshot problem")
    audit = {"position": pos, "trait_id": trait, "protein_id": pid, "record_path": path,
             "record_sha256": digest(raw), "blob": oid, "identity": identity, "dat_dr_line": line,
             "snapshot": snap, "original_hold": MISSING, "function_verified": False}
    if snap["issues"]:
        return {**audit, "disposition": CAP}
    evidence, reason = d.evidence(trait, pid, sources, raw, doc, path, snap["example_number"] - 1,
                                  before, None)
    check(not reason and evidence and evidence["dat_dr_line"] == line and evidence["blob"] == oid
          and evidence["qualification"] == q.LEGACY and evidence["coordinate_claims"] == 0
          and evidence["full_byte_reversal"] and evidence["reversed_sha256"] == digest(raw)
          and evidence["added_fields"] == {k: identity[k] for k in q.PIN_FIELDS},
          "identity projection failed")
    return {**audit, "disposition": "identity_only", **{k: evidence[k] for k in p.FIELDS}}


def run(stage, meta, items, evaluate, expected=None):
    def receipt(name, rows):
        return serialized({**meta, "stage": name, "rows": rows, "writes": 0, "promotions": 0,
                           "dispositions": dict(Counter(r["disposition"] for r in rows)),
                           "proteins": len({r["protein_id"] for r in rows}),
                           "control_sha256": digest(expected) if name == "batch" else None})

    if stage == "plan":
        return receipt(stage, [])
    first = evaluate(items[0])
    check(first["disposition"] == "identity_only", "control must exercise projection")
    control = receipt("control", [first])
    if stage == "control":
        return control
    check(stage == "batch" and expected == control, "control replay differs")
    return receipt(stage, [first, *(evaluate(item) for item in items[1:])])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "batch"))
    parser.add_argument("--main", required=True, type=Path)
    parser.add_argument("--work-root", required=True, type=Path)
    parser.add_argument("--control", type=Path)
    parser.add_argument("--control-sha256")
    args = parser.parse_args(argv)
    expected = None
    if args.stage == "batch":
        check(args.control and args.control_sha256, "supply control and digest")
        expected = install.pinned(args.control, args.control_sha256)
    else:
        check(args.control is None and args.control_sha256 is None, "unexpected control")
    code = checkpoint()
    work = args.work_root.resolve()
    _, _, batch = landed.inputs(work)
    catalog = json.loads(install.pinned(work / adapter.CATALOG, d.CATALOG))
    config = {"inputs": {"dat": str(work / adapter.DAT), "fasta": catalog["local_path"],
                         "profiles": str(args.main.resolve() / "data/profiles/profiles.jsonl")}}
    paths, links, indexes = adapter._sources(work, config, BASE)
    closed, reserved = p.exclusions(work, links)
    facts, bound, manifests = d.qualification()
    check(digest(serialized(sorted(closed | facts))) == batch["excluded_sha256"]
          and equal_json(manifests, batch["manifests"]), "exclusion drift")
    items = selected(batch, p.shortlist(links, indexes[0], closed | facts))
    check(len(items) == 25, "unexpected scope")
    meta = {"base": BASE, "tree": TREE, "source_sha256": q.HASHES, "batch_sha256": landed.BATCH,
            "helper_sha256": code, "selected": len(items), "scope_sha256": digest(serialized(items))}
    if args.stage == "plan":
        output = run("plan", meta, items, None)
    else:
        records = adapter._records(BASE)
        needed = items[:1] if args.stage == "control" else items
        ids = {carrier(keys, records(t)[3]["canonical_examples"]) for _, t, keys in needed}
        sources = (*indexes, q.dat_index(paths["dat"], ids), q.fasta_index(paths["fasta"], ids))
        adapter._shared_pins(reserved, sources)
        output = run(args.stage, meta, items, lambda i: inspect(i, records, sources, bound), expected)
    check(checkpoint() == code, "input drift")
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
