"""PTM M5 after #1969, 2026-12-29. Adapt the reviewed legacy identity subset only.

After explicit release and landing, use offline Python -B from interpro/work.
Inputs are the sibling lane seals, both independent reviews, --released-base,
--prep-sha256 (writer-prep/SHA256SUMS) and the exact Git preimages and registry.
Save private stdout in ../writer-{one,rest}/{plan,apply,repeat}.json. Inspect
plan before apply --plan-sha256, then repeat with --apply-sha256 as well.
Only after separate acceptance, rest also requires --first-sha256 and
--first-repeat-sha256 at all stages. No discovery or source reassessment.
"""

import argparse
import json
import os
from pathlib import Path
import sys

import m5_interpro_batch_1969 as batch
import m5_interpro_writer_1966 as previous
from m5_registry_batch_qa import ROOT, check, digest, equal_json, serialized

io, inv, q = batch.io, batch.prefix.inv, batch.prefix.q
BASE = inv.BASE
SCRIPT = "scripts/adhoc/m5_interpro_writer_1969.py"
TEST = "tests/test_m5_interpro_writer_1969.py"
REVIEWS = {
    "lead/interpro-batch.md": "406663f0e2aadde42d22f024601878e3fe688a1c7ed4fe4ff3a1a0d5e417277f",
    "interpro-qa/batch.md": "82dbcb46c8fca74659564a291a7b565b99e462342a9cf83e4f6668ccf67d724b",
}
MANIFEST = "81dceffea29cfc893f279e09cfa89fbf668f2fb7d7cfa7942b33ff1e984f7d6a"
FULL = "c6903868b25e4588d326a3b2258233c4c5abf10a79f73f2dd986182b042c4c21"
RANKS = (1, 2, 3, 4, 6, 7, 9, 10, 13, 14)


def regular(path):
    check(path == path.resolve() and path.is_file() and path.stat().st_nlink == 1,
          "missing or aliased input")
    return path


def manifest(folder, pin):
    regular(folder / "SHA256SUMS")
    files = io.verify_manifest(folder, pin)
    for name in files:
        regular(folder / name)
    return files


def code_pins(names):
    return "".join(f"{digest(io.read(regular(ROOT / name)))}  {name}\n" for name in names).encode()


def workspace(released):
    """Check the landed ref locally. live() separately bounds every unstaged change."""
    check(released == BASE and sys.dont_write_bytecode and ROOT == Path.cwd() == io.ROOT
          and ROOT.parts[-2:] == ("interpro", "work") and Path(__file__).absolute() == ROOT / SCRIPT
          and os.environ.get("GIT_NO_LAZY_FETCH") == os.environ.get("GIT_NO_REPLACE_OBJECTS") == "1"
          and os.environ.get("GIT_OPTIONAL_LOCKS") == "0"
          and not any(k in os.environ for k in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE",
                                                 "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")), "wrong environment")
    check(io.git("rev-parse", "--show-toplevel").decode().strip() == str(ROOT)
          and io.git("branch", "--show-current").decode().strip() == inv.BRANCH
          and io.revision("HEAD") == io.revision("refs/heads/main") == BASE
          and io.revision("HEAD^{tree}") == inv.TREE and io.revision("HEAD:data/traits") == inv.TRAITS,
          "wrong checkout or queue has not landed")
    check(not io.git(*io.post.DIFF, "--cached", "--name-only", BASE), "staged changes")
    others = set(io.git("ls-files", "--others", "-z").decode().split("\0")) - {""}
    lock = "data/grounding/.grounding-registries.lock"
    if lock in others:
        regular(ROOT / lock)
        others.remove(lock)
    check(others == {SCRIPT, TEST, "scripts/adhoc/m5_interpro_batch_1969.py",
                     "scripts/adhoc/m5_interpro_inventory_1969.py", "scripts/adhoc/m5_interpro_prefix_1969.py",
                     "tests/test_m5_interpro_prefix_1969.py", "tests/test_m5_interpro_batch_1969.py"},
          "unexpected untracked inputs")
    check(Path(io.writer.__file__) == ROOT / "scripts/plant_registry_link_apply.py", "wrong writer")
    for module in (previous, previous.pilot.previous, previous.post, io, io.discovery, io.post, q,
                   io.writer, sys.modules["record_io"]):
        path = regular(Path(module.__file__))
        check(io.read(path) == io.blob(BASE, path.relative_to(ROOT).as_posix()), "dependency drift")


