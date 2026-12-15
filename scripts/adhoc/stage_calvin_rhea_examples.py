"""Stage four Arabidopsis Calvin-cycle protein/reaction candidates (2026-12-15).

Read the release-2026_03 DAT/FASTA, production registry and four Rhea records at
the #1628 baseline; write a JSON discovery receipt to stdout for the scale pilot.
"""

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

from verify_plant_carbon_evidence import (
    HASHES, RELEASE, canonical_fasta, check, dat_entries, index_jsonl_stream,
)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from seed_uniprot import parse_flatfile  # noqa: E402
from uniprot_membership_snapshot import SWISSPROT_ENTRY_TYPE, fact_evidence_failure  # noqa: E402

BASE = "16a6d533cb14575df83f758ab80e5e9608abdad5"
DIR = "data/traits/function/enzymatic_activity/rhea"
PANEL = {
    "23124": ("O03042", "2-2r-3-phosphoglycerate-2-h-d-ribulose-1-5-bisphosphate-co2-h2o"),
    "19365": ("P25697", "d-ribulose-5-phosphate-atp-d-ribulose-1-5-bisphosphate-adp-h"),
    "17461": ("P46283", "d-sedoheptulose-1-7-bisphosphate-h2o-d-sedoheptulose-7-phosphate-phosp"),
    "11064": ("P25851", "beta-d-fructose-1-6-bisphosphate-h2o-beta-d-fructose-6-phosphate-phosp"),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def original_blob(repo, revision, path):
    return subprocess.check_output(["git", "--no-replace-objects", "cat-file", "blob",
                                    f"{revision}:{path}"], cwd=repo)


# The separately dated selector imports this name for the pinned trait YAML.
historical_trait_bytes = original_blob


def historical_registry(repo, revision, proteins, expected):
    path = "data/grounding/protein_registry.jsonl"
    raw = original_blob(repo, revision, path)
    check(digest(raw) == expected, f"{path}: input hash differs")
    return index_jsonl_stream(io.BytesIO(raw), "protein_id", proteins, path)


def reaction_evidence(block, reaction_id):
    """Read only the direct reaction's Xref and Evidence fields from its own block."""
    block = re.sub(r"(?<=-)\n\s*", "", block)
    fields = {}
    for field in " ".join(block.split()).removesuffix(";").split(";"):
        key, sep, value = field.strip().partition("=")
        check(key, "empty field in catalytic-activity clause")
        if key in {"PhysiologicalDirection", "Note"}:
            check(sep and value.strip(), "malformed scoped catalytic-activity field")
            break
        if not fields and key != "Reaction":
            return None  # No unscoped primary reaction (e.g. an isoform clause).
        check(sep and key in {"Reaction", "EC", "Xref", "Evidence"}, "unparsed reaction field")
        check(key not in fields, f"duplicate {key} in catalytic-activity clause")
        fields[key] = value
    xrefs = [value.strip() for value in fields.get("Xref", "").split(",")]
    if f"Rhea:{reaction_id}" not in xrefs:
        return None
    check(bool(fields.get("Reaction")), "missing reaction equation")
    evidences = []
    if "Evidence" in fields:
        evidence = re.fullmatch(r"\{([^{}]+)\}", fields["Evidence"])
        check(evidence, "unparsed reaction evidence")
        for item in evidence[1].split(","):
            code, _, source = item.strip().partition("|")
            check(re.fullmatch(r"ECO:[0-9]{7}", code), "malformed reaction ECO code")
            evidences.append({"evidenceCode": code, "source": source})
    return {
        "equation": fields["Reaction"], "ec": fields.get("EC"), "evidence": evidences,
        "evidence_policy_failure": fact_evidence_failure({
            "database": "Rhea", "uniprot_entry_type": SWISSPROT_ENTRY_TYPE,
            "database_cross_reference": {"evidences": evidences},
        }),
    }


def stage(reaction, accession, slug, dat, fasta, registry):
    protein = f"UniProtKB:{accession}"
    trait = f"RHEA:{reaction}"
    path = f"{DIR}/{slug}-rhea{reaction}.yaml"
    raw_trait = historical_trait_bytes(ROOT, BASE, path)
    record = yaml.safe_load(raw_trait)
    check(record["identifier"] == trait and record["definition_source"] == "Rhea",
          f"{path}: wrong source or trait")
    examples = record.get("canonical_examples", [])
    check(isinstance(examples, list) and not examples, f"{trait}: expected an empty list")
    raw = dat[protein]
    text = raw.decode("utf-8")
    entry, = parse_flatfile(text)
    sequence, version = fasta[protein]
    dat_versions = re.findall(r"^DT   [^\n]+, sequence version (\d+)\.$", text, re.M)
    check(entry.accession == accession and entry.taxid == "3702" and " Reviewed;" in text.splitlines()[0]
          and not re.search(r"^DE   Flags:.*\bFragments?\b", text, re.M),
          f"{protein}: unexpected primary accession, taxon or review status")
    check(entry.sequence == sequence and len(sequence) == entry.sequence_length
          and re.fullmatch(r"[A-Z]+", sequence) and dat_versions == [str(version)],
          f"{protein}: DAT and FASTA sequence/version mismatch")
    region = entry.cc_blocks.get("CATALYTIC ACTIVITY", [])
    matches = [evidence for block in region if (evidence := reaction_evidence(block, trait)) is not None]
    reference = registry.get(protein)
    sequence_hash = digest(sequence.encode("ascii"))
    if reference:
        row = reference[0]
        check(row["uniprot_release"] == RELEASE and row["reviewed"] is True and
              row["taxon_id"] == "NCBITaxon:3702" and row["sequence_version"] == version and
              row["sequence"] == sequence and row["sequence_sha256"] == sequence_hash and
              row["sequence_length"] == len(sequence), f"{protein}: registry identity mismatch")
    holds = []
    if len(matches) != 1:
        holds.append("expected_exactly_one_direct_reaction_block")
    elif matches[0]["evidence_policy_failure"]:
        holds.append(matches[0]["evidence_policy_failure"])
    if not reference:
        holds.append("missing_registry_reference")
    return {
        "trait": trait, "trait_path": path, "trait_sha256": digest(raw_trait),
        "protein": protein, "taxon": "NCBITaxon:3702", "reviewed": True, "scope": "WHOLE_PROTEIN",
        "sequence_version": version, "length": len(sequence), "sequence_sha256": sequence_hash,
        "dat_record_sha256": digest(raw), "registry_row_sha256": reference[2] if reference else None,
        "matches": matches, "holds": holds,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dat", type=Path, required=True)
    parser.add_argument("--fasta", type=Path, required=True)
    parser.add_argument("--panel", action="store_true", help="include the three additional Calvin-cycle enzymes")
    args = parser.parse_args()
    reactions = PANEL if args.panel else {"23124": PANEL["23124"]}
    proteins = {f"UniProtKB:{accession}" for accession, _ in reactions.values()}
    dat = dat_entries(args.dat, proteins, HASHES["dat"])
    fasta = canonical_fasta(args.fasta, proteins, HASHES["fasta"])
    check(set(dat) == set(fasta) == proteins, "incomplete primary accession coverage")
    registry = historical_registry(ROOT, BASE, proteins, HASHES["registry"])
    rows = [stage(reaction, accession, slug, dat, fasta, registry)
            for reaction, (accession, slug) in reactions.items()]
    print(json.dumps({
        "status": "DISCOVERY_ONLY", "trait_revision": BASE, "uniprot_release": RELEASE,
        "input_sha256": {key: HASHES[key] for key in ("dat", "fasta", "registry")},
        "rows": rows,
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
