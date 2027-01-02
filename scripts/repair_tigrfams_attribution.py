"""Audit and repair historical PGAP member credits (#1445, #1498, 2026-12-10).

Input: the original hmm_PGAP.tsv and canonical NCBIfam YAMLs. Output: an
inventory, or validated credit edits and corresponding record hashes with --apply.
"""

import argparse
import csv
import hashlib
import io
import re
from contextlib import ExitStack
from pathlib import Path

import yaml

from trait_yaml import YAML_ERRORS, YAML_LOADER

import grounding_registry_layout as layout
from adhoc.tigrfams_record_receipts import plan_receipts, preserve_binding_preimage
from ground_uniprot_examples import _install_promotion_transaction
from record_io import ncbifam_writer_lock
from seed_ncbifam import TIGRFAMS_ATTRIBUTION, TIGRFAMS_LICENSE, is_tigrfams_member, member_terms
from yaml_emit import yaml_escape

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_SHA256 = "972f910ac7c54c6373e286c0d96dee71f643f9abd576a019bcb05ec7f5834b7b"
OLD_LICENSE = "license: US Government public domain"
NEW_LICENSE = f"license: {TIGRFAMS_LICENSE}"
CREDIT = f"source_attribution: {yaml_escape(TIGRFAMS_ATTRIBUTION)}"


def historical_rows(tsv: Path):
    snapshot = tsv.read_bytes()
    if hashlib.sha256(snapshot).hexdigest() != SNAPSHOT_SHA256:
        raise ValueError("Expected the original PTM import table, SHA-256 " + SNAPSHOT_SHA256)
    with io.StringIO(snapshot.decode("utf-8"), newline="") as stream:
        rows = csv.DictReader(stream, delimiter="\t", quoting=csv.QUOTE_NONE)
        yield from rows


def historical_accessions(tsv: Path) -> set[str]:
    return {r["#ncbi_accession"].split(".")[0] for r in historical_rows(tsv)
            if is_tigrfams_member(r["#ncbi_accession"], r["source"])}


def historical_pfam_terms(tsv: Path) -> dict[str, tuple[str, str]]:
    members = {}
    for row in historical_rows(tsv):
        if row["source"] != "EBI-EMBL":
            continue
        accession = row["#ncbi_accession"].split(".")[0]
        license_tag, attribution = member_terms(accession, row["source"], row["source_identifier"])
        if license_tag != "CC0-1.0" or not attribution or accession in members:
            raise ValueError(f"Ambiguous historical Pfam source for {accession}")
        members[accession] = (f"license: {license_tag}", f"source_attribution: {yaml_escape(attribution)}")
    return members


def prior_license_lines(new_license: str) -> tuple[str, ...]:
    """Only Pfam was also emitted without a note under its correct license."""
    if new_license == "license: CC0-1.0":
        return OLD_LICENSE, new_license
    return (OLD_LICENSE,)


def corrected(text: str, new_license: str = NEW_LICENSE, credit: str = CREDIT) -> str:
    licenses = re.findall(r"^license:.*$", text, re.MULTILINE)
    credits = re.findall(r"^source_attribution:.*$", text, re.MULTILINE)
    if new_license == "license: CC0-1.0":
        # A quoted key or YAML merge can supply an existing curator credit
        # without a literal source_attribution: line. Never write over it.
        document = yaml.compose(text, Loader=YAML_LOADER)
        keys = [key.value for key, _ in document.value] if isinstance(document, yaml.MappingNode) else []
        if ("<<" in keys or keys.count("license") != len(licenses)
                or keys.count("source_attribution") != len(credits)):
            raise ValueError("Unexpected license or attribution. Inspect this record individually.")
    if licenses == [new_license] and credits == [credit]:
        return text
    if len(licenses) != 1 or licenses[0] not in prior_license_lines(new_license) or credits:
        raise ValueError("Unexpected license or attribution. Inspect this record individually.")
    return re.sub(r"^" + re.escape(licenses[0]) + r"$",
                  lambda _: f"{new_license}\n{credit}", text, flags=re.MULTILINE)


def primary_accession(lines, path: Path) -> str:
    match = next((re.fullmatch(r"identifier: NCBIfam:([A-Za-z0-9]+)\s*", line)
                  for line in lines if line.startswith("identifier:")), None)
    if match is None:
        raise ValueError(f"Unrecognized primary identifier in {path}")
    return match[1]


