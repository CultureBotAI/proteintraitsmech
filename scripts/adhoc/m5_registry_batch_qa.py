"""PTM #1884/#1885, M5 independent registry QA, 2026-12-24.

Purpose: reproduce the frozen 310 pairs and test only eligible three-field links
in memory. Inputs: pinned Git objects, one.json, cohort.json, caps1000.json,
original profile JSONL, Swiss-Prot DAT and catalogued canonical FASTA. Use
--work-root for the dated input directories or override individual input paths.

Run 'plan', then 'run' with identical paths and --dry-run. The launcher indexes
each archive once and pauses after the first record. Inspect batch-one.json and
batch-one.tsv before returning the JSON digest at the prompt. This keeps the
index in memory without serializing sequences. 'check' rechecks saved artifacts.
Outputs under .temp/: two plans, the canary pair, verified.tsv, held.tsv and
batch-summary.json. Use a fresh output subdirectory for an independent replay.
"""

import argparse
from collections import Counter
import csv
from datetime import date, datetime
import gzip
import io
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from plant_registry_coverage import sequence_backed  # noqa: E402
from plant_registry_link_apply import PIN_FIELDS, render_link  # noqa: E402
from suggest_canonical_examples import _CLASSIFICATION_PREFIXES, _MAX_CLASSIFICATIONS  # noqa: E402
from validate_strict import Severity, TARGET_CLASS, _get_validator  # noqa: E402
from validate_uniprot_grounding import validate_protein_reference  # noqa: E402
from verify_plant_carbon_evidence import (  # noqa: E402
    HASHES, RELEASE, check, digest, equal_json, indexed_lines, verified_stream,
)
from verify_plant_sequence_links import RELEASE_DATE  # noqa: E402

PIN = "43bcadc0d42e1f1b1f6c8e33c3294fe9cd528072"
OLD = "fd88dc9e068278369de8791d0d82eddb7bec8ea5"
CONTROL = ("InterPro:IPR000261", "UniProtKB:P32521")
REGISTRY = "data/grounding/protein_registry.jsonl"
INPUT_HASHES = {
    "one": "0ee25675dc8c1574917da32695a252b7efdc3eee72ac4d7f6260ff2053dcbcb6",
    "cohort": "63053350227602f6553e85197e072ef511d4c04b9c2ef63f5365af96d22b53e6",
    "historical": "ecdaf87820d9f5afeeb77142f87a9bad24fedd57f105d1be1215f7a0068280db",
}
SOURCE_HASHES = {"dat_gz_sha256": HASHES["dat"], "fasta_gz_sha256": HASHES["fasta"],
                 "profiles_sha256": HASHES["profiles"], "registry_sha256": HASHES["registry"]}
LEGACY = "LEGACY_UNVERIFIED"
VERIFIED = "verified_identity"
HELD = "held"


def git(*args, data=None):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT, input=data)


def pair(r):
    return r["trait_id"], r["protein_id"]


def serialized(data):
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()


def persist(path, payload):
    with path.open("xb") as stream:
        stream.write(payload)
    check(path.read_bytes() == payload, f"readback mismatch: {path}")
    print(path.name, digest(payload), flush=True)


def parameters():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["plan", "run", "check"])
    p.add_argument("--dry-run", required=True, action="store_true")
    p.add_argument("--work-root", type=Path, required=True)
    p.add_argument("--profiles", type=Path, required=True)
    p.add_argument("--out", type=Path, default=ROOT / ".temp")
    for name in ("integration", "historical", "dat", "fasta-catalog", "fasta"):
        p.add_argument("--" + name, type=Path)
    a = p.parse_args()
    work = a.work_root
    integration = a.integration or work / "registry-link-257-20261224"
    catalog = a.fasta_catalog or work / "registry-continuation-20261213/inputs/fasta-catalog.json"
    obj = json.loads(catalog.read_bytes())
    fasta = a.fasta or Path(obj["local_path"])
    check(obj["object_sha256"] == HASHES["fasta"] and fasta.stat().st_size == obj["size_bytes"],
          "wrong canonical FASTA catalog or size")
    paths = {"one": integration / "one.json", "cohort": integration / "cohort.json",
             "historical": a.historical or work / "registry-stack-20261223/caps1000.json",
             "dat": a.dat or work / "pfam-all-taxa-20261220/inputs/uniprot_sprot.dat.gz",
             "profiles": a.profiles, "fasta_catalog": catalog, "fasta": fasta}
    check(all(path.is_file() for path in paths.values()), "missing frozen input")
    out = a.out.resolve()
    check(out.is_relative_to(ROOT / ".temp"), "private output must stay under .temp/")
    if a.stage == "plan":
        out.mkdir(exist_ok=True, parents=True)
    return a.stage, out, paths


