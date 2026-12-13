"""Replay the named plant legacy sequence-link pilots for the #1569 plan (2026-12-12).

Read the retained ten-organism profile matrix, release 2026_03 Swiss-Prot DAT,
installed registry and selected trait YAML. Emit a JSON receipt. Optional
--link installs only the checked snapshot on one named legacy example.
"""

import argparse
from datetime import date, datetime
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from seed_uniprot import parse_flatfile  # noqa: E402
from record_io import write_validated_record  # noqa: E402
from validate_uniprot_grounding import validate_protein_reference  # noqa: E402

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


def check_file(path, expected):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    require(digest.hexdigest() == expected, f"unexpected input checksum for {path.name}")


def selected_row(path, key, protein):
    with path.open("rb") as stream:
        matches = [(number, raw) for number, raw in enumerate(stream, 1)
                   if protein.encode() in raw and json.loads(raw)[key] == protein]
    require(len(matches) == 1, f"expected one {protein} row in {path.name}")
    number, raw = matches[0]
    return json.loads(raw), number, hashlib.sha256(raw).hexdigest()


def release_entry(path, accession):
    check_file(path, DAT_HASH)
    # Accession and end-of-record lines are anchored within each DAT record.
    ac_line = f"\nAC   {accession};".encode()
    with gzip.open(path, "rb") as stream:
        pending = b""
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            *complete, pending = (pending + block).split(b"\n//\n")
            for raw in complete:
                if ac_line in raw:
                    return raw.decode("utf-8")
    raise ValueError("primary accession absent from pinned Swiss-Prot DAT")


def verify(record, path, state, reference, profile, entry, version_date):
    trait = record["identifier"]
    protein = reference["protein_id"]
    require(PILOTS.get(trait) == (protein, path.resolve()), f"unsupported pilot {trait} / {protein} / {path}")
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
    require(trait in example["family_classifications"] and trait in profile["traits"]
            and trait in entry.family_curies, f"{trait}: membership missing from a source")
    require(version_date <= date.fromisoformat(example["fetched_at"]) <= RELEASE_DATE,
            f"{trait}: source date outside the archived sequence version's verified interval")
    for key, profile_key in (("sequence_length", "length"), ("taxon_id", "taxon"),
                             ("taxon_label", "taxon_label"), ("protein_label", "name"), ("reviewed", "reviewed")):
        require(example[key] == profile[profile_key] == reference[key], f"{trait}: mismatched {key}")
    pins = ("uniprot_release", "sequence_sha256", "sequence_version")
    if state == "linked":
        require(all(example.get(k) == reference[k] for k in pins), f"{trait}: incomplete or incorrect pins")
    else:
        require(not any(k in example for k in pins), f"{trait}: expected original accession-only row")
    return {"trait": trait, "profile_source_date": example["fetched_at"], "coordinate_claims": 0,
            "qualification": "LEGACY_UNVERIFIED", "state": state}


def process(path, args, reference, profile, entry, version_date):
    before = path.read_bytes()
    record = yaml.safe_load(before)
    receipt = verify(record, path, args.expect, reference, profile, entry, version_date)
    if args.link:
        protein = reference["protein_id"]
        example = next(e for e in record["canonical_examples"] if e["protein_id"] == protein)
        fields = {key: reference[key] for key in ("uniprot_release", "sequence_version", "sequence_sha256")}
        example.update(fields)
        marker = f"  - protein_id: {protein}\n"
        original = before.decode("utf-8")
        require(original.count(marker) == 1, "ambiguous YAML location")
        changed = original.replace(marker, marker + "".join(f"    {k}: {json.dumps(v)}\n" for k, v in fields.items()))
        require(yaml.safe_load(changed) == record, "edit differs from the verified sequence-link fields")
        write_validated_record(path, changed, expected_bytes=before)
        receipt = verify(yaml.safe_load(path.read_bytes()), path, "linked", reference, profile, entry, version_date)
    return receipt


def main():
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
    proteins = {by_path.get(p.resolve()) for p in args.records}
    if None in proteins or len(proteins) != 1:
        parser.error("select supported pilot records for the same protein")
    protein, = proteins
    accession = protein.removeprefix("UniProtKB:")
    check_file(args.profiles, PROFILE_HASH)
    profile, _, profile_hash = selected_row(args.profiles, "accession", protein)
    reference, line, registry_hash = selected_row(REGISTRY, "protein_id", protein)
    require(not validate_protein_reference(reference, path=REGISTRY, line=line), "invalid registry reference")
    raw = release_entry(args.dat_gz, accession)
    entry, = parse_flatfile(raw)
    require(entry.accession == accession and "Reviewed;" in raw.splitlines()[0]
            and reference["uniprot_release"] == "2026_03" and reference["reviewed"] is True
            and "NCBITaxon:" + entry.taxid == reference["taxon_id"]
            and entry.protein_name == reference["protein_label"]
            and entry.sequence_length == reference["sequence_length"]
            and entry.sequence == reference["sequence"], "registry and Swiss-Prot DAT disagree")
    changed = re.findall(r"^DT   ([\dA-Z-]+), sequence version (\d+)\.$", raw, re.M)
    require(len(changed) == 1 and int(changed[0][1]) == reference["sequence_version"], "sequence version mismatch")
    version_date = datetime.strptime(changed[0][0], "%d-%b-%Y").date()
    records = [process(p, args, reference, profile, entry, version_date) for p in args.records]
    require(len({r["trait"] for r in records}) == len(records), "duplicate trait input")
    print(json.dumps(legacy_receipt(reference, version_date, profile_hash, registry_hash, records), indent=2))


def legacy_receipt(reference, version_date, profile_hash, registry_hash, records):
    return {"protein_id": reference["protein_id"], "release": "2026_03", "dat_gz_sha256": DAT_HASH,
            "profile_matrix_sha256": PROFILE_HASH, "profile_row_sha256": profile_hash,
            "registry_row_sha256": registry_hash, "sequence_sha256": reference["sequence_sha256"],
            "taxon": reference["taxon_id"], "sequence_length": reference["sequence_length"],
            "sequence_version": reference["sequence_version"], "sequence_version_date": str(version_date),
            "release_date": str(RELEASE_DATE), "records": records}


if __name__ == "__main__":
    main()
