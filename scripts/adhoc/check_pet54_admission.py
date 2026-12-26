"""M5 PTM Pfam ISA admission preflight for PET54, 2026-12-26.

Read the merged Git blobs, accepted private reservations and readiness pins,
Pfam 38.2, Swiss-Prot 2026_03 DAT and catalogued FASTA, and original profiles.
Check one discovery pair. Print counts and hashes only. No files are written,
no targets are staged and no search, mapping change or admission is performed.
Run with the PTM interpreter and -B in the isolated m5/pfam-20261226 checkout.
"""
from collections import Counter
import csv
import gzip
import io
import json
from pathlib import Path
import re
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from adhoc.select_plant_pfam import git  # noqa: E402
from adhoc.verify_plant_carbon_evidence import (  # noqa: E402
    HASHES, check, dat_entries, digest, indexed_lines, verified_stream,
)
import pfam_isa_inputs as isa  # noqa: E402
from select_swiss_prot_pilot import canonical_json, canonical_registry_fasta, parse_record  # noqa: E402

BASE = "3f829ae397431b4c7fdf92f5606a72ae82527e51"
OLD = "43bcadc0d42e1f1b1f6c8e33c3294fe9cd528072"
W = ROOT.parents[2]
PRIOR = W / "sequence-workers-20261224"
PF = PRIOR / "pfam/.temp"
IPR = PRIOR / "interpro/.temp/correction"
PID = "UniProtKB:P10834"
TRAIT = "Pfam:PF28459"
SCHEMA = "src/proteintraitsmech/schema/isa_occurrence.yaml"
ROW = "090993352ba9796fcb222d5c2f60ab133c14f433ac58a108e9c7fee51573e035"
FASTA = "1b52c56f2551c5cb69bf134d1d11c24b60c1895380cf46a0aa9229b30d4963c5"


def input_root():
    """The original profiles and archive live in the primary worktree."""
    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip())
    check(common.is_absolute() and common.name == ".git", "expected a regular primary checkout")
    return common.parent


def blob(path):
    return git("cat-file", "blob", f"{BASE}:{path}")


def pinned(path, sha):
    raw = path.read_bytes()
    check(digest(raw) == sha, f"drift in {path.name}")
    return raw


def tsv(path, sha):
    return list(csv.DictReader(io.StringIO(pinned(path, sha).decode()), delimiter="\t"))


def counts(label, rows):
    pairs = {(r["trait_id"].split(".")[0], r["protein_id"]) for r in rows}
    n = (len({t for t, _ in pairs}), len({p for _, p in pairs}), len(pairs))
    check(n[0] == n[2] == len(rows), f"trait or pair overlap in {label}")
    print(label, "traits/proteins/pairs", *n)
    return n


