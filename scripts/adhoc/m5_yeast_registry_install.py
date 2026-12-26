"""PTM M5 yeast registry installation, 2026-12-26. Offline, frozen roster only.

Inputs: released queue SHA, pinned provisional control, prior cohort and ledgers
under --work-root, complete same-commit --main, profiles, DAT and catalogued
FASTA. Work in the assigned sibling of .temp with the target paths checked out.
After release, freeze this file and supply --launcher-sha256 at every stage.
Use the same project Python (-B) for plan (dry run), apply, validate, repeat
and check. Inspect the saved plan before apply. Stop after scope one. The batch
requires a separately relayed --accepted-control-sha256 for one/SHA256SUMS.

Outputs: private .temp/{one,batch} receipts, validation logs, patch and checksums.
The only mutation of records is via plant_registry_link_apply.apply_eligible.
Imports do not read the inputs or launch a stage.
"""

import argparse
from collections import Counter
import csv
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from types import SimpleNamespace

import yaml

import m5_registry_batch_qa as q
import m5_registry_cohort_20261226 as cohort
import m5_registry_discovery_20261226 as discovery
import m5_registry_post_install as post
from m5_registry_batch_qa import ROOT, check, digest, equal_json, pair, serialized
import plant_registry_link_apply as writer

PRIVATE = ROOT.parent / ".temp"
LAUNCHER = Path(__file__).resolve()
TEST = "tests/test_m5_yeast_registry_install.py"
WRITER = "plant_registry_link_apply.apply_eligible"
CONTROL_PLAN = "ca7da7abc1877aba3e07ad37aae2745ee5e501ca7134a73ebf5a27dcaf96c8ef"
REVIEW = "9e38f165d317be0bf03d8181d7002e86ada71040"
PRIOR = "sequence-round-20261226"
PROOF = {"launcher.sha256", "plan.json", "apply.json", "identity.patch", "comparison.tsv",
         "readback.json", "strict.log", "strict.tsv", "semantic.log", "semantic.tsv",
         "writers.log", "tests.log", "validation.json", "repeat.json", "qa.md"}


def read(path):
    check(path == path.resolve() and path.is_file(), f"missing or aliased file: {path.name}")
    raw = path.read_bytes()
    check(raw, f"empty file: {path.name}")
    return raw


def pinned(path, sha):
    raw = read(path)
    check(digest(raw) == sha, f"pin drift: {path.name}")
    return raw


def table(raw):
    return list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t"))


def save(out, name, raw, create):
    if create:
        q.persist(out / name, raw)
    check(read(out / name) == raw, f"receipt drift: {name}")


def verify_manifest(folder, expected, names=None):
    body = pinned(folder / "SHA256SUMS", expected)
    entries = {}
    for line in body.decode().splitlines():
        sha, name = line.split("  ", 1)
        path = Path(name)
        check(not path.is_absolute() and ".." not in path.parts and str(path) == name
              and name not in entries and name != "SHA256SUMS", "unsafe or duplicate manifest path")
        entries[name] = pinned(folder / path, sha)
    if names is not None:
        check(entries.keys() == names, "incomplete receipt set")
    return entries


def git(*args):
    return post.git(ROOT, *args)


def revision(spec):
    return git("rev-parse", spec).decode().strip()


def blob(base, path):
    return git("cat-file", "blob", f"{base}:{path}")


def require_release(args, spec):
    check(args.released_base == spec["queue_commit"], "stop for SHA reconciliation")
    check(args.scope in ("one", "batch") and
          ((args.scope == "one" and args.accepted_control_sha256 is None) or
           (args.scope == "batch" and re.fullmatch("[0-9a-f]{64}", args.accepted_control_sha256 or ""))),
          "separate control acceptance required for batch")
    check(spec["scope"] == "one" and spec["status"] == "provisional", "control specification drift")


