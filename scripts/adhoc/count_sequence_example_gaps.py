"""Count sequence-backed canonical examples for the Swiss-Prot plan (PR #1569, 2026-12-12).

Read the trait YAML and protein registry from one Git commit. Optional inputs
are a reviewed accession/fragment TSV and a previously validated ISA JSONL.
Write aggregate JSON to stdout. No raw sequences or occurrence data are exported.
"""

import argparse
import csv
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_docs_index import SAFE_YAML_LOADER, infer_source  # noqa: E402
from validate_uniprot_grounding import (  # noqa: E402
    RELEASE_RE,
    SEQUENCE_RE,
    UNIPROT_RE,
    _validate_qualified_example,
    validate_protein_reference,
)

REGISTRY_PATH = "data/grounding/protein_registry.jsonl"
TRAITS_PATH = "data/traits"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def read_registry(repo, revision):
    raw = git(repo, "show", f"{revision}:{REGISTRY_PATH}")
    registry = {}
    for line_no, line in enumerate(raw.splitlines(), 1):
        entry = json.loads(line)
        findings = validate_protein_reference(entry, path=Path(REGISTRY_PATH), line=line_no)
        if findings:
            raise ValueError(f"Registry line {line_no}: {findings[0]}")
        pid = entry["protein_id"]
        if pid in registry:
            raise ValueError(f"Duplicate protein_id on registry line {line_no}")
        registry[pid] = entry
    return registry, hashlib.sha256(raw).hexdigest()


def read_accessions(path):
    accessions = {}
    digest = None
    if path:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                pid, fragment = row["protein_id"], row["fragment"]
                if (
                    not UNIPROT_RE.fullmatch(pid)
                    or pid in accessions
                    or fragment not in {"true", "false"}
                ):
                    raise ValueError("Invalid or duplicate reviewed accession/fragment row")
                accessions[pid] = fragment == "true"
        if not accessions:
            raise ValueError("Reviewed accession index contains no data")
    return (accessions if path else None), digest


def read_isa(path, expected_release):
    traits, proteins, occurrences = set(), set(), set()
    digest = None
    if path:
        if not expected_release or not RELEASE_RE.fullmatch(expected_release):
            raise ValueError("ISA ledger requires an expected UniProt release in YYYY_NN form")
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        with io.BytesIO(raw) as stream:
            for line in stream:
                row = json.loads(line)
                if row["evidence_class"] != "ISA" or row["occurrence_id"] in occurrences:
                    raise ValueError("Unexpected or duplicate occurrence in ISA ledger")
                if row.get("uniprot_release") != expected_release:
                    raise ValueError(
                        f"ISA occurrence does not match expected UniProt release {expected_release}"
                    )
                traits.add(row["trait_id"])
                proteins.add(row["protein_id"])
                occurrences.add(row["occurrence_id"])
    return traits, {
        "traits": len(traits),
        "proteins": len(proteins),
        "occurrences": len(occurrences),
        "sha256": digest,
        "uniprot_release": expected_release,
    }


def protein_flags(example, reference, record, path, index):
    """Assess sequence availability and snapshot agreement separately from occurrence replay."""
    flags = set()
    sequence = example.get("sequence")
    if (
        isinstance(sequence, str)
        and SEQUENCE_RE.fullmatch(sequence)
        and ("sequence_length" not in example or example["sequence_length"] == len(sequence))
        and (
            "sequence_sha256" not in example
            or example["sequence_sha256"] == hashlib.sha256(sequence.encode("ascii")).hexdigest()
        )
    ):
        flags.add("inline")
    if example.get("qualification_status") == "QUALIFIED":
        findings = _validate_qualified_example(
            example, record=record, reference=reference, file=str(path), example_index=index
        )
        if findings:
            raise ValueError(f"{path} qualified example {index}: {findings[0]}")
        identity = {
            "qualification_status": "QUALIFIED",
            "trait_id": record["identifier"],
            "protein_id": example["protein_id"],
            "sequence_sha256": reference["sequence_sha256"],
        }
        for occurrence in example["trait_occurrences"]:
            if not isinstance(occurrence, dict) or any(
                occurrence.get(key) != value for key, value in identity.items()
            ):
                raise ValueError(
                    f"{path} qualified example {index}: occurrence status or identity mismatch"
                )
        flags.add("qualified")
        if example.get("sequence_version") is not None:
            flags.add("qualified_with_version")
    elif (
        reference
        and all(
            example.get(field) == reference[field]
            for field in ("uniprot_release", "sequence_sha256", "sequence_length")
        )
        and (
            "sequence_version" not in example
            or example["sequence_version"] == reference.get("sequence_version")
        )
        and ("sequence" not in example or sequence == reference["sequence"])
    ):
        flags.add("legacy_exact_snapshot")
    return flags


def coverage_class(flags, examples, ids, registry_matches):
    if "inline" in flags and "qualified" in flags:
        return "inline_and_qualified"
    if "inline" in flags:
        return "inline_without_qualified"
    if "qualified" in flags:
        return "qualified_without_inline"
    if "legacy_exact_snapshot" in flags:
        return "legacy_exact_snapshot_only"
    if registry_matches:
        return "registry_accession_match_only"
    if ids:
        return "other_uniprot_accession_only"
    if examples:
        return "example_without_valid_uniprot_accession"
    return "no_canonical_example"