def approved(full, proposal, control):
    """Index the exact released positions only. Never consult the other records."""
    check(full["base"] == BASE and full["stage"] == "full" and full["plan_sha256"] == batch.PLAN
          and full["control_sha256"] == batch.CONTROL and full["sources"] == q.HASHES
          and len(full["rows"]) == len(proposal) == full["examined"] == 14
          and full["held"] == 4 and full["projected"] == len(RANKS)
          and full["pending"] == full["writes"] == full["promotions"] == full["approvals"] == 0
          and full["substitutions"] is False and full["backfill"] is False, "wrong batch")
    rows = [full["rows"][n - 1] for n in RANKS]
    io.check_unique(rows, [])
    check(equal_json(rows[:1], control["rows"]) and len({r["protein_id"] for r in rows}) == 9
          and sum(r["unchanged_siblings"] for r in rows) == 55, "control or totals drift")
    for n, r in zip(RANKS, rows, strict=True):
        slot = proposal[n - 1]
        check(type(r["rank"]) is int and r["rank"] == n and equal_json({k: r[k] for k in slot}, slot)
              and r["disposition"] == "identity_preview" and r["review_scope"] == "identity_only"
              and r["qualification"] == q.LEGACY and r["role_assigned"] is False
              and r["function_evidence"] is None and r["coordinate_claims"] == 0
              and r["full_byte_reversal"] is True and r["reversed_sha256"] == r["record_sha256"]
              and r["schema_and_semantics_before_after"] == "pass"
              and r["unchanged_siblings"] == r["prior"]["examples"] - 1
              and set(r["added_fields"]) == set(io.writer.PIN_FIELDS), "unapproved projection")
    return [{k: r[k] for k in ("rank", *previous.prior.FIELDS)} for r in rows]


def sealed(prep):
    lane = ROOT.parent
    for name, pin in REVIEWS.items():
        io.pinned(regular(lane.parent / name), pin)
    built = manifest(lane / "writer-prep", prep)
    check(built["code-tests.sha256"] == code_pins((SCRIPT, TEST)), "adapter drift")
    original = manifest(lane, batch.LANE)
    plan = manifest(lane / "preflight/plan", batch.PLAN)
    docs = manifest(lane / "batch", MANIFEST)
    check(docs["code-tests.sha256"] == code_pins(("scripts/adhoc/m5_interpro_batch_1969.py",
                                                "tests/test_m5_interpro_batch_1969.py"))
          and docs["control.json"] == original["preflight/control.json"] == original["preflight/repeat.json"]
          and digest(docs["control.json"]) == batch.CONTROL and digest(docs["full.json"]) == FULL
          and docs["full.json"] == docs["repeat.json"], "sealed batch drift")
    return approved(json.loads(docs["full.json"]), json.loads(plan["proposal.json"]),
                    json.loads(docs["control.json"]))


def registry():
    raw = io.blob(BASE, q.REGISTRY)
    check(digest(raw) == q.HASHES["registry"] and io.read(regular(ROOT / q.REGISTRY)) == raw,
          "registry drift")
    return {ref["protein_id"]: ref for ref in map(json.loads, raw.splitlines())}


