"""PTM #1884 M5 registry post-install QA, 2026-12-24. Read-only, never applies links.

Compare the integration worktree and apply/recheck/validation receipts (--integration)
with exact pinned blobs and prior independent projections (--qa). Run plan, one,
remaining --one-sha256 DIGEST, then check with --dry-run and the same paths.
Inspect post-one.tsv and post-one.json before passing the latter's digest.
Writes only new plans, one-record results, post-install.tsv and post-summary.json
under --out in .temp/. Requires the adjacent m5_registry_batch_qa.py helper.
"""

import argparse
from collections import Counter
from copy import deepcopy
import io
import json
from pathlib import Path
import re
import shlex
import subprocess

import yaml

import m5_registry_batch_qa as qa
from m5_registry_batch_qa import PIN, ROOT, check, digest, equal_json, pair

SUMMARY = "6f355a5de34e98bf91de29795ae8f3c43026f52fb8b0f285aa03c51dc7024edf"
PATCH = "407c22afc20cebe3c43401dbd4c1bda4813ac9a9bfeaace0d01087172dcf23d8"
LOGS = ("validation-one.log", "validation-257.log", "writers.log")
RECEIPTS = ("apply-one", "recheck-one", "apply-all", "recheck-all", "repeat-apply")
# Preserve the exact rendering and path order used by the dated receipt.
DIFF = ("-c", "diff.suppressBlankEmpty=false", "diff", "--no-ext-diff", "--no-textconv",
        "--no-color", "--no-renames", "--no-relative", "--abbrev=11", "-O/dev/null")
PATCH_FORMAT = ("--src-prefix=a/", "--dst-prefix=b/", "--unified=3", "--inter-hunk-context=0",
                "--diff-algorithm=myers", "--indent-heuristic")


def git(work, *args, data=None):
    return subprocess.check_output(["git", "--no-optional-locks", "--no-replace-objects",
                                    "-C", str(work), *args], input=data)


def inputs(args):
    """Pin the prior QA and record receipt digests before opening any trait."""
    root, out = args.integration, args.out
    raw = (args.qa / "batch-summary.json").read_bytes()
    check(digest(raw) == SUMMARY, "unexpected independent QA receipt")
    prior = json.loads(raw)
    check(prior["revision"] == PIN and not prior["drift"] and not prior["additional_failures"]
          and prior["helper_sha256"] == digest(Path(qa.__file__).read_bytes()), "prior QA changed")
    rows = []
    for file, state in (("verified.tsv", qa.VERIFIED), ("held.tsv", qa.HELD)):
        path = args.qa / file
        check(digest(path.read_bytes()) == prior["artifacts_sha256"][file], f"changed {file}")
        table = qa.read_table(path)
        check(all(r["independent_status"] == r["original_status"] == state for r in table), file)
        rows.extend(table)
    rows.sort(key=lambda r: int(r["ledger_index"]))
    check(pair(rows[0]) == qa.CONTROL and len(rows) == len({pair(r) for r in rows})
          == len({r["path"] for r in rows}) == 310, "unexpected independent roster")
    files = ["cohort.json", "changed.txt", "identity.patch", *LOGS, *(n + ".json" for n in RECEIPTS)]
    hashes = {name: digest((root / name).read_bytes()) for name in files}
    check(hashes["cohort.json"] == prior["ledger_sha256"]["cohort"]
          and hashes["identity.patch"] == PATCH, "unreviewed ledger or patch")
    check(git(ROOT, "rev-parse", "HEAD").decode().strip() == PIN, "worker revision drift")
    meta = {"base": PIN, "dry_run": True, "integration": str(root), "qa": str(args.qa),
            "helper_sha256": digest(Path(__file__).read_bytes()), "prior_summary_sha256": SUMMARY,
            "input_sha256": hashes, "prior_tables": {name: prior["artifacts_sha256"][name]
                                                     for name in ("verified.tsv", "held.tsv")}}
    for stage, selected in (("one", rows[:1]), ("all", rows)):
        plan = {**meta, "pairs": len(selected), "expected_links": sum(bool(r["projected_sha256"])
                for r in selected), "targets": [list(pair(r)) for r in selected]}
        path = out / f"post-plan-{stage}.json"
        if args.stage == "plan":
            qa.persist(path, qa.serialized(plan))
        check(json.loads(path.read_bytes()) == plan, f"changed plan: {stage}")
    return rows, meta


