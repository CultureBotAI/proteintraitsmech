"""Audit #1498 (2026-12-10) using the original PGAP table, Git snapshots and browser data.

Emit an identifier-only crosswalk and JSON evidence. The raw PGAP input stays local.
Run with --pgap PATH --history --baseline-detail DIR to reproduce baseline counts.
Use --accession NF023289 for the single-record canary, or --crosswalk FILE to write
the sorted historical accessions. --browser-output must point to a new directory.
"""

import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from docs_detail import detail_files, read_detail  # noqa: E402
from seed_ncbifam import member_terms  # noqa: E402

IMPORT = "f13d82c30479c85a99704384435759fbf6a21377"
OCTOBER = "93c1a021d76a94fd299e0a1e3cf8f1b9671a3703"
BASELINE = "b9b0b3836dde9fa7731f1f21c1c04421041f1697"
SOURCE_SHA256 = "972f910ac7c54c6373e286c0d96dee71f643f9abd576a019bcb05ec7f5834b7b"
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
RIGHTS = ("license", "source_attribution")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def members(path, accession):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError("Unexpected original PGAP table SHA-256")
    cohort = {}
    for row in csv.DictReader(io.StringIO(raw.decode()), delimiter="\t", quoting=csv.QUOTE_NONE):
        pfam = re.fullmatch(r"PF\d{5}\.\d+", row["source_identifier"])
        if row["source"] != "EBI-EMBL" and not pfam:
            continue
        if row["source"] != "EBI-EMBL" or not pfam:
            raise ValueError(f"Contributor and Pfam accession disagree: {row['#ncbi_accession']}")
        ncbi = row["#ncbi_accession"]
        if not re.fullmatch(r"NF\d{6}\.\d+", ncbi):
            raise ValueError(f"Invalid NCBI accession: {ncbi}")
        key = "NCBIfam:" + ncbi.split(".")[0]
        if key in cohort:
            raise ValueError(f"Duplicate primary key: {key}")
        cohort[key] = row
    if accession:
        key = "NCBIfam:" + accession
        return {key: cohort[key]}
    return cohort


def write_crosswalk(path, cohort):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as scratch:
        temp_path = Path(scratch) / path.name
        with temp_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
            writer.writerow(("ncbi_accession", "source_identifier"))
            for key in sorted(cohort):
                row = cohort[key]
                writer.writerow((row["#ncbi_accession"], row["source_identifier"]))
        temp_path.replace(path)


def snapshot(rev, cohort):
    """Resolve the versioned contributor cohort to primary IDs in the committed NCBIfam corpus."""
    dirs = [
        item
        for item in git("ls-tree", "-rd", "--name-only", rev, "data/traits").decode().splitlines()
        if item.endswith("/ncbifam")
    ]
    entries = []
    for line in git("ls-tree", "-r", "-z", rev, "--", *dirs).split(b"\0"):
        if line:
            metadata, name = line.split(b"\t", 1)
            if name.endswith((b".yaml", b".yml")):
                entries.append((name.decode(), metadata.split()[-1]))
    payload = io.BytesIO(git_blobs([oid for _, oid in entries]))
    fields = defaultdict(Counter)
    counts = Counter()
    found = {}
    for path, oid in entries:
        actual, kind, size = payload.readline().split()
        if actual != oid or kind != b"blob":
            raise ValueError(f"Unexpected Git object for {path}")
        raw = payload.read(int(size))
        if payload.read(1) != b"\n":
            raise ValueError("Truncated Git object stream")
        record = yaml.load(raw, Loader=LOADER)
        key = record["identifier"]
        if key not in cohort:
            continue
        if key in found:
            raise ValueError(f"Duplicate primary identifier at {rev}: {key}")
        row = cohort[key]
        label = record.get("label")
        found[key] = {
            "path": path,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "label": label,
            **{k: record.get(k) for k in RIGHTS},
        }
        for field in (
            *RIGHTS,
            "definition_source",
            "trait_axis",
            "trait_category",
            "mapping_status",
        ):
            fields[field][record.get(field) or "(absent)"] += 1
        for field in ("canonical_examples", "evidence", "xrefs", "mapped_xrefs", "synonyms"):
            items = record.get(field) or []
            counts["with_" + field] += bool(items)
            counts[field + "_items"] += len(items)
        for column in ("label", "product_name", "name_orig", "hmm_name"):
            if label == row[column]:
                counts["label_equals_pgap_" + column] += 1
        if any(item.get("synonym_text") == row["label"] for item in record.get("synonyms") or []):
            counts["pgap_model_label_in_synonyms"] += 1
        if record.get("definition") and record["definition"] == row["comment"].strip():
            counts["definition_equals_pgap_comment"] += 1
    return found, {
        "matched": len(found),
        "missing": sorted(cohort.keys() - found.keys()),
        "fields": fields,
        "counts": counts,
    }