def workspace(args, spec):
    require_release(args, spec)
    base = args.released_base
    check(ROOT == Path.cwd() == args.work_root / "yeast-rollout-20261226/registry/work"
          and PRIVATE.is_dir() and PRIVATE == PRIVATE.resolve(), "wrong isolated worktree")
    check(revision("HEAD") == revision("refs/heads/main") == base
          and revision("HEAD^{tree}") == spec["queue_tree"]
          and git("branch", "--show-current").decode().strip() == spec["branch"], "checkout drift")
    check(post.git(args.main, "rev-parse", "HEAD").decode().strip() == base
          and args.main != ROOT and not post.git(args.main, "diff", "--name-only", base, "--",
                                                "scripts", "src", "data/grounding",
                                                "data/grounding_snapshots", "data/traits"),
          "same-SHA validation checkout required")
    for directory in ("data/grounding", "data/grounding_snapshots"):
        tracked = post.git(args.main, "ls-files", "-t", "--", directory).splitlines()
        check(tracked and all(p.startswith(b"H ") for p in tracked), "incomplete validation snapshots")
    check(not git("diff", "--cached", "--name-only", base)
          and not git("ls-files", "--others", "--", "data"), "staging or unexpected data")
    check(LAUNCHER == ROOT / "scripts/adhoc/m5_yeast_registry_install.py"
          and Path(q.__file__).resolve() == ROOT / "scripts/adhoc/m5_registry_batch_qa.py"
          and q is discovery.q
          and Path(writer.__file__).resolve() == ROOT / "scripts/plant_registry_link_apply.py",
          "unexpected launcher, QA module or writer")
    pinned(LAUNCHER, args.launcher_sha256)
    for module in (cohort, discovery, q, post, writer):
        path = Path(module.__file__).resolve()
        relative = path.relative_to(ROOT).as_posix()
        check(read(path) == blob(base, relative), "implementation drift")
        if module in (cohort, discovery):
            check(revision(f"{base}:{relative}") == revision(f"{REVIEW}:{relative}"),
                  "reviewed helper drift")
    for name in ("dispatch", "prepare"):
        pinned(ROOT.parents[1] / (name + ".md"), spec[name + "_sha256"])
    return digest(read(ROOT / TEST))


def check_control(first, expected):
    observed = dict(first, rank=1, function_line=first["function_evidence"]["start"])
    check(equal_json({key: observed[key] for key in expected}, expected), "control identity drift")


def frozen(folder, spec):
    files = verify_manifest(folder, spec["cohort_manifest_sha256"])
    check(len(files) == 15 and digest(files["candidates.tsv"]) == spec["candidates_sha256"],
          "wrong cohort manifest or roster")
    plan, run, proof, reviews = [json.loads(files[k + ".json"]) for k in
                                ("plan", "dry-run", "verified", "role-review")]
    check(proof["replay"] == "byte-identical" and proof["persisted_readback"] is True
          and proof["plan_sha256"] == run["plan_sha256"] == digest(files["plan.json"])
          and proof["launcher_sha256"] == plan["launcher_sha256"]
          and run["dry_run"] is True and plan["base"] == discovery.BASE
          and plan["source_sha256"] == q.HASHES and plan["reservation_sha256"] == discovery.RESERVATIONS
          and plan["catalog_sha256"] == discovery.CATALOG, "unverified inputs")
    for name, sha in proof["artifacts"].items():
        check(digest(files[name]) == sha, "cohort proof drift")
    rows, holds = run["rows"], table(files["holds.tsv"])
    flat = table(files["candidates.tsv"])
    for rank, (r, saved) in enumerate(zip(rows, flat, strict=True), 1):
        values = cohort.flatten(r, rank, SimpleNamespace(used=reviews))
        check(saved == {k: str(v) for k, v in values.items()}, f"candidate mismatch at rank {rank}")
    skips = [[r[k] for k in cohort.HOLD_KEYS] for r in holds]
    totals = cohort.summarize(rows, skips)
    check(equal_json(totals, run["totals"]) and equal_json(totals, proof["totals"])
          and totals["traits"] == totals["pairs"] == len(rows) == cohort.LIMIT
          and totals["proteins"] == 20 and totals["namespaces"] == {"CDD": 18, "InterPro": 7}
          and totals["examples"] == 125 and totals["siblings"] == 100
          and totals["skips"] == len({pair(r) for r in holds}) == 131, "reviewed scope drift")
    check_control(rows[0], spec["control"])
    check(equal_json(json.loads(files["one/control.json"])["rows"], rows[:1])
          and files["holds.tsv"].startswith(files["one/holds.tsv"]), "lost original control or holds")
    return rows, holds, reviews, totals


