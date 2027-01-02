"""PTM #1884, M5 registry QA (2026-12-24). Reproduce only the EH/P32521 control.

Inputs are the pinned Git blobs, original profiles, local 2026_03 DAT and catalogued
canonical FASTA, verified1.json and the matching row in caps1000.json. Run with
the project Python, --dry-run, --work-root for the dated archive directories
and --profiles for the original profiles.jsonl. The link exists only in memory.
Output is one checked, sequence-free receipt in .temp/registry-1884.json.
"""

import argparse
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
PRIOR = "fd88dc9e068278369de8791d0d82eddb7bec8ea5"
TRAIT, PID, TAXON = "InterPro:IPR000261", "UniProtKB:P32521", "NCBITaxon:559292"
RESIDUES = "24b672f3191a5950b3c22cc7838779e17875d49a9c1544d21da98cef64edc6ef"
LEDGER = "ecdaf87820d9f5afeeb77142f87a9bad24fedd57f105d1be1215f7a0068280db"
RECORD = "data/traits/sequence/domain/interpro/eh-domain-ipr000261.yaml"
REGISTRY = "data/grounding/protein_registry.jsonl"
OUTPUT = ROOT / ".temp/registry-1884.json"


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def blob(path):
    oid = git("rev-parse", f"{PIN}:{path}").decode().strip()
    check(oid == git("rev-parse", f"{PRIOR}:{path}").decode().strip(), f"blob drift: {path}")
    return git("cat-file", "blob", f"{PIN}:{path}"), oid


def dat_entry(dat):
    """Check primary and secondary AC fields across the archive, retaining only P32521."""
    match = None
    with verified_stream(dat, HASHES["dat"]) as raw, gzip.open(raw, "rb") as stream:
        pending = b""
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            *entries, pending = (pending + block).split(b"\n//\n")
            for entry in entries:
                if b"P32521;" not in entry:
                    continue
                ac = [a.strip() for line in entry.splitlines() if line.startswith(b"AC   ")
                      for a in line[5:].split(b";") if a.strip()]
                if b"P32521" in ac:
                    check(match is None and ac[0] == b"P32521" and ac.count(b"P32521") == 1,
                          "ambiguous or secondary DAT accession")
                    match = entry + b"\n//\n"
        check(not pending and match, "truncated DAT or missing accession")
    text = match.decode()
    check(re.match(r"^ID   PAN1_YEAST\s+Reviewed;\s+1480 AA\.", text), "DAT identity")
    check(re.findall(r"^OX   NCBI_TaxID=(\d+)", text, re.M) == ["559292"], "DAT taxon")
    stamp, = re.findall(r"^DT   ([\dA-Z-]+), sequence version 2\.$", text, re.M)
    dr, = re.findall(r"^DR   InterPro; IPR000261; .*", text, re.M)
    name, = re.findall(r"^DE   RecName: Full=([^;{]+)", text, re.M)
    body = re.split(rb"\nSQ   SEQUENCE\s+1480 AA;[^\n]*\n", match)[1]
    seq = b"".join(body.removesuffix(b"//\n").split())
    details = {"dat_dr": dr, "primary_accession": "P32521", "entry": "PAN1_YEAST",
               "dat_eh_feature_notes": re.findall(r'^FT +/note="EH[^"]*"', text, re.M)}
    return seq, digest(match), datetime.strptime(stamp, "%d-%b-%Y").date(), name.strip(), details


def fasta_entry(catalog_path):
    catalog = json.loads(catalog_path.read_bytes())
    path = Path(catalog["local_path"])
    check(catalog["object_sha256"] == HASHES["fasta"] and
          path.stat().st_size == catalog["size_bytes"], "FASTA catalog mismatch")
    lines, active = [], False
    with verified_stream(path, HASHES["fasta"]) as raw, gzip.open(raw, "rb") as stream:
        for line in stream:
            if line.startswith(b">"):
                active = line.split(b"|", 2)[1] == b"P32521"
                if active:
                    check(not lines and line.startswith(b">sp|P32521|PAN1_YEAST ")
                          and b" OX=559292 " in line and line.rstrip().endswith(b" SV=2"),
                          "duplicate or wrong canonical FASTA identity")
            if active:
                lines.append(line)
    check(len(lines) > 1, "missing canonical FASTA")
    return b"".join(line.strip() for line in lines[1:]), digest(b"".join(lines)), path


