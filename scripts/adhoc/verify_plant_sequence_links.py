"""Replay the named plant legacy sequence-link pilots for the #1569 plan (2026-12-12).

Read the retained ten-organism profile matrix, release 2026_03 Swiss-Prot DAT,
installed registry and selected trait YAML. Emit a JSON receipt. Optional
--link installs only the checked snapshot on one named legacy example.
"""

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from plant_registry_link_apply import PIN_FIELDS, apply_eligible, has_membership  # noqa: E402

REGISTRY = ROOT / "data/grounding/protein_registry.jsonl"
DAT_HASH = "c87208822a56e8ae0d6bf5072c287b35e42a8b9f25e8bd771389abc5b7a29c38"
PROFILE_HASH = "9a713d7c6619d976a564bd3325e97e8b298261fbaa13a9be84a96b5093930bbf"
RELEASE_DATE = date(2026, 9, 2)
SUPERFAMILIES = ROOT / "data/traits/sequence/homologous_superfamily/interpro"
PILOTS = {
    "InterPro:IPR024680": ("UniProtKB:P10795", ROOT / "data/traits/sequence/domain/interpro/"
                           "ribulose-1-5-bisphosphate-carboxylase-small-subunit-n-terminal-ipr024680.yaml"),
    "InterPro:IPR036385": ("UniProtKB:P10795", SUPERFAMILIES /
                           "ribulose-bisphosphate-carboxylase-small-subunit-superfamily-ipr036385.yaml"),
    "InterPro:IPR036099": ("UniProtKB:P56775", SUPERFAMILIES / "cytochrome-b6-f-complex-subunit-5-superfamily-ipr036099.yaml"),
    "InterPro:IPR036062": ("UniProtKB:P56769", SUPERFAMILIES / "photosystem-i-psaj-reaction-centre-subunit-ix-superfamily-ipr036062.yaml"),
    "InterPro:IPR037271": ("UniProtKB:P62100", SUPERFAMILIES / "photosystem-ii-psbi-superfamily-ipr037271.yaml"),
    "InterPro:IPR037267": ("UniProtKB:P56781", SUPERFAMILIES / "photosystem-ii-psbj-superfamily-ipr037267.yaml"),
    "InterPro:IPR036863": ("UniProtKB:P56780", SUPERFAMILIES / "photosystem-ii-reaction-centre-protein-h-superfamily-ipr036863.yaml"),
}


def require(value, message):
    if not value:
        raise ValueError(message)


def pilot_path(path):
    """Bind the checked filename to the exact path that would be replaced."""
    absolute = path.absolute()
    require(absolute == path.resolve() and absolute.is_file(), f"expected a regular pilot path: {path}")
    return absolute


def verify(record, path, state, reference, profile, entry, version_date):
    trait = record["identifier"]
    protein = reference["protein_id"]
    require(PILOTS.get(trait) == (protein, pilot_path(path)), f"unsupported pilot {trait} / {protein} / {path}")
    return verify_example(record, state, reference, profile, entry, version_date)


def verify_example(record, state, reference, profile, entry, version_date):
    """Verify the original association on a selected trait and exact protein."""
    trait = record["identifier"]
    protein = reference["protein_id"]
    matches = [e for e in record["canonical_examples"] if e["protein_id"] == protein]
    require(len(matches) == 1, f"{trait}: expected one example for {protein}")
    example = matches[0]
    require(example.get("qualification_status", "LEGACY_UNVERIFIED") == "LEGACY_UNVERIFIED"
            and example.get("source") == "SWISSPROT_PROFILE", f"{trait}: unexpected status or source")
    require(not any(k in example for k in ("trait_occurrences", "features", "sequence")),
            f"{trait}: this pilot only covers examples with no coordinate assertions or inline sequence")
    require(all(has_membership(values, trait) for values in (
        example.get("family_classifications"), profile.get("traits"), entry.family_curies,
    )), f"{trait}: membership missing from a source")
    require(version_date <= date.fromisoformat(example["fetched_at"]) <= RELEASE_DATE,
            f"{trait}: source date outside the archived sequence version's verified interval")
    for key, profile_key in (("sequence_length", "length"), ("taxon_id", "taxon"),
                             ("taxon_label", "taxon_label"), ("protein_label", "name"), ("reviewed", "reviewed")):
        require(type(example[key]) is type(profile[profile_key]) is type(reference[key])
                and example[key] == profile[profile_key] == reference[key], f"{trait}: mismatched {key}")
    if state == "linked":
        require(all(type(example.get(k)) is type(reference[k]) and example[k] == reference[k]
                    for k in PIN_FIELDS), f"{trait}: incomplete or incorrect pins")
    else:
        require(not any(k in example for k in PIN_FIELDS), f"{trait}: expected original accession-only row")
    return {"trait": trait, "profile_source_date": example["fetched_at"], "coordinate_claims": 0,
            "qualification": "LEGACY_UNVERIFIED", "state": state}


def process(path, args, reference, profile, entry, version_date):
    path = pilot_path(path)
    before = path.read_bytes()
    record = yaml.safe_load(before)
    receipt = verify(record, path, args.expect, reference, profile, entry, version_date)
    if args.link:
        apply_eligible([{
            "status": "eligible", "trait_id": record["identifier"], "protein_id": reference["protein_id"],
            "record_path": str(path.relative_to(ROOT)), "record_sha256": hashlib.sha256(before).hexdigest(),
            "pins": {k: reference[k] for k in PIN_FIELDS},
        }], ROOT)
        receipt = verify(yaml.safe_load(path.read_bytes()), path, "linked", reference, profile, entry, version_date)
    return receipt


def main():
    # The index imports this module's immutable release pins.
    from plant_registry_source_index import load_sources

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profiles", type=Path, required=True)
    parser.add_argument("--dat-gz", type=Path, required=True)
    parser.add_argument("--expect", choices=("unlinked", "linked"), required=True)
    parser.add_argument("--link", action="store_true", help="install one verified sequence link")
    parser.add_argument("records", type=Path, nargs="+")
    args = parser.parse_args()
    if args.link and (args.expect != "unlinked" or len(args.records) != 1):
        parser.error("--link requires one accession-only record and --expect unlinked")
    by_path = {path: protein for protein, path in PILOTS.values()}
    proteins = {by_path.get(pilot_path(p)) for p in args.records}
    if None in proteins or len(proteins) != 1:
        parser.error("select supported pilot records for the same protein")
    protein, = proteins
    sources, _ = load_sources({protein}, args.profiles, args.dat_gz, REGISTRY)
    source = sources[protein]
    if isinstance(source, str):
        raise ValueError(f"{protein}: {source}")
    records = [process(p, args, source.reference, source.profile, source.entry, source.version_date)
               for p in args.records]
    require(len({r["trait"] for r in records}) == len(records), "duplicate trait input")
    print(json.dumps(legacy_receipt(source.reference, source.version_date, source.profile_row_sha256,
                                   source.registry_row_sha256, records), indent=2))


def legacy_receipt(reference, version_date, profile_hash, registry_hash, records):
    return {"protein_id": reference["protein_id"], "release": "2026_03", "dat_gz_sha256": DAT_HASH,
            "profile_matrix_sha256": PROFILE_HASH, "profile_row_sha256": profile_hash,
            "registry_row_sha256": registry_hash, "sequence_sha256": reference["sequence_sha256"],
            "taxon": reference["taxon_id"], "sequence_length": reference["sequence_length"],
            "sequence_version": reference["sequence_version"], "sequence_version_date": str(version_date),
            "release_date": str(RELEASE_DATE), "records": records}


if __name__ == "__main__":
    main()