def reservations():
    check(git("rev-parse", "HEAD", "HEAD^").decode().splitlines() == [BASE, OLD], "base drift")
    check(git("branch", "--show-current").strip() == b"m5/pfam-20261226", "wrong lane")
    note = pinned(PF / "pet54-readiness.md", "c2ebfc1687c1b484472f0eeb033408ba71f5d8e993c92d1d7a1da6be21aec412")
    check(all(s.encode() in note for s in (ROW, FASTA)), "historical pins")
    batch = json.loads(pinned(PF / "pfam-batch.json", "70783c8309a86bae29cdf8826ed47a00d2069f4af94c2fd5efc09c915aa029b2"))
    control = json.loads(pinned(PF / "pfam-control.json", batch["control_sha256"]))
    pins = batch["release_pins"]
    check(all(pins[k] == v for k, v in HASHES.items()) and pins["archive"] == isa.PFAM_SHA256, "release drift")
    caps = json.loads(pinned(W / "registry-stack-20261223/caps1000.json", pins["reserved"]))
    prior = caps["rows"]
    check(Counter(r["status"] for r in prior) == {"held": 53, "verified_identity": 257}, "ledger split")
    changed = git("diff", "--name-only", OLD, BASE, "--", "data/traits").decode().splitlines()
    check(sorted(changed) == sorted(r["path"] for r in prior if r["status"] == "verified_identity"), "merge drift")
    roster = tsv(IPR / "reassessment.tsv", "40337caa5964dccddbd4a6a32bbbf571fdb2a57a0df715e823de7e39584c5481")
    active = tsv(IPR / "proposed-ten.tsv", "39b132bfc60e720a7b03a142496abad94dfb308c0c490d42b01c9e403a0bef4a")
    check([(x["trait_id"], x["protein_id"]) for x in active] ==
          [(x["trait_id"], x["protein_id"]) for x in roster if x["proposal"] == "first_ten"], "roster drift")
    candidates = tsv(PF / "candidates.tsv", batch["tsv_sha256"]["candidates.tsv"])
    holds = tsv(PF / "holds.tsv", batch["tsv_sha256"]["holds.tsv"])
    check([(r["model_accession"], r["protein_id"]) for r in candidates] ==
          [("PF28459.2", PID), ("PF28618.1", "UniProtKB:Q5Q0E6")], "shortlist drift")
    check(counts("ledger", prior)[0] == 310 and counts("InterPro", roster) == (22, 18, 22), "reservation size")
    counts("quarantine", [r for r in prior if r["status"] == "held"])
    counts("shortlist", candidates)
    counts("holds", holds)
    check(counts("Pfam", candidates + holds) == (5, 5, 5), "Pfam observations")
    counts("union", prior + roster + candidates + holds)
    print("changed paths", len(changed), "cross-lane trait and pair collisions 0")
    for path, sha in control["input_sha256"].items():
        if path.startswith(("data/", "src/", "scripts/", "research/")):
            check(digest(blob(path)) == sha, f"changed exclusion source {path}")
        elif path.startswith("pfam-backlog-20261223/") or path.endswith("/leads.json"):
            pinned(W / path, sha)
    return candidates[0], batch


def admission(r):
    record = blob(r["record_path"])
    check(digest(record) == r["record_sha256"] and git("rev-parse", BASE + ":" + r["record_path"]).decode().strip()
          == r["git_blob"], "trait bytes")
    trait = yaml.safe_load(record)
    check((trait["identifier"], trait["trait_axis"], trait["trait_category"], trait["term_kind"],
           trait["mapping_status"]) == (TRAIT, "SEQUENCE", "SEQ_DOMAIN", "CLASS", "SEEDED")
          and not trait.get("canonical_examples") and {"synonym_text": "PET54_N", "synonym_type": "EXACT_SYNONYM"}
          in trait["synonyms"] and any(x["object"] == "InterPro:IPR059859" for x in trait["mapped_xrefs"]), "trait")
    enum = yaml.safe_load(blob(SCHEMA))["enums"]["PfamPilotTrait"]["permissible_values"]
    ids = {"Pfam:" + a.split(".")[0] for a in isa.PILOT_MODELS}
    check(ids == set(enum) and len(ids) == len(isa.PILOT_MODELS) == 419 and TRAIT not in ids, "catalogue or enum")
    methods = blob(isa.CATALOGUE)
    check(digest(methods) == "1a0940b44fdf879489b664614debac0347b7780f1d9cc2d0c3c863a6fea78b54", "method")
    check(sum(m.get("recipe") == isa.RECIPE for m in yaml.safe_load(methods)["by_source"]["Pfam"]) == 1, "recipe")
    registry = blob("data/grounding/protein_registry.jsonl")
    check(digest(registry) == HASHES["registry"], "registry bytes")
    check(not any(json.loads(line)["protein_id"] == PID for line in registry.splitlines()), "registry overlap")
    print("trait", r["git_blob"], digest(record), "canonical examples 0")
    print("pilot original/expansion/enum", len(isa.ORIGINAL_MODELS), len(isa.EXPANSION_MODELS), len(enum),
          "PET54 model/enum/registry matches 0/0/0")
    print("registry", digest(registry))
    profiles = input_root() / "data/profiles/profiles.jsonl"
    profile, line, sha = indexed_lines(profiles, "accession", {PID}, HASHES["profiles"])[PID]
    check((line, sha) == (int(r["profile_line"]), r["profile_row_sha256"]) and TRAIT not in profile["traits"]
          and profile["reviewed"] and profile["length"] == 293 and profile["taxon"] == r["taxon_id"], "profile")
    print("profiles", HASHES["profiles"], "line", line, sha, "trait absent")


