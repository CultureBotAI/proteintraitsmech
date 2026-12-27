"""Independently check plant-carbon sequence links for the #1603 follow-up, 2026-12-13.

Read a production pre-link receipt, frozen source files and the post-link checkout.
Check selected references against the canonical FASTA and return a JSON QA summary.
Use --trait for a one-trait canary before supplying the full frozen manifest.
"""

import argparse
from collections import Counter
from contextlib import contextmanager
import csv
from dataclasses import dataclass
from datetime import date, datetime
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess

import yaml


ROOT = Path(__file__).resolve().parents[2]
BASE = "9c9fd3b605c3fc7585cd99f561af71f75102a303"
MANIFEST = ROOT / "data/methods/plant-carbon-registry-cohort.tsv"
MANIFEST_SHA256 = "8cf8239c8e0de362776ba9c92fbb312b727335b5d12b483821c5aa2a05221e47"
PFAM_BASE = "987baf8d79042eeb4003b4665769bf2dbef0c329"
PFAM_MANIFEST = ROOT / "data/methods/plant-carbon-pfam-registry-cohort.tsv"
PFAM_MANIFEST_SHA256 = "988630a07b17237dfd90de0edaa954d8ecb855c723848aebb2a151fbbc66fc35"
PFAM_HOLD = ("Pfam:PF08472", "UniProtKB:Q93WU4")


@dataclass(frozen=True)
class Cohort:
    base: str
    manifest: Path
    sha256: str
    holds: frozenset = frozenset()


COHORTS = {
    "plant-carbon": Cohort(BASE, MANIFEST, MANIFEST_SHA256),
    "plant-carbon-pfam": Cohort(PFAM_BASE, PFAM_MANIFEST, PFAM_MANIFEST_SHA256, frozenset({PFAM_HOLD})),
    "oleosin-pfam": Cohort("0c385ecd239d018aa5ff4f04dbbfd985c055754f",
                           ROOT / "data/methods/oleosin-pfam-registry-cohort.tsv",
                           "1fc435b50f3fd6c4cfb93fc3a3f02948837b97034dde4b19054d0542b29a70a7"),
}

RELEASE = "2026_03"
HASHES = {
    "registry": "beca7bd5768ef4727a42bb0e33eeb288dfc835feb00a44041bb2196a96f3d4db",
    "profiles": "9a713d7c6619d976a564bd3325e97e8b298261fbaa13a9be84a96b5093930bbf",
    "dat": "c87208822a56e8ae0d6bf5072c287b35e42a8b9f25e8bd771389abc5b7a29c38",
    "fasta": "a9c3496aa727e61d25d9e1291c9ba28d2c2ad19c0e26569dc083d53ec4169536",
}


def check(value, message):
    if not value:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def equal_json(actual, expected):
    """Compare exact JSON values, including the difference between true and 1."""
    return json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True)


class _HashingReader(io.RawIOBase):
    """Hash the exact bytes fed to the buffered JSONL or gzip reader."""

    def __init__(self, source):
        self.source = source
        self.hasher = hashlib.sha256()

    def readable(self):
        return True

    def readinto(self, buffer):
        count = self.source.readinto(buffer)
        self.hasher.update(memoryview(buffer)[:count])
        return count


@contextmanager
def verified_stream(path, expected):
    with path.open("rb") as source:
        reader = _HashingReader(source)
        with io.BufferedReader(reader, buffer_size=1024 * 1024) as stream:
            yield stream
            check(stream.read(1) == b"" and reader.hasher.hexdigest() == expected, f"{path.name}: input hash differs")


def indexed_lines(file, key, ids, expected):
    rows = {}
    with verified_stream(file, expected) as stream:
        for number, raw in enumerate(stream, 1):
            row = json.loads(raw)
            if row[key] in ids:
                check(row[key] not in rows, f"duplicate {key} in {file}")
                rows[row[key]] = (row, number, digest(raw))
    return rows