def coverage(record, registry):
    examples = record["canonical_examples"]
    ids = {e["protein_id"] for e in examples}
    check(PID in ids and len(ids) == len(examples), "missing control or duplicate example")
    refs, locations = {}, {}
    for number, raw in enumerate(io.BytesIO(registry), 1):
        row = json.loads(raw)
        pid = row["protein_id"]
        if pid in ids:
            check(pid not in refs and not validate_protein_reference(row, path=Path(REGISTRY), line=number),
                  "ambiguous or invalid reference")
            refs[pid] = row
            locations[pid] = (number, digest(raw))
    checks = []
    for e in examples:
        pid = e["protein_id"]
        backed = sequence_backed({**record, "canonical_examples": [e]}, RECORD, refs)
        checks.append({"protein_id": pid, "registry_present": pid in refs, "strict": backed,
                       "inline": "sequence" in e, "pin_fields": sorted(set(PIN_FIELDS) & e.keys()),
                       "qualification": e.get("qualification_status", "LEGACY_UNVERIFIED")})
    check(not any(c["strict"] for c in checks) and not sequence_backed(record, RECORD, refs),
          "pre-existing strict coverage")
    return refs, locations[PID], checks


def compare_ledgers(row, hashes, stack):
    results = {}
    for name in ("verified1.json", "caps1000.json"):
        raw = (stack / name).read_bytes()
        data = json.loads(raw)
        if name == "caps1000.json":
            check(digest(raw) == LEDGER, "reserved ledger digest mismatch")
        else:
            check(len(data["rows"]) == data["selected"] == data["requested"] == 1
                  and data["counts"] == {"verified_identity": 1}
                  and data["verified_taxa"] == {TAXON: 1} and data["verified_proteins"] == 1,
                  "invalid single-control summary")
        check(data["commit"] == PRIOR and all(data[k] == v for k, v in hashes.items()),
              f"{name}: source pins differ")
        index, = [i for i, r in enumerate(data["rows"]) if r["trait_id"] == TRAIT]
        check(equal_json(data["rows"][index], row), f"{name}: reconstructed row differs")
        results[name] = {"sha256": digest(raw), "row_index_zero_based": index, "exact_match": True}
    return results


def check_checkout():
    check(git("rev-parse", "HEAD").decode().strip() == PIN, "unexpected checkout")
    changed = git("diff", "--no-ext-diff", "--no-textconv", "--name-only", PIN,
                  "--", "scripts", "src", "schema", "pyproject.toml", "uv.lock")
    check(not changed, "modified audit dependencies")


