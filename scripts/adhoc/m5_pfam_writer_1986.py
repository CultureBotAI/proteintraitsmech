"""PTM M5 #1986, 2026-12-30. Gated identity links for the archived Pfam singletons.

Use Python -B from the assigned checkout after landing. Inputs are --review
(the archived Pfam lane), --profiles, --released-base, --released-tree and
--code-sha256 (SHA-256 of shasum -a 256 on this file then its focused test).
Save stdout privately in ../writer-{one,rest}/{plan,apply,repeat}.json.
Inspect plan before apply --write-scope SCOPE --plan-sha256 HASH. The actual
repeat needs those arguments plus --apply-sha256. Only after independent
release may rest use --first-sha256 and --first-repeat-sha256 at all stages.
No selection, source reassessment, or changes outside the three identity pins.
Require the sealed source runs and lead notes, including preflight.md.
The notes attest the supplementary log index. Verify a local copy if present.
"""

import argparse
from datetime import date
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import yaml

import m5_filtered_role_review as historical
from m5_cdd_writer_1974 import ROOT, check, digest, equal_json, io, previous, prior, q, regular, serialized

REVIEW = "6e27a5f50031f6e66b4608cfe4e6560c4b0056ea"
EXPECTED_TREE = "28ad97634026cd4b66ef1502a27fa037f64c65cf"
TRAITS_TREE = "8b34248d13ec79f8137f6904b3658d60eb378774"
BRANCH = "m5/pfam-30-links-after-1986"
SCRIPT = "scripts/adhoc/m5_pfam_writer_1986.py"
TEST = "tests/test_m5_pfam_writer_1986.py"
ARCHIVE = "88f3aad6d5e983ee0caebb0c153fd022e72070b9cb90c6cf7a6dbb6373639901"
CONTROL = "75dad9d7ece189f578ff8604e54792765510bc7f143982f021712379fdf13cfd"
BATCH = "2409d84f95ec2f8f93e69a0b931b901bc76b14031fa03b4a152efe3241676d6d"
FULL = "184e1d149aa306a3876330c1364f2eb79a4455c9528555af7f135510cef8dda5"
FIRST_QA = "818972671fc939fa7bad00f8b00f08353ca516aa4c673d9d7bb4ee75a83ab713"
FINAL_QA = "245411dc6d50368327228546f2ecef08d2c8891339219a0e02d086dab753b748"
PREFLIGHT = "0345bfe7b925735e09cad1bab2fa516982dd219562fbe21568b7fda1ebdbd966"


def target(base, tree):
    check(base != REVIEW and all(re.fullmatch("[a-f0-9]{40}", s) for s in (base, tree))
          and io.revision("HEAD") == base and io.revision("HEAD^{tree}") == tree == EXPECTED_TREE
          and io.git("branch", "--show-current").decode().strip() == BRANCH
          and io.revision(base + ":data/traits") == TRAITS_TREE
          and io.revision(base + ":data/grounding") == io.revision(REVIEW + ":data/grounding")
          == io.revision(io.discovery.BASE + ":data/grounding"), "merged target, traits or grounding drift")


def workspace(args):
    base = args.released_base
    check(sys.dont_write_bytecode and Path.cwd() == ROOT == io.ROOT and ROOT.parts[-2:] == ("pfam", "work")
          and Path(__file__).absolute() == ROOT / SCRIPT and io.revision("--show-toplevel") == str(ROOT)
          and os.getenv("GIT_NO_LAZY_FETCH") == os.getenv("GIT_NO_REPLACE_OBJECTS") == "1"
          and os.getenv("GIT_OPTIONAL_LOCKS") == "0"
          and not any(k in os.environ for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                                                 "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")), "wrong environment")
    target(base, args.released_tree)
    check(not io.git(*io.post.DIFF, "--cached", "--name-only", base)
          and set(io.git("ls-files", "--others", "-z").decode().split("\0")) == {"", SCRIPT, TEST}
          and digest(prior.code_pins((SCRIPT, TEST))) == args.code_sha256, "staging, extras or code drift")
    check(Path(io.writer.__file__) == ROOT / "scripts/plant_registry_link_apply.py"
          and io.writer.PIN_FIELDS == ("uniprot_release", "sequence_version", "sequence_sha256"), "editor drift")
    for module in (prior, previous, previous.post, io, io.discovery, io.post, q, historical,
                   io.writer, sys.modules["record_io"], sys.modules["m5_cdd_writer_1974"]):
        path = regular(Path(module.__file__))
        check(io.read(path) == io.blob(base, path.relative_to(ROOT).as_posix()), "dependency drift")


