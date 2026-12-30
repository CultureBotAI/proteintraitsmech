"""PTM M5 after #1987, 2026-12-30. Offline review of the earlier-wording Pfam slice.

Inputs are the frozen #1973 order, its inventory, exclusions, CDD and Pfam review
receipts, installation preflight, pinned Git objects, profiles, DAT and FASTA.
Python -B --dry-run writes only private sibling review/*.json. Run plan, control,
verify-control and repeat in order. The remainder needs a separate pinned lead
PASS, then full, verify-full and full-repeat. No selector, inference or writes
to records. A name match records historical scope only.
"""

import argparse
from collections import Counter
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import yaml

import m5_pfam_review_1981 as prior
import m5_pfam_writer_1986 as archive
from m5_pfam_review_1981 import ROOT, cdd, check, digest, equal_json, io, pilot, q, serialized

BASE = "3c17229e591f6ec8beaf43ab8633ade45e6719e7"
TREE = "69597330700ff96808520743bd8a614276017f61"
BEFORE = "bf9f71c0cb8d139d50579602e8a736bc54754a33"
PATCH = "911d4b50610b93cd43e742dff0418226ea1b8ec352d49b90003876b161c01b06"
SCRIPT = "scripts/adhoc/m5_pfam_earlier_1987.py"
TEST = "tests/test_m5_pfam_earlier_1987.py"
OUT = ROOT.parent / "review"


def guard():
    check(Path.cwd() == ROOT == Path(__file__).resolve().parents[2] and sys.dont_write_bytecode
          and ROOT.parts[-2:] == ("pfam", "work") and io.revision("--show-toplevel") == str(ROOT)
          and os.getenv("GIT_NO_LAZY_FETCH") == os.getenv("GIT_NO_REPLACE_OBJECTS") == "1"
          and os.getenv("GIT_OPTIONAL_LOCKS") == "0" and OUT.resolve() == OUT
          and io.git("branch", "--show-current").decode().strip() == "m5/pfam-earlier-names-after-1987"
          and io.revision("HEAD") == BASE and io.revision("HEAD^{tree}") == TREE
          and not io.git(*io.post.DIFF, "--name-only", BASE)
          and not io.git(*io.post.DIFF, "--cached", "--name-only", BASE)
          and set(io.git("ls-files", "--others", "-z").decode().split("\0")) == {"", SCRIPT, TEST},
          "unexpected checkout, files or environment")
    return {p: digest(io.read(ROOT / p)) for p in (SCRIPT, TEST)}