def inventory(traits: Path, members: set[str]) -> dict[str, Path]:
    paths = {}
    for path in traits.glob("*/*/ncbifam/*.yaml"):
        with path.open(encoding="utf-8") as stream:
            accession = primary_accession(stream, path)
        if accession in members:
            if accession in paths:
                raise ValueError(f"Duplicate primary identifier {accession} in {path}")
            paths[accession] = path
    missing = members - paths.keys()
    if missing:
        raise ValueError(f"Missing canonical records for {sorted(missing)}")
    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pgap-tsv", type=Path, default=ROOT / "data/raw/ncbifam/hmm_PGAP.tsv")
    parser.add_argument("--cohort", choices=("tigrfams", "pfam"), default="tigrfams")
    parser.add_argument("--accession", help="Limit the repair or report to one member accession")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true", help="Exit nonzero if repairs are pending")
    mode.add_argument("--list", action="store_true", help="Write accession and path as TSV")
    args = parser.parse_args()
    try:
        terms = (historical_pfam_terms(args.pgap_tsv) if args.cohort == "pfam" else
                 dict.fromkeys(historical_accessions(args.pgap_tsv), (NEW_LICENSE, CREDIT)))
        paths = inventory(ROOT / "data/traits", set(terms))
        if args.accession:
            if args.accession not in paths:
                raise ValueError(f"No historical {args.cohort} record for {args.accession}")
            paths = {args.accession: paths[args.accession]}
        if args.list:
            for accession, path in sorted(paths.items()):
                print(f"NCBIfam:{accession}\t{path.relative_to(ROOT)}")
            return 0
        with ExitStack() as locks:
            if args.apply:
                locks.enter_context(layout.registry_lock(ROOT / "data/grounding"))
                for directory in sorted({path.parent for path in paths.values()}):
                    locks.enter_context(ncbifam_writer_lock(directory))
            records = {}
            changes = {}
            for accession, path in sorted(paths.items()):
                live = path.read_bytes().decode("utf-8")
                if primary_accession(io.StringIO(live), path) != accession:
                    raise ValueError(f"{path}: primary identifier changed after inventory")
                try:
                    new_license, credit = terms[accession]
                    new = corrected(live, new_license, credit)
                except ValueError as error:
                    raise ValueError(f"{path}: {error}") from error
                # Before installation the observed input is the only possible
                # preimage. After installation an outstanding receipt can identify
                # either of the historical Pfam labels, with all other bytes fixed.
                originals = (live,)
                if live == new:
                    installed = "^" + re.escape(new_license + "\n" + credit) + "$"
                    originals = tuple(re.sub(installed, label, new, flags=re.MULTILINE)
                                      for label in prior_license_lines(new_license))
                relative = path.relative_to(ROOT).as_posix()
                records[relative] = (f"NCBIfam:{accession}", live, originals, new)
                if new != live:
                    changes[path] = new
            coverage_path = ROOT / "data/cross_mech/coverage.json"
            coverage_before = coverage_path.read_bytes()
            receipts, coverage_count, binding_count = plan_receipts(ROOT, records)
            if args.apply:
                for relative, (_, live, _, _) in records.items():
                    if (ROOT / relative).read_bytes() != live.encode("utf-8"):
                        raise ValueError(f"Record changed after preflight: {relative}")
                if coverage_path.read_bytes() != coverage_before:
                    raise ValueError("Cross-Mech coverage changed during the repair")
                expected = {path: records[path.relative_to(ROOT).as_posix()][1].encode("utf-8")
                            for path in changes}
                bindings = ROOT / "data/grounding/qualified_record_bindings.jsonl.d"
                if bindings in receipts:
                    preserve_binding_preimage(ROOT, bindings)
                if changes or receipts:
                    _install_promotion_transaction(list(receipts.items()), changes, expected_traits=expected)
        print(f"{len(paths)} historical records checked; {len(changes)} record(s), "
              f"{coverage_count} coverage pin(s), and {binding_count} grounding binding(s) "
              f"{'corrected' if args.apply else 'requiring correction'}.")
        if not binding_count and ROOT / "data/grounding/qualified_record_bindings.jsonl.d" in receipts:
            print("Binding registry manifest " + ("corrected." if args.apply else "requires correction."))
        return int(args.check and bool(changes or receipts))
    except (OSError, ValueError, *YAML_ERRORS) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
