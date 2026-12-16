"""Check the SCOPe plastocyanin control for the PTM sequence-example pilot, 2026-12-15.

Read five private captures and pinned PTM Git objects. Print a private, staged
ProteinReference with the interval checks. This is neither a provider fetch
receipt nor an authorized mapping for the production resolver.
"""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_ecod_sifts_candidates import NativePosition, load_sifts_xml  # noqa: E402
from fetch_uniprot_registry import Target, _entry_reference  # noqa: E402
from ground_uniprot_examples import _merge_protein_reference_rows, _value_digest  # noqa: E402

REVISION = "cea11f28935441673d4ded0276fc82e978914f44"
TRAIT = "data/traits/structure/domain/scope/plastocyanin-sunid49507.yaml"
REGISTRY = "data/grounding/protein_registry.jsonl"
CLA = "dir.cla.scope.2.08-stable.txt"
XML = "1plc.xml.gz"
PROTEIN = "UniProtKB:P00299"
RELEASE = "2026_04"
SEQUENCE_SHA256 = "b5cee28fcb9fa63efbe49ab70e6e75513ff71fa589af13c13b9ca0ea8ec9fc60"
PINS = {
    TRAIT: "19ed531cc811e36da289a262873a42be4241d9d95be217babb4c3e469a420b5c",
    REGISTRY: "beca7bd5768ef4727a42bb0e33eeb288dfc835feb00a44041bb2196a96f3d4db",
    CLA: "979eceafbc2cb8c50a6549d156d888478a43003e8f9e21e1940d11bcf3d728ca",
    XML: "f0750eacb3534995acc5209dbaf26d2ccab00f7c0b5d2deea398a3516a54d292",
    "P00299.json": "ba4a85e95f2ec16013d258d2fd13659a9d512484de03b55db96856ad7d715281",
    "P00299.headers": "7a042afc2c7cc7bbcc30cf67cdd21b66274e84567195218f7926b617627b17b0",
    "P00299-2026_03.fasta": "109710b5ae774b3be982815b3cd0f19c00802131880b75e60faf7b8f84d1268e",
}


def pinned(source, name):
    if name in (TRAIT, REGISTRY):
        raw = subprocess.check_output(
            ["git", "--no-replace-objects", "cat-file", "blob", f"{REVISION}:{name}"], cwd=ROOT
        )
    else:
        raw = (source / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != PINS[name]:
        raise ValueError(f"capture digest mismatch for {name}")
    return raw


def protein_reference(source):
    headers = pinned(source, "P00299.headers").decode("ascii").lower().splitlines()
    if f"x-uniprot-release: {RELEASE}" not in headers or not headers[0].startswith("http/2 200"):
        raise ValueError("wrong UniProt response or release")
    target = Target(PROTEIN, "P00299", (), 168, SEQUENCE_SHA256, RELEASE)
    reference, errors = _entry_reference(json.loads(pinned(source, "P00299.json")), target, RELEASE)
    if errors or not reference or reference["reviewed"] is not True or reference["sequence_version"] != 2:
        raise ValueError(f"expected reviewed P00299 SV2: {errors}")
    header, *lines = pinned(source, "P00299-2026_03.fasta").decode("ascii").splitlines()
    if (header.split()[0] != ">sp|P00299|PLAS1_POPNI" or not {"OX=3691", "SV=2"} <= set(header.split())
            or reference["taxon_id"] != "NCBITaxon:3691" or "".join(lines) != reference["sequence"]):
        raise ValueError("precursor differs between Swiss-Prot 2026_03 and UniProt 2026_04")
    return reference


def check_chain(entry, sequence):
    """Match each observed author position to the full precursor, including both amino acid calls."""
    if (entry.pdb_id, entry.pdb_version, entry.uniprot_release, len(entry.residues)) != ("1plc", "49.26", RELEASE, 99):
        raise ValueError("expected 99 residues in the archived 1PLC entry")
    for i, res in enumerate(entry.residues, 1):
        if (res.chain != "A" or res.native != NativePosition(i) or res.pdbe_position != i
                or res.ambiguous or res.not_observed or res.uniprot_accession != "P00299"
                or res.uniprot_position != i + 69 or res.pdb_amino_acid != sequence[i + 68]
                or res.uniprot_amino_acid != sequence[i + 68]):
            raise ValueError(f"unexpected residue at 1PLC A {i}")


def replay(source):
    trait = yaml.safe_load(pinned(source, TRAIT))
    if (trait["identifier"] != "SCOP:49507" or trait["trait_category"] != "STRUCT_DOMAIN"
            or trait.get("canonical_examples") or "SCOP:b.6.1.1" not in trait["xrefs"]):
        raise ValueError("expected the empty plastocyanin domain")
    assignment = pinned(source, CLA).splitlines()[74064].decode("ascii").split("\t")
    if assignment != ["d1plca_", "1plc", "A:", "b.6.1.1", "22846",
                      "cl=48724,cf=49502,sf=49503,fa=49504,dm=49507,sp=49508,px=22846"]:
        raise ValueError("SCOPe 2.08 chain assignment differs")
    ref = protein_reference(source)
    entry = load_sifts_xml(source / XML, expected_sha256=PINS[XML])
    check_chain(entry, ref["sequence"])
    existing = {}
    for line in pinned(source, REGISTRY).splitlines():
        row = json.loads(line)
        if row["protein_id"] in existing:
            raise ValueError("duplicate registry identity")
        existing[row["protein_id"]] = row
    if PROTEIN in existing:
        raise ValueError("expected an unregistered precursor")
    merged = _merge_protein_reference_rows(existing, {PROTEIN: ref}, [])
    if merged.get(PROTEIN) != ref or len(merged) != len(existing) + 1:
        raise ValueError("in-memory reference addition failed")
    return {
        "status": "PRIVATE_REFERENCE_ONLY", "revision": REVISION, "input_sha256": PINS,
        "reference": ref, "reference_sha256": _value_digest(ref), "registry_delta_in_memory": 1,
        "trait_id": trait["identifier"], "scope_release": "2.08", "scope_assignment": assignment,
        "sifts_date": entry.entry_date, "sifts_uniprot": entry.uniprot_release,
        "pdb_id": entry.pdb_id, "pdb_chain": "A", "pdb_interval": [1, 99],
        "precursor_interval": [70, 168], "observed_residues": len(entry.residues),
        "full_precursor_matches_2026_03": True, "canonical_examples_added": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    print(json.dumps(replay(parser.parse_args().source), sort_keys=True, indent=2))
