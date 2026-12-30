"""PTM M5 after #1981, 2026-12-29. Offline source audit of four sealed #1975 references.

Python -B with --dry-run, --work-root (frozen archives and receipts), --profiles
and --out (fresh private sibling). Run plan, control --plan-pin, repeat with
--control-pin added. A separately released full replays that control first.
Private JSON includes source locators and approved context for manual inspection.
No name matching, candidate discovery, projections, role decisions or links.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import yaml

import m5_cdd_review_1973 as legacy
from m5_registry_batch_qa import ROOT, check, digest, equal_json, serialized

pilot, io, q = legacy.pilot, legacy.io, legacy.q
BASE = "6e27a5f50031f6e66b4608cfe4e6560c4b0056ea"
TREE = "9777d80b5982a400d6c1f117b855389c5d8aac40"
BRANCH = "m5/interpro-link-review-after-1981"
FILES = ("scripts/adhoc/interpro_source_after_1981.py", "tests/test_interpro_source_after_1981.py")
PLAN = "6b2b7e64863f46391ad5784dd4284597babef6392f4a817f9d7307487fa3385a"
DIAGNOSTIC = "d77423d5ec7702b206e785c1aff092dc759559e5f94ab33eea00b067c4fa6a70"
MANUAL = "062ab713e2c67e1bb8788112fc6b45c9731681fd9efab0a4957fd004297a4562"
PRIOR = "c6903868b25e4588d326a3b2258233c4c5abf10a79f73f2dd986182b042c4c21"
CDD = "02ed96edf7bc944102dc957af90ce49ff54aea996a93242b67640867e697a484"


def guard():
    check(Path.cwd() == ROOT and Path(__file__).resolve() == ROOT / FILES[0]
          and sys.dont_write_bytecode and os.environ.get("GIT_OPTIONAL_LOCKS") == "0"
          and os.environ.get("GIT_NO_REPLACE_OBJECTS") == os.environ.get("GIT_NO_LAZY_FETCH") == "1",
          "offline checkout required")
    check(io.revision("HEAD") == BASE and io.revision("HEAD^{tree}") == TREE
          and io.git("symbolic-ref", "--short", "HEAD").decode().strip() == BRANCH
          and not io.git("diff", "--name-only", BASE)
          and not io.git("diff", "--cached", "--name-only", BASE)
          and set(io.git("ls-files", "--others").decode().splitlines()) == set(FILES),
          "checkout drift")
    return {p: digest(io.read(ROOT / p)) for p in FILES}


def paired(left, right, pin):
    raw = io.pinned(left, pin)
    check(raw == io.pinned(right, pin), "archived replay drift")
    return json.loads(raw)


def roster(rows, notes, gaps, closed, avoid):
    """Join only explicitly marked variants. First singleton trait, then original order."""
    items = []
    for row, note in zip(rows, notes, strict=True):
        trait = row["slot"]["trait_id"]
        check((note["rank"], note["trait_id"], note["category"]) ==
              (row["rank"], trait, row["category"]), "review target drift")
        for choice, decision in zip(row["choices"], note["judgments"], strict=True):
            if decision["reason"] != "wording_variant":
                continue
            pid, number = choice["protein_id"], choice["example"]
            gap = gaps[trait]
            match = [m for m in gap["matches"] if m["protein_id"] == pid]
            path = legacy.frozen.IP_PATH.fullmatch(gap["path"])
            check(decision["family"] == 6 and all(choice[k] == decision[k] for k in
                  ("protein_id", "label", "taxon")) and choice["taxon"] in pilot.d.TAXA
                  and row["slot"]["source"] == gap["source"] == "InterPro"
                  and row["slot"]["route"] == "vocabulary" and path and path[1] == row["category"]
                  and row["inventory_blob"] == gap["blob"] and trait not in closed and pid not in avoid
                  and type(number) is int and number > 0 and equal_json(match, [
                      dict(protein_id=pid, number=number, profile=True, stored=True)]),
                  "association or reservation drift")
            items.append(dict(trait_id=trait, protein_id=pid, taxon_id=choice["taxon"],
                              original_rank=row["rank"], example_number=number,
                              registry_line=choice["registry_line"], blob=gap["blob"],
                              record_path=gap["path"], name_sha256=digest(choice["label"].encode())))
    counts = Counter(r["trait_id"] for r in items)
    check(sorted(counts.values()) == [1, 1, 2] and len({r["protein_id"] for r in items}) == 4
          and {r["taxon_id"] for r in items} == set(pilot.d.TAXA), "scope drift")
    first = next(r for r in items if counts[r["trait_id"]] == 1)
    return [first] + [r for r in items if r is not first]


def prepare(args, code):
    work = args.work_root
    prior = work / "sequence-next-1969-20261229/interpro"
    folder = work / "review-after-1973-20261229"
    vocab = folder / "vocabulary"
    plan = json.loads(io.pinned(vocab / "final/plan.json", PLAN))
    diag = paired(vocab / "final/full.json", vocab / "replay/full.json", DIAGNOSTIC)
    manual = paired(vocab / "assessments/full.json", vocab / "assessments/repeat.json", MANUAL)
    check(diag["plan_sha256"] == PLAN and manual["full"] == DIAGNOSTIC
          and manual["reviewer_kind"] == "AI manual review" and manual["human_decision"] is False
          and diag["examined"] == len(diag["rows"]) == 60 and diag["pending"] == 0
          and [r["slot"] for r in diag["rows"]] == plan["slots"] and plan["base"] == legacy.BASE
          and [r["rank"] for r in diag["rows"]] == list(range(1, 61)), "wrong diagnostic")
    files = io.verify_manifest(prior / "preflight/plan", legacy.batch.PLAN)
    history = json.loads(files["plan.json"])
    check(digest(files["plan.json"]) == plan["preflight"] and history["sources"] == q.HASHES
          and history["index_sha256"]["full.json"] == plan["inventory"]
          and history["stored_cap"] == q._MAX_CLASSIFICATIONS == 12
          and q.RELEASE == "2026_03", "prior pin drift")
    visits = paired(prior / "batch/full.json", prior / "batch/repeat.json", PRIOR)["rows"]
    cdd = paired(folder / "cdd/pilot-v2/full.json", folder / "cdd/full-replay/full.json", CDD)["rows"]
    check(len(visits) == 14 and len(cdd) == 10 and [q.pair(r) for r in visits] ==
          [q.pair(r) for r in json.loads(files["proposal.json"])], "prior visits drift")
    closed = set(files["excluded-traits.txt"].decode().splitlines())
    avoid = set(files["avoided-carriers.txt"].decode().splitlines())
    for key in ("historical-carriers.txt", "reserved-pfam.txt", "held-carriers.txt"):
        check(set(files[key].decode().splitlines()) <= avoid, "lost prior exclusion")
    closed.update(r["trait_id"] for r in visits)
    avoid.update(r["protein_id"] for r in visits)
    check(len(closed) == plan["reserved_traits"] and len(avoid) == plan["reserved_carriers"]
          and io.revision(f"{BASE}:data/grounding") == io.revision(f"{legacy.BASE}:data/grounding"),
          "historical closure drift")
    index = json.loads(io.pinned(prior / "inventory/full.json", plan["inventory"]))
    targets = {r["trait_id"] for r in manual["rows"]
               if any(j["reason"] == "wording_variant" for j in r["judgments"])}
    matching = [r for r in index["rows"] if r["trait_id"] in targets]
    check(len(matching) == len(targets) == 3 and index["base"] == history["base"]
          and index["registry_sha256"] == plan["registry"] == q.HASHES["registry"], "index drift")
    items = roster(diag["rows"], manual["rows"], {r["trait_id"]: r for r in matching},
                   closed, avoid | {r["protein_id"] for r in cdd if r["disposition"] == "held"})
    catalog = json.loads(io.pinned(work / pilot.a.CATALOG, pilot.d.CATALOG))
    paths = dict(dat=work / pilot.a.DAT, fasta=Path(catalog["local_path"]), profiles=args.profiles)
    check(catalog["object_sha256"] == q.HASHES["fasta"]
          and paths["fasta"].stat().st_size == catalog["size_bytes"], "FASTA catalog drift")
    if args.stage == "plan":
        check(all(pilot.d.file_hash(p) == q.HASHES[k] for k, p in paths.items())
              and digest(io.blob(BASE, q.REGISTRY)) == q.HASHES["registry"], "source drift")
    return paths, serialized(dict(base=BASE, tree=TREE, code=code, branch=BRANCH, rows=items,
        diagnostic=DIAGNOSTIC, manual=MANUAL, original_plan=PLAN, inventory=plan["inventory"],
        preflight_manifest=legacy.batch.PLAN, archived_visits=PRIOR, cdd_holds_receipt=CDD,
        closed_traits=len(closed), avoided_carriers=len(avoid), catalog=pilot.d.CATALOG,
        sources=q.HASHES, release=q.RELEASE, reviewed=0, writes=0, substitutions=False, backfill=False))


def audit(item, raw, doc, sources):
    trait, pid = q.pair(item)
    refs, _, profiles, dat, _ = sources
    ex = doc["canonical_examples"][item["example_number"] - 1]
    check(doc["identifier"] == trait and doc["trait_axis"] == "SEQUENCE"
          and ex["protein_id"] == pid and refs[pid]["taxon_id"] == item["taxon_id"]
          and digest(refs[pid]["protein_label"].encode()) == item["name_sha256"], "slot drift")
    result = dict(item, record_sha256=digest(raw), example_sha256=digest(serialized(ex)),
                  disposition="held", scope="source_only", routing="unchanged")

    def hold(reason):
        return dict(result, reason=reason)

    if (pilot.tail.record_blocked(pilot.old, item["record_path"], doc)
            or pilot.tail.restricted(pilot.old, legacy.text_fields(doc))):
        return hold("record_scope")
    reason = legacy.screen(pid, sources)
    if reason:
        return hold(reason)
    profile = profiles[pid][0]
    if not pilot.tail.dat_member(trait, dat[pid]):
        return hold("missing_or_ambiguous_DAT_membership")
    if profile["traits"].count(trait) != 1 or profile["axes"].get(trait) != "SEQUENCE":
        return hold("profile_membership")
    info, changed, direct, classes = q.identity(pid, sources)
    check(trait in direct and info["registry_line"] == item["registry_line"], "join drift")
    snapshot = pilot.tail.p.pre.review._snapshot(SimpleNamespace(**item), doc, refs,
                                                profile, changed, classes)
    result.update(identity=info, snapshot=snapshot)
    if snapshot["issues"]:
        return hold(",".join(snapshot["issues"]))
    check(snapshot["example_number"] == item["example_number"], "wrong snapshot")
    spans, reason = pilot.metadata_context(dat[pid])
    check(not reason and len(spans) >= 2, "context drift")
    lines = dat[pid].splitlines(keepends=True)
    marker = ("DR   InterPro; " + trait.split(":")[1] + ";").encode()
    number, = [n for n, line in enumerate(lines, 1) if line.startswith(marker)]
    context = []
    for span in spans:
        block = b"".join(lines[span["start"] - 1:span["end"]])
        check(digest(block) == span["lines_sha256"], "context locator drift")
        context.append(dict(span, text=block.decode()))
    return dict(result, disposition="source_consistent", reason="direct_membership_and_snapshot",
                profile_axis="SEQUENCE", dat_line=number, dat_line_sha256=digest(lines[number - 1]),
                dat_membership=lines[number - 1].decode(), context=context,
                qualification=ex.get("qualification_status", q.LEGACY))


def visit(items, paths):
    registry = io.blob(BASE, q.REGISTRY)
    check(digest(registry) == q.HASHES["registry"], "registry drift")
    lines = registry.splitlines(keepends=True)
    refs, locations = {}, {}
    for item in items:
        pid, n = item["protein_id"], item["registry_line"]
        raw = lines[n - 1]
        ref = json.loads(raw)
        check(n > 0 and ref["protein_id"] == pid and not q.validate_protein_reference(
            ref, path=Path(q.REGISTRY), line=n), "invalid registry line")
        refs[pid], locations[pid] = ref, (n, digest(raw))
    ids = set(refs)
    data = (refs, locations, q.indexed_lines(paths["profiles"], "accession", ids, q.HASHES["profiles"]),
            q.dat_index(paths["dat"], ids), q.fasta_index(paths["fasta"], ids))
    rows = []
    for item in items:
        path = item["record_path"]
        check(all(io.revision(f"{rev}:{path}") == item["blob"] for rev in
                  (BASE, legacy.BASE, pilot.d.BASE, legacy.batch.prefix.BASE)), "record history drift")
        raw = io.blob(BASE, path)
        rows.append(audit(item, raw, yaml.safe_load(raw), data))
    return rows


def run(plan, paths, accepted=None):
    items = json.loads(plan)["rows"]

    def receipt(rows):
        return serialized(dict(base=BASE, plan_sha256=digest(plan), examined=len(rows),
            pending=len(items) - len(rows), rows=rows, held=sum(r["disposition"] == "held" for r in rows),
            writes=0, links=0, projections=0, qualification_changes=0, role_claims=0,
            site_claims=0, approvals=0, promotions=0, substitutions=False, backfill=False))

    first = visit(items[:1], paths)
    if accepted is None:
        return receipt(first)
    check(receipt(first) == accepted, "control replay drift")
    return receipt(first + visit(items[1:], paths))


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("stage", choices=("plan", "control", "repeat", "full", "full-repeat"))
    p.add_argument("--dry-run", required=True, action="store_true")
    p.add_argument("--release-full", action="store_true")
    for key in ("work-root", "profiles", "out"):
        p.add_argument("--" + key, type=Path, required=True)
    for key in ("plan", "control", "full"):
        p.add_argument("--" + key + "-pin")
    args = p.parse_args()
    out, stage = args.out, args.stage
    check(out.resolve() == out and out.parent == ROOT.parent and out != ROOT
          and args.release_full == stage.startswith("full")
          and [bool(args.plan_pin), bool(args.control_pin), bool(args.full_pin)] ==
          [stage != "plan", stage not in ("plan", "control"), stage == "full-repeat"], "wrong gate")
    code = guard()
    paths, plan = prepare(args, code)
    if stage == "plan":
        out.mkdir(mode=0o700)
        raw = plan
    else:
        check(io.pinned(out / "plan.json", args.plan_pin) == plan, "plan drift")
        one = io.pinned(out / "control.json", args.control_pin) if args.control_pin else None
        if args.release_full:
            check(one == io.pinned(out / "repeat.json", args.control_pin), "repeat drift")
        raw = run(plan, paths, one if args.release_full else None)
        if stage in ("repeat", "full-repeat"):
            saved = one if stage == "repeat" else io.pinned(out / "full.json", args.full_pin)
            check(raw == saved, "replay drift")
    check(guard() == code, "code drift")
    io.save(out, stage + ".json", raw, True)


if __name__ == "__main__":
    main()
