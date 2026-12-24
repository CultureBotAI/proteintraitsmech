"""Preview legacy registry links for the #1569 follow-up, 2026-12-23.

Inputs are the committed PTM records and registry, archived profile JSONL,
Swiss-Prot DAT.gz and canonical FASTA.gz. Emit a private review ledger on stdout.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import io
from itertools import zip_longest
import json
from pathlib import Path
import re
import subprocess

import plant_registry_source_index as sources
from plant_registry_coverage import sequence_backed
from reconcile_plant_registry_batch import read_record
from suggest_canonical_examples import _CLASSIFICATION_PREFIXES, _MAX_CLASSIFICATIONS
from validate_uniprot_grounding import validate_protein_reference
from verify_plant_carbon_evidence import HASHES, canonical_fasta
import verify_plant_sequence_links as pilot

# Restrict this first review to model eukaryotes and ordinary cell components.
TAXA = frozenset(f"NCBITaxon:{n}" for n in (3702, 559292, 6239, 7227, 7955, 9606, 10090, 10116))
LABEL = re.compile(
    r"^(?:probable )?(?:(?:[0-9]+S |mitochondrial |chloroplastic )*ribosomal protein |"
    r"(?:[0-9]+S )?ribosomal subunit protein |histone [Hh][1-4]|actin(?:\b|[-_])|"
    r"tubulin (?:alpha|beta|gamma)|myosin[- ]|kinesin[- ]|collagen alpha[- ]|"
    r"(?:26S )?proteasome |eukaryotic translation initiation factor |"
    r"(?:translation )?elongation factor |spliceosome[- ]|splicing factor |"
    r"nucleoporin |nuclear pore complex protein |succinate dehydrogenase |"
    r"(?:mitochondrial )?ATP synthase |cytochrome c oxidase subunit )", re.I
)
TRAIT = re.compile(r"(?:InterPro:IPR[0-9]{6}|Pfam:PF[0-9]{5})")
FILE = re.compile(r"(?:^|-)(ipr[0-9]{6}|pf[0-9]{5})\.yaml$")
REGISTRY = "data/grounding/protein_registry.jsonl"


def git(*args, data=None):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=pilot.ROOT, input=data)


def registry(raw):
    pilot.require(sha256(raw).hexdigest() == sources.REGISTRY_HASH, "registry snapshot changed")
    result = {}
    for number, line in enumerate(io.BytesIO(raw), 1):
        row = json.loads(line)
        pid = row["protein_id"]
        pilot.require(pid not in result, "duplicate registry accession")
        pilot.require(not validate_protein_reference(row, path=Path(REGISTRY), line=number),
                      f"invalid registry reference on line {number}")
        result[pid] = row, number, sha256(line).hexdigest()
    return result


def associations(refs, profiles):
    selected = {pid for pid, (ref, _, _) in refs.items()
                if ref["reviewed"] is True and ref["taxon_id"] in TAXA
                and ref["uniprot_release"] == "2026_03" and LABEL.search(ref["protein_label"])}
    rows = sources._index_jsonl(profiles, "accession", selected, pilot.PROFILE_HASH)
    links = defaultdict(set)
    for pid, result in rows.items():
        pilot.require(not isinstance(result, str), f"{pid}: ambiguous profile")
        row = result[0]
        if row["taxon"] != refs[pid][0]["taxon_id"] or row["reviewed"] is not True:
            continue
        pilot.require(isinstance(row["traits"], list), f"{pid}: malformed profile memberships")
        for trait in row["traits"]:
            if TRAIT.fullmatch(trait):
                links[trait].add(pid)
    return links, rows


def candidates(revision, links):
    paths = {}
    for line in git("ls-tree", "-r", "--name-only", revision, "--", "data/traits/sequence").decode().splitlines():
        path = Path(line)
        match = FILE.search(path.name)
        if not match or path.parent.name not in ("interpro", "pfam"):
            continue
        provider = "Pfam" if path.parent.name == "pfam" else "InterPro"
        trait = provider + ":" + match[1].upper()
        if trait in links:
            pilot.require(trait not in paths, f"ambiguous record for {trait}")
            paths[trait] = line
    return paths


def read_blobs(revision, paths):
    # Alternate sources so a bounded review includes both even when one is much larger.
    groups = [sorted(t for t in paths if t.startswith(p)) for p in ("InterPro:", "Pfam:")]
    order = [trait for pair in zip_longest(*groups) for trait in pair if trait is not None]
    request = "".join(f"{revision}:{paths[t]}\n" for t in order)
    stream = io.BytesIO(git("cat-file", "--batch", data=request.encode()))
    for trait in order:
        header = stream.readline().split()
        pilot.require(len(header) == 3 and header[1] == b"blob", f"missing trait {trait}")
        raw = stream.read(int(header[2]))
        pilot.require(stream.read(1) == b"\n", "truncated trait data")
        yield trait, paths[trait], raw


def select(blobs, links, references, limit):
    """Choose one exact historical association per previously unbacked trait."""
    choices = []
    for trait, path, raw in blobs:
        record, ids = read_record(raw, allow_absent_examples=True)
        if isinstance(record, str):
            raise ValueError(f"{trait}: {record}")
        pilot.require(record["identifier"] == trait and record["trait_axis"] == "SEQUENCE",
                      f"{trait}: incorrect record identity")
        if sequence_backed(record, path, references):
            continue
        examples = record.get("canonical_examples") or []
        for protein in sorted(ids & links[trait]):
            rows = [e for e in examples if e["protein_id"] == protein]
            if len(rows) != 1 or rows[0].get("source") != "SWISSPROT_PROFILE":
                continue
            choices.append((trait, protein, path, sha256(raw).hexdigest(), record))
            break
        if len(choices) == limit:
            break
    return choices


def classification_evidence(trait, example, profile):
    """Compare the importer output without treating free text as a structured assertion (#1885)."""
    families = sorted(t for t in set(profile["traits"]) if t.partition(":")[0] in _CLASSIFICATION_PREFIXES)
    note = example.get("note")
    return {
        "matches_capped_list": (trait in families[_MAX_CLASSIFICATIONS:]
                                and example.get("family_classifications") == families[:_MAX_CLASSIFICATIONS]),
        "note_names_trait": isinstance(note, str) and f"carrier of {trait} (" in note,
    }


def evaluate(choices, refs, profiles, dat, fasta):
    """Bind the evidence for each selected pair or preserve the specific reason to hold it."""
    rows = []
    for trait, protein, path, record_sha, record in choices:
        taxon = refs[protein][0]["taxon_id"]
        row = {"trait_id": trait, "protein_id": protein, "taxon_id": taxon, "path": path,
               "record_sha256": record_sha, "status": "planned"}
        rows.append(row)
        if dat is None:
            continue
        pilot.require(taxon in TAXA, "unexpected carrier taxon")
        source = sources._resolve(protein, refs[protein], profiles[protein],
                                  dat.get(protein, "missing DAT accession"), taxon=taxon)
        if isinstance(source, str):
            row.update(status="held", reason=source)
            continue
        if fasta.get(protein) != (source.reference["sequence"], source.reference["sequence_version"]):
            row.update(status="held", reason="missing or inconsistent canonical FASTA")
            continue
        example, = [e for e in record["canonical_examples"] if e["protein_id"] == protein]
        memberships = {"historical_example": example.get("family_classifications"),
                       "profile": source.profile.get("traits"), "release": source.entry.family_curies}
        missing = [key for key, values in memberships.items() if not pilot.has_membership(values, trait)]
        if missing:
            row.update(status="held", reason="membership missing", missing_membership=missing)
            if "historical_example" in missing:
                row.update(classification_evidence(trait, example, source.profile))
            continue
        try:
            pilot.verify_example(record, "unlinked", source.reference, source.profile,
                                 source.entry, source.version_date)
        except (KeyError, TypeError, ValueError) as error:
            row.update(status="held", reason=str(error))
            continue
        row.update(status="verified_identity", registry_row_sha256=source.registry_row_sha256,
                   profile_row_sha256=source.profile_row_sha256, dat_row_sha256=source.dat_row_sha256,
                   sequence_sha256=source.reference["sequence_sha256"],
                   sequence_version=source.reference["sequence_version"],
                   uniprot_release=source.reference["uniprot_release"])
    return rows


def preview(revision, profiles, dat_gz, limit, *, fasta_gz=None, trait=None):
    pilot.require(1 <= limit <= 1000, "limit must be between 1 and 1000")
    pilot.require(bool(dat_gz) == bool(fasta_gz), "both DAT and FASTA are required for verification")
    commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    refs = registry(git("cat-file", "blob", f"{commit}:{REGISTRY}"))
    links, profile_rows = associations(refs, profiles)
    paths = candidates(commit, links)
    if trait is not None:
        pilot.require(limit == 1 and trait in paths, "select one known trait for a control")
        paths = {trait: paths[trait]}
    choices = select(read_blobs(commit, paths), links, {p: r[0] for p, r in refs.items()}, limit)
    pilot.require(choices, "no matching accession-only traits")
    proteins = {item[1] for item in choices}
    dat = sources._index_dat(dat_gz, proteins) if dat_gz else None
    taxa = {p: refs[p][0]["taxon_id"] for p in proteins}
    fasta = canonical_fasta(fasta_gz, proteins, HASHES["fasta"], taxa=taxa) if fasta_gz else None
    rows = evaluate(choices, refs, profile_rows, dat, fasta)
    verified = [r for r in rows if r["status"] == "verified_identity"]
    return {"commit": commit, "registry_sha256": sources.REGISTRY_HASH,
            "fasta_gz_sha256": HASHES["fasta"] if fasta_gz else None,
            "profiles_sha256": pilot.PROFILE_HASH, "dat_gz_sha256": pilot.DAT_HASH if dat_gz else None,
            "requested": limit, "selected": len(rows), "counts": dict(Counter(r["status"] for r in rows)),
            "verified_proteins": len({r["protein_id"] for r in verified}),
            "verified_taxa": dict(Counter(r["taxon_id"] for r in verified)), "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--profiles", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--trait", help="restrict a one-record control to a selected trait")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="select candidates without opening the DAT")
    mode.add_argument("--dat-gz", type=Path, help="verify against the retained DAT.gz")
    parser.add_argument("--fasta-gz", type=Path, help="canonical FASTA.gz from the same release")
    args = parser.parse_args()
    if bool(args.dat_gz) != bool(args.fasta_gz):
        parser.error("supply both --dat-gz and --fasta-gz, or only --plan")
    report = preview(args.revision, args.profiles, args.dat_gz, args.limit, fasta_gz=args.fasta_gz, trait=args.trait)
    print(json.dumps(report, sort_keys=True, indent=2))
