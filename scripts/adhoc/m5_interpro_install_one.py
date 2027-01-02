"""ProteinTraitsMech M5 #1887, 2026-12-26. Install just the accepted eL24A control.

Inputs: merged #1886 Git objects, the dated private proposal and reservation
ledgers, original profiles, archived DAT and catalogued FASTA. No discovery.
Run from sequence-round-20261226/interpro/work with the project Python (-B).
Pass --profiles with the original profiles.jsonl file on every invocation.
Default dry run saves ../.temp/plan.json. Review it before --apply, then run
--apply again for idempotence. Only the registered route can edit the target.
Private outputs are apply-one.json, repeat-one.json and identity.patch beside
the plan. --check verifies the three receipts and patch without writing.
"""

import argparse
from collections import Counter
import csv
import io
import json
import os
from pathlib import Path

import yaml

import m5_registry_batch_qa as qa
import m5_registry_post_install as post
from m5_registry_batch_qa import ROOT, check, digest, git, pair, persist, serialized
from grounding_registry_layout import build_manifest_text
import plant_registry_link_apply as writer
from seed_uniprot import parse_flatfile
from validate_uniprot_grounding import validate_record
from verify_plant_sequence_links import verify_example

BASE = "3f829ae397431b4c7fdf92f5606a72ae82527e51"
BRANCH = "m5/interpro-20261226"
TRAIT, PID = "InterPro:IPR000988", "UniProtKB:P04449"
PATH = ("data/traits/sequence/domain/interpro/"
        "large-ribosomal-subunit-protein-el24-related-n-terminal-ipr000988.yaml")
EXPECTED = "de7e1a980fa241d6c6bdd315a9acf378ae31eba5e139d44b73f9852ff81361e0"
WORK = ROOT.parents[2]
OUT = ROOT.parent / ".temp"
PRIOR = WORK / "sequence-workers-20261224"
OLD = "scripts/adhoc/link_model_organism_examples.py"
WRITER = "scripts/plant_registry_link_apply.py"
PINS = {
    "proposal": (PRIOR / "interpro/.temp/correction/proposed-ten.tsv",
                 "39b132bfc60e720a7b03a142496abad94dfb308c0c490d42b01c9e403a0bef4a"),
    "interpro": (PRIOR / "interpro/.temp/correction/reassessment.tsv",
                 "40337caa5964dccddbd4a6a32bbbf571fdb2a57a0df715e823de7e39584c5481"),
    "pfam_candidates": (PRIOR / "pfam/.temp/candidates.tsv",
                        "c8da97010434fc61abc93bc3d9558356fbc1d1f93417255b1e5e951ffbdf1a12"),
    "pfam_holds": (PRIOR / "pfam/.temp/holds.tsv",
                   "a392e1084adb8a7c28767244a69834dc297156e92129668a8e92c420bfcd2985"),
    "reserved": (WORK / "registry-stack-20261223/caps1000.json", qa.INPUT_HASHES["historical"]),
    "catalog": (WORK / "registry-continuation-20261213/inputs/fasta-catalog.json",
                "62fa8c58e172cc286971647f23c53fdb03d9e03099c5097cae5e1147a6ca0d77"),
    "old_installer": (ROOT / OLD, "cffa19e6d8810285be090e546ccb4a751ecf0f7d722604c5e8d40f3839616ddc"),
    "writer": (ROOT / WRITER, "625cb845e18aa835deffd7b1d0812dcf47bb18f2a17ecc9baff053f5980b74a9"),
}


def revision(spec):
    return git("rev-parse", spec).decode().strip()


def workspace():
    check(ROOT == WORK / "sequence-round-20261226/interpro/work" and OUT.resolve() == OUT
          and OUT.is_dir() and ROOT == Path.cwd(), "unexpected workspace")
    check(git("branch", "--show-current").decode().strip() == BRANCH
          and revision("HEAD") == revision("refs/heads/main") == BASE
          and revision("HEAD^") == qa.PIN, "branch or pin drift")
    check(not git("diff", "--cached", "--name-only", BASE), "staged changes")
    check(git("diff", "--name-only", BASE).decode().splitlines() in ([], [PATH]), "other edits")
    # Include ignored and untracked data. No new registry files or trait records.
    check(not git("ls-files", "--others", "--", "data"), "unexpected data")
    check(revision(BASE + ":data/grounding") == revision(qa.PIN + ":data/grounding"),
          "grounding differs from prior QA")
    check(Path(writer.__file__).resolve() == ROOT / WRITER, "wrong writer import")


