"""PTM M5 #1966, 2026-12-28. Prepare gated writes from the sealed InterPro batch.

Only after independent release, run with Python -B from the assigned checkout.
Inputs: --work-root, --profiles, --lane (private pilot directory), --released-base
and the independent batch QA file --qa with --qa-sha256. Save stdout privately.
For scope one, inspect the default dry plan. Supply it via --plan and --plan-sha256
with --apply, then repeat the same invocation to verify a real zero-write replay.
After separate release, scope rest requires --first and --first-repeat with their
SHA-256 pins at every step. It retains the original sealed ranks, skipping all
holds. Only plant_registry_link_apply.apply_eligible may write record bytes.
"""

import sys

if __name__ == "__main__" and not sys.dont_write_bytecode:
    raise SystemExit("use Python -B")

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import m5_interpro_batch_1966 as batch
from m5_registry_batch_qa import ROOT, check, digest, equal_json, serialized

pilot, io = batch.pilot, batch.io
prior, post = pilot.deferred, pilot.deferred.post
BASE = pilot.BASE
SCRIPT = "scripts/adhoc/m5_interpro_writer_1966.py"
TEST = "tests/test_m5_interpro_writer_1966.py"
QA = "0d3fbb6e7908fee1bfed03e1b68154907667980913ad819459fa662269b08aa4"
MANIFEST = "133fce0a21b7e4a38d451e8703337984c23982ff42f692550f0a59ea4aacc1a1"


def workspace():
    """Tracked differences are checked against the exact postimages by live()."""
    check(Path.cwd() == ROOT and (ROOT / SCRIPT) == Path(__file__).resolve() and sys.dont_write_bytecode
          and io.revision("HEAD") == BASE and io.revision("HEAD^{tree}") == pilot.refresh.TREE
          and io.revision("HEAD:data/traits") == pilot.refresh.TRAITS and io.revision("refs/heads/main") == BASE
          and io.git("branch", "--show-current").decode().strip() == pilot.refresh.BRANCH,
          "unexpected writer checkout")
    check(not io.git("diff", "--cached", "--name-only", BASE)
          and not io.git("diff", "--name-only", BASE, "--", ".", ":(exclude)data/traits/**"),
          "staging or non-trait drift")
    extra = set(io.git("ls-files", "--others", "-z").decode().split("\0")) - {""}
    lock = "data/grounding/.grounding-registries.lock"
    if lock in extra:
        io_path = ROOT / lock
        check(io_path.is_file() and io_path.resolve() == io_path, "unexpected lock")
        extra.remove(lock)
    known = {pilot.SCRIPT, pilot.refresh.SCRIPT, batch.SCRIPT, batch.TEST, SCRIPT, TEST,
             "tests/test_m5_interpro_next50_1966.py"}
    check(extra <= known, "unexpected untracked inputs")
    for module in (io, io.writer, io.post, post, prior, pilot.previous, pilot.q, pilot.d,
                   pilot.tail, pilot.a, pilot.old, pilot.refresh.index, pilot.tail.p.pre.review):
        path = Path(module.__file__).resolve()
        check(io.read(path) == io.blob(BASE, path.relative_to(ROOT).as_posix()), "dependency drift")
    return dict(code=dict(launcher=digest(io.read(ROOT / pilot.SCRIPT)),
                          index_launcher=digest(io.read(ROOT / pilot.refresh.SCRIPT))),
                wrapper=digest(io.read(ROOT / batch.SCRIPT)), tests=digest(io.read(ROOT / batch.TEST)),
                helper=digest(io.read(ROOT / SCRIPT)), writer_test=digest(io.read(ROOT / TEST)),
                writer=digest(io.read(Path(io.writer.__file__).resolve())))