def git_blobs(oids):
    return subprocess.check_output(
        ["git", "cat-file", "--batch"], input=b"\n".join(oids) + b"\n", cwd=ROOT
    )


def release_surface(records, working=False):
    """Check coverage pins, exported inventory labels, and binding shards at the chosen revision."""

    def read(path):
        return (ROOT / path).read_bytes() if working else git("show", f"{BASELINE}:{path}")

    paths = {item["path"]: key for key, item in records.items()}
    pins = json.loads(read("data/cross_mech/coverage.json"))["record_sha256"]
    coverage_records = sorted(paths[path] for path in pins if path in paths)
    for key in coverage_records:
        item = records[key]
        if item["sha256"] != pins[item["path"]]:
            raise ValueError(f"Incorrect coverage hash: {key}")
    inventory = Counter()
    for line in read("data/cross_mech/protein_inventory.jsonl").splitlines():
        for example in json.loads(line)["ptm_examples"]:
            key, path = example["trait_id"], example["record_path"]
            if key in records or path in paths:
                if key != paths.get(path) or example["label"] != records[key]["label"]:
                    raise ValueError(f"Inventory disagrees with the canonical record: {key}")
                inventory[key] += 1
    bindings = Counter()
    folder = "data/grounding/qualified_record_bindings.jsonl.d"
    manifest = json.loads(read(f"{folder}/manifest.json"))
    for name, meta in manifest["shards"].items():
        raw = read(f"{folder}/{name}")
        if hashlib.sha256(raw).hexdigest() != meta["sha256"]:
            raise ValueError(f"Incorrect binding manifest hash: {name}")
        for line in raw.splitlines():
            row = json.loads(line)
            key, path = row["trait_id"], row["record_path"]
            if key in records or path in paths:
                if key != paths.get(path) or row["record_sha256"] != records[key]["sha256"]:
                    raise ValueError(f"Binding disagrees with the canonical record: {key}")
                bindings[key] += 1
    return {
        "coverage_pins": coverage_records,
        "inventory_examples_by_trait": inventory,
        "qualified_bindings_by_trait": bindings,
    }


def published_surfaces(folder, records):
    digests = {}
    licenses = Counter()
    with_attribution = 0
    for bucket in detail_files(folder):
        for key, item in read_detail(bucket).items():
            if key not in records:
                continue
            if key in digests:
                raise ValueError(f"Duplicate published browser record: {key}")
            for field in ("path", *RIGHTS):
                if item.get(field) != records[key][field]:
                    raise ValueError(f"Published {field} differs from the canonical record: {key}")
            licenses[item.get("license") or "(absent)"] += 1
            with_attribution += bool(item.get("source_attribution"))
            other = {k: v for k, v in item.items() if k not in RIGHTS}
            digests[key] = hashlib.sha256(json.dumps(other, sort_keys=True).encode()).hexdigest()
    if digests.keys() != records.keys():
        raise ValueError(
            f"Browser is missing {len(records.keys() - digests.keys())} cohort records"
        )
    return {
        "matching_records": len(digests),
        "licenses": licenses,
        "with_attribution": with_attribution,
        "non_rights_detail_sha256": hashlib.sha256(
            json.dumps(digests, sort_keys=True).encode()
        ).hexdigest(),
    }