def inputs():
    raw = {}
    for key, (path, sha) in PINS.items():
        raw[key] = path.read_bytes()
        check(digest(raw[key]) == sha, f"input drift: {key}")

    def table(key):
        return list(csv.DictReader(io.StringIO(raw[key].decode()), delimiter="\t"))

    # Only reservation keys are used outside the accepted control.
    proposed = table("proposal")
    row = proposed[0]
    interpro = table("interpro")
    pfam = table("pfam_candidates") + table("pfam_holds")
    ledger = json.loads(raw["reserved"])
    reserved = ledger["rows"]
    check(all(ledger[k] == v for k, v in qa.SOURCE_HASHES.items()), "source pins")
    check(len(proposed) == 10 and pair(row) == (TRAIT, PID)
          and row["base"] == qa.PIN and row["record_path"] == PATH
          and row["supported_rank"] == "1" and row["support"] == "supported"
          and row["active_status"] == "pass" and row["projected_record_sha256"] == EXPECTED,
          "wrong control")
    check([pair(r) for r in proposed] == [pair(r) for r in interpro if r["proposal"] == "first_ten"],
          "roster membership")
    check((len(reserved), len(interpro), len(pfam)) == (310, 22, 5)
          and Counter(r["status"] for r in reserved) == {"verified_identity": 257, "held": 53},
          "reservation counts")
    all_rows = reserved + interpro + pfam
    uniq_traits = {r["trait_id"] for r in all_rows}
    uniq_pairs = {pair(r) for r in all_rows}
    check(len(uniq_pairs) == len(uniq_traits) == len(all_rows)
          and pair(row) in {pair(r) for r in interpro}
          and PID not in {r["protein_id"] for r in reserved}, "overlap")
    merged = git("diff", "--no-renames", "--name-only", qa.PIN, BASE, "--", "data/traits")
    check(set(merged.decode().splitlines()) == {r["path"] for r in reserved if r["status"] == qa.VERIFIED}
          and PATH not in {r["path"] for r in reserved}, "merge overlap or drift")
    counts = {"prior": len(reserved), "quarantined": 53, "merged_paths": 257,
              "interpro_including_control": len(interpro), "pfam": len(pfam),
              "distinct_traits": len(uniq_traits), "distinct_pairs": len(uniq_pairs),
              "distinct_proteins": len({r["protein_id"] for r in all_rows}),
              "trait_conflicts": 0, "pair_conflicts": 0}
    return row, counts, json.loads(raw["catalog"])


def grounding():
    # The entire tree is identical across pins. Check its disk bytes against Git.
    refs, stats = post.grounding(ROOT, False)
    for name in ("occurrence_evidence", "qualified_record_bindings"):
        folder = ROOT / "data/grounding" / (name + ".jsonl.d")
        shards = {p.name: p.read_bytes() for p in folder.glob("*.jsonl")}
        manifest = (folder / "manifest.json").read_bytes()
        check(build_manifest_text(shards).encode() == manifest, f"invalid manifest: {name}")
        hits = 0
        for raw in shards.values():
            for line in raw.splitlines():
                item = json.loads(line)
                hits += item["trait_id"] == TRAIT or item.get("record_path") == PATH
        check(not hits, f"existing assertion or binding: {name}")
        stats[name] = {"manifest_sha256": digest(manifest), "hits": hits}
    return refs, stats