def approved(plan, full, control):
    rows, selected, protected, excluded = full["rows"], [], [], set()
    check(plan["base"] == full["base"] == REVIEW and plan["release"] == q.RELEASE
          and plan["sources"] == full["sources"] == q.HASHES and plan["stored_cap"] == q._MAX_CLASSIFICATIONS
          and plan["control_rank"] == 2 and full["stage"] == "full" and full["source_only"] is True
          and full["visits"] == len(rows) == 35 and full["options"] == 36
          and full["dispositions"] == {"source_verified": 30, "held": 4, "ambiguous": 1}
          and full["substitutions"] is full["backfill"] is False
          and all(full[k] == 0 for k in ("pending", "writes", "links", "role_claims",
                                         "site_claims", "qualifications", "promotions")), "wrong source review")
    check(len({r["trait_id"] for r in rows}) == len({io.record_path(r) for r in rows}) == len(rows)
          and equal_json(rows[1:2], control["rows"]), "duplicate or wrong control")
    for n, (slot, row) in enumerate(zip(plan["rows"], rows, strict=True), 1):
        opts = row["options"]
        check(type(row["rank"]) is int and row["rank"] == n and re.fullmatch(r"Pfam:PF[0-9]{5}", row["trait_id"])
              and Path(row["record_path"]).parent.name == "pfam"
              and row["record_path"].endswith("-" + row["trait_id"].split(":")[1].lower() + ".yaml")
              and equal_json({**slot, "options": opts}, {k: row[k] for k in slot}), "slot drift")
        for original, option in zip(slot["options"], opts, strict=True):
            check(equal_json({k: option[k] for k in original}, original), "option drift")
        if row["disposition"] != "source_verified":
            check((row["disposition"] == "ambiguous" and n == 1 and len(opts) == 2
                   and all(o["disposition"] == "source_verified" for o in opts))
                  or (row["disposition"] == "held" and len(opts) == 1 and opts[0]["disposition"] == "held"
                      and opts[0]["reasons"] == ["missing_function_context"]), "lost protection")
            excluded.update(o["protein_id"] for o in opts)
            protected.append(row)
            continue
        o, = opts
        check(o["alternative"] == 1 and o["disposition"] == "source_verified" and o["reasons"] == []
              and o["reviewed"] is o["residues_equal"] is o["nonfragment"] is True and o["dat_dr_line"] > 0
              and o["schema_and_semantics"] == "pass" and o["snapshot"]["issues"] == []
              and o["snapshot"]["example_number"] == o["example_number"] and o["snapshot"]["matches"] == 1
              and o["source_spans"][0]["field"] == "DE" and len(o["source_spans"]) > 1
              and all(s["field"] == "CC FUNCTION" for s in o["source_spans"][1:]), "unverified singleton")
        selected.append(row)
    ids = {r["options"][0]["protein_id"] for r in selected}
    check(len(selected) == 30 and selected[0]["rank"] == 2 and len(ids) == 26 and len(excluded) == 6
          and not ids & excluded and len(protected) == 5, "held carrier or cohort drift")
    return selected, protected