def trait_records(repo, revision, paths):
    command = ["git", "-C", str(repo), "archive", revision, "--", *paths]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
        try:
            with tarfile.open(fileobj=proc.stdout, mode="r|", bufsize=1024 * 1024) as archive:
                for member in archive:
                    path = Path(member.name)
                    if (
                        not member.isfile()
                        or path.suffix != ".yaml"
                        or not path.is_relative_to(TRAITS_PATH)
                    ):
                        continue
                    with archive.extractfile(member) as stream:
                        yield path, yaml.load(stream.read(), Loader=SAFE_YAML_LOADER)
        finally:
            proc.stdout.close()
        if proc.wait():
            raise RuntimeError("git archive failed")


def audit(repo, revision, paths, registry, accessions, isa):
    by_source = defaultdict(Counter)
    totals, partitions, example_counts = Counter(), Counter(), Counter()
    seen_traits, hydration_proteins = set(), set()
    for path, record in trait_records(repo, revision, paths):
        trait = record["identifier"]
        if trait in seen_traits:
            raise ValueError(f"Duplicate trait identifier {trait}")
        seen_traits.add(trait)
        examples = record.get("canonical_examples") or []
        flags, ids = set(), set()
        for index, example in enumerate(examples):
            pid = example.get("protein_id")
            if isinstance(pid, str) and UNIPROT_RE.fullmatch(pid):
                ids.add(pid)
                example_counts["with_valid_uniprot_accession"] += 1
            else:
                example_counts["without_valid_uniprot_accession"] += 1
            item = protein_flags(example, registry.get(pid), record, path, index)
            flags.update(item)
            example_counts.update(["all", *item])
        registry_matches = {pid for pid in ids if pid in registry}
        cohort_matches = {pid for pid in ids if accessions is not None and pid in accessions}
        group = coverage_class(flags, examples, ids, registry_matches)
        partitions[group] += 1
        metrics = {"all", *flags, "class_" + group}
        if examples:
            metrics.add("with_canonical_example")
        if ids:
            metrics.add("with_valid_uniprot_accession")
        if trait in isa:
            metrics.add("with_isa")
        if flags.intersection({"inline", "qualified", "legacy_exact_snapshot"}):
            metrics.add("sequence_backed")
        else:
            metrics.add("strict_gap")
            if trait in isa:
                metrics.add("strict_gap_with_isa")
            if registry_matches:
                metrics.add("strict_gap_registry_accession_match")
            if cohort_matches:
                metrics.add("strict_gap_reviewed_accession_match")
                hydration_proteins.update(cohort_matches)
                if any(not accessions[pid] for pid in cohort_matches):
                    metrics.add("strict_gap_reviewed_nonfragment_match")
            if registry_matches and cohort_matches:
                metrics.add("strict_gap_registry_and_reviewed_match")
            if accessions is not None and examples and not cohort_matches:
                metrics.add("strict_gap_example_without_reviewed_match")
        totals.update(metrics)
        by_source[infer_source(trait, path)].update(metrics)
    if not seen_traits:
        raise ValueError("No trait YAML read")
    return {
        "traits": totals,
        "disjoint_trait_classes": partitions,
        "example_entries": example_counts,
        "by_source": by_source,
        "distinct_reviewed_accessions_among_gap_matches": len(hydration_proteins),
        "isa_traits_outside_selected_tree": len(isa - seen_traits),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--revision", required=True, help="A Git commit or a ref to resolve once")
    parser.add_argument("--path", action="append", help="Limit the audit to a tracked trait path")
    parser.add_argument("--reviewed-index", type=Path, help="protein_id and fragment TSV")
    parser.add_argument("--isa-ledger", type=Path, help="A previously validated ISA JSONL")
    parser.add_argument("--isa-release", help="Expected UniProt release for every ISA occurrence")
    args = parser.parse_args()
    if bool(args.isa_ledger) != bool(args.isa_release):
        parser.error("--isa-ledger and --isa-release must be supplied together")
    revision = (
        git(args.repo, "rev-parse", "--verify", f"{args.revision}^{{commit}}").decode().strip()
    )
    registry, registry_hash = read_registry(args.repo, revision)
    accessions, index_hash = read_accessions(args.reviewed_index)
    isa, isa_counts = read_isa(args.isa_ledger, args.isa_release)
    paths = args.path or [TRAITS_PATH]
    report = audit(args.repo, revision, paths, registry, accessions, isa)
    inputs = {
        "commit": revision,
        "traits_tree": git(args.repo, "rev-parse", f"{revision}:{TRAITS_PATH}").decode().strip(),
        "paths": paths,
        "registry": {"sha256": registry_hash, "proteins": len(registry)},
    }
    if args.reviewed_index:
        inputs["reviewed_index"] = {"proteins": len(accessions), "sha256": index_hash}
    if args.isa_ledger:
        inputs["isa_ledger"] = isa_counts
    print(json.dumps({"inputs": inputs, **report}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