def verify_credit(record, row):
    """Allow curator credit alongside the complete family-specific, scoped source statement.

    >>> row = {"#ncbi_accession": "NF023289.7", "source": "EBI-EMBL", "source_identifier": "PF11861.14"}
    >>> license_tag, scoped = member_terms(row["#ncbi_accession"], row["source"], row["source_identifier"])
    >>> "https://creativecommons.org/publicdomain/zero/1.0/" in scoped
    True
    >>> record = {"identifier": "NCBIfam:NF023289", "license": license_tag}
    >>> verify_credit({**record, "source_attribution": "Earlier credit. " + scoped + " Later credit."}, row)
    >>> verify_credit({**record, "source_attribution": "The whole record is Pfam PF11861 CC0."}, row)
    Traceback (most recent call last):
        ...
    ValueError: Incomplete Pfam source credit: NCBIfam:NF023289
    """
    license_tag, expected = member_terms(
        row["#ncbi_accession"], row["source"], row["source_identifier"]
    )
    credit = record.get("source_attribution")
    if (
        license_tag != "CC0-1.0"
        or record.get("license") != license_tag
        or not expected
        or (not isinstance(credit, str) or expected not in credit)
    ):
        raise ValueError(f"Incomplete Pfam source credit: {record['identifier']}")


def verify_working(cohort, records):
    """Reverse the two-line rights edit in memory and compare to each immutable baseline byte hash."""
    if records.keys() != cohort.keys():
        raise ValueError("Original source membership and baseline primary records disagree")
    result = {}
    for key, baseline in records.items():
        raw = (ROOT / baseline["path"]).read_bytes()
        original, count = re.subn(
            rb"^license: CC0-1\.0\nsource_attribution: [^\r\n]+$",
            b"license: US Government public domain",
            raw,
            flags=re.MULTILINE,
        )
        if count != 1 or hashlib.sha256(original).hexdigest() != baseline["sha256"]:
            raise ValueError(
                f"Reversing the rights change did not reproduce the exact input: {key}"
            )
        record = yaml.load(raw, Loader=LOADER)
        verify_credit(record, cohort[key])
        result[key] = {
            **baseline,
            "sha256": hashlib.sha256(raw).hexdigest(),
            **{k: record[k] for k in RIGHTS},
        }
    return result


def audit_history(cohort, detail):
    source = defaultdict(Counter)
    for row in cohort.values():
        source["family_type"][row["family_type"]] += 1
        for field in ("label", "product_name", "comment", "pmids", "ec_numbers", "go_terms"):
            if row[field]:
                source["populated"][field] += 1
        if "(from pfam)" in row["comment"].casefold():
            source["counts"]["comment_credits_pfam"] += 1
    report = {"source_fields": source, "snapshots": {}}
    old_paths = {}
    for rev in (IMPORT, OCTOBER, BASELINE):
        records, summary = snapshot(rev, cohort)
        if old_paths:
            summary["changed_paths_since_previous_snapshot"] = sum(
                key in old_paths and item["path"] != old_paths[key] for key, item in records.items()
            )
        old_paths = {key: item["path"] for key, item in records.items()}
        report["snapshots"][rev] = summary
    report["baseline_exports"] = release_surface(records)
    if detail:
        report["archived_browser_vs_baseline"] = published_surfaces(detail, records)
    return report, records