def plans(stage, out, paths):
    check(git("rev-parse", "HEAD").decode().strip() == PIN, "wrong checkout")
    check(_MAX_CLASSIFICATIONS == 12 and PIN_FIELDS == ("uniprot_release", "sequence_version",
          "sequence_sha256"), "unexpected importer or link definition")
    receipts = {}
    for key, sha in INPUT_HASHES.items():
        raw = paths[key].read_bytes()
        check(digest(raw) == sha, f"receipt integrity failure: {key}")
        obj = receipts[key] = json.loads(raw)
        check(obj["commit"] == (OLD if key == "historical" else PIN), f"wrong revision: {key}")
        check(all(obj[k] == v for k, v in SOURCE_HASHES.items()), f"source pins: {key}")
        rows = obj["rows"]
        good = [r for r in rows if r["status"] == VERIFIED]
        check(len(rows) == len({r["trait_id"] for r in rows}) == len({r["path"] for r in rows})
              == obj["selected"] == (1 if key == "one" else 310), f"duplicate or missing targets: {key}")
        check(Counter(r["status"] for r in rows) == obj["counts"]
              and len({r["protein_id"] for r in good}) == obj["verified_proteins"]
              and Counter(r["taxon_id"] for r in good) == obj["verified_taxa"], f"summary: {key}")
    rows = receipts["cohort"]["rows"]
    check(pair(rows[0]) == CONTROL and equal_json(rows[:1], receipts["one"]["rows"]), "wrong control")
    check(equal_json({**receipts["historical"], "commit": PIN}, receipts["cohort"]),
          "receipt differences beyond commit")
    for r in rows:
        check(re.fullmatch(r"(?:InterPro:IPR[0-9]{6}|Pfam:PF[0-9]{5})", r["trait_id"])
              and re.fullmatch(r"UniProtKB:[A-Z0-9]+", r["protein_id"])
              and re.fullmatch(r"data/traits/sequence/[\w-]+/(?:interpro|pfam)/[\w.-]+\.yaml", r["path"])
              and r["status"] in (VERIFIED, HELD), "unexpected target")
    meta = {"revision": PIN, "historical_revision": OLD, "dry_run": True,
            "inputs": {k: str(v.resolve()) for k, v in paths.items()},
            "ledger_sha256": INPUT_HASHES, "source_pins": SOURCE_HASHES,
            "helper_sha256": digest(Path(__file__).read_bytes())}
    for name, targets in (("one", rows[:1]), ("cohort", rows)):
        path = out / f"plan-{name}.json"
        plan = {**meta, "pairs": len(targets), "proteins": len({r["protein_id"] for r in targets}),
                "expected": dict(Counter(r["status"] for r in targets)),
                "targets": [{k: r[k] for k in ("trait_id", "protein_id", "path", "status")}
                            for r in targets]}
        if stage == "plan":
            persist(path, serialized(plan))
        check(equal_json(json.loads(path.read_bytes()), plan), f"stale or incorrect plan: {name}")
    return receipts, meta


def dat_index(path, ids):
    """Keep exact raw entries, checking all AC lines including secondary accessions."""
    wanted = {pid.split(":")[1].encode(): pid for pid in ids}
    result = {}
    with verified_stream(path, HASHES["dat"]) as source, gzip.open(source, "rb") as stream:
        tail = b""
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            *entries, tail = (tail + block).split(b"\n//\n")
            for entry in entries:
                ac = entry.split(b"\nDT   ", 1)[0].splitlines()[1:]
                check(ac and all(line.startswith(b"AC   ") for line in ac), "bad DAT AC block")
                values = b" ".join(line[5:] for line in ac).replace(b";", b" ").split()
                for value in wanted.keys() & values:
                    pid = wanted[value]
                    check(value == values[0] and values.count(value) == 1 and pid not in result,
                          f"ambiguous or secondary DAT accession: {pid}")
                    result[pid] = entry + b"\n//\n"
        check(not tail and result.keys() == ids, "missing DAT entry or truncated DAT")
    return result