def canonical_fasta(path, ids, expected, *, taxa=None):
    result = {}
    target = None
    with verified_stream(path, expected) as raw, gzip.open(raw, "rt", encoding="ascii") as stream:
        for line in stream:
            if line.startswith(">"):
                prefix, accession, detail = line.rstrip().split("|", 2)
                target = "UniProtKB:" + accession
                if target in ids:
                    check(target not in result and prefix == ">sp", f"{target}: nonunique/unreviewed FASTA")
                    taxid = "3702" if taxa is None else taxa[target].removeprefix("NCBITaxon:")
                    check(f" OX={taxid} " in detail, f"{target}: FASTA taxonomy")
                    result[target] = ([], int(detail.rsplit(" SV=", 1)[1]))
                else:
                    target = None
            elif target:
                result[target][0].append(line.strip())
    return {key: ("".join(seq), sv) for key, (seq, sv) in result.items()}


def dat_entries(path, ids, expected):
    result = {}
    with verified_stream(path, expected) as raw_source, gzip.open(raw_source, "rb") as stream:
        pending = b""
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            *complete, pending = (pending + block).split(b"\n//\n")
            for raw in complete:
                first_ac = raw.partition(b"\nAC   ")[2].partition(b";")[0]
                protein = "UniProtKB:" + first_ac.decode("ascii")
                if protein in ids:
                    check(protein not in result, f"{protein}: ambiguous primary")
                    result[protein] = raw + b"\n//\n"
        check(not pending, "unterminated DAT")
    return result


def check_source(row, source, ref, profile, fasta, example):
    trait, pid = row["trait_id"], row["protein_id"]
    accession = pid.split(":", 1)[1]
    reference, registry_line, registry_hash = ref
    original, profile_line, profile_hash = profile
    seq, sv = fasta
    lines = source.decode("utf-8").splitlines()
    ox, = [line for line in lines if line.startswith("OX   ")]
    check(" Reviewed;" in lines[0] and re.fullmatch(r"OX   NCBI_TaxID=3702(?: \{[^{}]+\})?;", ox),
          f"{pid}: DAT taxonomy or review")
    seq_start = next(i for i, line in enumerate(lines) if line.startswith("SQ   "))
    check("".join("".join(lines[seq_start + 1:-1]).split()) == seq == reference["sequence"],
          f"{pid}: DAT/FASTA/registry residues")
    check(re.fullmatch(r"[A-Z]+", seq) and reference["sequence_length"] == original["length"] == len(seq),
          f"{pid}: full-length residues")
    provider, family_id = trait.split(":", 1)
    headers = [refline for refline in lines if refline.startswith(f"DR   {provider}; ")]
    check(any(refline.split("; ")[1] == family_id for refline in headers)
          and trait in original["traits"], f"{pid}: source membership for {trait}")
    stamp, version = re.search(r"^DT   ([\dA-Z-]+), sequence version (\d+)\.$",
                               source.decode("utf-8"), re.M).groups()
    changed = datetime.strptime(stamp, "%d-%b-%Y").date()
    check(reference["sequence_version"] == int(version) == sv and reference["uniprot_release"] == RELEASE,
          f"{pid}: release/version")
    check(reference["taxon_id"] == original["taxon"] == "NCBITaxon:3702"
          and reference["reviewed"] is original["reviewed"] is True, f"{pid}: profile identity")
    pins = {"uniprot_release": RELEASE, "sequence_version": sv, "sequence_sha256": digest(seq.encode("ascii"))}
    check(reference["sequence_sha256"] == pins["sequence_sha256"],
          f"{pid}: receipt sequence identity")
    check(reference["protein_label"] == original["name"] == example["protein_label"]
          and reference["taxon_label"] == original["taxon_label"] == example["taxon_label"],
          f"{pid}: source naming")
    receipt = {"protein_id": pid, "release": RELEASE, "dat_gz_sha256": HASHES["dat"],
               "profile_matrix_sha256": HASHES["profiles"], "profile_row_sha256": profile_hash,
               "registry_row_sha256": registry_hash, "sequence_sha256": pins["sequence_sha256"],
               "taxon": "NCBITaxon:3702", "sequence_length": len(seq), "sequence_version": sv,
               "sequence_version_date": changed.isoformat(), "release_date": "2026-09-02",
               "records": [{"trait": trait, "profile_source_date": example["fetched_at"],
                            "coordinate_claims": 0, "qualification": "LEGACY_UNVERIFIED", "state": "unlinked"}]}
    # The caller already bound these four fields to the manifest and baseline record.
    expected = {k: row[k] for k in ("trait_id", "protein_id", "record_path", "record_sha256")}
    if (trait, pid) == PFAM_HOLD:
        check(trait not in example["family_classifications"] and trait in example["note"],
              f"{trait}: expected omission from original example classifications")
        expected.update(sequence_backed_before=False, status="held", reason=f"{trait}: membership missing from a source")
        check(equal_json(row, expected), f"{trait}: unexplained hold or unexpected provenance")
        return changed, pins
    expected.update(sequence_backed_before=False, status="eligible", source="SWISSPROT_PROFILE",
                    coordinate_disposition="no_asserted_coordinates", pins=pins, dat_row_sha256=digest(source),
                    registry_line=registry_line, profile_line=profile_line, legacy_receipt=receipt)
    check(equal_json(row, expected), f"{accession}: scientific receipt differs from the verified source")
    return changed, pins