def sources(row, refs, record, catalog, profiles):
    """Check the release bytes once per invocation, retaining only this accession."""
    dat = WORK / "pfam-all-taxa-20261220/inputs/uniprot_sprot.dat.gz"
    fasta = Path(catalog["local_path"])
    check(catalog["object_sha256"] == qa.HASHES["fasta"]
          and fasta.stat().st_size == catalog["size_bytes"], "FASTA catalog")
    paths = {"profiles": profiles, "dat": dat, "fasta": fasta}
    merged = git("cat-file", "blob", f"{BASE}:{qa.REGISTRY}")
    check(merged == (ROOT / qa.REGISTRY).read_bytes() and digest(merged) == qa.HASHES["registry"],
          "merged registry drift")
    found = qa.index_sources(paths, {PID})
    check(qa.equal_json(found[0], refs), "registry mismatch between pins")
    info, date, dr, classes = qa.identity(PID, found)
    profile, raw = found[2][PID][0], found[3][PID]
    entry, = parse_flatfile(raw.decode())
    lines = raw.splitlines(keepends=True)
    de = lines[int(row["evidence_start"]) - 1]
    matches = [(n, line.decode().strip()) for n, line in enumerate(lines, 1)
               if line.startswith(b"DR   InterPro; IPR000988;")]
    check(entry.entry_name == row["dat_entry"] == "RL24A_YEAST"
          and entry.protein_name == row["protein_label"] == "Large ribosomal subunit protein eL24A"
          and entry.sequence == refs[PID]["sequence"] and entry.sequence_length == 155
          and entry.taxid == "559292" and info["sequence_version"] == 1
          and not any(line.startswith(b"DE   Flags:") and b"fragment" in line.lower() for line in lines)
          and row["evidence_start"] == row["evidence_end"] and de.startswith(b"DE   RecName: Full=")
          and digest(de) == row["evidence_lines_sha256"] and TRAIT in dr
          and matches == [(int(row["dat_dr_line"]), row["dat_dr"])], "primary identity or membership")
    check(profile["axes"][TRAIT] == "SEQUENCE" and qa._MAX_CLASSIFICATIONS == 12,
          "profile axis or classification cap")
    examples = record["canonical_examples"]
    index, = [i for i, ex in enumerate(examples) if ex["protein_id"] == PID]
    example = examples[index]
    check(index == 6 and len(examples) == 8 and record["trait_axis"] == "SEQUENCE"
          and record["identifier"] == TRAIT and record["label"] == row["trait_label"]
          and example["family_classifications"] == classes[:qa._MAX_CLASSIFICATIONS]
          and not any(e.get("qualification_status") == "QUALIFIED" or e.get("trait_occurrences")
                      for e in examples), "record or historical classification")
    state = verify_example(record, "unlinked", refs[PID], profile, entry, date)
    info.update(sequence_version_date=info.pop("version_date"), release_date=qa.RELEASE_DATE.isoformat(),
                fetched_at=example["fetched_at"], classification_rank=classes.index(TRAIT) + 1,
                classifications_total=len(classes), classifications_stored=len(example["family_classifications"]),
                profile_trait_index=profile["traits"].index(TRAIT) + 1, dat_dr_line=matches[0][0],
                evidence_lines_sha256=digest(de), qualification=state["qualification"],
                coordinate_claims=state["coordinate_claims"])
    for k, v in info.items():
        if k not in ("primary_accession", "residues_equal"):
            check(str(v) == row[k], f"source field drift: {k}")
    return (info, {k: str(v) for k, v in paths.items()}, (refs[PID], profile, entry, date))


def validate(record, refs):
    check(qa.schema_ok(record), "closed schema failed")
    findings = validate_record(record, refs, file=PATH)
    check(not findings, f"UniProt semantic findings: {len(findings)}")
    return {"schema_ok": True, "semantic_findings": len(findings),
            "examples": len(record["canonical_examples"])}


def prepare(profiles):
    workspace()
    row, counts, catalog = inputs()
    refs, ground = grounding()
    oid = revision(f"{BASE}:{PATH}")
    before = git("cat-file", "blob", f"{BASE}:{PATH}")
    check(oid == row["git_blob"] == revision(f"{qa.PIN}:{PATH}") and digest(before) == row["record_sha256"],
          "control blob drift")
    record = yaml.safe_load(before)
    check(not post.strict_indices(record, PATH, refs), "no strict gap")
    evidence, files, args = sources(row, refs, record, catalog, profiles)
    pins = post.pins(row)
    check(qa.equal_json(pins, {k: refs[PID][k] for k in writer.PIN_FIELDS})
          and ",".join(writer.PIN_FIELDS) == row["changed_fields"], "pin drift")
    after = writer.render_link(before, TRAIT, PID, pins).encode()
    projected = yaml.safe_load(after)
    check(qa.project(before, record, 6, PATH, pins, refs) == digest(after) == EXPECTED
          and post.strict_indices(projected, PATH, refs) == [6], "projection drift")
    verify_example(projected, "linked", *args)
    control = {"trait_id": TRAIT, "protein_id": PID, "record_path": PATH,
               "record_sha256": digest(before), "pins": pins, "expected_sha256": digest(after)}
    plan = {
        "task": "M5 PTM #1887", "branch": BRANCH, "base": BASE, "prior_base": qa.PIN,
        "record_blob": oid, "dry_run": True, "writes": 0, "rows": [{**control, "status": "eligible"}],
        "scope": {"traits": 1, "proteins": 1, "pairs": 1, "deferred": 9},
        "reservations": counts, "grounding": ground, "source_sha256": qa.HASHES,
        "files": {**files, **{k: str(path) for k, (path, _) in PINS.items()}},
        "input_sha256": {k: sha for k, (_, sha) in PINS.items()},
        "helper_sha256": digest(Path(__file__).read_bytes()), "evidence": evidence,
        "original": validate(record, refs), "projected": validate(projected, refs),
        "byte_exact_reversal": True, "unchanged_siblings": 7, "strict_before": 0,
        "strict_projected": 1, "installed_gains": 0, "changed_fields": list(writer.PIN_FIELDS),
    }
    adapted = dict(row, path=PATH, independent_status=qa.VERIFIED, record_blob=oid,
                   projected_sha256=EXPECTED, example_number=row["example_index"],
                   examples_checked=row["examples"], ledger_index=0)
    return plan, before, after, refs, args, (adapted, before, oid, None)