def fasta_index(path, ids):
    result = {}
    active = None
    with verified_stream(path, HASHES["fasta"]) as source, gzip.open(source, "rb") as stream:
        for line in stream:
            if line.startswith(b">"):
                pid = "UniProtKB:" + line.split(b"|", 2)[1].decode()
                active = None
                if pid in ids:
                    check(pid not in result, f"duplicate FASTA accession: {pid}")
                    active = result[pid] = []
            if active is not None:
                active.append(line)
    check(result.keys() == ids, "missing canonical FASTA entry")
    return result


def index_sources(paths, ids):
    raw = git("cat-file", "blob", f"{PIN}:{REGISTRY}")
    check(digest(raw) == HASHES["registry"], "registry integrity failure")
    refs, locations = {}, {}
    for number, line in enumerate(io.BytesIO(raw), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in refs, f"duplicate registry reference: {pid}")
        refs[pid] = ref
        locations[pid] = number, digest(line)
    profiles = indexed_lines(paths["profiles"], "accession", ids, HASHES["profiles"])
    check(ids <= refs.keys() and ids == profiles.keys(), "missing registry or profile reference")
    return refs, locations, profiles, dat_index(paths["dat"], ids), fasta_index(paths["fasta"], ids)


def records(rows):
    """Request Git objects only for the current stage. Check historical blob equality separately."""
    specs = [r["path"] for r in rows]
    old = git("cat-file", "--batch-check=%(objectname)",
              data="".join(f"{OLD}:{p}\n" for p in specs).encode()).decode().splitlines()
    stream = io.BytesIO(git("cat-file", "--batch",
                           data="".join(f"{PIN}:{p}\n" for p in specs).encode()))
    for r, old_oid in zip(rows, old, strict=True):
        oid, kind, size = stream.readline().split()
        check(kind == b"blob", f"missing record: {pair(r)}")
        raw = stream.read(int(size))
        check(stream.read(1) == b"\n", "truncated Git stream")
        yield r, raw, oid.decode(), old_oid
    check(not stream.read(), "extra Git objects")


def schema_ok(record):
    report = _get_validator().validate(record, target_class=TARGET_CLASS)
    return not any(r.severity == Severity.ERROR for r in report.results)


def project(raw, record, target_index, path, pins, refs):
    """Round trip both the complete typed record and the literal Git bytes."""
    target = record["canonical_examples"][target_index]
    pid = target["protein_id"]
    changed = render_link(raw, record["identifier"], pid, pins).encode()
    projected = yaml.safe_load(changed)
    after = projected["canonical_examples"][target_index]
    check(schema_ok(projected) and sequence_backed(projected, path, refs)
          and sequence_backed({**projected, "canonical_examples": [after]}, path, refs),
          f"projection failed: {path}")
    restored_pins = {key: after.pop(key) for key in PIN_FIELDS}
    check(equal_json(restored_pins, pins) and equal_json(projected, record), f"record drift: {path}")
    lines = changed.splitlines(keepends=True)
    anchor, = [i for i, line in enumerate(lines) if line.strip() == f"- protein_id: {pid}".encode()]
    extra = lines[anchor + 1:anchor + 4]
    check([line.strip().split(b":", 1)[0].decode() for line in extra] == list(PIN_FIELDS)
          and b"".join(lines[:anchor + 1] + lines[anchor + 4:]) == raw, f"byte drift: {path}")
    return digest(changed)


