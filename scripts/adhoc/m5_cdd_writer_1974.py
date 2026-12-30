"""PTM M5 #1974, 2026-12-29. Install only the sealed CDD legacy identity previews.

Run offline with Python -B from the queue checkout. Supply --review (the private
CDD receipt directory), --released-base and --code-sha256 (SHA-256 of the two
lines produced by shasum -a 256 on this file and its test, in that order).
Save each private stdout in ../writer-{one,rest}/{plan,apply,repeat}.json.
Inspect the dry plan before apply --plan-sha256. Repeat also needs --apply-sha256.
Only after separate release may rest use --first-sha256 and --first-repeat-sha256.
No discovery or inference. Holds enter only byte and scope checks.
"""

import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import sys

import yaml

import m5_cdd_review_1973 as review
import m5_interpro_writer_1969 as prior
from m5_interpro_writer_1969 import io, previous, q, regular
from m5_registry_batch_qa import ROOT, check, digest, equal_json, serialized

BASE = "7eec25f85148dcba5677b49abafebce2bffa4f61"
TREE = "74aaa5950e49b597e5dfd632a1c38bcbc2e5130e"
BRANCH = "m5/cdd-eight-links-after-1975"
SCRIPT = "scripts/adhoc/m5_cdd_writer_1974.py"
TEST = "tests/test_m5_cdd_writer_1974.py"
FULL = "02ed96edf7bc944102dc957af90ce49ff54aea996a93242b67640867e697a484"
QA = "8afdbecd9f12b8960d50f411c5e7f143b9020a2c6b4f9dfe803398d0e8b36d55"
MANIFEST = "6d455be086c728fb3e7cbb3dea825b05a86beeb56c3d81b55f48218700985e2e"


def workspace(args):
    check(args.released_base == BASE and sys.dont_write_bytecode and Path.cwd() == ROOT == io.ROOT
          and ROOT.parts[-2:] == ("cdd", "work") and Path(__file__).absolute() == ROOT / SCRIPT
          and os.getenv("GIT_NO_LAZY_FETCH") == os.getenv("GIT_NO_REPLACE_OBJECTS") == "1"
          and os.getenv("GIT_OPTIONAL_LOCKS") == "0"
          and not any(k in os.environ for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                                                 "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")), "wrong environment")
    check(io.revision("--show-toplevel") == str(ROOT) and io.revision("HEAD") == BASE
          and io.git("branch", "--show-current").decode().strip() == BRANCH
          and io.revision("HEAD^{tree}") == TREE and io.revision(review.BASE + "^{tree}") == review.TREE
          and io.revision(BASE + ":data/traits") == io.revision(review.BASE + ":data/traits")
          and io.revision(BASE + ":data/grounding") == io.revision(review.BASE + ":data/grounding")
          == io.revision(io.discovery.BASE + ":data/grounding"), "queue or grounding drift")
    check(not io.git(*io.post.DIFF, "--cached", "--name-only", BASE)
          and set(io.git("ls-files", "--others", "-z").decode().split("\0")) == {"", SCRIPT, TEST}
          and digest(prior.code_pins((SCRIPT, TEST))) == args.code_sha256, "staging, extras or code drift")
    check(Path(io.writer.__file__) == ROOT / "scripts/plant_registry_link_apply.py", "wrong editor")
    for module in (prior, review, previous, previous.pilot.previous, previous.post, io, io.discovery,
                   io.post, q, io.writer, sys.modules["record_io"]):
        path = regular(Path(module.__file__))
        check(io.read(path) == io.blob(BASE, path.relative_to(ROOT).as_posix()), "dependency drift")