def record_path(row):
    name = row.get("record_path") or row.get("path") or row.get("trait_path")
    check(name and Path(name).is_relative_to("data/traits/sequence") and ".." not in Path(name).parts
          and Path(name).as_posix() == name and name.endswith(".yaml"), "unsafe record path")
    return name


def check_unique(rows, holds):
    paths = {record_path(r) for r in rows}
    keys = {pair(r) for r in rows}
    check(len(paths) == len(keys) == len({r["trait_id"] for r in rows}) == len(rows),
          "overlap in traits, paths or pairs")
    check(all(r["reason"].strip() for r in holds) and not keys.intersection(map(pair, holds)),
          "lost hold or held pair selected")
    return {"distinct_traits": len({r["trait_id"] for r in rows}), "distinct_paths": len(paths),
            "distinct_pairs": len(keys)}


def identity_pins(row):
    return {k: row[k] for k in writer.PIN_FIELDS}


def shared_links(reservations, rows, refs, preserve, fetch):
    targets = {r["protein_id"] for r in rows}
    prior = set()
    for item in reservations:
        trait, pid = pair(item)
        if pid not in targets:
            continue
        prior.add(pid)
        pins = identity_pins(refs[pid])
        doc = yaml.safe_load(fetch(record_path(item)))
        check(doc["identifier"] == trait, "reserved record drift")
        linked = [e for e in doc.get("canonical_examples", []) if e["protein_id"] == pid
                  and set(writer.PIN_FIELDS).intersection(e)]
        for ex in linked:
            check(set(writer.PIN_FIELDS).issubset(ex) and equal_json(identity_pins(ex), pins),
                  "shared protein link drift")
        if item.get("status") == q.VERIFIED or item.get("proposal") == "first_ten":
            check(len(linked) == 1 and equal_json(post.pins(item), pins), "lost prior link")
        if trait == preserve:
            check(len(linked) == 1 and pid == rows[0]["protein_id"], "control sibling link drift")
    check(any(r["trait_id"] == preserve and r["protein_id"] == rows[0]["protein_id"]
              for r in reservations), "missing preserved trait")
    for row in rows:
        check(equal_json(row["added_fields"], identity_pins(refs[row["protein_id"]]))
              and row["protein_used_on_other_reserved_trait"] is (row["protein_id"] in prior),
              "registry identity mismatch")
    return prior


def exclusions(root, base, spec, rows, holds, refs):
    traits, pairs = discovery.reservations(root)
    raw = [pinned(root / name, sha) for name, sha in discovery.RESERVATIONS.items()]
    old = json.loads(raw[0])["rows"]
    interpro, installed, candidates, held = map(table, raw[1:])
    reserved = old + interpro + candidates + held
    counts = check_unique(reserved + rows, holds)
    check({pair(r) for r in reserved} == pairs and len(traits) == len(reserved) == 337
          and counts["distinct_paths"] == 362, "reservation drift")
    for item in installed:
        check(digest(blob(base, record_path(item))) == item["projected_record_sha256"],
              "merged installation drift")
    for item in holds:
        check(digest(blob(base, record_path(item))) == item["record_sha256"], "skipped record drift")
    shared = shared_links(reserved, rows, refs, spec["preserve_trait"], lambda p: blob(base, p))
    return {**counts, "reserved": len(reserved), "quarantines": sum(r["status"] == q.HELD for r in old),
            "interpro": dict(Counter(r["proposal"] for r in interpro)),
            "merged_checked": len(installed), "pfam": len(candidates) + len(held),
            "skips": dict(Counter(r["reason"] for r in holds)), "shared_proteins": len(shared)}