def protected(args, current):
    """Validate prior dispositions and the exact landed delta without invoking a writer."""
    folder = args.archive
    for name, pin in (("pfam-control.md", archive.FIRST_QA), ("pfam-qa.md", archive.FINAL_QA)):
        io.pinned(folder.parent / "lead" / name, pin)
    io.pinned(folder / "full-checks/SHA256SUMS", archive.ARCHIVE)
    preflight = io.pinned(args.preflight, archive.PREFLIGHT)
    first = archive.prior.manifest(folder / "control", archive.CONTROL)
    raw = archive.prior.manifest(folder / "full", archive.BATCH)
    plan, full = json.loads(raw["plan.json"]), json.loads(raw["full.json"])
    check(raw == archive.prior.manifest(folder / "full-replay", archive.BATCH)
          and all(raw[k] == v for k, v in first.items()) and raw["control.json"] == raw["repeat.json"]
          and digest(raw["full.json"]) == archive.FULL and full["plan_sha256"] == digest(raw["plan.json"])
          and full["control_sha256"] == digest(raw["control.json"]) and archive.FULL.encode() in preflight
          and equal_json(plan["rows"], current)
          and plan["code"] == {k: digest(io.blob(BASE, k)) for k in (prior.SCRIPT, prior.TEST)},
          "prior review drift")
    linked, deferred = archive.approved(plan, full, json.loads(raw["control.json"]))
    diff = (*io.post.DIFF, "--full-index", BEFORE, BASE, "--", "data/traits")
    check(digest(io.git(*diff)) == PATCH and io.revision(BEFORE + ":data/traits") == archive.TRAITS_TREE
          and set(io.git(*io.post.DIFF, "--name-only", BEFORE, BASE, "--", "data/traits").decode().splitlines())
          == {r["record_path"] for r in linked}, "prior landing drift")
    for row in linked:
        option, = row["options"]
        path = row["record_path"]
        original = yaml.safe_load(io.blob(BEFORE, path))
        landed = yaml.safe_load(io.blob(BASE, path))
        slot = original["canonical_examples"][option["example_number"] - 1]
        check(slot["protein_id"] == option["protein_id"] and not set(q.PIN_FIELDS) & slot.keys(),
              "prior example drift")
        observed = landed["canonical_examples"][option["example_number"] - 1]
        check(equal_json({k: observed[k] for k in q.PIN_FIELDS}, {k: option[k] for k in q.PIN_FIELDS})
              and {k: v for k, v in observed.items() if k not in q.PIN_FIELDS} == slot, "prior pin drift")
    check(all(io.revision(BASE + ":" + r["record_path"]) == r["blob"] for r in deferred),
          "prior deferral changed")
    return dict(links=len(linked), linked_carriers=len(carriers(linked)), protected_carriers=len(carriers(deferred)),
                deferred=Counter(r["disposition"] for r in deferred), options=sum(len(g["options"]) for g in current),
                review_sha256=archive.FULL, patch_sha256=PATCH, preflight_sha256=archive.PREFLIGHT)


def carriers(rows):
    return Counter(o["protein_id"] for r in rows for o in r["options"])


def historical(lead, gap, refs, limits):
    """Replay the wording comparison on one archived slot, including every original option."""
    choices = {}
    for match in gap["matches"]:
        pid, n = match["protein_id"], match["number"]
        if pid in limits.historical or not (match["profile"] is True and match["stored"] is True):
            continue
        ref = refs[pid]
        if ref["reviewed"] is True and ref["uniprot_release"] == q.RELEASE and ref["taxon_id"] in pilot.d.TAXA:
            choices[pid] = min(choices.get(pid, n), n)
    check(lead["name"] == "earlier" and lead["route"] == "source_review"
          and all(gap[k] == lead[k] for k in ("source", "path", "blob", "trait_id"))
          and equal_json(cdd.frozen.evaluate(gap, choices, refs), lead), "historical wording or option drift")


def ordered(queue, inventory, refs, locations, limits, current):
    rows = [(i, r) for i, r in enumerate(queue, 1) if r["source"] == "Pfam"]
    check(Counter(r["name"] for _, r in rows) == {"earlier": 20, "current": 35}
          and len({r["trait_id"] for _, r in rows}) == len({r["path"] for _, r in rows}) == 55,
          "not the frozen complement")
    ids = {r["trait_id"] for _, r in rows if r["name"] == "earlier"}
    gaps = {g["trait_id"]: g for g in inventory if g["trait_id"] in ids}
    groups = []
    forbidden = limits.avoid | limits.blocked | limits.reserved | set(carriers(current))
    for position, lead in rows:
        if lead["name"] != "earlier":
            continue
        tid, path = lead["trait_id"], lead["path"]
        check(re.fullmatch(r"Pfam:PF[0-9]{5}", tid) and path.endswith("-" + tid[5:].lower() + ".yaml")
              and re.fullmatch(r"data/traits/sequence/(domain|family)/pfam/[^/]+\.yaml", path)
              and tid not in limits.closed and path not in limits.paths
              and io.revision(f"{BASE}:{path}") == lead["blob"], "trait excluded or changed")
        gap = gaps[tid]
        historical(lead, gap, refs, limits)
        options = []
        for alt, (pid, n, taxon) in enumerate(lead["options"], 1):
            check(pid not in forbidden and (tid, pid) != prior.PFAM_HOLD and type(n) is int and n > 0
                  and equal_json([m for m in gap["matches"] if m["protein_id"] == pid],
                                 [dict(protein_id=pid, number=n, profile=True, stored=True)]),
                  "carrier overlap, hold or changed slot")
            line, sha = locations[pid]
            options.append(dict(alternative=alt, protein_id=pid, example_number=n, taxon_id=taxon,
                                registry_line=line, registry_row_sha256=sha))
        groups.append(dict(rank=len(groups) + 1, priority_position=position, trait_id=tid, record_path=path,
                           blob=lead["blob"], options=options))
    counts = carriers(groups)
    check([len(g["options"]) for g in groups] == [2] + [1] * 19 and len(counts) == 20
          and counts[groups[1]["options"][0]["protein_id"]] == 1 and groups[1]["priority_position"] == 47,
          "changed alternatives or shared control")
    return groups, gaps