def target(r, batch):
    catalog = json.loads(pinned(W / "registry-continuation-20261213/inputs/fasta-catalog.json",
                                batch["fasta_catalog_sha256"]))
    check(catalog["object_sha256"] == HASHES["fasta"], "catalogue pin")
    path = Path(catalog["local_path"])
    lines = []
    with verified_stream(path, HASHES["fasta"]) as source, gzip.open(source) as stream:
        copying = False
        for number, line in enumerate(stream, 1):
            if line.startswith(b">"):
                copying = line.split(b"|", 2)[1] == b"P10834"
                if copying:
                    check(not lines and number == int(r["fasta_header_line"]), "FASTA multiplicity or line")
            if copying:
                lines.append(line)
    raw = b"".join(lines)
    check(len(lines) == 6 and digest(raw) == r["fasta_row_sha256"], "source FASTA")
    header, *parts = raw.decode("ascii").splitlines()
    row, fragment = parse_record(header, parts, "2026_03")
    check(not fragment and row["reviewed"] and row["protein_id"] == PID and row["sequence_version"] == 1
          and row["sequence_length"] == 293 and row["taxon_id"] == "NCBITaxon:559292"
          and row["sequence_sha256"] == r["sequence_sha256"], "target identity")
    check(not isa.validate_protein_reference(row, path=path, line=1, fetch_staging=True), "reference validation")
    row_hash = digest((canonical_json(row) + "\n").encode("ascii"))
    projection = digest(canonical_registry_fasta([row]))
    check((row_hash, projection) == (ROW, FASTA), "historical projection drift")
    print("FASTA", HASHES["fasta"], "record", digest(raw))
    print("in-memory LF row", row_hash, "two-line FASTA", projection)
    dat = dat_entries(W / "pfam-all-taxa-20261220/inputs/uniprot_sprot.dat.gz", {PID}, HASHES["dat"])[PID]
    check(digest(dat) == r["dat_row_sha256"], "DAT entry")
    header, seq = dat.removesuffix(b"//\n").split(b"\nSQ   ")
    check(re.match(rb"ID   PET54_YEAST\s+Reviewed;\s+293 AA\.", header)
          and b"DT   01-JUL-1989, sequence version 1." in header and b"OX   NCBI_TaxID=559292" in header
          and b"DR   Pfam; PF28459; PET54_N; 1." in header.splitlines()
          and b"DR   InterPro; IPR059859; PET54_N." in header.splitlines()
          and b"".join(seq.partition(b"\n")[2].split()) == row["sequence"].encode("ascii"), "DAT concordance")
    print("DAT", HASHES["dat"], "record", digest(dat))
    print(PID, "SV1 1989-07-01 reviewed nonfragment 293 aa", row["sequence_sha256"])


def member(r):
    path = input_root() / "data/raw/pfam/38.2/Pfam-A.hmm.gz"
    with path.open("rb") as source:
        before = path.stat()
        archive = isa.archive_digest(source)
        with gzip.GzipFile(fileobj=source) as stream:
            (raw,) = (m for m in isa.model_records(stream) if isa.profile_header(m, "ACC").split(".")[0] == "PF28459")
        check(before.st_ctime_ns == path.stat().st_ctime_ns, "archive changed")
    check(digest(raw) == r["model_sha256"], "member hash")
    fields = [isa.profile_header(raw, key) for key in ("ACC", "NAME", "ALPH", "LENG")]
    ga = list(map(float, isa.profile_header(raw, "GA").removesuffix(";").split()))
    check(fields == ["PF28459.2", "PET54_N", "amino", "94"] and ga == [27, 27], "member fields")
    print("Pfam 38.2", archive, "member", digest(raw), *fields, "GA", *ga)


if __name__ == "__main__":
    candidate, receipt = reservations()
    admission(candidate)
    target(candidate, receipt)
    member(candidate)
    print("PASS 1 trait, 1 protein, 1 pair. Admission and execution remain held.")