def identity(pid, sources):
    """Parse release fields directly, without using the preview resolver."""
    refs, locations, profiles, dat, fasta = sources
    ref, entry, lines = refs[pid], dat[pid], fasta[pid]
    profile, profile_line, profile_hash = profiles[pid]
    number, reg_hash = locations[pid]
    text = entry.decode()
    name, reviewed, length = re.fullmatch(r"ID +(\S+) +(\w+); +(\d+) AA\.", text.splitlines()[0]).groups()
    acc = text.split("\nAC   ", 1)[1].split(";", 1)[0]
    taxon, = re.findall(r"^OX   NCBI_TaxID=(\d+)", text, re.M)
    label = re.search(r"^DE   RecName: Full=([^;{\n]+)", text, re.M)[1].strip()
    (stamp, version), = re.findall(r"^DT   ([\dA-Z-]+), sequence version (\d+)\.$", text, re.M)
    changed = datetime.strptime(stamp, "%d-%b-%Y").date()
    header = lines[0].decode().strip()
    fasta_taxon, = re.findall(r" OX=(\d+)\b", header)
    fasta_sv, = re.findall(r" SV=(\d+)$", header)
    sq_len, body = re.split(rb"\nSQ   SEQUENCE\s+(\d+) AA;[^\n]*\n", entry)[1:]
    seq = b"".join(body.removesuffix(b"//\n").split())
    residues = digest(seq)
    checks = {
        "canonical_primary": "UniProtKB:" + acc == pid == ref["protein_id"] == profile["accession"]
                             and header.startswith(f">sp|{acc}|{name} "),
        "reviewed": reviewed == "Reviewed" and ref["reviewed"] is True,
        "taxon": taxon == fasta_taxon and "NCBITaxon:" + taxon == ref["taxon_id"],
        "release_version": ref["uniprot_release"] == RELEASE and
                           int(version) == int(fasta_sv) == ref["sequence_version"],
        "residues": seq == b"".join(line.strip() for line in lines[1:]) == ref["sequence"].encode()
                    and residues == ref["sequence_sha256"],
        "length": int(length) == int(sq_len) == len(seq) == ref["sequence_length"],
        "dat_label": label == ref["protein_label"],
    }
    check(all(checks.values()), f"{pid} source integrity: {[k for k, v in checks.items() if not v]}")
    families = sorted(t for t in set(profile["traits"]) if t.partition(":")[0] in _CLASSIFICATION_PREFIXES)
    dr = {db + ":" + key for db, key in re.findall(r"^DR   (InterPro|Pfam); ([^;]+);", text, re.M)}
    evidence = {"primary_accession": acc, "reviewed": True, "taxon_id": "NCBITaxon:" + taxon,
                "sequence_version": int(version), "uniprot_release": RELEASE,
                "sequence_length": len(seq), "sequence_sha256": residues, "residues_equal": True,
                "version_date": changed.isoformat(), "registry_line": number,
                "profile_line": profile_line, "registry_row_sha256": reg_hash,
                "profile_row_sha256": profile_hash, "dat_row_sha256": digest(entry),
                "fasta_row_sha256": digest(b"".join(lines))}
    return evidence, changed, dr, families