def prepare(args, code):
    priority = json.loads(io.pinned(args.priority, cdd.PRIORITY))
    inventory, limits, index = prior.history(args, priority)
    raw = io.blob(BASE, q.REGISTRY)
    check(digest(raw) == q.HASHES["registry"] and raw == io.read(ROOT / q.REGISTRY)
          and io.revision(BASE + ":data/grounding") == io.revision(prior.BASE + ":data/grounding"), "registry drift")
    refs, locations = {}, {}
    for i, line in enumerate(BytesIO(raw), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in refs, "duplicate registry reference")
        refs[pid], locations[pid] = ref, (i, digest(line))
    for module in (cdd.frozen.inventory, pilot, pilot.d, pilot.old, pilot.tail):
        path = Path(module.__file__).resolve()
        check(io.read(path) == io.blob(cdd.frozen.BASE, path.relative_to(ROOT).as_posix()), "wording code drift")
    queue = priority["private_review_order"]
    current, _, _ = prior.ordered(queue, inventory, refs, locations, limits)
    previous = protected(args, current)
    groups, gaps = ordered(queue, inventory, refs, locations, limits, current)
    if args.stage == "plan":
        for key in ("profiles", "dat", "fasta"):
            check(pilot.d.file_hash(getattr(args, key)) == q.HASHES[key], "archive digest drift")
    plan = serialized(dict(base=BASE, tree=TREE, code=code, priority_sha256=cdd.PRIORITY, prior_plan=cdd.batch.PLAN,
                           prior_batch=prior.PREVIOUS, cdd_sha256=prior.CDD, inventory_sha256=index, sources=q.HASHES,
                           release=q.RELEASE, stored_cap=q._MAX_CLASSIFICATIONS, prior_pfam=previous, rows=groups,
                           control_rank=groups[1]["rank"], closed_traits=len(limits.closed), excluded_paths=len(limits.paths),
                           avoided=len(limits.avoid), held_carriers=len(limits.blocked), reserved_pfam=len(limits.reserved),
                           historical_earlier=len(groups), historical_current=len(current), options=sum(carriers(groups).values()),
                           carriers=len(carriers(groups)), prior_trait_overlap=0, prior_carrier_overlap=0,
                           metadata_only=True, visits=0, writes=0, substitutions=False, backfill=False))
    return SimpleNamespace(groups=groups, first=groups[1], gaps=gaps, refs=refs, locations=locations, plan=plan)