def selected(full, items, first, exclusions):
    """Hold every non-preview permanently. Preserve initial visit numbers even across gaps."""
    rows = full["rows"]
    check(len(rows) == len(items) == full["examined"] == pilot.COUNT and equal_json(rows[0], first)
          and full["stage"] == "full" and full["pending"] == full["writes"] == full["approvals"]
          == full["promotions"] == 0 and full["substitutions"] is False and full["backfill"] is False,
          "invalid batch scope")
    io.check_unique(rows, [])
    kept, held = [], []
    for rank, (row, slot) in enumerate(zip(rows, items, strict=True), 1):
        trait, pid = pilot.pair(row)
        path = io.record_path(row)
        check(slot["rank"] == rank and equal_json({k: row[k] for k in slot}, slot)
              and path == row["record_path"] and trait.startswith("InterPro:IPR")
              and "/interpro/" in path and trait not in exclusions.closed and path not in exclusions.paths
              and pid not in exclusions.avoid and pid not in exclusions.blocked, "changed or closed slot")
        if row["disposition"] == "held":
            check(row["reason"] and "added_fields" not in row and "projected_sha256" not in row,
                  "ambiguous hold")
            held.append(row)
            continue
        check(row["disposition"] == "identity_preview" and row["review_scope"] == "identity_only"
              and row["qualification"] == pilot.q.LEGACY and row["role_assigned"] is False
              and row["function_evidence"] is None and row["coordinate_claims"] == 0
              and row["full_byte_reversal"] is True and row["record_sha256"] == row["reversed_sha256"]
              and set(row["added_fields"]) == set(io.writer.PIN_FIELDS), "unverified identity")
        kept.append(row)
    check(len(kept) == full["projected"] and len(held) == full["held"] and kept and kept[0]["rank"] == 1
          and {r["protein_id"] for r in held}.isdisjoint(r["protein_id"] for r in kept),
          "hold overlap or wrong totals")
    return kept


def prepare(args, code):
    lane = args.lane.resolve()
    docs = io.verify_manifest(lane / "batch", MANIFEST,
                              {"plan.json", "control.json", "full.json", "repeat.json", "aggregate.json"})
    check(docs["full.json"] == docs["repeat.json"] and digest(docs["control.json"]) == batch.CONTROL
          and docs["aggregate.json"] == batch.summary(docs["full.json"]), "batch replay drift")
    full = json.loads(docs["full.json"])
    archived = json.loads(docs["plan.json"])
    pinned = {k: code[k] for k in ("code", "wrapper", "tests")}
    check(all(equal_json(archived[k], v) for k, v in pinned.items())
          and full["batch_plan_sha256"] == digest(docs["plan.json"])
          and full["base"] == BASE and full["plan_sha256"] == batch.PLAN
          and full["control_sha256"] == batch.CONTROL, "frozen helper or receipt drift")
    inputs = SimpleNamespace(work_root=args.work_root, profiles=args.profiles, stage="plan",
                             index=lane / "index-v2", prior_plan=lane / "preflight/plan",
                             accepted=lane / "preflight-v2")
    state = pilot.prepare(inputs, code["code"])
    first = batch.accepted(inputs, state)
    check(batch.plan_bytes(state, pinned) == docs["plan.json"], "inventory or seal drift")
    kept = selected(full, state.items, first, state.exclusions)
    target = kept[:1] if args.scope == "one" else kept
    ids = {r["protein_id"] for r in target}
    sources = (*state.indexes, pilot.q.dat_index(state.paths["dat"], ids),
               pilot.q.fasta_index(state.paths["fasta"], ids))
    records = pilot.a._records(BASE)
    for row in target:
        slot = state.items[row["rank"] - 1]
        actual = pilot.inspect_one(slot, state.exclusions, state.inventory[row["trait_id"]], sources, records)
        check(equal_json(actual, row), "identity replay differs")
    return state.indexes[0], [{k: r[k] for k in ("rank", *prior.FIELDS)} for r in target]


def plan_bytes(scope, rows, code, qa, first=None, replay=None):
    return serialized(dict(scope=scope, base=BASE, tree=pilot.refresh.TREE, code=code, qa_sha256=qa,
                           manifest_sha256=MANIFEST, original_plan=batch.PLAN, sources=pilot.q.HASHES,
                           first_sha256=digest(first) if first else None,
                           first_repeat_sha256=digest(replay) if replay else None, rows=rows, writes=0))