def live(rows, images, installed):
    """The entire checkout must match exactly the requested prefix or complete replay."""
    paths = []
    names = sorted(io.record_path(r) for r in rows)
    check(io.git("ls-files", "-v", "--", *names).decode().splitlines() == ["H " + p for p in names],
          "target is not materialized or tracked normally")
    for i, (row, image) in enumerate(zip(rows, images, strict=True)):
        name = io.record_path(row)
        target = regular(ROOT / name)
        check(not target.stat().st_mode & 0o111 and io.read(target) == image[int(i < installed)],
              "partial state or wrong control")
        if i < installed:
            paths.append(name)
    diff = io.post.DIFF
    check(io.git(*diff, "--numstat", BASE).decode().splitlines() == ["3\t0\t" + p for p in sorted(paths)]
          and not io.git(*diff, "--summary", BASE), "unexpected paths, modes or line counts")
    io.git(*diff, "--check", BASE)
    patch = io.git(*diff, *io.post.PATCH_FORMAT, BASE, "--", "data/traits")
    check(bool(patch) == bool(paths), "patch mismatch")
    return patch


def receipt(scope, stage, pin, expected):
    path = ROOT.parent / f"writer-{scope}" / f"{stage}.json"
    raw = io.pinned(regular(path), pin)
    check(raw == expected, "saved receipt mismatch")


def execute(args):
    rest, repeat = args.scope == "rest", args.stage == "repeat"
    check(args.scope in ("one", "rest") and args.stage in ("plan", "apply", "repeat")
          and bool(args.plan_sha256) == (args.stage != "plan") and bool(args.apply_sha256) == repeat
          and bool(args.first_sha256) == bool(args.first_repeat_sha256) == rest, "wrong phase pins")
    workspace(args.released_base)
    count = len(RANKS) if rest else 1
    rows = sealed(args.prep_sha256)[:count]
    check(tuple(r["rank"] for r in rows) == RANKS[:count], "wrong control or incomplete scope")
    refs = registry()
    images = [previous.pilot.previous.image(BASE, row, refs) for row in rows]
    installed = len(rows) if repeat else int(rest)
    old = live(rows, images, installed)
    meta = dict(base=BASE, tree=inv.TREE, prep_sha256=args.prep_sha256, reviews=REVIEWS,
                manifest_sha256=MANIFEST, full_sha256=FULL, writer=io.WRITER, writes=0)
    plan = serialized(dict(meta, scope="one", rows=rows[:1]))
    if rest:
        totals = previous.readback(rows[:1], images[:1], refs)
        receipt("one", "plan", digest(plan), plan)
        for phase, pin in (("apply", args.first_sha256), ("repeat", args.first_repeat_sha256)):
            receipt("one", phase, pin, previous.post.receipt(plan, rows[:1], totals, phase == "repeat"))
        plan = serialized(dict(meta, scope="rest", rows=rows[1:], first_sha256=args.first_sha256,
                               first_repeat_sha256=args.first_repeat_sha256))
    active = rows[int(rest):]
    if args.stage != "plan":
        receipt(args.scope, "plan", args.plan_sha256, plan)
    if repeat:
        totals = previous.readback(rows, images, refs)
        receipt(args.scope, "apply", args.apply_sha256, previous.post.receipt(plan, active, totals, False))
    workspace(args.released_base)
    check(equal_json(sealed(args.prep_sha256)[:len(rows)], rows)
          and live(rows, images, installed) == old, "preflight drift")
    if args.stage == "plan":
        return plan
    status = "already_linked" if repeat else "eligible"
    requests = [io.planned_row(r, r["rank"], status) for r in active]
    before = io.metadata(rows)
    result = io.writer.apply_eligible(requests, ROOT)
    after = io.metadata(rows)
    workspace(args.released_base)
    new = live(rows, images, len(rows))
    io.verify_write(requests, result, before, after, old, new, repeat)
    control = rows[0]["record_path"]
    check(not rest or before[control] == after[control], "control rewritten")
    check(equal_json(sealed(args.prep_sha256)[:len(rows)], rows), "seal drift")
    return previous.post.receipt(plan, active, previous.readback(rows, images, refs), repeat)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("scope", choices=("one", "rest"))
    parser.add_argument("stage", choices=("plan", "apply", "repeat"))
    parser.add_argument("--released-base", required=True)
    parser.add_argument("--prep-sha256", required=True)
    for key in ("plan", "apply", "first", "first-repeat"):
        parser.add_argument("--" + key + "-sha256")
    sys.stdout.buffer.write(execute(parser.parse_args()))


if __name__ == "__main__":
    main()