def approved(plan, full, control):
    rows = full["rows"]
    check(plan["scope"] == "CDD/name_review" and plan["tree"] == review.TREE
          and plan["base"] == full["base"] == review.BASE and plan["priority_sha256"] == review.PRIORITY
          and plan["sources"] == full["sources"] == q.HASHES and plan["release"] == q.RELEASE
          and plan["cap"] == q._MAX_CLASSIFICATIONS and full["stage"] == "full"
          and full["examined"] == len(rows) == review.LIMIT and full["projected"] == 8 and full["held"] == 2
          and full["backfill"] is full["substitutions"] is False
          and all(full[k] == 0 for k in ("pending", "writes", "role_claims", "site_claims", "approvals",
                                         "promotions", "qualification_changes")), "wrong review scope")
    io.check_unique(rows, [])
    selected, holds = [], []
    for n, (slot, row) in enumerate(zip(plan["rows"], rows, strict=True), 1):
        check(type(row["rank"]) is int and row["rank"] == n and row["trait_id"].startswith("CDD:")
              and equal_json(slot, {k: row[k] for k in slot}), "slot drift")
        if row["disposition"] == "held":
            check("added_fields" not in row and "projected_sha256" not in row, "projected hold")
            holds.append(row)
        else:
            check(row["disposition"] == "identity_preview" and row["review_scope"] == "identity_only"
                  and row["role_assigned"] is False and row["function_evidence"] is None
                  and row["binding_hits"] == row["assertion_hits"] == row["coordinate_claims"] == 0
                  and row["qualification"] == q.LEGACY and row["schema_and_semantics_before_after"] == "pass"
                  and row["reversed_sha256"] == row["record_sha256"] and row["full_byte_reversal"] is True
                  and row["historical_snapshot_exact"] is row["residues_equal"] is row["reviewed"]
                  is row["nonfragment"] is True, "unapproved change")
            selected.append(row)
    io.check_unique(selected, holds)
    blocked = {r["protein_id"] for r in holds}
    carriers = {r["protein_id"] for r in selected}
    check(len(holds) == len(blocked) == 2 and not blocked & carriers and len(carriers) == 5
          and len(selected) == 8 and selected[0]["rank"] == 1 and equal_json(selected[:1], control["rows"])
          and sum(r["unchanged_siblings"] for r in selected) == 33, "control, hold or sibling drift")
    return selected, holds


def sealed(folder):
    """Only receipt paths are opened. Review code comes from this checkout."""
    qa = io.pinned(regular(folder.parent / "lead/cdd-qa.md"), QA)
    io.pinned(regular(folder / "full-checks/SHA256SUMS"), MANIFEST)
    raw = {}
    for name in ("plan", "control", "repeat", "full"):
        filename = name + ".json"
        raw[name] = io.read(regular(folder / "pilot-v2" / filename))
        check(raw[name] == io.read(regular(folder / "full-replay" / filename)), "fresh replay drift")
    check(digest(raw["full"]) == FULL and raw["control"] == raw["repeat"], "batch drift")
    full, plan = json.loads(raw["full"]), json.loads(raw["plan"])
    check(full["plan_sha256"] == digest(raw["plan"]) and full["control_sha256"] == digest(raw["control"])
          and all(p.encode() in qa for p in (FULL, MANIFEST, full["plan_sha256"], full["control_sha256"]))
          and plan["code"] == {k: digest(io.blob(BASE, k)) for k in (review.SCRIPT, review.TEST)},
          "unbound review")
    return approved(plan, full, json.loads(raw["control"]))


def verify(rows, holds):
    raw = io.blob(BASE, q.REGISTRY)
    check(digest(raw) == q.HASHES["registry"] and io.read(regular(ROOT / q.REGISTRY)) == raw, "registry drift")
    refs, locations = {}, {}
    for n, line in enumerate(BytesIO(raw), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in refs, "duplicate registry key")
        refs[pid], locations[pid] = ref, (n, digest(line))
    facts, bound, manifests = io.discovery.qualification()
    images = []
    for r in rows + holds:
        name, pid = io.record_path(r), r["protein_id"]
        check(locations[pid] == (r["registry_line"], r["registry_row_sha256"]), "registry location drift")
        if r["disposition"] == "held":
            before = io.blob(BASE, name)
            check(io.revision(f"{BASE}:{name}") == r["blob"] and digest(before) == r["record_sha256"],
                  "hold preimage drift")
            images.append((before, before))
            continue
        check(name not in bound and r["trait_id"] not in facts and refs[pid]["taxon_id"] == r["taxon_id"]
              and not q.validate_protein_reference(refs[pid], path=Path(q.REGISTRY), line=r["registry_line"]),
              "bound record or invalid reference")
        before, after = previous.pilot.previous.image(BASE, r, refs)
        doc, changed = yaml.safe_load(before), yaml.safe_load(after)
        i = r["example_number"] - 1
        ex = doc["canonical_examples"][i]
        classes = ex["family_classifications"]
        check(doc["trait_axis"] == "SEQUENCE" and ex["source"] == r["source"] == "SWISSPROT_PROFILE"
              and ex["fetched_at"] == r["fetched_at"] and classes == r["stored_classifications"]
              and len(classes) == min(r["classification_count"], q._MAX_CLASSIFICATIONS)
              and r["classification_cap"] == q._MAX_CLASSIFICATIONS and 1 <= r["classification_rank"] <= len(classes)
              and classes[r["classification_rank"] - 1] == r["trait_id"]
              and equal_json(r["added_fields"], io.identity_pins(r)), "historical example drift")
        for record, key in ((doc, "prior"), (changed, "projected")):
            io.discovery.check_record(record, name, refs)
            check(equal_json(io.discovery.coverage(record, name, refs), r[key]), "coverage drift")
        check(r["prior"]["siblings_checked"] == r["unchanged_siblings"]
              and r["prior"]["qualified"] == r["prior"]["linked"] == r["prior"]["strict"] == 0
              and equal_json(r["projected"], dict(r["prior"], strict=1, linked=1))
              and q.project(before, doc, i, name, r["added_fields"], refs) == digest(after), "reversal drift")
        images.append((before, after))
    return refs, images, manifests