def evaluate(index, item, sources, cache, validated, receipts):
    expected, raw, oid, old_oid = item
    trait, pid = pair(expected)
    path = expected["path"]
    refs, locations, profiles, _, _ = sources
    profile, ref = profiles[pid][0], refs[pid]
    record = yaml.safe_load(raw)
    examples = record["canonical_examples"]
    target, = [i for i, e in enumerate(examples) if e["protein_id"] == pid]
    example = examples[target]
    if pid not in cache:
        cache[pid] = identity(pid, sources)
    info, changed, dr, families = cache[pid]
    for other in ({e["protein_id"] for e in examples} & refs.keys()) - validated:
        check(not validate_protein_reference(refs[other], path=Path(REGISTRY), line=locations[other][0]),
              f"invalid registry entry: {other}")
        validated.add(other)
    strict_ids = [e["protein_id"] for e in examples
                  if sequence_backed({**record, "canonical_examples": [e]}, path, refs)]
    check(bool(strict_ids) == sequence_backed(record, path, refs), f"inconsistent coverage: {trait}")
    stored = example.get("family_classifications", [])
    rank = families.index(trait) + 1 if trait in families else 0
    capped = stored == families[:_MAX_CLASSIFICATIONS]
    omitted = capped and rank > _MAX_CLASSIFICATIONS
    note = f"carrier of {trait} (" in example.get("note", "")
    hits = {"historical_example": trait in stored, "profile": trait in profile["traits"],
            "release": trait in dr}
    absent = [k for k, v in hits.items() if not v]
    when = example.get("fetched_at", "")
    try:
        dates_ok = changed <= date.fromisoformat(when) <= RELEASE_DATE
    except (TypeError, ValueError):
        dates_ok = False
    qualification = example.get("qualification_status", LEGACY)
    checks = {
        "trait_identity": record["identifier"] == trait and record["trait_axis"] == "SEQUENCE",
        "record_hash": digest(raw) == expected["record_sha256"], "historical_blob": oid == old_oid,
        "closed_schema": schema_ok(record), "profile_source": example.get("source") == "SWISSPROT_PROFILE",
        "legacy": qualification == LEGACY, "unlinked": not set((*PIN_FIELDS, "sequence")) & example.keys(),
        "no_coordinates": not {"features", "trait_occurrences"} & example.keys(),
        "history_date": dates_ok, "classification_replay": capped, "strict_gap": not strict_ids,
    }
    for key, other in (("sequence_length", "length"), ("taxon_id", "taxon"),
                       ("taxon_label", "taxon_label"), ("protein_label", "name"), ("reviewed", "reviewed")):
        checks[key] = equal_json(example.get(key), ref[key]) and equal_json(profile.get(other), ref[key])
    extra = [k for k, ok in checks.items() if not ok]
    problems = ["missing_" + k for k in absent] + extra
    derived = HELD if problems else VERIFIED
    reconstructed = {"trait_id": record["identifier"], "protein_id": example["protein_id"],
                     "taxon_id": info["taxon_id"], "path": path, "record_sha256": digest(raw),
                     "status": derived}
    if absent:
        reconstructed.update(reason="membership missing", missing_membership=absent,
                             matches_capped_list=omitted, note_names_trait=note)
    elif extra:
        reconstructed.update(reason=",".join(extra))
    else:
        for key in (*PIN_FIELDS, "registry_row_sha256", "profile_row_sha256", "dat_row_sha256"):
            reconstructed[key] = info[key]
    matches = {k: equal_json(reconstructed, receipts[k]["rows"][index])
               for k in ("cohort", "historical")}
    if index == 0:
        matches["one"] = equal_json(reconstructed, receipts["one"]["rows"][0])
    # No projection for a held pair even when its accession is verified on another trait.
    eligible = derived == expected["status"] == VERIFIED and all(matches.values())
    after_sha = ""
    if eligible:
        pins = {key: info[key] for key in PIN_FIELDS}
        after_sha = project(raw, record, target, path, pins, refs)
    return {
        "ledger_index": index, "trait_id": trait, "protein_id": pid, "path": path,
        "original_status": expected["status"], "independent_status": derived,
        "original_reason": expected.get("reason", ""),
        "original_missing": ",".join(expected.get("missing_membership", [])),
        "independent_reasons": ",".join(problems), "additional_failures": ",".join(extra),
        "cohort_match": matches["cohort"], "historical_match": matches["historical"],
        "one_match": matches.get("one", ""), "record_blob": oid, "historical_blob_equal": oid == old_oid,
        "record_sha256": digest(raw), **info, "fetched_at": when, "date_in_range": dates_ok,
        "stored_member": hits["historical_example"], "profile_member": hits["profile"],
        "dat_member": hits["release"], "profile_axis": profile["axes"].get(trait, ""),
        "classification_rank": rank, "classification_count": len(families), "stored_count": len(stored),
        "cap": _MAX_CLASSIFICATIONS, "stored_matches_importer": capped, "omitted_by_cap": omitted,
        "note_names_trait": note, "example_number": target + 1, "examples_checked": len(examples),
        "siblings_checked": len(examples) - 1, "strict_examples_before": len(strict_ids),
        "strict_ids_before": ",".join(strict_ids), "qualification": qualification,
        "features_present": "features" in example, "occurrences_present": "trait_occurrences" in example,
        "schema_ok": checks["closed_schema"], "projected_sha256": after_sha,
        "only_three_pins_round_trip": True if eligible else "",
        "strict_after_projection": True if eligible else "", "projected_new_gap_closure": eligible,
    }


