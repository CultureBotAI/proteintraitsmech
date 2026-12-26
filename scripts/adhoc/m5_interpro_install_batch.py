"""M5 PTM #1887, 2026-12-26. Install only the accepted InterPro identities.

Inputs are the pinned #1886 Git objects, prior reservation ledgers, corrected
ten, old receipts and offline profile, DAT and catalogued FASTA archives.
Place identical copies in scripts/adhoc of batch-control and work under the
dated interpro lane. Freeze with shasum -a 256 on the relative script path
in ../.temp/batch/launcher.sha256. Use the common checkout's project Python.

Run --scope one from batch-control, then --scope ten from work. Each requires
--dry-run, --apply, --readback, --validate, --apply again, then --check.
Inspect receipts between steps. Seal the successful one directory with
shasum -a 256 on its files (checksums.sha256) before opening the ten.
Private outputs below ../.temp/batch/{one/,} are a plan, apply, repeat,
comparison, patch and validator receipts. Only apply_eligible edits traits.
"""

import argparse
from collections import Counter
import csv
import gzip
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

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
CONTROL_PATCH = "379905f1d252e9239af898e58d9eeba3b03b57477e179e52f136aef1a1a0d5b3"
CONTROL_SHA = "de7e1a980fa241d6c6bdd315a9acf378ae31eba5e139d44b73f9852ff81361e0"
DECISION = "36177e5093a1495a315662cf7469d4b31ed5a1ef64b899ebc1508f4406c2aca5"
PROPOSAL = "39b132bfc60e720a7b03a142496abad94dfb308c0c490d42b01c9e403a0bef4a"
SCRIPT = "scripts/adhoc/m5_interpro_install_batch.py"
WORK = ROOT.parents[2]
LANE = WORK / "sequence-round-20261226/interpro"
BATCH = LANE / ".temp/batch"
ONE = BATCH / "one"
COMMON = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip())
MAIN = COMMON.parent
SCOPES = {"one": ("batch-control", "m5/interpro-batch-control-20261226"),
          "ten": ("work", "m5/interpro-20261226")}
ACCEPTED = [
    ("IPR000988", "P04449"), ("IPR001351", "P05750"), ("IPR002014", "P40343"),
    ("IPR002420", "P22543"), ("IPR002784", "P36105"), ("IPR004044", "P05750"),
    ("IPR004148", "P25343"), ("IPR005633", "P04456"), ("IPR006581", "P32319"),
    ("IPR006895", "P15303"),
]
PROOF = {"plan.json", "apply.json", "identity.patch", "comparison.tsv", "readback.json",
         "strict.log", "strict.tsv", "semantic.log", "semantic.tsv", "validation.json",
         "repeat.json", "check.log"}