def pins(r):
    return {k: int(r[k]) if k == "sequence_version" else r[k] for k in qa.PIN_FIELDS}


def receipts(root, rows, one):
    """Rebuild the complete expected JSON, including write order and null vs zero writes."""
    result = {}
    for phase in RECEIPTS[:2] if one else RECEIPTS:
        control = phase.endswith("-one")
        expected, written = [], []
        for r in rows[:1] if control else rows:
            identity = {"trait_id": r["trait_id"], "protein_id": r["protein_id"]}
            if r["independent_status"] == qa.HELD:
                expected.append({**identity, "status": "held"})
                continue
            write = phase == "apply-one" or (phase == "apply-all" and pair(r) != qa.CONTROL)
            expected.append({**identity, "status": "eligible" if write else "already_linked",
                             "record_sha256": r["record_sha256"], "record_path": r["path"],
                             "pins": pins(r), "expected_sha256": r["projected_sha256"]})
            if write:
                written.append({**identity, "record_sha256": r["projected_sha256"]})
        before = dict(Counter(r["status"] for r in expected))
        applied = None if phase.startswith("recheck") else {"count": len(written), "rows": written}
        planned = {"control": control, "base": PIN, "ledger_sha256": qa.INPUT_HASHES["cohort"],
                   "before": before, "applied": applied, "rows": expected}
        actual = json.loads((root / (phase + ".json")).read_bytes())
        for a, b in zip(actual["rows"], expected, strict=True):
            check(equal_json(a, b), f"{phase}: row mismatch for {pair(b)}")
        check(equal_json(actual, planned), f"{phase}: receipt mismatch")
        result[phase] = {"before": before, "writes": None if applied is None else len(written)}
    return result


def gates(root, rows, one):
    stats = {}
    for name in LOGS[:1] if one else LOGS[:2]:
        text = (root / name).read_text()
        selected = rows[:1] if name == "validation-one.log" else rows
        paths = sorted(r["path"] for r in selected if r["projected_sha256"])
        commands = [shlex.split(line) for line in text.splitlines() if line.startswith("uv run ")]
        for cmd, script in zip(commands, ("validate_strict", "validate_uniprot_grounding"), strict=True):
            check(cmd[:4] == ["uv", "run", "python", f"scripts/{script}.py"] and sorted(cmd[4:]) == paths,
                  f"{name}: wrong scope for {script}")
        counts = [int(n) for n in re.findall(r"^ *files scanned: +(\d+)$", text, re.M)]
        check(counts == [len(paths), len(paths)], f"{name}: scan count mismatch")
        for label in ("files with ERROR", "total ERROR rows", "semantic findings"):
            check(re.findall(rf"^ *{label}: +(\d+)$", text, re.M) == ["0"], f"{name}: {label}")
        stats[name] = {"strict_files": counts[0], "semantic_files": counts[1],
                       "strict_errors": 0, "semantic_findings": 0}
    log = (root / "writers.log").read_text()
    check(log.splitlines()[0].strip() == "uv run python scripts/audit_writers.py"
          and log.strip().endswith("OK: every writer of a trait record is a seeder, a registered editor, "
                                  "a registered validated promoter, or a declared bypass."), "writer audit")
    stats["writer_audit_scripts"] = int(re.search(r"^scripts examined: (\d+)$", log, re.M)[1])
    return stats


def work_bytes(work, path):
    file = work / path
    check(file.resolve() == file and file.is_file(), f"unexpected file: {path}")
    return file.read_bytes()