def _control(work_root, profiles):
    stack = work_root / "registry-stack-20261223"
    dat = work_root / "pfam-all-taxa-20261220/inputs/uniprot_sprot.dat.gz"
    catalog = work_root / "registry-continuation-20261213/inputs/fasta-catalog.json"
    raw, record_oid = blob(RECORD)
    registry, registry_oid = blob(REGISTRY)
    check(digest(registry) == HASHES["registry"], "wrong registry digest")
    record = yaml.safe_load(raw)
    check((record["identifier"], record["label"], record["trait_axis"], record["trait_category"])
          == (TRAIT, "EH domain", "SEQUENCE", "SEQ_DOMAIN"), "wrong trait")
    refs, (reg_line, reg_hash), census = coverage(record, registry)
    ref = refs[PID]
    example, = [e for e in record["canonical_examples"] if e["protein_id"] == PID]
    check(example["source"] == "SWISSPROT_PROFILE"
          and example.get("qualification_status", "LEGACY_UNVERIFIED") == "LEGACY_UNVERIFIED"
          and not set((*PIN_FIELDS, "sequence", "features", "trait_occurrences")) & example.keys(),
          "unexpected historical fields")
    profile, line, profile_hash = indexed_lines(profiles, "accession", {PID}, HASHES["profiles"])[PID]
    for key, other in (("taxon_id", "taxon"), ("sequence_length", "length"), ("reviewed", "reviewed"),
                       ("protein_label", "name"), ("taxon_label", "taxon_label")):
        check(equal_json(example[key], ref[key]) and equal_json(ref[key], profile[other]), key)
    families = sorted(t for t in set(profile["traits"]) if t.partition(":")[0] in _CLASSIFICATION_PREFIXES)
    stored = example["family_classifications"]
    check(stored == families[:_MAX_CLASSIFICATIONS] and TRAIT in stored
          and profile["axes"][TRAIT] == "SEQUENCE", "classification or membership drift")
    seq, dat_hash, changed, name, evidence = dat_entry(dat)
    fasta, fasta_hash, fasta_path = fasta_entry(catalog)
    check(seq == fasta == ref["sequence"].encode("ascii") and len(seq) == ref["sequence_length"] == 1480
          and digest(seq) == RESIDUES == ref["sequence_sha256"], "residue mismatch")
    check(name == ref["protein_label"] and ref["taxon_id"] == TAXON and ref["reviewed"] is True
          and ref["sequence_version"] == 2 and ref["uniprot_release"] == RELEASE, "identity mismatch")
    check(changed <= date.fromisoformat(example["fetched_at"]) <= RELEASE_DATE, "historical date")
    pins = {k: ref[k] for k in PIN_FIELDS}
    projected = yaml.safe_load(render_link(raw, TRAIT, PID, pins))
    check(sequence_backed(projected, RECORD, refs), "dry-run link did not close gap")
    validator = _get_validator()
    for instance in (record, projected):
        report = validator.validate(instance, target_class=TARGET_CLASS)
        check(not any(r.severity == Severity.ERROR for r in report.results), "closed schema error")
    row = {"trait_id": TRAIT, "protein_id": PID, "taxon_id": TAXON, "path": RECORD, **pins,
           "record_sha256": digest(raw), "registry_row_sha256": reg_hash,
           "profile_row_sha256": profile_hash, "dat_row_sha256": dat_hash, "status": "verified_identity"}
    hashes = {"registry_sha256": digest(registry), "profiles_sha256": HASHES["profiles"],
              "dat_gz_sha256": HASHES["dat"], "fasta_gz_sha256": HASHES["fasta"]}
    return {"commit": PIN, "receipt_commit": PRIOR, "dry_run": True, "rows": [row],
            "comparisons": compare_ledgers(row, hashes, stack), "verified_input_digests": hashes,
            "record_blob": record_oid, "registry_blob": registry_oid, "registry_path": REGISTRY,
            "paths": {"profiles": str(profiles), "dat": str(dat), "fasta_catalog": str(catalog),
                      "fasta": str(fasta_path), "receipts": str(stack)},
            "profile_line": line, "registry_line": reg_line, "fasta_row_sha256": fasta_hash,
            "row_hash_scope": "Raw bytes including line endings and DAT terminator or FASTA header",
            "sequence_length": len(seq), "reviewed": True, "equal_residues": ["DAT", "FASTA", "registry"],
            "sequence_version_date": str(changed), "fetched_at": example["fetched_at"],
            "release_date": str(RELEASE_DATE), "source": example["source"], **evidence,
            "stored_classifications": stored, "profile_family_count": len(families),
            "cap": _MAX_CLASSIFICATIONS, "trait_rank_one_based": families.index(TRAIT) + 1,
            "profile_axis": profile["axes"][TRAIT], "coordinate_claims": 0,
            "coordinate_disposition": "no_asserted_coordinates_on_example",
            "coverage_before": census, "strict_before": False, "strict_if_linked": True,
            "closed_schema_errors_before_and_projected": [0, 0],
            "counts": {"traits": 1, "proteins": 1, "pairs": 1, "siblings": len(census) - 1,
                       "links_applied": 0, "gaps_closed": 0, "qualifications": 0}}


def write_receipt(work_root, profiles):
    check_checkout()
    # Reject stale output and aliases before scanning either archive.
    check(OUTPUT.parent.resolve() == ROOT / ".temp", "unexpected receipt directory")
    OUTPUT.parent.mkdir(mode=0o700, exist_ok=True)
    check(not OUTPUT.is_symlink() and not OUTPUT.exists(), "receipt already exists")
    receipt = _control(work_root, profiles)
    payload = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    check(OUTPUT.parent.resolve() == ROOT / ".temp", "unexpected receipt directory")
    with OUTPUT.open("xb") as handle:
        handle.write(payload)
    saved = OUTPUT.read_bytes()
    check(saved == payload and equal_json(json.loads(saved), receipt) and len(receipt["rows"]) == 1,
          "receipt readback mismatch")
    print(OUTPUT.relative_to(ROOT), digest(saved), "verified one dry-run row")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", required=True, action="store_true")
    parser.add_argument("--work-root", type=Path, required=True, help="Dated archive root")
    parser.add_argument("--profiles", type=Path, required=True, help="Original profiles.jsonl")
    args = parser.parse_args()
    if not args.work_root.is_dir():
        parser.error(f"--work-root must name an archive directory: {args.work_root}")
    if not args.profiles.is_file():
        parser.error(f"--profiles must name the original profiles.jsonl file: {args.profiles}")
    write_receipt(args.work_root.resolve(), args.profiles.resolve())


if __name__ == "__main__":
    main()