def sealed(folder, base):
    """Only archived receipts and merged review code are required from the review."""
    lead = folder.parent / "lead"
    io.pinned(regular(lead / "pfam-control.md"), FIRST_QA)
    qa = io.pinned(regular(lead / "pfam-qa.md"), FINAL_QA)
    preflight = io.pinned(regular(lead / "preflight.md"), PREFLIGHT)
    logs = folder / "full-checks"
    if os.path.lexists(logs):
        io.pinned(regular(logs / "SHA256SUMS"), ARCHIVE)
    first = prior.manifest(folder / "control", CONTROL)
    raw = prior.manifest(folder / "full", BATCH)
    check(raw == prior.manifest(folder / "full-replay", BATCH)
          and all(raw[k] == v for k, v in first.items()) and raw["control.json"] == raw["repeat.json"]
          and digest(raw["full.json"]) == FULL, "review replay drift")
    plan, full = json.loads(raw["plan.json"]), json.loads(raw["full.json"])
    pins = (ARCHIVE, FULL, FIRST_QA, FINAL_QA, full["plan_sha256"], full["control_sha256"])
    check(all(pin.encode() in preflight for pin in pins)
          and all(pin.encode() in qa for pin in (ARCHIVE, FULL)), "unbound QA attestation")
    check(full["plan_sha256"] == digest(raw["plan.json"]) and full["control_sha256"] == digest(raw["control.json"])
          and plan["tree"] == io.revision(REVIEW + "^{tree}")
          and plan["code"] == {k: digest(io.blob(base, k)) for k in ("scripts/adhoc/m5_pfam_review_1981.py",
                                                                       "tests/test_m5_pfam_review_1981.py")},
          "unbound control or merged review")
    return approved(plan, full, json.loads(raw["control.json"]))


def projection(row, raw, refs, locations, profiles):
    """Reconstruct a reversible image from a reviewed, unlinked profile example."""
    o, = row["options"]
    path, trait, pid = io.record_path(row), row["trait_id"], o["protein_id"]
    profile, line, sha = profiles[pid]
    ref, pins = refs[pid], io.identity_pins(o)
    check((line, sha) == (o["profile_line"], o["profile_row_sha256"])
          and profile["accession"] == pid and profile["traits"].count(trait) == 1
          and profile["traits"].index(trait) == o["profile_membership_index"] and profile["axes"][trait] == "SEQUENCE"
          and locations[pid] == (o["registry_line"], o["registry_row_sha256"])
          and not q.validate_protein_reference(ref, path=Path(q.REGISTRY), line=o["registry_line"])
          and equal_json(pins, io.identity_pins(ref)) and pins["uniprot_release"] == q.RELEASE
          and ref["taxon_id"] == o["taxon_id"] and ref["sequence_length"] == o["sequence_length"]
          and ref["reviewed"] is True and digest(ref["sequence"].encode("ascii")) == pins["sequence_sha256"],
          "registry or profile drift")
    doc = yaml.safe_load(raw)
    classes = sorted(t for t in set(profile["traits"]) if t.partition(":")[0] in q._CLASSIFICATION_PREFIXES)
    snap = historical._snapshot(SimpleNamespace(trait_id=trait, protein_id=pid), doc, refs, profile,
                                date.fromisoformat(o["version_date"]), classes)
    check(doc["identifier"] == trait and doc["trait_axis"] == "SEQUENCE" and not snap["issues"]
          and equal_json(snap, o["snapshot"]), "historical example drift")
    io.discovery.check_record(doc, path, refs)
    before = io.discovery.coverage(doc, path, refs)
    check(before["qualified"] == before["linked"] == before["strict"] == 0, "existing coverage")
    projected = io.writer.render_link(raw, trait, pid, pins).encode()
    changed = yaml.safe_load(projected)
    io.discovery.check_record(changed, path, refs)
    check(equal_json(io.discovery.coverage(changed, path, refs), dict(before, linked=1, strict=1))
          and q.project(raw, doc, o["example_number"] - 1, path, pins, refs) == digest(projected),
          "unexpected projection")
    result = dict(row, protein_id=pid, example_number=o["example_number"], prior=before,
                  unchanged_siblings=before["siblings_checked"], added_fields=pins, projected_sha256=digest(projected))
    return {k: result[k] for k in ("rank", *previous.prior.FIELDS)}, projected


