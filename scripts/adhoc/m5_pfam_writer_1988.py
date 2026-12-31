"""PTM M5 #1988, 2026-12-30. Install only the 16 sealed legacy Pfam identities.

After landing and release, use Python -B with --review (corrected Pfam review
directory), --profiles, --released-base, --released-tree and --code-sha256
(hash of shasum -a 256 on SCRIPT then TEST). Keep stdout private as
../writer-{one,rest}/{plan,apply,repeat}.json. Inspect the plan before apply
--write-scope SCOPE --plan-sha256 HASH. Repeat also needs --apply-sha256.
Rest requires --first-sha256, --first-repeat-sha256 and --balance-sha256
for the independent lead decision. No selection or qualification.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import m5_pfam_earlier_1987 as review
import m5_pfam_writer_1986 as old
from m5_pfam_writer_1986 import ROOT, check, digest, equal_json, io, previous, prior, q, regular, serialized

BASE = "166c4e0a7ccda22bf8724bb098538d0c12ba4b5d"
TREE = "65c5d5a699976d79947972353f741c22a794e229"
BRANCH = "m5/pfam-16-links-after-1988"
SCRIPT = "scripts/adhoc/m5_pfam_writer_1988.py"
TEST = "tests/test_m5_pfam_writer_1988.py"
PLAN = "af3a362585b429e1af1f9b02a71c0a22996ad3452ec5de5fb3090e53a2e53fdd"
CONTROL = "de01b68374d010edf39d14be923a7aa3754e586a4fa192918dcdedcfdafe8cd9"
FULL = "94d4c00e3d969bbf004b4f1e7990bcffc17706d446f01debd40da115a8816257"
DECISION = "ad6b7370be3da33d7fd4e00092f0f04f84936529aeb6611b3b507b21fff2abf0"
QA = "9c4f7d681ec894b776826f99e0b3774311c326c8d2525a9d52eecab90dfd281e"
PREFLIGHT = "152de9ccc6da90087d13705141e4e921e132990e13aefc6b41940ce2e55433c7"


def target(base, tree):
    check(base == BASE == io.revision("HEAD") and tree == TREE == io.revision("HEAD^{tree}")
          and io.git("branch", "--show-current").decode().strip() == BRANCH
          and all(io.revision(BASE + ":" + name) == io.revision(review.BASE + ":" + name)
                  for name in ("data/traits", "data/grounding")), "wrong queue, branch or source tree")


def dependencies():
    return (old, review, prior, previous, previous.post, io, io.discovery, io.post, q, old.historical,
            io.writer, sys.modules["record_io"], sys.modules["m5_cdd_writer_1974"])


def workspace(args):
    target(args.released_base, args.released_tree)
    check(sys.dont_write_bytecode and ROOT == Path.cwd() == io.ROOT == prior.ROOT == old.ROOT
          and ROOT.parts[-2:] == ("pfam", "work") and Path(__file__).absolute() == ROOT / SCRIPT
          and io.revision("--show-toplevel") == str(ROOT)
          and os.getenv("GIT_NO_LAZY_FETCH") == os.getenv("GIT_NO_REPLACE_OBJECTS") == "1"
          and os.getenv("GIT_OPTIONAL_LOCKS") == "0"
          and not any(k in os.environ for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                                                 "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"))
          and not io.git(*io.post.DIFF, "--cached", "--name-only", BASE)
          and set(io.git("ls-files", "--others", "-z").decode().split("\0")) == {"", SCRIPT, TEST}
          and digest(prior.code_pins((SCRIPT, TEST))) == args.code_sha256, "wrong workspace or code")
    check(Path(io.writer.__file__) == ROOT / "scripts/plant_registry_link_apply.py"
          and io.writer.PIN_FIELDS == ("uniprot_release", "sequence_version", "sequence_sha256"), "editor drift")
    for module in dependencies():
        path = regular(Path(module.__file__))
        check(io.read(path) == io.blob(BASE, path.relative_to(ROOT).as_posix()), "dependency drift")


def approved(plan, full, control):
    """Partition only the frozen dispositions. Keep all alternatives on protected paths."""
    rows, selected, protected = full["rows"], [], []
    check(plan["base"] == review.BASE and plan["tree"] == review.TREE and plan["release"] == q.RELEASE
          and plan["sources"] == q.HASHES and plan["stored_cap"] == q._MAX_CLASSIFICATIONS
          and plan["control_rank"] == 2 and len(rows) == len({r["trait_id"] for r in rows})
          == len({io.record_path(r) for r in rows}) == 20 and equal_json(control["rows"], rows[1:2]),
          "wrong archived cohort or control")
    carriers, held, reasons = {}, set(), Counter()
    for rank, (slot, row) in enumerate(zip(plan["rows"], rows, strict=True), 1):
        opts = row["options"]
        check(type(row["rank"]) is int and row["rank"] == rank and len(opts) == (2 if rank == 1 else 1)
              and re.fullmatch(r"Pfam:PF[0-9]{5}", row["trait_id"])
              and Path(row["record_path"]).parent.name == "pfam"
              and row["record_path"].endswith("-" + row["trait_id"][5:].lower() + ".yaml")
              and equal_json(dict(slot, options=opts), {k: row[k] for k in slot}), "wrong Pfam slot")
        for i, (original, o) in enumerate(zip(slot["options"], opts, strict=True), 1):
            check(o["alternative"] == i and equal_json({k: o[k] for k in original}, original), "option drift")
        if row["disposition"] != "source_verified":
            check(row["disposition"] == ("ambiguous" if rank == 1 else "held"), "wrong hold")
            for o in opts:
                check(o["disposition"] == "held" and o["reasons"] in (["record_scope"], ["source_scope"]),
                      "lost held alternative")
                held.add(o["protein_id"])
                reasons.update(o["reasons"])
            protected.append(row)
            continue
        o, = opts
        check(o["disposition"] == "source_verified" and o["reasons"] == []
              and o["reviewed"] is o["nonfragment"] is o["residues_equal"] is True
              and o["schema_and_semantics"] == "pass" and o["dat_dr_line"] > 0
              and o["snapshot"]["issues"] == [] and o["snapshot"]["matches"] == 1
              and o["snapshot"]["example_number"] == o["example_number"]
              and len(o["source_spans"]) > 1 and o["source_spans"][0]["field"] == "DE"
              and all(s["field"] == "CC FUNCTION" for s in o["source_spans"][1:]), "unverified singleton")
        identity = {k: v for k, v in o.items() if k not in
                    {"dat_dr_line", "profile_membership_index", "snapshot", "example_number"}}
        check(equal_json(carriers.setdefault(o["protein_id"], identity), identity), "shared identity drift")
        selected.append(row)
    uses = review.carriers(selected)
    check(len(selected) == 16 and len(protected) == 4 and selected[0]["rank"] == 2
          and len(carriers) == 15 and uses[selected[0]["options"][0]["protein_id"]] == 1
          and len(held) == 5 and held.isdisjoint(carriers)
          and reasons == {"record_scope": 3, "source_scope": 2}, "carrier or hold drift")
    return selected, protected


def attestations(source, preflight):
    """Bind the two historical QA notes to their own stages. Neither releases a write."""
    def verify(note, heading, pins):
        lines = note.decode("utf-8").splitlines()
        check(len(lines) >= 3 and re.match(heading, lines[2]), "wrong QA attestation scope or revision")
        for label, pin in pins.items():
            matches = [line for line in lines if line.startswith(f"| {label} |")]
            check(matches == [f"| {label} | `{pin}` |"], f"wrong QA attestation for {label}")

    common = {"Plan": PLAN, "Control and repeat": CONTROL}
    verify(source, rf"\*\*PASS for archived source verification only\.\*\* Base `{review.BASE}`\.",
           {**common, "Decision": DECISION, "Full and repeat": FULL})
    verify(preflight, r"\*\*PASS for source and identity scope\. HOLD all writes [^*]+\*\* "
           rf"[^`]*queue candidate `{BASE}`, tree `{TREE}`,",
           {**common, "Control decision": DECISION, "Full and full-repeat": FULL, "Lead QA": QA})


def sealed(folder):
    """Rebuild every receipt from the corrected, immutable review and its exact lead decision."""
    check(PREFLIGHT and folder.parts[-3:] == ("recheck", "pfam", "review"), "unreleased or wrong archive")
    preflight = io.pinned(regular(ROOT.parent.parent / "lead/preflight.md"), PREFLIGHT)
    lead = folder.parent.parent / "lead"
    review.release(io.pinned(regular(lead / "pfam-control.md"), DECISION), PLAN, CONTROL)
    source = io.pinned(regular(lead / "pfam-qa.md"), QA)
    attestations(source, preflight)
    plan_raw = io.pinned(regular(folder / "plan.json"), PLAN)
    plan = json.loads(plan_raw)
    check(plan["code"] == {k: digest(io.blob(BASE, k)) for k in (review.SCRIPT, review.TEST)}, "review code drift")
    state = SimpleNamespace(plan=plan_raw, groups=plan["rows"])
    receipts = []
    for stage, pin, replay in (("control", CONTROL, "repeat"), ("full", FULL, "full-repeat")):
        raw = io.pinned(regular(folder / (stage + ".json")), pin)
        saved = json.loads(raw)
        links = (CONTROL, DECISION) if stage == "full" else (None, None)
        check(raw == io.read(regular(folder / (replay + ".json")))
              == review.receipt(state, saved["rows"], *links)
              and io.read(regular(folder / ("verify-" + stage + ".json"))) == review.verification(raw),
              "receipt, readback or replay drift")
        receipts.append(saved)
    return approved(plan, receipts[1], receipts[0])


def balance(args):
    """The balance requires its own approval of the actual writer canary and zero-write replay."""
    plan = digest(io.read(regular(ROOT.parent / "writer-one/plan.json")))
    note = io.pinned(regular(ROOT.parent.parent / "lead/pfam-writer-control.md"), args.balance_sha256)
    expected = f"PASS pfam-rest {plan} {args.first_sha256} {args.first_repeat_sha256}\n".encode()
    check(note == expected, "wrong writer canary decision")


def execute(args):
    rest, repeat = args.scope == "rest", args.stage == "repeat"
    check(args.scope in ("one", "rest") and args.stage in ("plan", "apply", "repeat")
          and args.write_scope == (None if args.stage == "plan" else args.scope)
          and bool(args.plan_sha256) == (args.stage != "plan") and bool(args.apply_sha256) == repeat
          and bool(args.first_sha256) == bool(args.first_repeat_sha256) == bool(args.balance_sha256) == rest,
          "wrong phase or missing pins")
    workspace(args)
    if rest:
        balance(args)
    selected, protected = sealed(args.review)
    all_rows = selected + protected
    stop = len(selected) if rest else 1
    rows, images, refs, manifests = old.prepare(args, all_rows, stop)
    active = rows[int(rest):]
    before = io.metadata(all_rows)
    start = stop if repeat else int(rest)
    patch = old.live(BASE, all_rows, images, start)
    meta = dict(base=BASE, tree=TREE, code_sha256=args.code_sha256, full_sha256=FULL,
                review_plan=PLAN, review_control=CONTROL, control_qa=DECISION, final_qa=QA,
                preflight_sha256=PREFLIGHT, sources=q.HASHES, grounding=manifests, writer=io.WRITER,
                singletons=len(selected), protected=len(protected), writes=0)
    plan = serialized(dict(meta, scope="one", rows=rows[:1]))
    if rest:
        totals = previous.readback(rows[:1], images[:1], refs)
        prior.receipt("one", "plan", digest(plan), plan)
        for stage, pin in (("apply", args.first_sha256), ("repeat", args.first_repeat_sha256)):
            prior.receipt("one", stage, pin, previous.post.receipt(plan, rows[:1], totals, stage == "repeat"))
        plan = serialized(dict(meta, scope="rest", rows=active, first_sha256=args.first_sha256,
                               first_repeat_sha256=args.first_repeat_sha256, balance_sha256=args.balance_sha256))
    if args.stage != "plan":
        prior.receipt(args.scope, "plan", args.plan_sha256, plan)
    if repeat:
        totals = previous.readback(rows, images[:stop], refs)
        prior.receipt(args.scope, "apply", args.apply_sha256, previous.post.receipt(plan, active, totals, False))
    workspace(args)
    if rest:
        balance(args)
    check(equal_json(sealed(args.review), (selected, protected)) and before == io.metadata(all_rows)
          and old.live(BASE, all_rows, images, start) == patch, "preflight drift")
    if args.stage == "plan":
        return plan
    requests = [io.planned_row(r, r["rank"], "already_linked" if repeat else "eligible") for r in active]
    result = io.writer.apply_eligible(requests, ROOT)
    workspace(args)
    new = old.live(BASE, all_rows, images, stop)
    after = io.metadata(all_rows)
    io.verify_write(requests, result, before, after, patch, new, repeat)
    untouched = before.keys() - {r["record_path"] for r in active}
    check(all(before[k] == after[k] for k in untouched)
          and equal_json(sealed(args.review), (selected, protected)), "protected metadata or seal drift")
    return previous.post.receipt(plan, active, previous.readback(rows, images[:stop], refs), repeat)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("scope", choices=("one", "rest"))
    parser.add_argument("stage", choices=("plan", "apply", "repeat"))
    parser.add_argument("--review", required=True, type=Path)
    parser.add_argument("--profiles", required=True, type=Path)
    parser.add_argument("--write-scope", choices=("one", "rest"))
    for key in ("released-base", "released-tree", "code-sha256"):
        parser.add_argument("--" + key, required=True)
    for key in ("plan", "apply", "first", "first-repeat", "balance"):
        parser.add_argument("--" + key + "-sha256")
    sys.stdout.buffer.write(execute(parser.parse_args()))


if __name__ == "__main__":
    main()