def accounting(rows):
    opts = [o for r in rows for o in r["options"]]
    check(all(o["disposition"] in {"held", "source_verified"} for o in opts), "unknown source result")
    held = {o["protein_id"] for o in opts if o["disposition"] == "held"}
    ambiguous = {o["protein_id"] for r in rows if len(r["options"]) > 1 for o in r["options"]}
    outcomes = []
    for r in rows:
        pid = r["options"][0]["protein_id"]
        if len(r["options"]) > 1:
            outcomes.append("ambiguous")
        elif pid in held or pid in ambiguous:
            outcomes.append("held")
        else:
            outcomes.append("review_only")
    return dict(traits=len(rows), options=len(opts), carriers=len(carriers(rows)), held_carriers=len(held),
                source_options=Counter(o["disposition"] for o in opts), outcomes=Counter(outcomes),
                categories=Counter(Path(r["record_path"]).parents[1].name for r in rows),
                option_taxa=Counter(o["taxon_id"] for o in opts), shared_carriers=sum(n > 1 for n in carriers(rows).values()),
                source_reasons=Counter(reason for o in opts for reason in o["reasons"]),
                fully_supported_traits=sum(all(o["disposition"] == "source_verified" for o in r["options"])
                                           for r in rows), already_covered=0, historical_wording="earlier",
                review_only_carriers=len({r["options"][0]["protein_id"] for r, result in zip(rows, outcomes)
                                          if result == "review_only"}))


def receipt(state, rows, control=None, qa=None):
    return serialized(dict(base=BASE, stage="full" if control else "control", plan_sha256=digest(state.plan),
                           control_sha256=control, lead_sha256=qa, sources=q.HASHES, rows=rows,
                           pending=len(state.groups) - len(rows), counts=accounting(rows), writes=0,
                           role_claims=0, site_claims=0, qualifications=0, promotions=0, links=0,
                           substitutions=False, backfill=False, source_only=True))


def execute(args, state, control=None):
    """Open the control once, or carry its approved row forward and open only the balance."""
    if control is None:
        return receipt(state, prior.visit(args, state, [state.first]))
    check(args.stage in {"full", "full-repeat"} and args.qa_sha256, "separate lead PASS required")
    first, = json.loads(control)["rows"]
    rest = prior.visit(args, state, [g for g in state.groups if g != state.first])
    rows = sorted([first, *rest], key=lambda r: r["rank"])
    check([r["rank"] for r in rows] == [g["rank"] for g in state.groups], "unexpected order")
    return receipt(state, rows, digest(control), args.qa_sha256)


def readback(args, state, raw, control=None):
    """Reopen disk, Git and archived rows. Do not call visit or reuse its in-memory results."""
    rows = json.loads(raw)["rows"]
    groups = state.groups if control else [state.first]
    check(raw == receipt(state, rows, digest(control) if control else None, args.qa_sha256)
          and (not control or equal_json(rows[1:2], json.loads(control)["rows"])), "summary or control drift")
    blocked, docs = set(), {}
    for g, r in zip(groups, rows, strict=True):
        path = g["record_path"]
        blob = io.blob(BASE, path)
        doc = docs[path] = yaml.safe_load(blob)
        check(doc["identifier"] == g["trait_id"] and doc["trait_axis"] == "SEQUENCE"
              and r["record_sha256"] == digest(blob) and equal_json(dict(g, options=r["options"]),
                                                                   {k: r[k] for k in g}), "record drift")
        if pilot.tail.record_blocked(pilot.old, path, doc) or pilot.tail.restricted(pilot.old, cdd.text_fields(doc)):
            blocked.update(carriers([g]))
    ids = set(carriers(groups)) - blocked
    data = (state.refs, state.locations, q.indexed_lines(args.profiles, "accession", ids, q.HASHES["profiles"]),
            q.dat_index(args.dat, ids), q.fasta_index(args.fasta, ids)) if ids else None
    for g, r in zip(groups, rows, strict=True):
        doc = docs[g["record_path"]]
        for slot, opt in zip(g["options"], r["options"], strict=True):
            pid = slot["protein_id"]
            reason = "record_scope" if pid in blocked else cdd.screen(pid, data)
            if reason:
                check(equal_json(opt, dict(slot, disposition="held", reasons=[reason])), "hold drift")
                continue
            spans, issue = pilot.metadata_context(data[3][pid])
            check(not issue and len(spans) >= 2 and spans[0]["field"] == "DE", "context drift")
            if opt["disposition"] == "held":
                check(equal_json(opt, prior.inspect(g, slot, doc, data, spans)), "snapshot hold drift")
                continue
            info, changed, dr, classes = q.identity(pid, data)
            info.pop("primary_accession")
            trait = g["trait_id"]
            profile = data[2][pid][0]
            snap = prior._snapshot(SimpleNamespace(trait_id=trait, protein_id=pid), doc, state.refs,
                                   profile, changed, classes)
            dr_lines = [i for i, line in enumerate(data[3][pid].decode().splitlines(), 1)
                        if line.startswith("DR   Pfam; " + trait[5:] + ";")]
            check(dr_lines == [opt["dat_dr_line"]] and trait in dr
                  and prior.membership(trait, data[3][pid]) == dr_lines[0]
                  and profile["traits"].count(trait) == 1 and profile["axes"][trait] == "SEQUENCE"
                  and not snap["issues"] and snap["example_number"] == slot["example_number"]
                  and doc["canonical_examples"][slot["example_number"] - 1]["protein_id"] == pid
                  and equal_json({k: opt[k] for k in slot}, slot)
                  and equal_json(opt, dict(slot | info, disposition="source_verified", reasons=[], source_spans=spans,
                                           nonfragment=True, dat_dr_line=dr_lines[0], snapshot=snap,
                                           profile_membership_index=profile["traits"].index(trait),
                                           schema_and_semantics="pass")), "source readback mismatch")
        check(r["disposition"] == ("ambiguous" if len(g["options"]) > 1 else r["options"][0]["disposition"]),
              "substitution or ambiguity drift")
    return verification(raw)