def checked_rows(report, manifest, manifest_hash, trait, cohort="plant-carbon"):
    specification = COHORTS[cohort]
    check(manifest_hash == specification.sha256, "unexpected frozen manifest SHA-256")
    rows = report["rows"]
    wanted = [item for item in manifest if not trait or item["trait_id"] == trait]
    check(wanted and len({i["trait_id"] for i in manifest}) == len(manifest), "empty or duplicate manifest")
    selection = manifest if len(rows) == len(manifest) else wanted
    fields = ("trait_id", "protein_id", "record_path")
    check([tuple(r[k] for k in fields) for r in rows] == [tuple(r[k] for k in fields) for r in selection],
          "dry-run and manifest rows differ")
    dispositions = ["held" if (r["trait_id"], r["protein_id"]) in specification.holds else "eligible" for r in rows]
    check([r["status"] for r in rows] == dispositions, "unexpected cohort disposition")
    n = len(selection)
    held = dispositions.count("held")
    header = {"mode": "cohort", "release": RELEASE, "cohort_sha256": specification.sha256,
              "registry_sha256": HASHES["registry"], "dat_gz_sha256": HASHES["dat"],
              "profile_matrix_sha256": HASHES["profiles"], "summary": {"eligible": n - held, "held": held,
                  "already_linked": 0, "selected_pairs": n, "selected_traits": n,
                  "newly_sequence_backed_traits_if_linked": n - held}}
    check(equal_json({k: v for k, v in report.items() if k != "rows"}, header),
          "unexpected run identity, summary, or input hashes")
    return [row for row in rows if not trait or row["trait_id"] == trait]