def grounding(work, one):
    """Compare all durable bytes, including sharded evidence and bindings, to Git."""
    scope = qa.REGISTRY if one else "data/grounding"
    paths = git(ROOT, "ls-tree", "-r", "--name-only", PIN, "--", scope).decode().splitlines()
    requests = "".join(f"{PIN}:{p}\n" for p in paths).encode()
    stream = io.BytesIO(git(ROOT, "cat-file", "--batch", data=requests))
    refs, counts = {}, {}
    for path in paths:
        _, kind, size = stream.readline().split()
        raw = stream.read(int(size))
        check(kind == b"blob" and stream.read(1) == b"\n" and raw == work_bytes(work, path),
              f"grounding bytes differ: {path}")
        if path == qa.REGISTRY:
            check(digest(raw) == qa.HASHES["registry"], "unrecognized registry")
            for number, line in enumerate(io.BytesIO(raw), 1):
                ref = json.loads(line)
                pid = ref["protein_id"]
                check(pid not in refs and not qa.validate_protein_reference(ref, path=Path(path), line=number),
                      f"invalid registry reference: {pid}")
                refs[pid] = ref
        elif path.endswith(".jsonl"):
            key = path.split("/")[2]
            counts[key] = counts.get(key, 0) + len(raw.splitlines())
    check(not stream.read() and refs, "incomplete grounding comparison")
    return refs, {"identical_files": len(paths), "registry_references": len(refs),
                  "registry_sha256": qa.HASHES["registry"], "other_jsonl_rows": counts,
                  "tree": git(ROOT, "rev-parse", f"{PIN}:data/grounding").decode().strip()}


def patch(root, rows):
    work = root / "work"
    paths = sorted(r["path"] for r in rows if r["projected_sha256"])
    check((root / "changed.txt").read_text().splitlines() == paths, "changed.txt differs")
    diff = git(work, *DIFF, *PATCH_FORMAT, PIN, "--", "data/traits")
    check(digest(diff) == PATCH and diff == (root / "identity.patch").read_bytes(), "live patch drift")
    stats = git(work, *DIFF, "--numstat", PIN, "--", "data/traits").decode().splitlines()
    check(stats == ["3\t0\t" + path for path in paths], "unexpected trait diff")
    check(not git(work, *DIFF, PIN, "--", "data/grounding"), "durable evidence diff")
    # No --exclude-standard: include ignored files and allow only the transient validation lock.
    others = git(work, "ls-files", "--others", "-z", "--", "data/traits", "data/grounding")
    extra = sorted(p.decode() for p in others.split(b"\0") if p)
    unexpected = [p for p in extra if p != "data/grounding/.grounding-registries.lock"]
    check(not unexpected, f"extra data files: {unexpected}")
    return {"files": len(stats), "additions": 3 * len(stats), "deletions": 0,
            "sha256": digest(diff), "unexpected_untracked_including_ignored": unexpected}


def strict_indices(record, path, refs):
    result = [i for i, example in enumerate(record["canonical_examples"])
              if qa.sequence_backed({**record, "canonical_examples": [example]}, path, refs)]
    check(bool(result) == qa.sequence_backed(record, path, refs), f"strict count mismatch: {path}")
    return result