def verify_file(name, value):
    expected = serialized(value)
    check((OUT / name).read_bytes() == expected, f"receipt mismatch: {name}")
    print("verified", name, digest(expected), flush=True)


def installed_patch():
    workspace()
    patch = post.git(ROOT, *post.DIFF, *post.PATCH_FORMAT, BASE, "--", "data/traits")
    check(patch and git("diff", "--numstat", BASE) == f"3\t0\t{PATH}\n".encode(),
          "unexpected installed diff")
    git("diff", "--check", BASE)
    return patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    for option in ("--dry-run", "--apply", "--check"):
        modes.add_argument(option, action="store_true")
    parser.add_argument("--profiles", type=Path, required=True, help="Original profiles.jsonl")
    opts = parser.parse_args()
    if not opts.profiles.is_file():
        parser.error(f"--profiles must name the original profiles.jsonl file: {opts.profiles}")
    os.umask(0o077)
    plan, before, after, refs, args, item = prepare(opts.profiles.resolve())
    live = post.work_bytes(ROOT, PATH)
    check(live in (before, after), "unexpected disk bytes")
    if not opts.apply and not opts.check:
        check(live == before and not git("diff", "--name-only", BASE), "dry run requires clean base")
        persist(OUT / "plan.json", serialized(plan))
        verify_file("plan.json", plan)
        return
    verify_file("plan.json", plan)
    linked = live == after
    row = {**plan["rows"][0], "status": "already_linked" if linked else "eligible"}
    path = ROOT / PATH
    if linked:
        patch = installed_patch()
        check((OUT / "identity.patch").read_bytes() == patch, "saved diff differs")
        verify_file("apply-one.json", receipt(plan, item, refs, args, patch, False))
    if opts.check:
        check(linked, "no installed control")
        verify_file("repeat-one.json", receipt(plan, item, refs, args, patch, True))
        return
    name = "repeat-one.json" if linked else "apply-one.json"
    check(not (OUT / name).exists() and (linked or not (OUT / "identity.patch").exists()),
          "refusing to replace a receipt")
    workspace()
    stat = path.stat()
    actual = writer.apply_eligible([row], ROOT)
    now = path.stat()
    diff = installed_patch()
    check(post.work_bytes(ROOT, PATH) == after, "installed bytes differ from projection")
    if linked:
        check((stat.st_ino, stat.st_mtime_ns) == (now.st_ino, now.st_mtime_ns)
              and diff == patch, "repeat changed the target or diff")
    result = receipt(plan, item, refs, args, diff, linked)
    check(qa.equal_json(actual, result["applied"]), "unexpected registered writer result")
    result["applied"] = actual
    if not linked:
        persist(OUT / "identity.patch", diff)
    persist(OUT / name, serialized(result))
    verify_file(name, result)


def receipt(plan, item, refs, args, diff, repeat):
    comparison = post.compare(ROOT, item, refs)
    comparison["write_receipt"] = "apply-one"
    installed = yaml.safe_load(post.work_bytes(ROOT, PATH))
    verify_example(installed, "linked", *args)
    status = "already_linked" if repeat else "eligible"
    changes = [] if repeat else [{"trait_id": TRAIT, "protein_id": PID, "record_sha256": EXPECTED}]
    return {"base": BASE, "branch": BRANCH, "plan_sha256": digest(serialized(plan)),
            "writer": "plant_registry_link_apply.apply_eligible", "dry_run": False,
            "scope": plan["scope"], "before": {status: 1}, "rows": [{**plan["rows"][0], "status": status}],
            "applied": {"count": len(changes), "rows": changes}, "installed_gains": len(changes),
            "installed": comparison, "validation": validate(installed, refs),
            "repeat_inode_mtime_diff_unchanged": True if repeat else None,
            "diff": {"files": 1, "additions": 3, "deletions": 0, "sha256": digest(diff)}}


if __name__ == "__main__":
    main()