def load_sources(args, rows):
    base = args.released_base
    check(revision(f"{base}:data/grounding") == revision(f"{discovery.BASE}:data/grounding")
          == revision(f"{q.PIN}:data/grounding"), "grounding tree changed")
    refs, stats = post.grounding(ROOT, False)
    facts, bound, manifests = discovery.qualification()
    check(not facts.intersection(r["trait_id"] for r in rows)
          and not bound.intersection(record_path(r) for r in rows), "assertion or binding overlap")
    stats["manifests"] = manifests
    stats["snapshots"] = revision(f"{base}:data/grounding_snapshots")
    registry = blob(base, q.REGISTRY)
    check(digest(registry) == q.HASHES["registry"], "registry drift")
    ids = {r["protein_id"] for r in rows}
    locations = {}
    for n, line in enumerate(io.BytesIO(registry), 1):
        pid = json.loads(line)["protein_id"]
        if pid in ids:
            locations[pid] = n, digest(line)
    root = args.work_root
    catalog = json.loads(pinned(root / "registry-continuation-20261213/inputs/fasta-catalog.json",
                                discovery.CATALOG))
    fasta = args.fasta or Path(catalog["local_path"])
    check(catalog["object_sha256"] == q.HASHES["fasta"]
          and fasta.stat().st_size == catalog["size_bytes"], "catalog mismatch")
    profiles = q.indexed_lines(args.profiles or args.main / "data/profiles/profiles.jsonl",
                               "accession", ids, q.HASHES["profiles"])
    dat = q.dat_index(args.dat or root / "pfam-all-taxa-20261220/inputs/uniprot_sprot.dat.gz", ids)
    sequences = q.fasta_index(fasta, ids)
    check(locations.keys() == profiles.keys() == dat.keys() == sequences.keys() == ids,
          "incomplete source index")
    return (refs, locations, profiles, dat, sequences), stats


def recheck(base, row, source, reviews):
    trait, pid = pair(row)
    path = record_path(row)
    raw = blob(base, path)
    check(row["blob"] == revision(f"{base}:{path}") == revision(f"{discovery.BASE}:{path}")
          and digest(raw) == row["record_sha256"], "original Git blob drift")
    doc = yaml.safe_load(raw)
    check(doc["identifier"] == trait and doc["trait_axis"] == "SEQUENCE"
          and not discovery.EXCLUDE.search(path) and not discovery.EXCLUDE.search(doc["label"]),
          "record subject drift")
    proof, reason = discovery.role(source[3][pid])
    check(not reason and equal_json(proof, row["function_evidence"]), "reviewed role drift")
    if proof["field"] == "CC FUNCTION":
        review = reviews[pid]
        check(review["decision"] == "direct" and review["reason"].strip()
              and equal_json(proof, review["proof"]) and review["dat_row_sha256"] == digest(source[3][pid]),
              "missing direct role review")
    matches = [i for i, e in enumerate(doc["canonical_examples"]) if e["protein_id"] == pid]
    check(matches == [row["example_number"] - 1], "wrong target example")
    index = matches[0]
    example = doc["canonical_examples"][index]
    before = discovery.coverage(doc, path, source[0])
    check(not before["strict"] and not before["qualified"]
          and example["source"] == "SWISSPROT_PROFILE" and example["taxon_id"] == discovery.TAXA[0]
          and example.get("qualification_status", q.LEGACY) == q.LEGACY
          and not set((*writer.PIN_FIELDS, "sequence", "features", "trait_occurrences")).intersection(example),
          "existing coverage, qualification or wrong source")
    actual, reason = discovery.evidence(trait, pid, source, raw, doc, path, index, before, proof)
    check(actual and not reason, f"identity evidence failed: {reason}")
    # The reservation and shared-carrier flags are checked against the ledgers separately.
    evidence = {k: v for k, v in row.items() if k not in
                {"reserved_trait", "reserved_pair", "protein_used_on_other_reserved_trait"}}
    check(row["reserved_trait"] is False and row["reserved_pair"] is False
          and equal_json(actual, evidence), "snapshot, membership or projection drift")
    after = writer.render_link(raw, trait, pid, actual["added_fields"]).encode()
    check(digest(after) == row["projected_sha256"], "projected bytes drift")
    return raw, after


def live_status(live, original, projected):
    check(original != projected and live in (original, projected), "unexpected live bytes")
    return "eligible" if live == original else "already_linked"


def check_phase(statuses, scope, installed):
    check(len(statuses) == cohort.LIMIT and scope in ("one", "batch"), "wrong phase size")
    count = (1 if scope == "one" else len(statuses)) if installed else int(scope == "batch")
    check(statuses == ["already_linked"] * count + ["eligible"] * (len(statuses) - count),
          "unexpected linked ranks")


def planned_row(row, rank, status):
    return {"rank": rank, "trait_id": row["trait_id"], "protein_id": row["protein_id"],
            "record_path": record_path(row), "record_sha256": row["record_sha256"],
            "pins": row["added_fields"], "expected_sha256": row["projected_sha256"],
            "status": status}