def compare(work, item, refs):
    r, before, oid, _ = item
    path, pid, trait = r["path"], r["protein_id"], r["trait_id"]
    linked = r["independent_status"] == qa.VERIFIED
    check(oid == r["record_blob"] and digest(before) == r["record_sha256"], f"baseline: {path}")
    installed = work_bytes(work, path)
    check(digest(installed) == (r["projected_sha256"] if linked else r["record_sha256"]),
          f"installed digest: {path}")
    old, new = yaml.safe_load(before), yaml.safe_load(installed)
    check(old["identifier"] == new["identifier"] == trait and qa.schema_ok(new), f"schema: {path}")
    examples = new["canonical_examples"]
    target, = [i for i, e in enumerate(examples) if e["protein_id"] == pid]
    check(target + 1 == int(r["example_number"]) and len(examples) == int(r["examples_checked"]),
          f"example selection: {path}")
    pre, post = strict_indices(old, path, refs), strict_indices(new, path, refs)
    check(not pre and post == ([target] if linked else []), f"strict coverage: {path}")
    original = old["canonical_examples"][target]
    observed = examples[target]
    check(original.get("qualification_status", qa.LEGACY) == observed.get("qualification_status", qa.LEGACY)
          == qa.LEGACY and not {"features", "trait_occurrences"} & observed.keys(),
          f"qualification or coordinates: {path}")
    check(not set(qa.PIN_FIELDS) & original.keys(), f"pre-existing pins: {path}")
    stripped, restored = deepcopy(new), installed
    if linked:
        removed = {k: stripped["canonical_examples"][target].pop(k) for k in qa.PIN_FIELDS}
        check(equal_json(removed, pins(r)) and equal_json(removed, {k: refs[pid][k] for k in qa.PIN_FIELDS}),
              f"incorrect registry pins: {path}")
        lines = installed.splitlines(keepends=True)
        anchor, = [i for i, line in enumerate(lines) if line.strip() == f"- protein_id: {pid}".encode()]
        fields = lines[anchor + 1:anchor + 4]
        check([line.strip().split(b":", 1)[0].decode() for line in fields] == list(qa.PIN_FIELDS),
              f"unexpected inserted lines: {path}")
        restored = b"".join(lines[:anchor + 1] + lines[anchor + 4:])
    check(restored == before and equal_json(stripped, old), f"record or sibling drift: {path}")
    return {"ledger_index": r["ledger_index"], "trait_id": trait, "protein_id": pid, "path": path,
            "disposition": "installed" if linked else "held_unchanged",
            "write_receipt": ("apply-one" if pair(r) == qa.CONTROL else "apply-all") if linked else "",
            "record_blob": oid, "original_sha256": digest(before), "projected_sha256": r["projected_sha256"],
            "installed_sha256": digest(installed), "recovered_sha256": digest(restored),
            "pins_added": 3 if linked else 0, "registry_pins_equal": True if linked else "",
            "qualification": observed.get("qualification_status", qa.LEGACY),
            "coordinate_changes": 0, "sibling_changes": 0, "example_number": target + 1,
            "examples_checked": len(examples), "siblings_checked": len(examples) - 1,
            "strict_before": len(pre), "strict_after": len(post), "new_strict_trait": bool(post),
            "schema_ok": True, "byte_recovery": True, "full_record_recovery": True}


def verify_table(path, rows):
    table = qa.read_table(path)
    for r, actual in zip(rows, table, strict=True):
        linked = bool(r["projected_sha256"])
        check(all(actual[k] == r[k] for k in ("ledger_index", "path", "trait_id", "protein_id",
                  "record_blob", "projected_sha256", "qualification", "examples_checked", "siblings_checked"))
              and actual["original_sha256"] == actual["recovered_sha256"] == r["record_sha256"]
              and actual["installed_sha256"] == (r["projected_sha256"] or r["record_sha256"])
              and actual["disposition"] == ("installed" if linked else "held_unchanged")
              and actual["strict_before"] == actual["sibling_changes"] == actual["coordinate_changes"] == "0"
              and actual["strict_after"] == str(int(linked)) and actual["new_strict_trait"] == str(linked)
              and actual["pins_added"] == ("3" if linked else "0")
              and actual["byte_recovery"] == actual["full_record_recovery"] == actual["schema_ok"] == "True",
              f"saved result mismatch: {pair(r)}")
    return table


def counts(rows):
    return {"traits": len({r["trait_id"] for r in rows}), "pairs": len({pair(r) for r in rows}),
            "proteins": len({r["protein_id"] for r in rows}),
            "namespaces": dict(Counter(r["trait_id"].split(":")[0] for r in rows)),
            "examples_checked": sum(int(r["examples_checked"]) for r in rows),
            "siblings_checked": sum(int(r["siblings_checked"]) for r in rows),
            "strict_examples_before": sum(int(r["strict_before"]) for r in rows),
            "strict_examples_after": sum(int(r["strict_after"]) for r in rows),
            "new_strict_traits": sum(r["new_strict_trait"] == "True" for r in rows)}


