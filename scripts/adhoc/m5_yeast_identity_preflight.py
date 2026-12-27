"""Read-only M5 identity preflight for the #1907 yeast leads, 2026-12-26.

Inputs are the archived #1907 audit and control, the #1905 batch plan, earlier
reservations and frozen Swiss-Prot 2026_03 sources under --work-root. Use a
clean checkout at TARGET with the helper on PYTHONPATH or run it by path with
TARGET/scripts/adhoc on PYTHONPATH. Keep stdout and stderr private.

Run plan, then control. Inspect the result before passing its saved path and
independent SHA-256 to batch. Repeat batch and compare stdout byte for byte.
Only the original 22 unheld leads can enter the projection. No writer, network,
qualification, review decision or discovery. The output is not an approval.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import yaml

import m5_filtered_role_adapter as adapter
import m5_filtered_role_review as review
import m5_yeast_registry_install as install
from m5_registry_batch_qa import ROOT, check, digest, equal_json, pair, serialized

q = review.q
d = review.historical
TARGET = "818982b5a384f07faf4b580950c8fd4b7700c9f6"
TREE = "821ae09bc1d2fca023a13496bd9e79f26a12a3af"
HISTORY = "e882ea3c63595a389a10d2a4614b64b2275c9aae"
AUDIT = "1b032081a4cd8a70f8312a7a1d50fa8cacb293bce6c7754e53f42d851720ab06"
RELEASE = "ae84e9209028cfcae280c4ab8200c89ca0f33eec7e6dd5756aba28687385eac8"
CONTROL = "fd08db015f9992b574bd1b3d168d1a3331ada87ddf46e085545810b427e796a7"
INSTALLED = "a4b12dc37e2e37c53788d8c2c865ec7f82ab53bfba7f57e045e43cbe4d0357fb"
SKIPS = "0295dc11cf74a94b1a4ee909a4f0c65241bfe2164ca0bd7a2060e1d89c0444b0"


def checkpoint():
    check(Path.cwd() == ROOT and install.revision("HEAD") == TARGET
          and install.revision("HEAD^{tree}") == TREE, "use the frozen target checkout")
    check(not q.git("diff", "--name-only", TARGET, "--", "data", "src", "scripts"),
          "tracked inputs differ from target")


def read_inputs(work):
    rollout = work / "yeast-rollout-20261226"
    archive = rollout / "interpro/.temp/audit-1904/attempt-01"
    audit = json.loads(install.pinned(archive / "audit.json", AUDIT))
    release = json.loads(install.pinned(archive / "release.json", RELEASE))
    control = json.loads(install.pinned(rollout / "interpro/.temp/one-1904/control.json", CONTROL))
    check(audit["release_sha256"] == RELEASE and release["revision"] == HISTORY
          and release["replayed_control_sha256"] == CONTROL
          and audit["scope_sha256"] == digest(serialized(release["scope"]))
          and audit["bindings"]["source_sha256"] == q.HASHES, "wrong historical release")
    prior = json.loads(install.pinned(rollout / "registry/.temp/batch/plan.json", INSTALLED))["rows"]
    skips = install.table(install.pinned(work / install.PRIOR / "registry/.temp/cohort/holds.tsv", SKIPS))
    check(len(prior) == 25 and len(skips) == 131, "earlier cohort drift")
    for row in prior:
        check(digest(install.blob(TARGET, install.record_path(row))) == row["expected_sha256"],
              "previously installed example drift")
    _, reserved = adapter._reservations(work, TARGET, prior)
    return audit, release["scope"], control, prior, reserved, skips


def candidates(audit, scope, control):
    """Join by exact pair and historical position. Never infer a lead from a role alone."""
    leads = {tuple(key) for key in scope["leads"]}
    comparisons = {tuple(key) for key in [*scope["role_holds"], *scope["context_holds"],
                                           scope["earlier_skip"], scope["outside_cap"]]}
    root = tuple(scope["control"])
    rows = audit["audit"]["rows"]
    check(len(leads) == 24 and len(comparisons) == 8 and not leads & comparisons
          and root in leads and len(rows) == 32
          and {pair(r["original"]) for r in rows} == leads | comparisons, "historical roster drift")
    check(audit["status"] == "provisional" and equal_json(audit["promotions"], 0)
          and audit["human_sha256"] is None, "unexpected review state")
    selected, withheld = [], 0
    previous = 0
    for item in rows:
        original = item["original"]
        key, pos = pair(original), original["position"]
        check(type(pos) is int and pos > previous, "visit order drift")
        previous = pos
        if key in comparisons:
            check(item["holds"], "lost comparison hold")
            continue
        if item.get("status") == "withheld":
            check(key != root and item["holds"] and "assessment" not in item
                  and str(pos) not in audit["packets"], "unexpected withheld evidence")
            withheld += 1
            continue
        packet = audit["packets"][str(pos)]
        result = item["assessment"]
        check(original["disposition"] == "filtered" and not item["holds"]
              and result["reviewer_kind"] == "ai" and result["role_assessment"] == "direct"
              and pair(result) == key == pair(packet) and equal_json(packet["position"], pos)
              and packet["revision"] == HISTORY and packet["source_sha256"] == q.HASHES
              and item["packet_sha256"] == digest(serialized(packet)), "assessment or packet drift")
        if key == root:
            check(equal_json(control["audit"]["rows"], [item])
                  and equal_json(control["packets"], {str(pos): packet}), "first control drift")
        selected.append((packet, result))
    check(withheld == 2 and len(selected) == 22 and len({p["protein_id"] for p, _ in selected}) == 16
          and Counter(p["trait_id"].partition(":")[0] for p, _ in selected) == {"CDD": 14, "InterPro": 8},
          "lead totals drift")
    return selected, root


def project(packet, result, sources):
    """Recheck the historical decision and current carrier before rendering in memory."""
    trait, pid = pair(packet)
    path = install.record_path(packet)
    raw = install.blob(TARGET, path)
    check(install.revision(f"{TARGET}:{path}") == packet["record_blob"]
          and digest(raw) == packet["record_sha256"] and install.read(ROOT / path) == raw,
          "target record drift")
    doc = yaml.safe_load(raw)
    check(doc["identifier"] == trait and doc["trait_axis"] == "SEQUENCE"
          and not d.EXCLUDE.search(path) and not d.EXCLUDE.search(doc["label"]), "trait mismatch")
    refs, _, profiles, dat, _ = sources
    identity, changed, _, classes = q.identity(pid, sources)
    check(equal_json(identity, packet["identity"]) and identity["taxon_id"] == d.TAXA[0]
          and equal_json(review._context(dat[pid], trait), packet["context"]), "source evidence drift")
    snapshot = review._snapshot(SimpleNamespace(trait_id=trait, protein_id=pid),
                                doc, refs, profiles[pid][0], changed, classes)
    check(not snapshot["issues"] and equal_json(snapshot, packet["snapshot"]), "stored example drift")
    review.replay(packet, serialized(result))
    before = d.coverage(doc, path, refs)
    check(equal_json(before, packet["exclusions"]["prior_coverage"])
          and not any(before[k] for k in ("linked", "strict", "qualified")), "coverage drift")
    index = snapshot["example_number"] - 1
    ex = doc["canonical_examples"][index]
    check(ex["protein_id"] == pid and ex["source"] == "SWISSPROT_PROFILE"
          and ex.get("qualification_status", q.LEGACY) == q.LEGACY
          and not {"sequence", "features", "trait_occurrences"}.intersection(ex), "ineligible carrier")
    # The legacy wording filter missed this record. Keep the separate role review
    # bound by digest and never manufacture a historical function match.
    evidence, reason = d.evidence(trait, pid, sources, raw, doc, path, index, before, None)
    check(evidence and not reason and evidence["blob"] == packet["record_blob"], "legacy projection failed")
    return {**{k: evidence[k] for k in (
        "trait_id", "protein_id", "record_path", "record_sha256", "blob", "example_number",
        "projected_sha256", "added_fields", "prior", "projected", "unchanged_siblings",
        "classification_rank", "classification_count", "classification_cap", "dat_dr_line",
        "full_byte_reversal", "reversed_sha256", "qualification", "coordinate_claims")},
        "position": packet["position"], "packet_sha256": digest(serialized(packet)),
        "role_review_sha256": digest(serialized(result)), "identity": identity}


def receipt(meta, stage, rows, control_sha=None):
    return serialized({**meta, "stage": stage, "control_sha256": control_sha, "rows": rows,
                       "pairs": len(rows), "proteins": len({r["protein_id"] for r in rows}),
                       "unchanged_siblings": sum(r["unchanged_siblings"] for r in rows),
                       "projected_gains": len(rows), "writes": 0, "promotions": 0,
                       "status": "pending_independent_approval"})


def preflight(stage, meta, selected, root, sources, expected=None):
    first, = [item for item in selected if pair(item[0]) == root]
    control = project(*first, sources)
    raw = receipt(meta, "control", [control])
    if stage == "control":
        return raw
    check(stage == "batch" and raw == expected, "control replay differs")
    rows = [control if pair(packet) == root else project(packet, result, sources)
            for packet, result in selected]
    return receipt(meta, "batch", rows, digest(raw))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "batch"))
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--control", type=Path)
    parser.add_argument("--control-sha256")
    args = parser.parse_args(argv)
    expected = None
    if args.stage == "batch":
        check(args.control and args.control_sha256, "supply the independently checked control")
        expected = install.pinned(args.control, args.control_sha256)
    else:
        check(args.control is None and args.control_sha256 is None, "unexpected control")
    checkpoint()
    work = args.work_root.resolve()
    audit, scope, first, prior, reserved, skips = read_inputs(work)
    selected, root = candidates(audit, scope, first)
    packets = [p for p, _ in selected]
    install.check_unique(reserved + prior + packets, skips)
    meta = {"target": TARGET, "tree": TREE, "audit_sha256": AUDIT, "release_sha256": RELEASE,
            "prior_plan_sha256": INSTALLED, "skips_sha256": SKIPS, "original_control_sha256": CONTROL,
            "helper_sha256": d.file_hash(Path(__file__)), "source_sha256": q.HASHES,
            "candidate_set_sha256": digest(serialized([p["position"] for p in packets])),
            "reservations": len(reserved), "installed": len(prior), "prior_skips": len(skips)}
    if args.stage == "plan":
        return serialized({**meta, "stage": "plan", "candidates": len(packets), "writes": 0})
    targets = [p for p in packets if pair(p) == root] if args.stage == "control" else packets
    inputs = SimpleNamespace(released_base=TARGET, work_root=work, main=ROOT, profiles=None, dat=None, fasta=None)
    sources, _ = install.load_sources(inputs, targets)
    adapter._shared_pins(reserved, sources)
    result = preflight(args.stage, meta, selected, root, sources, expected)
    checkpoint()
    return result


if __name__ == "__main__":
    sys.stdout.buffer.write(main())