def save_table(path, rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    persist(path, buf.getvalue().encode())
    check(read_table(path) == [{k: str(v) for k, v in r.items()} for r in rows],
          f"TSV content changed: {path}")


def read_table(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def verify_one(out, receipts, meta):
    path = out / "batch-one.json"
    raw = path.read_bytes()
    saved = json.loads(raw)
    row, = saved["rows"]
    tsv, = read_table(out / "batch-one.tsv")
    check(tsv == {k: str(v) for k, v in row.items()} and equal_json(saved, {**meta, "rows": [row]}),
          "one-record TSV / JSON mismatch")
    check(pair(row) == CONTROL and row["ledger_index"] == 0 and row["independent_status"] == VERIFIED
          and row["cohort_match"] and row["historical_match"] and row["one_match"]
          and row["examples_checked"] == 8 and row["siblings_checked"] == 7
          and row["strict_examples_before"] == 0 and row["qualification"] == LEGACY
          and row["projected_new_gap_closure"] and row["only_three_pins_round_trip"]
          and row["sequence_length"] == 1480 and row["sequence_version"] == 2
          and row["classification_rank"] == 3 and row["stored_count"] == 11
          and row["date_in_range"] and row["residues_equal"] and not row["independent_reasons"],
          "one-record checks failed")
    for obj in receipts.values():
        check(all(equal_json(row["independent_status" if k == "status" else k], v)
                  for k, v in obj["rows"][0].items()), "saved control ledger mismatch")
    return digest(raw)


def summarize(out, receipts, meta):
    first = verify_one(out, receipts, meta)
    verified, held = (read_table(out / name) for name in ("verified.tsv", "held.tsv"))
    check(verified[:1] == read_table(out / "batch-one.tsv"), "control changed in batch")
    all_rows = sorted(verified + held, key=lambda r: int(r["ledger_index"]))
    check(len(all_rows) == 310 and len({pair(r) for r in all_rows}) == 310, "incomplete pair set")
    drift, additional = [], []
    for i, r in enumerate(all_rows):
        check(int(r["ledger_index"]) == i, "wrong ledger order")
        for source in ("cohort", "historical"):
            expected = receipts[source]["rows"][i]
            check(pair(r) == pair(expected) and r["original_status"] == expected["status"],
                  f"{source} pair mismatch: {i}")
            if r[source + "_match"] == "True":
                fields = {**r, "status": r["independent_status"], "reason": r["original_reason"],
                          "missing_membership": r["original_missing"], "matches_capped_list": r["omitted_by_cap"]}
                check(all(fields[k] == (",".join(v) if isinstance(v, list) else str(v))
                          for k, v in expected.items()), f"persisted comparison failed: {source} {i}")
        if any(r[k] != "True" for k in ("cohort_match", "historical_match", "historical_blob_equal")):
            drift.append({"pair": pair(r), "index": i, "reasons": r["independent_reasons"]})
        if r["additional_failures"]:
            additional.append({"pair": pair(r), "index": i, "failures": r["additional_failures"]})
    check(all(r["original_status"] == r["independent_status"] == VERIFIED
              and r["only_three_pins_round_trip"] == r["strict_after_projection"] == "True"
              and r["strict_examples_before"] == "0" and not r["independent_reasons"]
              and len(r["projected_sha256"]) == 64 for r in verified), "unsafe verified table")
    check(all(not r["projected_sha256"] and r["projected_new_gap_closure"] == "False"
              for r in held), "quarantined pair projected")

    def totals(rows):
        return {"traits": len({r["trait_id"] for r in rows}), "pairs": len({pair(r) for r in rows}),
                "proteins": len({r["protein_id"] for r in rows}),
                "namespaces": dict(Counter(r["trait_id"].split(":")[0] for r in rows)),
                "taxon_pairs": dict(Counter(r["taxon_id"] for r in rows)),
                "examples_checked": sum(int(r["examples_checked"]) for r in rows),
                "siblings_checked": sum(int(r["siblings_checked"]) for r in rows),
                "preexisting_strict_examples": sum(int(r["strict_examples_before"]) for r in rows),
                "preexisting_strict_traits": sum(int(r["strict_examples_before"]) > 0 for r in rows),
                "projected_gap_closures": sum(r["projected_new_gap_closure"] == "True" for r in rows)}

    shared = {r["protein_id"] for r in verified} & {r["protein_id"] for r in held}
    artifacts = {name: digest((out / name).read_bytes()) for name in
                 ("plan-one.json", "plan-cohort.json", "batch-one.tsv", "verified.tsv", "held.tsv")}
    ranks = [int(r["classification_rank"]) for r in held]
    return {**meta, "artifacts_sha256": {**artifacts, "batch-one.json": first},
            "registry_path": REGISTRY, "registry_blob": git("rev-parse", f"{PIN}:{REGISTRY}").decode().strip(),
            "release": RELEASE, "release_date": str(RELEASE_DATE), "all": totals(all_rows),
            "verified": totals(verified), "held": totals(held), "shared_proteins": len(shared),
            "shared_protein_held_pairs": sum(r["protein_id"] in shared for r in held),
            "held_reasons": dict(Counter(r["independent_reasons"] for r in held)),
            "held_cap_omissions": sum(r["omitted_by_cap"] == "True" for r in held),
            "held_notes_naming_trait": sum(r["note_names_trait"] == "True" for r in held),
            "held_rank_range": [min(ranks), max(ranks)], "additional_failures": additional,
            "drift": drift, "links_installed": 0, "actual_gap_closures": 0,
            "checks_passing": {k: sum(r[k] == "True" for r in all_rows) for k in
                               ("cohort_match", "historical_match", "historical_blob_equal", "reviewed",
                                "residues_equal", "date_in_range", "stored_member", "profile_member",
                                "dat_member", "stored_matches_importer", "schema_ok", "only_three_pins_round_trip")},
            "qualification": dict(Counter(r["qualification"] for r in all_rows)),
            "coordinate_fields_present": sum("True" in (r["features_present"], r["occurrences_present"])
                                             for r in all_rows),
            "profile_axes": dict(Counter(r["profile_axis"] for r in all_rows))}


def run(out, paths, receipts, meta):
    rows = receipts["cohort"]["rows"]
    print("Indexing source bytes once. No other records are opened before the gate.", flush=True)
    sources = index_sources(paths, {r["protein_id"] for r in rows})
    cache, validated = {}, set()
    item, = records(rows[:1])
    first = evaluate(0, item, sources, cache, validated, receipts)
    save_table(out / "batch-one.tsv", [first])
    persist(out / "batch-one.json", serialized({**meta, "rows": [first]}))
    sha = verify_one(out, receipts, meta)
    gate = input("Inspect both saved artifacts. Enter the batch-one.json SHA-256 to continue: ")
    check(gate.strip() == sha == verify_one(out, receipts, meta), "control gate closed")
    check(meta["helper_sha256"] == digest(Path(__file__).read_bytes()), "helper changed during gate")
    results = [first]
    for index, item in enumerate(records(rows[1:]), 1):
        results.append(evaluate(index, item, sources, cache, validated, receipts))
        if len(results) % 50 == 0:
            print(f"{len(results)}/{len(rows)} pairs checked", flush=True)
    check(len(results) == len(rows) and len(cache) == len({r["protein_id"] for r in rows}),
          "incomplete cohort")
    save_table(out / "verified.tsv", [r for r in results if r["projected_sha256"]])
    save_table(out / "held.tsv", [r for r in results if not r["projected_sha256"]])


def main():
    stage, out, paths = parameters()
    receipts, meta = plans(stage, out, paths)
    if stage == "plan":
        return
    if stage == "run":
        run(out, paths, receipts, meta)
    result = summarize(out, receipts, meta)
    path = out / "batch-summary.json"
    if stage == "run":
        persist(path, serialized(result))
    check(equal_json(result, json.loads(path.read_bytes())), "summary readback failed")
    print(json.dumps(result, indent=2, sort_keys=True))
    check(not result["drift"] and not result["additional_failures"], "see individual discrepancies")


if __name__ == "__main__":
    main()