PRIOR = WORK / "sequence-workers-20261224"
OLD = "scripts/adhoc/link_model_organism_examples.py"
WRITER = "scripts/plant_registry_link_apply.py"
PINS = {
    "decision": (LANE.parent / "accept-interpro.md", DECISION),
    "original": (BATCH / "original.sha256",
                 "4df8172e03818c85c33d0b97a8874317692d6abf13f43d3b3d2e3966eb2be6a8"),
    "prior_check": (BATCH / "prior-check.log",
                    "7fc1b95329586e296300563944bf2a5a7aeefd6be28846291e114faa6805928c"),
    "proposal": (PRIOR / "interpro/.temp/correction/proposed-ten.tsv",
                 PROPOSAL),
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


def read(path):
    check(path.resolve() == path and path.is_file(), f"unexpected file: {path.name}")
    data = path.read_bytes()
    check(data, f"empty file: {path.name}")
    return data


def manifest(directory, raw):
    names = set()
    for line in raw.decode().splitlines():
        sha, name = line.split("  ", 1)
        check(name not in names and not Path(name).is_absolute() and ".." not in Path(name).parts
              and digest(read(directory / name)) == sha, f"checksum mismatch: {name}")
        names.add(name)
    return names


def workspace(scope):
    directory, branch = SCOPES[scope]
    check(ROOT == LANE / directory == Path.cwd() and Path(__file__).resolve() == ROOT / SCRIPT,
          "wrong checkout path")
    check(all(p.is_dir() and p.resolve() == p for p in (BATCH, ONE)), "private directory alias")
    check(git("branch", "--show-current").decode().strip() == branch
          and revision("HEAD") == revision("refs/heads/main") == BASE and revision("HEAD^") == qa.PIN
          and post.git(MAIN, "rev-parse", "HEAD").decode().strip() == BASE, "revision or branch drift")
    check(revision(BASE + ":data/grounding") == revision(qa.PIN + ":data/grounding")
          and Path(writer.__file__).resolve() == ROOT / WRITER, "registry tree or writer drift")
    check(not git("diff", "--cached", "--name-only", BASE)
          and not git("ls-files", "--others", "--", "data"), "index or extra data including ignored")
    freeze = read(BATCH / "launcher.sha256")
    for path, name in SCOPES.values():
        root = LANE / path
        check(root == root.resolve() and manifest(root, freeze) == {SCRIPT}
              and post.git(root, "branch", "--show-current").decode().strip() == name
              and post.git(root, "rev-parse", "HEAD").decode().strip() == BASE
              and Path(post.git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
                       .decode().strip()) == COMMON, "wrong or changed peer checkout")
    check(len(manifest(LANE, read(BATCH / "original.sha256"))) == 10, "old control drift")
    return digest(read(ROOT / SCRIPT))


def patch(root, paths):
    stats = post.git(root, *post.DIFF, "--numstat", BASE).decode().splitlines()
    check(stats == ["3\t0\t" + p for p in sorted(paths)], "unexpected paths or diff size")
    post.git(root, "diff", "--check", BASE)
    return post.git(root, *post.DIFF, *post.PATCH_FORMAT, BASE, "--", "data/traits")


def control_gate(first, sha):
    """Require the separately run clean control, its logs and the live postimage."""
    raw = read(ONE / "checksums.sha256")
    check(manifest(ONE, raw) == PROOF, "incomplete control evidence")
    ctl = LANE / SCOPES["one"][0]
    path = first["record_path"]
    check(digest(read(ctl / path)) == CONTROL_SHA
          and patch(ctl, [path]) == read(ONE / "identity.patch") == read(LANE / ".temp/identity.patch")
          and digest(read(ONE / "identity.patch")) == CONTROL_PATCH, "control patch drift")
    plan, applied, repeated, audited = [json.loads(read(ONE / (name + ".json")))
                                        for name in ("plan", "apply", "repeat", "readback")]
    check(plan["scope"] == "one" and plan["launcher_sha256"] == sha
          and plan["before"] == {"eligible": 1} and plan["dry_run"] and plan["base"] == BASE
          and plan["rows"][0]["expected_sha256"] == CONTROL_SHA
          and applied["applied"]["count"] == 1 and applied["applied"]["rows"][0]["record_sha256"] == CONTROL_SHA
          and repeated["before"] == {"already_linked": 1} and repeated["unchanged_on_repeat"]
          and repeated["applied"] == {"count": 0, "rows": []}
          and applied["plan_sha256"] == repeated["plan_sha256"] == digest(read(ONE / "plan.json"))
          and audited["unchanged_siblings"] == 7 and audited["strict_gains"] == 1
          and read(ONE / "check.log").decode().strip() == f"PASS one {sha} {CONTROL_PATCH}",
          "separate installation proof failed")
    validation_logs(ONE, 1)
    return digest(raw)


def inputs(scope):
    raw = {}
    for key, (path, sha) in PINS.items():
        raw[key] = read(path)
        check(digest(raw[key]) == sha, f"input drift: {key}")

    def table(key):
        return list(csv.DictReader(io.StringIO(raw[key].decode()), delimiter="\t"))

    proposal = table("proposal")
    interpro = table("interpro")
    pfam = table("pfam_candidates") + table("pfam_holds")
    ledger = json.loads(raw["reserved"])
    reserved = ledger["rows"]
    check(all(ledger[k] == v for k, v in qa.SOURCE_HASHES.items()), "source pins")
    keys = [("InterPro:" + trait, "UniProtKB:" + pid) for trait, pid in ACCEPTED]
    check([pair(r) for r in proposal] == keys == [pair(r) for r in interpro if r["proposal"] == "first_ten"]
          and len({r["record_path"] for r in proposal}) == len(keys) == 10, "accepted order")
    for rank, r in enumerate(proposal, 1):
        corrected = rank in (7, 10)
        check(r["base"] == qa.PIN and r["supported_rank"] == str(rank)
              and r["support"] == "supported" and r["proposal"] == "first_ten"
              and r["transition"] == ("hold_to_first_ten" if corrected else "retain_pass")
              and r["original_status"] == r["active_status"] == ("hold" if corrected else "pass")
              and bool(r["original_reason"]) == corrected, "historical disposition")
    check((len(reserved), len(interpro), len(pfam)) == (310, 22, 5)
          and Counter(r["status"] for r in reserved) == {"verified_identity": 257, "held": 53},
          "reservation counts")
    all_rows = reserved + interpro + pfam
    uniq_traits = {r["trait_id"] for r in all_rows}
    uniq_pairs = {pair(r) for r in all_rows}
    check(len(uniq_pairs) == len(uniq_traits) == len(all_rows)
          and not {r["protein_id"] for r in proposal} & {r["protein_id"] for r in reserved}, "overlap")
    merged = git("diff", "--no-renames", "--name-only", qa.PIN, BASE, "--", "data/traits")
    check(set(merged.decode().splitlines()) == {r["path"] for r in reserved if r["status"] == qa.VERIFIED}
          and not {r["record_path"] for r in proposal} & {r["path"] for r in reserved}, "merge overlap")
    counts = {"prior": len(reserved), "quarantined": 53, "merged_paths": 257,
              "interpro_including_control": len(interpro), "pfam": len(pfam),
              "distinct_traits": len(uniq_traits), "distinct_pairs": len(uniq_pairs),
              "distinct_proteins": len({r["protein_id"] for r in all_rows}),
              "trait_conflicts": 0, "pair_conflicts": 0}
    return (proposal[:1] if scope == "one" else proposal), counts, json.loads(raw["catalog"])


def grounding(rows):
    traits = {r["trait_id"] for r in rows}
    paths = {r["record_path"] for r in rows}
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
                hits += item["trait_id"] in traits or item.get("record_path") in paths
        check(not hits, f"existing assertion or binding: {name}")
        stats[name] = {"manifest_sha256": digest(manifest), "hits": hits}
    return refs, stats


def sources(rows, refs, catalog):
    ids = {r["protein_id"] for r in rows}
    profiles = MAIN / "data/profiles/profiles.jsonl"
    dat = WORK / "pfam-all-taxa-20261220/inputs/uniprot_sprot.dat.gz"
    fasta = Path(catalog["local_path"])
    check(catalog["object_sha256"] == qa.HASHES["fasta"]
          and fasta.stat().st_size == catalog["size_bytes"], "FASTA catalog")
    merged = git("cat-file", "blob", f"{BASE}:{qa.REGISTRY}")
    check(merged == read(ROOT / qa.REGISTRY) and digest(merged) == qa.HASHES["registry"],
          "merged registry drift")
    locations = {}
    for n, line in enumerate(io.BytesIO(merged), 1):
        pid = json.loads(line)["protein_id"]
        if pid in ids:
            locations[pid] = (n, digest(line))
    profile = qa.indexed_lines(profiles, "accession", ids, qa.HASHES["profiles"])
    entries = qa.dat_index(dat, ids)
    headers, sequences = {}, {}
    current = None
    with qa.verified_stream(fasta, qa.HASHES["fasta"]) as source, gzip.open(source, "rb") as stream:
        for n, line in enumerate(stream, 1):
            if line.startswith(b">"):
                pid = "UniProtKB:" + line.split(b"|", 2)[1].decode()
                current = None
                if pid in ids:
                    check(pid not in headers, "duplicate FASTA accession")
                    headers[pid] = n
                    current = sequences[pid] = []
            if current is not None:
                current.append(line)
    check(locations.keys() == profile.keys() == headers.keys() == ids, "missing source entry")
    return (refs, locations, profile, entries, sequences), headers


def validate(record, path, refs):
    check(qa.schema_ok(record) and not validate_record(record, refs, file=path),
          f"schema or UniProt semantic error: {path}")


def evidence(r, record, found, headers):
    trait, pid = pair(r)
    info, date, dr, classes = qa.identity(pid, found)
    ref, profile, raw = found[0][pid], found[2][pid][0], found[3][pid]
    entry, = parse_flatfile(raw.decode())
    lines = raw.splitlines(keepends=True)
    start, end = int(r["evidence_start"]), int(r["evidence_end"])
    block = b"".join(lines[start-1:end])
    check(1 <= start <= end <= len(lines) and digest(block) == r["evidence_lines_sha256"],
          "role evidence changed")
    if r["evidence_section"] == "CC FUNCTION":
        origin = start - 1
        while origin > 0 and lines[origin].startswith(b"CC       "):
            origin -= 1
        check(lines[origin].startswith(b"CC   -!- FUNCTION:") and r["reviewed_role"] == "intracellular trafficking"
              and r["evidence_excerpt"] in " ".join(" ".join(line[5:].decode().split())
                                                      for line in lines[start-1:end]), "FUNCTION evidence")
    else:
        check(r["evidence_section"] == "DE RecName" and r["reviewed_role"] == "ribosomal protein"
              and start == end and block.startswith(b"DE   RecName: Full=")
              and entry.protein_name == r["evidence_excerpt"], "component evidence")
    prefix = ("DR   InterPro; " + trait.split(":")[1] + ";").encode()
    matches = [(n, line.decode().strip()) for n, line in enumerate(lines, 1) if line.startswith(prefix)]
    check(entry.entry_name == r["dat_entry"] and entry.protein_name == r["protein_label"]
          and "UniProtKB:" + entry.accession == pid and entry.taxid == "559292"
          and entry.sequence == ref["sequence"] and entry.sequence_length == ref["sequence_length"]
          and not any(line.startswith(b"DE   Flags:") and b"fragment" in line.lower() for line in lines)
          and matches == [(int(r["dat_dr_line"]), r["dat_dr"])] and trait in dr
          and profile["axes"][trait] == "SEQUENCE", "primary identity, membership or scope")
    examples = record["canonical_examples"]
    index, = [i for i, ex in enumerate(examples) if ex["protein_id"] == pid]
    example = examples[index]
    check(record["trait_axis"] == "SEQUENCE" and record["identifier"] == trait
          and record["label"] == r["trait_label"]
          and example["family_classifications"] == classes[:qa._MAX_CLASSIFICATIONS]
          and not any(e.get("qualification_status") == "QUALIFIED" or e.get("trait_occurrences")
                      for e in examples), "record or historical classification")
    args = (ref, profile, entry, date)
    state = verify_example(record, "unlinked", *args)
    info.update(sequence_version_date=info.pop("version_date"), release_date=qa.RELEASE_DATE.isoformat(),
                fetched_at=example["fetched_at"], classification_rank=classes.index(trait) + 1,
                classification_cap=qa._MAX_CLASSIFICATIONS,
                classifications_total=len(classes), classifications_stored=len(example["family_classifications"]),
                profile_trait_index=profile["traits"].index(trait) + 1, dat_dr_line=matches[0][0],
                evidence_lines_sha256=digest(block), qualification=state["qualification"],
                coordinate_claims=state["coordinate_claims"], fasta_header_line=headers[pid],
                example_index=index+1, examples=len(examples), siblings_checked=len(examples)-1,
                unchanged_siblings=len(examples)-1, source=example["source"])
    for k, v in info.items():
        if k not in ("primary_accession", "residues_equal"):
            check(str(v) == r[k], f"{trait} evidence drift at {k}")
    return info, args, index


def prepare(scope):
    sha = workspace(scope)
    rows, counts, catalog = inputs(scope)
    gate = control_gate(rows[0], sha) if scope == "ten" else None
    refs, ground = grounding(rows)
    found, headers = sources(rows, refs, catalog)
    selected = []
    for rank, r in enumerate(rows, 1):
        trait, pid = pair(r)
        path = r["record_path"]
        oid = revision(f"{BASE}:{path}")
        raw = git("cat-file", "blob", f"{BASE}:{path}")
        check(oid == r["git_blob"] == revision(f"{qa.PIN}:{path}")
              and digest(raw) == r["record_sha256"] == r["reversed_sha256"], f"preimage: {trait}")
        record = yaml.safe_load(raw)
        validate(record, path, refs)
        check(not post.strict_indices(record, path, refs), f"no strict gap: {trait}")
        info, args, index = evidence(r, record, found, headers)
        pins = post.pins(r)
        check(qa.equal_json(pins, {k: refs[pid][k] for k in writer.PIN_FIELDS})
              and ",".join(writer.PIN_FIELDS) == r["changed_fields"], "wrong pins")
        after = writer.render_link(raw, trait, pid, pins).encode()
        projected = yaml.safe_load(after)
        check(qa.project(raw, record, index, path, pins, refs) == digest(after) == r["projected_record_sha256"]
              and post.strict_indices(projected, path, refs) == [index], f"projection: {trait}")
        validate(projected, path, refs)
        verify_example(projected, "linked", *args)
        if rank == 1:
            check(digest(after) == CONTROL_SHA and read(LANE / "work" / path) == after,
                  "accepted working control drift")
        status = "already_linked" if scope == "ten" and rank == 1 else "eligible"
        selected.append({"rank": rank, "trait_id": trait, "protein_id": pid, "record_path": path,
                         "record_sha256": digest(raw), "record_blob": oid, "expected_sha256": digest(after),
                         "pins": pins, "status": status, "evidence": info, "strict_before": 0,
                         "strict_projected": 1, "original_status": r["original_status"],
                         "active_status": r["active_status"], "transition": r["transition"],
                         "original_reason": r["original_reason"], "reviewed_role": r["reviewed_role"],
                         "evidence_section": r["evidence_section"], "evidence_start": int(r["evidence_start"]),
                         "evidence_end": int(r["evidence_end"])})
    examples = sum(r["evidence"]["examples"] for r in selected)
    proteins = len({r["protein_id"] for r in selected})
    check((len(selected), proteins, examples) == ((1, 1, 8) if scope == "one" else (10, 9, 78)),
          "cohort totals")
    counts_by_status = dict(Counter(r["status"] for r in selected))
    plan = {"task": "M5 PTM #1887", "base": BASE, "prior_base": qa.PIN, "scope": scope,
            "branch": SCOPES[scope][1], "launcher_sha256": sha, "one_checksums_sha256": gate,
            "proposal_sha256": PROPOSAL, "input_sha256": {k: v[1] for k, v in PINS.items()},
            "source_sha256": qa.HASHES, "grounding": ground, "reservations": counts,
            "traits": len(selected), "proteins": proteins, "pairs": len(selected), "examples": examples,
            "siblings": examples-len(selected), "dry_run": True, "writes": 0, "before": counts_by_status,
            "projected_net_strict": len(selected), "projected_additional": counts_by_status["eligible"],
            "rows": selected}
    return plan, rows, refs


def current(plan, linked):
    """Derive actual status from disk and require precisely the expected phase."""
    result, changed = [], []
    for row in plan["rows"]:
        path = row["record_path"]
        live = read(ROOT / path)
        before = git("cat-file", "blob", f"{BASE}:{path}")
        after = writer.render_link(before, *pair(row), row["pins"]).encode()
        check(live in (before, after) and digest(after) == row["expected_sha256"], "live drift")
        status = "eligible" if live == before else "already_linked"
        check(status == ("already_linked" if linked else row["status"]), f"unexpected phase: {path}")
        if status == "already_linked":
            changed.append(path)
        result.append({**row, "status": status})
    diff = patch(ROOT, changed)
    if len(changed) == 1:
        check(digest(diff) == CONTROL_PATCH, "control diff changed")
    return result, diff


def stats(plan):
    result = {}
    for row in plan["rows"]:
        p = row["record_path"]
        s = (ROOT / p).stat()
        result[p] = (s.st_ino, s.st_mtime_ns, s.st_size)
    return result


def receipt(plan, diff, repeat):
    written = [] if repeat else [
        {"trait_id": r["trait_id"], "protein_id": r["protein_id"], "record_sha256": r["expected_sha256"]}
        for r in plan["rows"] if r["status"] == "eligible"]
    return {"branch": plan["branch"], "base": BASE, "launcher_sha256": plan["launcher_sha256"],
            "plan_sha256": digest(serialized(plan)), "writer": "plant_registry_link_apply.apply_eligible",
            "before": {"already_linked": plan["traits"]} if repeat else plan["before"],
            "dry_run": False, "applied": {"count": len(written), "rows": written},
            "unchanged_on_repeat": True if repeat else None,
            "retained_linked": plan["traits"] - len(written), "new_strict": len(written),
            "installed_net_strict": plan["traits"], "files": plan["traits"],
            "additions": 3 * plan["traits"], "deletions": 0, "patch_sha256": digest(diff)}


def saved(out, name, payload, create=False):
    path = out / name
    if create:
        persist(path, payload)
    check(read(path) == payload, f"saved artifact differs: {name}")


def compare(out, plan, rows, refs, diff, create):
    """Check persisted YAML independently of render_link by literal reversal and typed recovery."""
    comparisons = []
    for r, step in zip(rows, plan["rows"], strict=True):
        path = r["record_path"]
        raw = git("cat-file", "blob", f"{BASE}:{path}")
        adapted = dict(r, path=path, independent_status=qa.VERIFIED, record_blob=r["git_blob"],
                       projected_sha256=r["projected_record_sha256"], example_number=r["example_index"],
                       examples_checked=r["examples"], ledger_index=step["rank"]-1)
        result = post.compare(ROOT, (adapted, raw, revision(f"{BASE}:{path}"), None), refs)
        actual = yaml.safe_load(read(ROOT / path))
        validate(actual, path, refs)
        result.update(rank=step["rank"], historical_status=r["original_status"], transition=r["transition"],
                      write_receipt="prior control" if step["status"] == "already_linked" else "apply.json",
                      semantic_findings=0)
        comparisons.append(result)
    buf = io.StringIO()
    table = csv.DictWriter(buf, fieldnames=list(comparisons[0]), delimiter="\t", lineterminator="\n")
    table.writeheader()
    table.writerows(comparisons)
    data = buf.getvalue().encode()
    saved(out, "comparison.tsv", data, create)
    totals = {"comparison_sha256": digest(data), "patch_sha256": digest(diff),
              "strict_gains": sum(i["new_strict_trait"] for i in comparisons),
              "examples": sum(i["examples_checked"] for i in comparisons),
              "unchanged_siblings": sum(i["siblings_checked"] for i in comparisons),
              "byte_exact_reversals": sum(i["byte_recovery"] for i in comparisons),
              "coordinate_changes": sum(i["coordinate_changes"] for i in comparisons),
              "qualifications_added": 0, "semantic_findings": 0}
    check(totals["examples"] == plan["examples"] and totals["unchanged_siblings"] == plan["siblings"]
          and totals["strict_gains"] == totals["byte_exact_reversals"] == plan["traits"], "QA totals")
    saved(out, "readback.json", serialized(totals), create)


def validation_logs(out, n, create=False):
    expected = {"strict": {"files scanned": n, "files with ERROR": 0, "total ERROR rows": 0},
                "semantic": {"files scanned": n, "registry proteins": 14024,
                             "source evidence objects": 24027, "qualified record bindings": 24027,
                             "UniProt membership objects": 431, "semantic findings": 0}}
    hashes = {}
    for kind, counters in expected.items():
        log = read(out / (kind + ".log"))
        report = read(out / (kind + ".tsv"))
        check(len(report.splitlines()) == 1, f"{kind} findings")
        for label, want in counters.items():
            values = re.findall(rf"^ *{re.escape(label)}: +(\d+) *$", log.decode(), re.M)
            check(values == [str(want)], f"{kind} counter: {label}")
        hashes[kind + ".log"] = digest(log)
        hashes[kind + ".tsv"] = digest(report)
    saved(out, "validation.json", serialized({"base": BASE, "results": expected, "sha256": hashes,
                                              "snapshots_tree": revision(BASE + ":data/grounding_snapshots")}),
          create)


def validators(out, plan):
    """Use the complete checkout's pinned snapshots and the worker's installed targets and registry."""
    paths = [str(ROOT / r["record_path"]) for r in plan["rows"]]
    commands = {"strict": [ROOT / "scripts/validate_strict.py", "--workers", "1"],
                "semantic": [MAIN / "scripts/validate_uniprot_grounding.py", "--registry", ROOT / qa.REGISTRY]}
    for kind, args in commands.items():
        check(not post.git(MAIN, "diff", "--name-only", BASE, "--", "scripts", "src",
                           "data/grounding", "data/grounding_snapshots", "data/traits"),
              "complete validation checkout drift")
        report = out / (kind + ".tsv")
        check(not os.path.lexists(report), "report already exists")
        cmd = list(map(str, [sys.executable, "-B", *args, "--out", report, *paths]))
        print("running", kind, len(paths), flush=True)
        with (out / (kind + ".log")).open("xb") as handle:
            handle.write((shlex.join(cmd) + "\n").encode())
            handle.flush()
            subprocess.run(cmd, cwd=ROOT, stdout=handle, stderr=subprocess.STDOUT, check=True)
    validation_logs(out, len(paths), True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=SCOPES, required=True)
    modes = parser.add_mutually_exclusive_group()
    for option in ("--dry-run", "--apply", "--readback", "--validate", "--check"):
        modes.add_argument(option, action="store_true")
    opts = parser.parse_args()
    os.umask(0o077)
    out = ONE if opts.scope == "one" else BATCH
    plan, rows, refs = prepare(opts.scope)
    new = not (opts.apply or opts.check or opts.readback or opts.validate)
    repeat = opts.apply and (out / "apply.json").exists()
    linked = repeat or opts.readback or opts.validate or opts.check
    live, diff = current(plan, linked)
    saved(out, "plan.json", serialized(plan), new)
    if new:
        return
    if linked:
        saved(out, "identity.patch", diff)
        saved(out, "apply.json", serialized(receipt(plan, diff, False)))
        compare(out, plan, rows, refs, diff, opts.readback)
        if opts.readback:
            return
        if opts.validate:
            validators(out, plan)
            current(plan, True)
            return
        validation_logs(out, len(rows))
        if opts.check:
            saved(out, "repeat.json", serialized(receipt(plan, diff, True)))
            print("PASS", opts.scope, plan["launcher_sha256"], digest(diff))
            return
    name = "repeat.json" if repeat else "apply.json"
    check(opts.apply and not os.path.lexists(out / name)
          and (repeat or not os.path.lexists(out / "identity.patch")), "unexpected prior receipts")
    check(workspace(opts.scope) == plan["launcher_sha256"], "launcher changed")
    if opts.scope == "ten":
        check(control_gate(rows[0], plan["launcher_sha256"]) == plan["one_checksums_sha256"],
              "control proof changed")
    before = stats(plan)
    live, prior = current(plan, repeat)
    check(prior == diff, "preflight diff drift")
    applied = writer.apply_eligible(live, ROOT)
    now = stats(plan)
    _, installed = current(plan, True)
    check(all(before[r["record_path"]] == now[r["record_path"]]
              for r in live if r["status"] == "already_linked"), "already-linked file rewritten")
    check(not repeat or installed == diff, "repeat changed the patch")
    result = receipt(plan, installed, repeat)
    check(qa.equal_json(result["applied"], applied), "unexpected registered writer result")
    result["applied"] = applied
    saved(out, "identity.patch", installed, not repeat)
    saved(out, name, serialized(result), True)


if __name__ == "__main__":
    main()