def live(rows, images, start, applying):
    """Use only this writer's frozen BASE, including for the whole-worktree diff."""
    linked = [io.live_status(io.read(ROOT / io.record_path(row)), *image) == "already_linked"
              for row, image in zip(rows, images, strict=True)]
    repeat = all(linked)
    check(linked and start in (0, 1) and start < len(rows)
          and ((applying and repeat) or linked == [True] * start + [False] * (len(rows) - start)),
          "partial or out-of-order installation")
    paths = sorted(io.record_path(row) for row, changed in zip(rows, linked, strict=True) if changed)
    stats = io.git(*io.post.DIFF, "--numstat", BASE).decode().splitlines()
    check(stats == ["3\t0\t" + name for name in paths]
          and not io.git(*io.post.DIFF, "--summary", BASE), "unexpected paths, modes or line counts")
    io.git("diff", "--check", BASE)
    patch = io.git(*io.post.DIFF, *io.post.PATCH_FORMAT, BASE, "--", "data/traits")
    check(bool(patch) == bool(paths), "patch mismatch")
    return repeat, patch


def readback(rows, images, refs):
    expanded = [{**r, **r["added_fields"]} for r in rows]
    table, totals = io.compare(expanded, images, refs)
    details = io.table(table)
    for item, row in zip(details, rows, strict=True):
        item["rank"] = row["rank"]
        item["schema_and_semantics"] = "pass"
    return dict(totals, details=details)


def execute(args, expected=None, first=None, replay=None):
    start = int(args.scope == "rest")
    check(args.scope in ("one", "rest") and args.released_base == BASE and args.qa_sha256 == QA
          and (bool(first) and bool(replay) if start else first is replay is None)
          and args.apply == bool(expected), "wrong release or missing receipts")
    io.pinned(args.qa, args.qa_sha256)
    code = workspace()
    refs, rows = prepare(args, code)
    check(rows and rows[0]["rank"] == 1 and (len(rows) > 1 if start else len(rows) == 1),
          "wrong control or empty scope")
    images = [pilot.previous.image(BASE, r, refs) for r in rows]
    repeat, old_patch = live(rows, images, start, args.apply)
    if start:
        one = plan_bytes("one", rows[:1], code, args.qa_sha256)
        totals = readback(rows[:1], images[:1], refs)
        check(first == post.receipt(one, rows[:1], totals, False)
              and replay == post.receipt(one, rows[:1], totals, True), "first installation or repeat drift")
    active = rows[start:]
    plan = plan_bytes(args.scope, active, code, args.qa_sha256, first, replay)
    io.pinned(args.qa, args.qa_sha256)
    io.verify_manifest(args.lane.resolve() / "batch", MANIFEST)
    check(workspace() == code and live(rows, images, start, args.apply) == (repeat, old_patch),
          "workspace drift")
    if not args.apply:
        return plan
    check(expected == plan, "inspected plan differs")
    status = "already_linked" if repeat else "eligible"
    requests = [io.planned_row(r, r["rank"], status) for r in active]
    before = io.metadata(rows)
    result = io.writer.apply_eligible(requests, ROOT)
    after = io.metadata(rows)
    complete, new_patch = live(rows, images, start, True)
    check(complete and workspace() == code, "partial installation or workspace drift")
    io.verify_write(requests, result, before, after, old_patch, new_patch, repeat)
    if start:
        path = io.record_path(rows[0])
        check(before[path] == after[path], "control rewritten")
    return post.receipt(plan, active, readback(rows, images, refs), repeat)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("one", "rest"))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--released-base", required=True)
    for key in ("work-root", "profiles", "lane", "qa"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--qa-sha256", required=True)
    for key in ("plan", "first", "first-repeat"):
        parser.add_argument("--" + key, type=Path)
        parser.add_argument("--" + key + "-sha256")
    args = parser.parse_args(argv)
    receipts = []
    for key, needed in (("plan", args.apply), ("first", args.scope == "rest"),
                        ("first_repeat", args.scope == "rest")):
        path, sha = getattr(args, key), getattr(args, key + "_sha256")
        check((path and sha) if needed else path is None and sha is None, "missing or unexpected receipt")
        receipts.append(io.pinned(path, sha) if needed else None)
    sys.stdout.buffer.write(execute(args, *receipts))


if __name__ == "__main__":
    main()