def prepare(args, rows, stop):
    base = args.released_base
    registry = io.blob(base, q.REGISTRY)
    check(digest(registry) == q.HASHES["registry"] and io.read(regular(ROOT / q.REGISTRY)) == registry,
          "registry drift")
    refs, locations = {}, {}
    for i, line in enumerate(BytesIO(registry), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in refs, "duplicate registry accession")
        refs[pid], locations[pid] = ref, (i, digest(line))
    ids = {r["options"][0]["protein_id"] for r in rows[:stop]}
    profiles = q.indexed_lines(regular(args.profiles), "accession", ids, q.HASHES["profiles"])
    facts, bound, manifests = io.discovery.qualification()
    targets, images = [], []
    for i, row in enumerate(rows):
        path = io.record_path(row)
        raw = io.blob(base, path)
        check(io.revision(f"{base}:{path}") == row["blob"] and digest(raw) == row["record_sha256"],
              "preimage drift")
        after = raw
        if i < stop:
            check(row["trait_id"] not in facts and path not in bound, "bound record")
            target_row, after = projection(row, raw, refs, locations, profiles)
            targets.append(target_row)
        images.append((raw, after))
    return targets, images, refs, manifests


def live(base, rows, images, count):
    names = [io.record_path(r) for r in rows]
    check(io.git("ls-files", "-v", "--", *names).decode().splitlines() == ["H " + p for p in sorted(names)],
          "unexpected materialization")
    for i, (name, pair) in enumerate(zip(names, images, strict=True)):
        path = regular(ROOT / name)
        check(not path.stat().st_mode & 0o111 and io.read(path) == pair[int(i < count)], "wrong disk state")
    diff = io.post.DIFF
    check(io.git(*diff, "--numstat", base).decode().splitlines() == ["3\t0\t" + p for p in sorted(names[:count])]
          and not io.git(*diff, "--summary", base), "unexpected paths or modes")
    io.git(*diff, "--check", base)
    patch = io.git(*diff, "--full-index", *io.post.PATCH_FORMAT, base, "--", "data/traits")
    check(bool(patch) == bool(count), "missing or extra patch")
    return patch


def execute(args):
    rest, repeat = args.scope == "rest", args.stage == "repeat"
    check(args.scope in ("one", "rest") and args.stage in ("plan", "apply", "repeat")
          and args.write_scope == (None if args.stage == "plan" else args.scope)
          and bool(args.plan_sha256) == (args.stage != "plan") and bool(args.apply_sha256) == repeat
          and bool(args.first_sha256) == bool(args.first_repeat_sha256) == rest, "wrong release or phase pins")
    base = args.released_base
    workspace(args)
    selected, protected = sealed(args.review, base)
    all_rows = selected + protected
    stop = len(selected) if rest else 1
    rows, images, refs, manifests = prepare(args, all_rows, stop)
    active = rows[int(rest):]
    before = io.metadata(all_rows)
    old = live(base, all_rows, images, stop if repeat else int(rest))
    meta = dict(base=base, tree=args.released_tree, code_sha256=args.code_sha256, full_sha256=FULL,
                control_qa=FIRST_QA, final_qa=FINAL_QA, preflight_sha256=PREFLIGHT,
                attested_log_index=ARCHIVE, control_manifest=CONTROL,
                batch_manifest=BATCH, sources=q.HASHES, grounding=manifests,
                singletons=len(selected), held=4, unresolved=1, writer=io.WRITER, writes=0)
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
        totals = previous.readback(rows, images[:stop], refs)
        prior.receipt(args.scope, "apply", args.apply_sha256, previous.post.receipt(plan, active, totals, False))
    workspace(args)
    check(equal_json(sealed(args.review, base), (selected, protected)) and before == io.metadata(all_rows)
          and live(base, all_rows, images, stop if repeat else int(rest)) == old, "preflight drift")
    if args.stage == "plan":
        return plan
    requests = [io.planned_row(r, r["rank"], "already_linked" if repeat else "eligible") for r in active]
    result = io.writer.apply_eligible(requests, ROOT)
    workspace(args)
    new = live(base, all_rows, images, stop)
    after = io.metadata(all_rows)
    io.verify_write(requests, result, before, after, old, new, repeat)
    untouched = before.keys() - {r["record_path"] for r in active}
    check(all(before[k] == after[k] for k in untouched)
          and equal_json(sealed(args.review, base), (selected, protected)), "protected metadata or seal drift")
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
    for key in ("plan", "apply", "first", "first-repeat"):
        parser.add_argument("--" + key + "-sha256")
    sys.stdout.buffer.write(execute(parser.parse_args()))


if __name__ == "__main__":
    main()