def live(rows, images, count):
    names = [io.record_path(r) for r in rows]
    check(io.git("ls-files", "-v", "--", *names).decode().splitlines() == ["H " + p for p in sorted(names)],
          "unexpected materialization")
    for i, (name, pair) in enumerate(zip(names, images, strict=True)):
        path = regular(ROOT / name)
        check(not path.stat().st_mode & 0o111 and io.read(path) == pair[int(i < count)], "wrong disk state")
    diff = io.post.DIFF
    check(io.git(*diff, "--numstat", BASE).decode().splitlines() == ["3\t0\t" + p for p in sorted(names[:count])]
          and not io.git(*diff, "--summary", BASE), "unexpected checkout changes")
    io.git(*diff, "--check", BASE)
    patch = io.git(*diff, "--full-index", *io.post.PATCH_FORMAT, BASE, "--", "data/traits")
    check(bool(patch) == bool(count), "missing or extra patch")
    return patch


def execute(args):
    rest, repeat = args.scope == "rest", args.stage == "repeat"
    check(args.scope in ("one", "rest") and args.stage in ("plan", "apply", "repeat")
          and bool(args.plan_sha256) == (args.stage != "plan") and bool(args.apply_sha256) == repeat
          and bool(args.first_sha256) == bool(args.first_repeat_sha256) == rest, "missing or extra phase pins")
    workspace(args)
    selected, holds = sealed(args.review)
    refs, images, manifests = verify(selected, holds)
    all_rows = selected + holds
    rows = [{k: r[k] for k in ("rank", *previous.prior.FIELDS)} for r in selected]
    stop = len(rows) if rest else 1
    active = rows[int(rest):stop]
    installed = stop if repeat else int(rest)
    before = io.metadata(all_rows)
    old = live(all_rows, images, installed)
    meta = dict(base=BASE, tree=TREE, code_sha256=args.code_sha256, full_sha256=FULL, qa_sha256=QA,
                manifest_sha256=MANIFEST, registry_sha256=q.HASHES["registry"], grounding=manifests,
                previews=len(rows), holds=len(holds), siblings=sum(r["unchanged_siblings"] for r in rows),
                writer=io.WRITER, writes=0)
    plan = serialized(dict(meta, scope="one", rows=rows[:1]))
    if rest:
        totals = previous.readback(rows[:1], images[:1], refs)
        prior.receipt("one", "plan", digest(plan), plan)
        for stage, pin in (("apply", args.first_sha256), ("repeat", args.first_repeat_sha256)):
            prior.receipt("one", stage, pin, previous.post.receipt(plan, rows[:1], totals, stage == "repeat"))
        plan = serialized(dict(meta, scope="rest", rows=active, first_sha256=args.first_sha256,
                               first_repeat_sha256=args.first_repeat_sha256))
    if args.stage != "plan":
        prior.receipt(args.scope, "plan", args.plan_sha256, plan)
    if repeat:
        totals = previous.readback(rows[:stop], images[:stop], refs)
        prior.receipt(args.scope, "apply", args.apply_sha256, previous.post.receipt(plan, active, totals, False))
    workspace(args)
    check(equal_json(sealed(args.review), (selected, holds)) and live(all_rows, images, installed) == old
          and before == io.metadata(all_rows), "preflight drift")
    if args.stage == "plan":
        return plan
    status = "already_linked" if repeat else "eligible"
    requests = [io.planned_row(r, r["rank"], status) for r in active]
    result = io.writer.apply_eligible(requests, ROOT)
    workspace(args)
    after = io.metadata(all_rows)
    new = live(all_rows, images, stop)
    io.verify_write(requests, result, before, after, old, new, repeat)
    protected = {r["record_path"] for r in all_rows} - {r["record_path"] for r in active}
    check(all(before[p] == after[p] for p in protected)
          and equal_json(sealed(args.review), (selected, holds)), "protected metadata or receipt drift")
    totals = previous.readback(rows[:stop], images[:stop], refs)
    return previous.post.receipt(plan, active, totals, repeat)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("scope", choices=("one", "rest"))
    parser.add_argument("stage", choices=("plan", "apply", "repeat"))
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--released-base", required=True)
    parser.add_argument("--code-sha256", required=True)
    for key in ("plan", "apply", "first", "first-repeat"):
        parser.add_argument("--" + key + "-sha256")
    sys.stdout.buffer.write(execute(parser.parse_args()))


if __name__ == "__main__":
    main()