def current(base, scope, rows, images, installed):
    statuses = [live_status(read(ROOT / record_path(r)), *image)
                for r, image in zip(rows, images, strict=True)]
    check_phase(statuses, scope, installed)
    active = rows[:1] if scope == "one" else rows
    live = [planned_row(r, i, statuses[i-1]) for i, r in enumerate(active, 1)]
    paths = sorted(r["record_path"] for r in live if r["status"] == "already_linked")
    stats = git(*post.DIFF, "--numstat", base).decode().splitlines()
    check(stats == ["3\t0\t" + name for name in paths], "unexpected diff or path")
    git("diff", "--check", base)
    patch = git(*post.DIFF, *post.PATCH_FORMAT, base, "--", "data/traits")
    check(bool(patch) == bool(paths), "patch presence mismatch")
    return live, patch


def metadata(rows):
    result = {}
    for r in rows:
        path = record_path(r)
        info = (ROOT / path).stat()
        result[path] = {"inode": info.st_ino, "mtime_ns": info.st_mtime_ns, "size": info.st_size}
    return result


def verify_write(live, result, before, after, old_patch, new_patch, repeat):
    check(live and all(r["status"] in ("already_linked", "eligible") for r in live),
          "unknown writer status")
    expected = [{"trait_id": r["trait_id"], "protein_id": r["protein_id"],
                 "record_sha256": r["expected_sha256"]} for r in live if r["status"] == "eligible"]
    check(equal_json(result, {"count": len(expected), "rows": expected}), "writer receipt mismatch")
    for row in live:
        path = record_path(row)
        if row["status"] == "already_linked":
            check(before[path] == after[path], "linked file changed")
    if repeat:
        check(not expected and before == after and old_patch == new_patch, "repeat changed state")
    else:
        check(expected and old_patch != new_patch, "missing installation")


def compare(rows, images, refs):
    results = []
    for rank, (row, image) in enumerate(zip(rows, images, strict=True), 1):
        raw, projected = image
        path = record_path(row)
        installed = read(ROOT / path)
        check(installed == projected, "postimage mismatch")
        for content in (raw, installed):
            discovery.check_record(yaml.safe_load(content), path, refs)
        adapted = dict(row, path=path, independent_status=q.VERIFIED, record_blob=row["blob"],
                       examples_checked=row["prior"]["examples"], ledger_index=rank-1)
        result = post.compare(ROOT, (adapted, raw, row["blob"], None), refs)
        result.pop("write_receipt")
        result["rank"] = rank
        results.append(result)
    totals = {"strict_gains": sum(r["strict_after"] - r["strict_before"] for r in results),
              "unchanged_siblings": sum(r["siblings_checked"] - r["sibling_changes"] for r in results),
              "examples": sum(r["examples_checked"] for r in results),
              "reversals": sum(r["byte_recovery"] and r["full_record_recovery"] for r in results),
              "coordinate_changes": sum(r["coordinate_changes"] for r in results),
              "qualification_changes": sum(r["qualification"] != q.LEGACY for r in results)}
    check(totals["strict_gains"] == totals["reversals"] == len(rows)
          and totals["unchanged_siblings"] == sum(r["unchanged_siblings"] for r in rows)
          and not totals["coordinate_changes"] and not totals["qualification_changes"], "readback totals")
    return cohort.table(list(results[0]), [r.values() for r in results]), totals


def validation_counts(log, labels):
    observed = {}
    for key, expected in labels.items():
        hits = re.findall(rf"^ *{re.escape(key)}: +(\d+) *$", log, re.M)
        check(hits == [str(expected)], f"unexpected validator counter: {key}")
        observed[key] = int(hits[0])
    return observed