def canary(args, rows, meta):
    out, work = args.out, args.integration / "work"
    table, receipt = out / "post-one.tsv", out / "post-one.json"
    if args.stage == "one":
        refs, info = grounding(work, True)
        item, = qa.records(rows[:1])
        result = compare(work, item, refs)
        qa.save_table(table, [result])
        data = {**meta, "rows": [result], "grounding": info,
                "receipts": receipts(args.integration, rows, True),
                "validation": gates(args.integration, rows, True), "table_sha256": digest(table.read_bytes())}
        qa.persist(receipt, qa.serialized(data))
    raw = receipt.read_bytes()
    if args.stage == "remaining":
        check(args.one_sha256 == digest(raw), "inspect post-one.tsv and post-one.json before continuing")
    saved = json.loads(raw)
    result, = saved["rows"]
    tsv, = verify_table(table, rows[:1])
    check(saved["table_sha256"] == digest(table.read_bytes()) and all(saved[k] == v for k, v in meta.items())
          and pair(result) == qa.CONTROL and result["examples_checked"] == 8 and result["strict_after"] == 1
          and tsv == {k: str(v) for k, v in result.items()}
          and digest(work_bytes(work, result["path"])) == result["installed_sha256"]
          and saved["receipts"] == receipts(args.integration, rows, True)
          and saved["validation"] == gates(args.integration, rows, True), "saved control failed")
    return result, digest(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "one", "remaining", "check"))
    parser.add_argument("--dry-run", action="store_true", required=True)
    parser.add_argument("--integration", type=Path, required=True)
    parser.add_argument("--qa", type=Path, default=ROOT / ".temp")
    parser.add_argument("--out", type=Path, default=ROOT / ".temp")
    parser.add_argument("--one-sha256")
    args = parser.parse_args()
    args.integration, args.out, args.qa = args.integration.resolve(), args.out.resolve(), args.qa.resolve()
    root, out, work = args.integration, args.out, args.integration / "work"
    check(out.is_relative_to(ROOT / ".temp"), "private outputs must stay under .temp/")
    if args.stage == "plan":
        out.mkdir(parents=True, exist_ok=True)
    rows, meta = inputs(args)
    if args.stage == "plan":
        return
    first, control_hash = canary(args, rows, meta)
    if args.stage == "one":
        return
    phases, validation = receipts(root, rows, False), gates(root, rows, False)
    refs, info = grounding(work, False)
    table, receipt = out / "post-install.tsv", out / "post-summary.json"
    if args.stage == "remaining":
        other = [compare(work, item, refs) for item in qa.records(rows[1:])]
        qa.save_table(table, [first, *other])
    results = verify_table(table, rows)
    check(results[:1] == qa.read_table(out / "post-one.tsv"), "control changed in batch")
    linked = [r for r in results if r["disposition"] == "installed"]
    held = [r for r in results if r["disposition"] == "held_unchanged"]
    summary = {**meta, "one_sha256": control_hash, "table_sha256": digest(table.read_bytes()),
               "receipts": phases, "validation": validation, "grounding": info, "trait_patch": patch(root, rows),
               "all": counts(results), "installed": counts(linked), "held": counts(held),
               "legacy_examples_preserved": sum(r["qualification"] == qa.LEGACY for r in results),
               "sibling_changes": sum(int(r["sibling_changes"]) for r in results),
               "coordinate_changes": sum(int(r["coordinate_changes"]) for r in results),
               "discrepancies": []}
    check(len(linked) == 257 and len(held) == 53 and summary["installed"]["proteins"] == 126
          and summary["all"]["examples_checked"] == 1808 and summary["all"]["new_strict_traits"] == 257,
          "unexpected coverage totals")
    check(all(digest((root / name).read_bytes()) == sha for name, sha in meta["input_sha256"].items()),
          "integration receipts changed during verification")
    if args.stage == "remaining":
        qa.persist(receipt, qa.serialized(summary))
    check(equal_json(json.loads(receipt.read_bytes()), summary), "saved batch summary changed")
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
