"""Find plant leads for the #1840 Pfam expansion, 2026-12-19.

Read the frozen Swiss-Prot 2026_03 DAT, panel accession ledger from 2026_04
and immutable PTM traits. Emit private candidate JSON on stdout. Cross-references
only select models, never generate ISA records or alignment coordinates.
"""

import argparse
from collections import defaultdict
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
from adhoc.scan_plant_panel import MANIFEST, accession_rows, eligible, sha  # noqa: E402
from pfam_isa_inputs import _git_blob  # noqa: E402

BASE = "7cc0f5e2c50bea92e759ed72f595c241a2f3d076"
DAT = "c87208822a56e8ae0d6bf5072c287b35e42a8b9f25e8bd771389abc5b7a29c38"
PLANT = re.compile(
    rb"chloroplast|plastid|thylakoid|photosynth|photosystem|chlorophyll|phytochrome|"
    rb"carotene|carotenoid|starch|zein|seed|flower|floral|photoperiod|meristem|"
    rb"leaf|shoot|root|circadian|auxin|greening|pollen|gametophyte|cotyledon|"
    rb"petal|anther|fruit|gibberellin|flavonoid|anthocyanin|vernalization", re.I,
)


def entries(raw):
    tail = b""
    with gzip.open(io.BytesIO(raw), "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            *complete, tail = (tail + block).split(b"\n//\n")
            yield from complete
    if tail:
        raise ValueError("unterminated Swiss-Prot record")


def leads(records, selected):
    by_protein = {}
    for record in records:
        if b"\nOC   Eukaryota; Viridiplantae;" not in record or b"\nDR   Pfam; " not in record:
            continue
        annotations, _, sequence = record.partition(b"\nSQ   ")
        profiles = set(re.findall(rb"^DR   Pfam; (PF\d{5});", annotations, re.M))
        if selected:
            profiles &= selected
        description = b" ".join(re.findall(rb"^DE   (.*)$", annotations, re.M))
        if not profiles or not PLANT.search(description) or b"Flags: Fragment" in description:
            continue
        pid = "UniProtKB:" + annotations.partition(b"\nAC   ")[2].partition(b";")[0].decode("ascii")
        version, = re.findall(rb"^DT   \S+, sequence version (\d+)\.$", annotations, re.M)
        taxon, = re.findall(rb"^OX   NCBI_TaxID=(\d+)\b", annotations, re.M)
        residues = b"".join(sequence.partition(b"\n")[2].split())
        if (pid in by_protein or b" Reviewed;" not in record.split(b"\n", 1)[0]
                or not re.fullmatch(b"[A-Z]+", residues)):
            raise ValueError(f"invalid Swiss-Prot record {pid}")
        by_protein[pid] = (profiles, taxon.decode(), version.decode(), len(residues), sha(residues))
    return by_protein


def reconcile(old, rows):
    result = defaultdict(list)
    for row in rows:
        pid = row["protein_id"]
        if pid not in old or not eligible(row) or row["fragment"] != "0" or row["representative_id"] != pid:
            continue
        profiles, taxon, version, length, checksum = old[pid]
        if (row["taxon_id"], row["sequence_version"], row["length"], row["sequence_sha256"]) != (
            "NCBITaxon:" + taxon, version, str(length), checksum
        ):
            continue
        for profile in profiles:
            result[profile.decode()].append(pid)
    return result


def git(*args, data=None):
    return subprocess.check_output(["git", "--no-replace-objects", *args], input=data, cwd=ROOT)


def traits(ids):
    """Read only the candidate blobs, including from a sparse checkout."""
    paths = git("ls-tree", "-r", "--name-only", BASE, "--", "data/traits/sequence").decode().splitlines()
    names = {}
    for path in paths:
        match = re.fullmatch(r"data/traits/sequence/(family|domain)/pfam/[^/]+-(pf\d{5})\.yaml", path)
        if match and match[2].upper() in ids:
            key = match[2].upper()
            if key in names:
                raise ValueError(f"duplicate trait path for {key}")
            names[key] = path
    request = "".join(f"{BASE}:{path}\n" for path in names.values())
    response = io.BytesIO(git("cat-file", "--batch", data=request.encode()))
    for key, path in names.items():
        _, kind, size = response.readline().split()
        raw = response.read(int(size))
        if kind != b"blob" or response.read(1) != b"\n":
            raise ValueError(f"invalid Git response for {path}")
        if b"canonical_examples:" in raw and b"EXACT_SYNONYM" not in raw:
            continue
        trait = yaml.safe_load(raw)
        if trait["identifier"] != "Pfam:" + key:
            raise ValueError(f"mismatched identifier in {path}")
        if not trait.get("canonical_examples"):
            names_for_trait = [s["synonym_text"] for s in trait.get("synonyms", [])
                               if s["synonym_type"] == "EXACT_SYNONYM"]
            if names_for_trait:
                yield key, {"path": path, "label": trait["label"], "names": names_for_trait, "sha256": sha(raw)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dat", type=Path, required=True)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--only", action="append", help="inspect a specific accession, including past controls")
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    raw = args.dat.read_bytes()
    manifest = (args.panel / "manifest.json").read_bytes()
    if sha(raw) != DAT or sha(manifest) != MANIFEST:
        raise ValueError("expected the frozen source and panel")
    checksum = json.loads(manifest)["sha256"]["accessions.tsv"]
    ledger = args.panel / "accessions.tsv"
    prior = yaml.safe_load(_git_blob(ROOT, BASE, "src/proteintraitsmech/schema/isa_occurrence.yaml"))
    exclude = {k.split(":")[1] for k in prior["enums"]["PfamPilotTrait"]["permissible_values"]}
    if args.plan:
        if sha(ledger.read_bytes()) != checksum:
            raise ValueError("unexpected panel metadata")
        print(json.dumps({"base": BASE, "excluded": sorted(exclude), "only": args.only}))
        return
    old = leads(entries(raw), {p.encode() for p in args.only or ()})
    matches = reconcile(old, accession_rows(ledger, checksum))
    wanted = set(matches) if args.only else matches.keys() - exclude
    batch = {acc: dict(metadata, proteins=sorted(matches[acc])) for acc, metadata in traits(wanted)}
    if args.only and batch.keys() != set(args.only):
        raise ValueError(f"unavailable or ineligible: {sorted(set(args.only) - batch.keys())}")
    print(json.dumps({"revision": BASE, "dat_sha256": DAT, "panel_sha256": MANIFEST,
                      "candidates": batch}, sort_keys=True))


if __name__ == "__main__":
    main()