def verify_browser_canary(record_path, output, cohort):
    """Use the production YAML reader and writer, then reopen the routed disk bucket."""
    import build_docs_index as browser

    path = ROOT / record_path
    before_bytes = git("show", f"{BASELINE}:{path.relative_to(ROOT)}")
    after_bytes = path.read_bytes()
    before, after = (yaml.load(data, Loader=LOADER) for data in (before_bytes, after_bytes))
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    if changed != sorted(RIGHTS):
        raise ValueError(f"Unexpected changed fields: {changed}")
    key = after["identifier"]
    verify_credit(after, cohort[key])
    output.mkdir(parents=True, exist_ok=False)
    browser.OUT_DIR = output
    loaded = browser.load_record(
        path, protein_sequences=browser.ProteinSequenceRegistry(browser.PROTEIN_REGISTRY)
    )
    if not loaded or loaded["id"] != key:
        raise ValueError(f"Browser reader failed for {key}")
    pairs = browser.split_detail([loaded])
    browser.write_detail(pairs)
    bucket = output / loaded["df"]
    published = read_detail(bucket)[key]
    if published["path"] != str(path.relative_to(ROOT)) or any(
        published.get(k) != after[k] for k in RIGHTS
    ):
        raise ValueError(f"Persisted detail disagrees with the YAML for {key}")
    return {
        "accession": key,
        "fields_changed": changed,
        "before_sha256": hashlib.sha256(before_bytes).hexdigest(),
        "after_sha256": hashlib.sha256(after_bytes).hexdigest(),
        "bucket": loaded["df"],
        "bucket_bytes": bucket.stat().st_size,
        "bucket_sha256": hashlib.sha256(bucket.read_bytes()).hexdigest(),
        "public_fields": {field: published[field] for field in RIGHTS},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pgap", type=Path, required=True)
    parser.add_argument("--accession", help="One unversioned NF accession, e.g. NF023289")
    parser.add_argument("--crosswalk", type=Path)
    parser.add_argument(
        "--history", action="store_true", help="Audit three immutable Git revisions"
    )
    parser.add_argument(
        "--baseline-detail", type=Path, help="Archived baseline browser detail directory"
    )
    parser.add_argument("--canary-record", type=Path)
    parser.add_argument("--browser-output", type=Path)
    parser.add_argument(
        "--verify-working",
        action="store_true",
        help="Byte-verify the corrected canonical cohort and its provisioned receipts",
    )
    parser.add_argument(
        "--working-detail", type=Path, help="Completed corrected browser detail directory"
    )
    args = parser.parse_args()
    if bool(args.canary_record) != bool(args.browser_output):
        parser.error("--canary-record and --browser-output must be supplied together")
    if args.baseline_detail and not (args.history or args.verify_working):
        parser.error("--baseline-detail requires --history or --verify-working")
    if args.working_detail and not args.verify_working:
        parser.error("--working-detail requires --verify-working")
    if (
        args.accession
        and args.crosswalk
        and (args.crosswalk.resolve() == ROOT / "data/provenance/pgap-pfam-members.tsv")
    ):
        parser.error("Write the single-accession canary crosswalk to a separate path")
    cohort = members(args.pgap, args.accession)
    report = {"source_sha256": SOURCE_SHA256, "members": len(cohort)}
    if args.crosswalk:
        write_crosswalk(args.crosswalk, cohort)
    if args.history:
        history, baseline = audit_history(cohort, args.baseline_detail)
        report.update(history)
    if args.verify_working:
        if not args.history:
            baseline, _ = snapshot(BASELINE, cohort)
            if args.baseline_detail:
                report["archived_browser_vs_baseline"] = published_surfaces(
                    args.baseline_detail, baseline
                )
        working = verify_working(cohort, baseline)
        report["working_byte_verified_records"] = len(working)
        report["working_exports"] = release_surface(working, working=True)
        if args.working_detail:
            verified = published_surfaces(args.working_detail, working)
            report["working_browser"] = verified
            if args.baseline_detail and (
                verified["non_rights_detail_sha256"]
                != report["archived_browser_vs_baseline"]["non_rights_detail_sha256"]
            ):
                raise ValueError("Non-rights browser fields changed since the baseline")
    if args.canary_record:
        report["corrected_browser_canary"] = verify_browser_canary(
            args.canary_record, args.browser_output, cohort
        )
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