def validators(args, out, plan, run):
    targets = [ROOT / r["record_path"] for r in plan["rows"]]
    commands = {
        "strict": [ROOT / "scripts/validate_strict.py", "--workers", "1",
                   "--out", out / "strict.tsv", *targets],
        "semantic": [args.main / "scripts/validate_uniprot_grounding.py",
                     "--registry", ROOT / q.REGISTRY, "--out", out / "semantic.tsv", *targets],
        "writers": [ROOT / "scripts/audit_writers.py"],
        "tests": ["-m", "pytest", "--noconftest", "-p", "no:cacheprovider", "-q", TEST],
    }
    if run:
        for key, command in commands.items():
            check(not os.path.lexists(out / (key + ".tsv")), "existing validation report")
            cmd = list(map(str, [sys.executable, "-B", *command]))
            with (out / (key + ".log")).open("xb") as log:
                log.write((shlex.join(cmd) + "\n").encode())
                log.flush()
                subprocess.run(cmd, cwd=ROOT, check=True, stdout=log, stderr=subprocess.STDOUT,
                               env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
    logs = {key: read(out / (key + ".log")).decode() for key in commands}
    for key in ("strict", "semantic"):
        check(len(read(out / (key + ".tsv")).splitlines()) == 1, "validator findings")
    ground = plan["grounding"]
    strict = validation_counts(logs["strict"], {"files scanned": len(targets), "files with ERROR": 0,
                                                "total ERROR rows": 0})
    semantic = validation_counts(logs["semantic"], {
        "files scanned": len(targets), "registry proteins": ground["registry_references"],
        "source evidence objects": ground["manifests"]["occurrence_evidence"]["rows"],
        "qualified record bindings": ground["manifests"]["qualified_record_bindings"]["rows"],
        "UniProt membership objects": ground["other_jsonl_rows"]["uniprot_memberships.jsonl"],
        "semantic findings": 0})
    check("OK: every writer of a trait record" in logs["writers"]
          and re.search(r"(?m)^[1-9]\d* passed(?:, [0-9]+ warnings?)? in ", logs["tests"]), "audit or regressions failed")
    hashes = {p.name: digest(read(p)) for p in out.iterdir()
              if p.suffix == ".log" or p.name in ("strict.tsv", "semantic.tsv")}
    save(out, "validation.json", serialized({"strict": strict, "semantic": semantic,
                                            "sha256": hashes, "snapshots": ground["snapshots"]}), run)


def verify_receipt(receipt, plan, patch, prior, observed, repeat):
    """Check the writer's claims independently of the manifest that preserved them."""
    expected = plan["rows"]
    if repeat:
        expected = [dict(r, status="already_linked") for r in expected]
    check(receipt.get("writer") == WRITER and receipt["plan_sha256"] == digest(serialized(plan))
          and receipt["patch_sha256"] == digest(patch)
          and equal_json(receipt["metadata_after"], observed), "saved writer evidence drift")
    check(equal_json(receipt["before"], dict(Counter(r["status"] for r in expected))),
          "wrong writer phase")
    before = receipt["metadata_before"]
    changed = {record_path(r) for r in expected if r["status"] == "eligible"}
    check(isinstance(before, dict) and isinstance(observed, dict) and before.keys() == observed.keys()
          and {record_path(r) for r in expected} <= observed.keys(), "writer metadata paths")
    for path, info in observed.items():
        for stamp in (before[path], info):
            check(isinstance(stamp, dict) and set(stamp) == {"inode", "mtime_ns", "size"}
                  and all(type(value) is int for value in stamp.values()), "invalid writer metadata")
        if path not in changed:
            check(before[path] == info, "unexpected metadata change")
    verify_write(expected, receipt["applied"], before, observed, prior, patch, repeat)
    return receipt["applied"]["count"]


def gate(out, args, rows, test_sha):
    first = rows[0]
    files = verify_manifest(out, args.accepted_control_sha256, PROOF)
    plan, applied, readback, repeat = [json.loads(files[k + ".json"])
                                       for k in ("plan", "apply", "readback", "repeat")]
    check(plan["scope"] == "one" and plan["base"] == args.released_base
          and plan["launcher_sha256"] == args.launcher_sha256 and plan["test_sha256"] == test_sha
          and plan["dry_run"] is True and equal_json(plan["before"], {"eligible": 1})
          and equal_json(plan["projected_new_strict"], 1)
          and equal_json(plan["rows"], [planned_row(first, 1, "eligible")])
          and files["plan.json"] == serialized(plan)
          and equal_json(readback, {"strict_gains": 1, "reversals": 1,
                                     "unchanged_siblings": first["unchanged_siblings"],
                                     "examples": first["prior"]["examples"],
                                     "coordinate_changes": 0, "qualification_changes": 0}),
          "missing or stale control approval evidence")
    path = record_path(first)
    # Later stages may have installed the remaining records. Compare their
    # historical metadata across control receipts, and the control itself to disk.
    observed = applied["metadata_after"]
    check(isinstance(observed, dict) and set(observed) == {record_path(r) for r in rows}
          and equal_json(observed[path], metadata([first])[path]), "control metadata drift")
    verify_receipt(applied, plan, files["identity.patch"], b"", observed, False)
    verify_receipt(repeat, plan, files["identity.patch"], files["identity.patch"], observed, True)
    check(git(*post.DIFF, *post.PATCH_FORMAT, args.released_base, "--", path) == files["identity.patch"]
          and digest(read(ROOT / path)) == first["projected_sha256"], "installed control drift")
    validators(args, out, plan, False)


def load_plan(args, spec, out, test_sha):
    prior = args.work_root / PRIOR
    decisions = {name: digest(read(prior / name)) for name in
                 ("accept-registry.md", "qa-registry.md", "qa-interpro.md")}
    check(decisions["accept-registry.md"] == cohort.DECISION, "prior decision drift")
    rows, holds, reviews, totals = frozen(prior / "registry/.temp/cohort", spec)
    if args.scope == "batch":
        gate(PRIVATE / "one", args, rows, test_sha)
    source, grounding = load_sources(args, rows)
    reserved = exclusions(args.work_root, args.released_base, spec, rows, holds, source[0])
    images = [recheck(args.released_base, r, source, reviews) for r in rows]
    installed = args.stage not in ("plan", "apply")
    live, patch = current(args.released_base, args.scope, rows, images, installed)
    new = args.stage == "plan"
    if new:
        out.mkdir(mode=0o700)
    check(out.resolve() == out and out.is_dir(), "unexpected receipt directory")
    save(out, "launcher.sha256", f"{args.launcher_sha256}  {LAUNCHER.relative_to(ROOT)}\n".encode(), new)
    initial = live
    if installed:
        initial = json.loads(read(out / "plan.json"))["rows"]
        check(equal_json([{**r, "status": "already_linked"} for r in initial], live),
              "plan disagrees with current identities")
    check_phase([r["status"] for r in initial] + ["eligible"] * (len(rows) - len(initial)),
                args.scope, False)
    plan = {"scope": args.scope, "branch": spec["branch"], "base": args.released_base,
            "tree": spec["queue_tree"], "launcher_sha256": args.launcher_sha256,
            "test_sha256": test_sha, "python": sys.version.split()[0], "control_plan_sha256": CONTROL_PLAN,
            "accepted_control_sha256": args.accepted_control_sha256, "decisions": decisions,
            "source_sha256": q.HASHES, "catalog_sha256": discovery.CATALOG,
            "cohort_manifest_sha256": spec["cohort_manifest_sha256"], "candidates_sha256": spec["candidates_sha256"],
            "reservation_sha256": discovery.RESERVATIONS, "exclusions": reserved, "grounding": grounding,
            "rechecked": totals, "dry_run": True, "before": dict(Counter(r["status"] for r in initial)),
            "rows": initial, "projected_new_strict": sum(r["status"] == "eligible" for r in initial)}
    save(out, "plan.json", serialized(plan), new)
    return plan, rows, images, source[0], live, patch


def run_writer(args, out, spec, plan, rows, images, live, patch, repeat):
    name = "repeat.json" if repeat else "apply.json"
    check(not os.path.lexists(out / name) and (repeat or not os.path.lexists(out / "identity.patch")),
          "prior installation receipt")
    check(workspace(args, spec) == plan["test_sha256"], "changed tests")
    if args.scope == "batch":
        gate(PRIVATE / "one", args, rows, plan["test_sha256"])
    before = metadata(rows)
    check(current(args.released_base, args.scope, rows, images, repeat) == (live, patch),
          "phase changed before writer")
    applied = writer.apply_eligible(live, ROOT)
    after = metadata(rows)
    _, new_patch = current(args.released_base, args.scope, rows, images, True)
    verify_write(live, applied, before, after, patch, new_patch, repeat)
    for r in rows[len(live):]:
        check(before[record_path(r)] == after[record_path(r)], "out-of-scope file changed")
    result = {"plan_sha256": digest(serialized(plan)), "writer": WRITER,
              "before": dict(Counter(r["status"] for r in live)), "applied": applied,
              "patch_sha256": digest(new_patch), "metadata_before": before, "metadata_after": after}
    save(out, "identity.patch", new_patch, not repeat)
    save(out, name, serialized(result), True)
    return new_patch


def check_receipt(out, plan, patch, rows, repeat):
    receipt = json.loads(read(out / ("repeat.json" if repeat else "apply.json")))
    prior = patch if repeat else (read(PRIVATE / "one/identity.patch") if plan["scope"] == "batch" else b"")
    return verify_receipt(receipt, plan, patch, prior, metadata(rows), repeat)


def finish(out, plan, patch, active, totals, written, repeated, create):
    stats = git(*post.DIFF, "--numstat", plan["base"]).decode().splitlines()
    adds, deletes = (sum(int(line.split("\t")[i]) for line in stats) for i in (0, 1))
    summary = f"""# M5 PTM yeast registry QA, {plan['scope']}

Branch {plan['branch']} at {plan['base']}. Launcher SHA-256 {plan['launcher_sha256']}.
The reviewed manifest SHA-256 is {plan['cohort_manifest_sha256']}.
The exclusion check covered {plan['exclusions']['distinct_traits']} distinct traits,
{plan['exclusions']['distinct_paths']} paths and {plan['exclusions']['distinct_pairs']} pairs.
The preserved skip count is {sum(plan['exclusions']['skips'].values())}.

The scope covers {len(active)} traits, {len({r['protein_id'] for r in active})} proteins and
{len({pair(r) for r in active})} pairs. Projected additional strict gains were
{plan['projected_new_strict']}. The registered writer installed {written} new links.
Readback verified {totals['strict_gains']} net strict gains across {totals['examples']} examples,
{totals['unchanged_siblings']} unchanged siblings and {totals['reversals']} exact reversals.
Qualification changes were {totals['qualification_changes']} and coordinate changes were
{totals['coordinate_changes']}. The patch affects {len(stats)} files with +{adds}/-{deletes}.
Its SHA-256 is {digest(patch)}.

See comparison.tsv for individual records and validation.json for scoped validation results.
The writer audit and focused tests passed. The live repeat wrote {repeated} records.
File inodes, nanosecond modification times, sizes and the patch were unchanged on repeat.
Stop for independent review. No further scope is authorized by this receipt.
"""
    save(out, "qa.md", summary.encode(), create)
    check({p.name for p in out.iterdir()} - {"SHA256SUMS"} == PROOF, "unexpected proof set")
    body = "".join(f"{digest(read(out / name))}  {name}\n" for name in sorted(PROOF)).encode()
    save(out, "SHA256SUMS", body, create)
    verify_manifest(out, digest(body), PROOF)


def execute(args):
    spec = json.loads(pinned(PRIVATE / "provisional-control.json", CONTROL_PLAN))
    test_sha = workspace(args, spec)
    out = PRIVATE / args.scope
    plan, rows, images, refs, live, patch = load_plan(args, spec, out, test_sha)
    if args.stage == "plan":
        return
    active = rows[:len(live)]
    if args.stage == "apply":
        patch = run_writer(args, out, spec, plan, rows, images, live, patch, False)
    save(out, "identity.patch", patch, False)
    written = check_receipt(out, plan, patch, rows, False)
    comparisons, totals = compare(active, images[:len(active)], refs)
    save(out, "comparison.tsv", comparisons, args.stage == "apply")
    save(out, "readback.json", serialized(totals), args.stage == "apply")
    if args.stage == "apply":
        return
    validators(args, out, plan, args.stage == "validate")
    check(workspace(args, spec) == test_sha
          and current(args.released_base, args.scope, rows, images, True) == (live, patch),
          "post-validation drift")
    if args.stage == "validate":
        return
    if args.stage == "repeat":
        run_writer(args, out, spec, plan, rows, images, live, patch, True)
    repeated = check_receipt(out, plan, patch, rows, True)
    finish(out, plan, patch, active, totals, written, repeated, args.stage == "repeat")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "apply", "validate", "repeat", "check"))
    parser.add_argument("--scope", choices=("one", "batch"), required=True)
    parser.add_argument("--released-base", required=True)
    parser.add_argument("--launcher-sha256", required=True)
    parser.add_argument("--accepted-control-sha256")
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--main", type=Path, required=True)
    for name in ("profiles", "dat", "fasta"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    args.work_root = args.work_root.resolve()
    args.main = args.main.resolve()
    execute(args)


if __name__ == "__main__":
    main()