def verification(raw):
    return serialized(dict(verified_sha256=digest(raw), counts=json.loads(raw)["counts"], passed=True))


def release(note, plan_sha, control_sha):
    """#1989. Accept one explicit release, never a mention in a narrative."""
    check(note == f"PASS pfam {plan_sha} {control_sha}\n".encode(), "wrong Pfam lead decision")


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("stage", choices=("plan", "control", "verify-control", "repeat", "full", "verify-full", "full-repeat"))
    p.add_argument("--dry-run", required=True, action="store_true")
    for key in ("priority", "prior", "cdd", "archive", "preflight", "profiles", "dat", "fasta"):
        p.add_argument("--" + key, type=Path, required=True)
    for key in ("plan", "control", "qa", "full"):
        p.add_argument("--" + key + "-sha256")
    args = p.parse_args()
    os.umask(0o077)
    stage = args.stage
    batch = stage in {"full", "verify-full", "full-repeat"}
    check(bool(args.plan_sha256) == (stage != "plan")
          and bool(args.control_sha256) == (stage not in {"plan", "control"})
          and bool(args.qa_sha256) == batch and bool(args.full_sha256) == (stage in {"verify-full", "full-repeat"}),
          "wrong stage pins")
    if batch:
        release(io.pinned(ROOT.parent.parent / "lead/pfam-control.md", args.qa_sha256),
                args.plan_sha256, args.control_sha256)
    code = guard()
    state = prepare(args, code)
    if stage == "plan":
        OUT.mkdir(mode=0o700)
        raw = state.plan
    else:
        check(io.pinned(OUT / "plan.json", args.plan_sha256) == state.plan, "plan drift")
        one = io.pinned(OUT / "control.json", args.control_sha256) if args.control_sha256 else None
        if batch or stage == "repeat":
            check(io.read(OUT / "verify-control.json") == verification(one), "missing control verification")
        if batch:
            check(io.read(OUT / "repeat.json") == one, "control repeat drift")
        full = io.pinned(OUT / "full.json", args.full_sha256) if args.full_sha256 else None
        if stage.startswith("verify-"):
            raw = readback(args, state, full or one, one if batch else None)
        else:
            if stage == "full-repeat":
                check(io.read(OUT / "verify-full.json") == verification(full), "missing full verification")
            raw = execute(args, state, one if batch else None)
            if stage in {"repeat", "full-repeat"}:
                check(raw == (full or one), "different replay")
    check(guard() == code, "checkout drift")
    io.save(OUT, stage + ".json", raw, True)


if __name__ == "__main__":
    main()