def audit(args):
    files = {"dat": args.dat, "fasta": args.fasta, "profiles": args.profiles,
             "registry": ROOT / "data/grounding/protein_registry.jsonl"}
    receipt_bytes = args.receipt.read_bytes()
    report = json.loads(receipt_bytes)
    base_commit = COHORTS[args.cohort].base
    manifest_bytes = COHORTS[args.cohort].manifest.read_bytes()
    manifest = list(csv.DictReader(manifest_bytes.decode("utf-8").splitlines(), delimiter="\t"))
    rows = checked_rows(report, manifest, digest(manifest_bytes), args.trait, args.cohort)
    ids = {r["protein_id"] for r in rows}
    originals = {}
    registry_ids = ids.copy()
    evidence = {}
    for row in rows:
        path = row["record_path"]
        base = subprocess.check_output(["git", "-C", str(ROOT), "show", f"{base_commit}:{path}"])
        check(digest(base) == row["record_sha256"], f"{row['trait_id']}: pre-link snapshot")
        old = yaml.safe_load(base)
        originals[path] = (base, old)
        if args.include_historical_examples:
            registry_ids.update(e["protein_id"] for e in old["canonical_examples"])
    registry = indexed_lines(files["registry"], "protein_id", registry_ids, HASHES["registry"])
    profiles = indexed_lines(files["profiles"], "accession", ids, HASHES["profiles"])
    fasta = canonical_fasta(files["fasta"], ids, HASHES["fasta"])
    entries = dat_entries(files["dat"], ids, HASHES["dat"])
    check(set(fasta) == set(entries) == set(profiles) == ids and ids <= registry.keys(), "missing source records")
    total_examples = 0
    statuses = Counter()
    for row in rows:
        trait, pid, path = row["trait_id"], row["protein_id"], row["record_path"]
        held = row["status"] == "held"
        base, old = originals[path]
        current = (ROOT / path).read_bytes()
        if args.include_historical_examples:
            examples = old["canonical_examples"]
            accessions = [e["protein_id"] for e in examples]
            normalized = json.dumps(examples, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            evidence[trait] = {"protein_ids": accessions, "registry_matches": sorted(registry.keys() & set(accessions)),
                               "original_examples_sha256": digest(normalized), "record_path": path,
                               "original_record_sha256": digest(base), "installed_record_sha256": digest(current)}
        total_examples += len(old["canonical_examples"])
        statuses[row["status"]] += 1
        old_example, = [e for e in old["canonical_examples"] if e["protein_id"] == pid]
        changed, pins = check_source(row, entries[pid], registry[pid], profiles[pid], fasta[pid], old_example)
        for example in old["canonical_examples"]:
            check(example.get("qualification_status", "LEGACY_UNVERIFIED") == "LEGACY_UNVERIFIED"
                  and not (set(pins) | {"sequence"}) & example.keys(),
                  f"{trait}: a sibling already has a sequence claim or snapshot")
        check(old["identifier"] == trait and (trait in old_example["family_classifications"]) == (not held)
              and old_example["source"] == "SWISSPROT_PROFILE" and old_example["reviewed"] is True
              and old_example["taxon_id"] == "NCBITaxon:3702" and old_example["sequence_length"] == len(fasta[pid][0])
              and old_example.get("qualification_status", "LEGACY_UNVERIFIED") == "LEGACY_UNVERIFIED"
              and not (set(pins) | {"sequence", "features", "trait_occurrences"}) & old_example.keys(),
              f"{trait}: original legacy association")
        check(changed <= date.fromisoformat(old_example["fetched_at"]) <= date(2026, 9, 2),
              f"{trait}: historical sequence continuity")
        if held:
            check(current == base, f"{trait}: held record bytes changed")
            continue
        new = yaml.safe_load(current)
        new_example, = [e for e in new["canonical_examples"] if e["protein_id"] == pid]
        check({k: new_example.pop(k) for k in pins} == pins and new == old, f"{trait}: semantic delta")
        inserted = "".join(f"    {k}: {json.dumps(v)}\n" for k, v in pins.items()).encode()
        check(current.count(inserted) == 1 and current.replace(inserted, b"", 1) == base,
              f"{trait}: affected bytes beyond the three identity fields")
    linked = {r["protein_id"] for r in rows if r["status"] == "eligible"}
    result = {"traits": len(rows), "proteins_with_verified_links": len(linked), "all_original_examples": total_examples,
              "dispositions": dict(statuses), "cohort_sha256": digest(manifest_bytes), "source_sha256": HASHES,
              "dry_run_sha256": digest(receipt_bytes), "baseline": base_commit}
    if args.include_historical_examples:
        result["historical_examples"] = evidence
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("profiles", "dat", "fasta", "receipt"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--trait", help="verify one selected trait")
    parser.add_argument("--include-historical-examples", action="store_true",
                        help="also report the original example list, all registry matches and installation hashes")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--cohort-name", dest="cohort", choices=COHORTS, default="plant-carbon")
    selection.add_argument("--pfam", action="store_const", dest="cohort", const="plant-carbon-pfam",
                           help="verify the original plant-carbon Pfam cohort and its historical hold")
    print(json.dumps(audit(parser.parse_args()), indent=2, sort_keys=True))
