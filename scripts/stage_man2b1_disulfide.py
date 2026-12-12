"""Stage the recombinant human MAN2B1 disulfide candidate for issue #1546.

Read the original WHO and EMA PDFs, the archived human UniSave entry, and the
tracked protein reference and trait. Emit a review packet to stdout. Supplying
a completed decision replays the same sources and checks the candidate identity.
"""

from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml
from linkml_runtime.utils.yamlutils import DupCheckYamlLoader

import ground_uniprot_examples as grounding
from fetch_uniprot_registry import RegistryBuildError, _load_json_unique


ROOT = Path(__file__).resolve().parents[1]
TRAIT_PATH = "data/traits/structure/disulfide/disulfide-bond.yaml"
REGISTRY = ROOT / "data/grounding/protein_registry.jsonl"
TRAIT = "proteintraitsmech:DISULFIDE_BOND"
PROTEIN = "UniProtKB:O00754"
WHO_SHA256 = "1bf044f0b7057194c7bfbb92832b6129ccff4505db2c4309735d1f2affce39f3"
EMA_SHA256 = "f2830aaa54e7683631d9d23a954d41f894d5b5e29a6a371322dacf01d83108c8"
UNISAVE_SHA256 = "cdac1489a2b5907de41d7221e6afdfd0af4e4fa24e75d9f3a478d3be76ec49fa"
PRECURSOR_SHA256 = "5bb8a08e43567ae3f6f41578f190d1d224de14c5f7094097ecc267899fddcda5"
MATURE_SHA256 = "a4d8a5472416a3d6f74c8f225bd77291f216616c57629bae48a53030dc8119ca"
MATURE_BRIDGE = (219, 224)
SIGNAL_END = 49


def _pinned_bytes(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"{path}: original file SHA-256 mismatch")
    return data


def _pdf_page(pdf: bytes, page: int) -> str:
    """Extract one page from the exact PDF bytes whose digest was verified."""
    try:
        result = subprocess.run(
            ["pdftotext", "-f", str(page), "-l", str(page), "-layout", "-", "-"],
            input=pdf, capture_output=True, check=True,
        )
    except FileNotFoundError as exc:
        raise ValueError("install Poppler's pdftotext to verify the WHO and EMA originals") from exc
    except subprocess.CalledProcessError as exc:
        diagnostic = " ".join((exc.stderr or b"").decode(errors="replace").split())[:300]
        raise ValueError(f"pdftotext page {page} failed (exit {exc.returncode}): {diagnostic}") from exc
    return result.stdout.decode("utf-8")


def verify_ema(title: str, page: str) -> None:
    """Verify the product identity and the aggregate characterization on page 14."""
    cover = " ".join(title.casefold().split())
    if not all(term in cover for term in (
        "ema/205473/2018", "lamzede", "international non-proprietary name: velmanase alfa",
    )):
        raise ValueError("EMA cover does not identify the Lamzede assessment and velmanase alfa")
    section = re.split(r"(?im)^\s*Characterisation\s*$", page, maxsplit=1)
    if len(section) != 2 or "EMA/205473/2018" not in section[1]:
        raise ValueError("expected the Characterisation section of EMA/205473/2018")
    detail = " ".join(section[1].partition("EMA/205473/2018")[0].casefold().split())
    if not all(term in detail for term in (
        "velmanase alfa", "has 4 disulphide bridges", "disulphide bridges have been investigated by lc/ms-ms",
    )):
        raise ValueError("EMA Characterisation does not confirm four bridges and aggregate LC/MS-MS")


def project_who(page: str, precursor: str, signal_end: int = SIGNAL_END) -> list[int]:
    """Map the named bridge through identity of the entire mature product."""
    heading = re.search(r"(?im)^[ \t]*velmanase alfa\b", page)
    if not heading:
        raise ValueError("missing WHO velmanase alfa entry")
    entry, found, bridge_table = page[heading.end():].partition("Disulfide bridges location")
    if not found or "(CHO)" not in entry:
        raise ValueError("missing WHO velmanase alfa product or bridge table")
    # The printed table has a multilingual heading, followed by the bridge list
    # and then a separate glycosylation table. Bridge rows may wrap or be blank.
    table = bridge_table.partition("\n")[2].partition("Glycosylation sites")[0].strip()
    if not re.fullmatch(r"[0-9]+-[0-9]+(?:\s+[0-9]+-[0-9]+)*", table):
        raise ValueError("invalid WHO mature disulfide bridge table")
    bonds = [tuple(int(pos) for pos in token.split("-")) for token in table.split()]
    touching = [bond for bond in bonds if set(MATURE_BRIDGE).intersection(bond)]
    if touching != [MATURE_BRIDGE]:
        raise ValueError("mature 219-224 bridge absent or ambiguous in the WHO assignment")

    mature = ""
    for line in entry.splitlines():
        row = re.fullmatch(r"\s*((?:[A-Z]{1,10}\s+)+)([0-9]+)\s*", line)
        if row:
            mature += "".join(row[1].split())
            if len(mature) != int(row[2]):
                raise ValueError("WHO sequence row numbering disagrees with printed residues")
    if (len(mature) != 962 or hashlib.sha256(mature.encode("ascii")).hexdigest() != MATURE_SHA256
            or mature != precursor[signal_end:]):
        raise ValueError("WHO mature product differs from the precursor after its signal peptide")
    positions = [signal_end + position for position in touching[0]]
    if any(precursor[position - 1] != "C" for position in positions):
        raise ValueError("WHO assignment does not map to two precursor cysteines")
    return positions


def _reference(registry: Path) -> str:
    rows = []
    with registry.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            row = _load_json_unique(line, source=f"{registry}:{number}")
            if not isinstance(row, dict):
                raise ValueError(f"{registry}:{number}: expected a protein reference object")
            if row.get("protein_id") == PROTEIN:
                rows.append(row)
    if len(rows) != 1:
        raise ValueError("expected one O00754 protein reference")
    row = rows[0]
    expected = {
        "uniprot_release": "2026_03", "sequence_version": 3, "sequence_length": 1011,
        "taxon_id": "NCBITaxon:9606", "sequence_sha256": PRECURSOR_SHA256,
    }
    seq = row.get("sequence")
    if (type(row.get("sequence_version")) is not int or type(row.get("sequence_length")) is not int
            or any(row.get(key) != value for key, value in expected.items())
            or not isinstance(seq, str) or len(seq) != expected["sequence_length"]
            or hashlib.sha256(seq.encode("ascii")).hexdigest() != PRECURSOR_SHA256):
        raise ValueError("O00754 reference sequence, release, version or taxon mismatch")
    return seq


def _verify_unisave(original: bytes, precursor: str) -> tuple[int, list[tuple[int, int]]]:
    text = original.decode("utf-8")
    checks = (
        r"^ID   MA2B1_HUMAN\s+Reviewed;\s+1011 AA\.$",
        r"^AC   O00754;", r"^OX   NCBI_TaxID=9606;",
        r"^DT   [^\n]+sequence version 3\.$", r"^DT   [^\n]+entry version 235\.$",
    )
    if any(re.search(pattern, text, re.MULTILINE) is None for pattern in checks):
        raise ValueError("archived O00754 identity, signal or bovine-similarity evidence mismatch")
    sequence = re.search(r"^SQ   SEQUENCE +1011 AA;[^\n]*\n([A-Z\s]+)^//\s*\Z", text, re.MULTILINE)
    if sequence is None or "".join(sequence[1].split()) != precursor:
        raise ValueError("archived sequence differs from the release-pinned O00754 precursor")
    signals = re.findall(
        r'^FT   SIGNAL +1\.\.(\d+)\nFT +/evidence="ECO:0000269\|PubMed:19722277"$', text, re.MULTILINE,
    )
    if len(signals) != 1:
        raise ValueError("missing or ambiguous human UniSave signal-peptide assignment")
    transferred = re.findall(
        r'^FT   DISULFID +(\d+)\.\.(\d+)\nFT +/evidence="ECO:0000250\|UniProtKB:Q29451"$', text, re.MULTILINE,
    )
    return int(signals[0]), [(int(start), int(end)) for start, end in transferred]


def build_candidate(
    who_pdf: Path, ema_pdf: Path, uniprot_entry: Path, *,
    registry: Path = REGISTRY, trait_record: Path = ROOT / TRAIT_PATH,
) -> dict:
    who = _pinned_bytes(who_pdf, WHO_SHA256)
    ema = _pinned_bytes(ema_pdf, EMA_SHA256)
    entry = _pinned_bytes(uniprot_entry, UNISAVE_SHA256)
    precursor = _reference(registry)
    verify_ema(_pdf_page(ema, 1), _pdf_page(ema, 14))
    signal_end, transferred_bonds = _verify_unisave(entry, precursor)
    positions = project_who(_pdf_page(who, 72), precursor, signal_end)
    if transferred_bonds.count(tuple(positions)) != 1:
        raise ValueError("WHO projection does not match a unique archived bond transferred from bovine Q29451")
    return project_candidate(precursor, positions, trait_record=trait_record, signal_end=signal_end)


def project_candidate(
    precursor: str, positions: list[int], *, trait_record: Path = ROOT / TRAIT_PATH, signal_end: int = SIGNAL_END,
) -> dict:
    """Render the public case projection from verified identity and endpoints.

    Source-file replay in build_candidate supplies these values from the originals.
    CI can independently exercise the same projection with the published reference
    and the two reported positions, including all production source metadata.
    """
    if hashlib.sha256(precursor.encode("ascii")).hexdigest() != PRECURSOR_SHA256:
        raise ValueError("case projection requires the exact O00754 precursor")
    mature = precursor[signal_end:]
    if hashlib.sha256(mature.encode("ascii")).hexdigest() != MATURE_SHA256:
        raise ValueError("case projection requires the exact mature sequence after the signal peptide")
    if (positions != [signal_end + site for site in MATURE_BRIDGE]
            or any(type(position) is not int or precursor[position - 1] != "C" for position in positions)):
        raise ValueError("case projection requires the projected WHO pair of precursor cysteines")
    record_bytes = trait_record.read_bytes()
    try:
        record = yaml.load(record_bytes, Loader=DupCheckYamlLoader)
    except (yaml.YAMLError, TypeError, ValueError) as exc:
        raise ValueError(f"{trait_record}: invalid trait YAML: {exc}") from exc
    if (not isinstance(record, dict) or record.get("identifier") != TRAIT
            or record.get("trait_category") != "STRUCT_DISULFIDE" or record.get("trait_axis") != "STRUCTURE"):
        raise ValueError("expected the structural disulfide bond trait record")

    material = {
        "product": "velmanase alfa", "target": "mature recombinant human MAN2B1",
        "expression_host": "Chinese hamster ovary (CHO) cells",
    }
    sources = {
        "product_assignment": {
            "document": "WHO Drug Information 30(1), Recommended INN List 75 (2016)",
            "locator": "velmanase alfa, printed pages 163–164, disulfide table on page 164",
            "url": "https://cdn.who.int/media/docs/default-source/international-nonproprietary-names-%28inn%29/rl75.pdf",
            "sha256": WHO_SHA256, "mature_sequence_sha256": MATURE_SHA256,
            "mature_positions": list(MATURE_BRIDGE), "precursor_start_1based": signal_end + 1,
            "mature_length": len(mature),
        },
        "product_characterisation": {
            "document": "EMA/205473/2018, Lamzede assessment report",
            "locator": "section 2.2.2.2, Characterisation, printed page 14",
            "url": "https://www.ema.europa.eu/en/documents/assessment-report/lamzede-epar-public-assessment-report_en.pdf",
            "sha256": EMA_SHA256, "scope": "aggregate disulfide characterisation by LC-MS/MS",
            "bridge_count": 4,
        },
        "uniprot_feature": {
            "url": "https://rest.uniprot.org/unisave/O00754?format=txt&versions=235",
            "sha256": UNISAVE_SHA256, "entry_version": 235, "evidence_code": "ECO:0000250",
            "mapping_method": "UNIPROT_FEATURE", "uniprot_release": "2026_03",
            "by_similarity_to": "UniProtKB:Q29451", "residue_positions": positions,
            "signal_peptide": {"start": 1, "end": signal_end, "evidence": "ECO:0000269", "reference": "PMID:19722277"},
        },
    }
    projection = {
        "method": "FULL_MATURE_SEQUENCE_IDENTITY",
        "source_start": 1, "source_end": len(mature), "source_sequence_sha256": MATURE_SHA256,
        "source_positions": list(MATURE_BRIDGE),
        "target_start": signal_end + 1, "target_end": len(precursor), "target_sequence_sha256": PRECURSOR_SHA256,
        "target_positions": positions,
    }
    assertion = {
        "material": material, "sources": sources, "coordinate_projection": projection,
        "scope_exclusions": ["endogenous human-tissue bond occupancy", "bond-specific folding or catalytic mechanism",
                             "disease-variant effects"],
    }
    assertion_sha = grounding._value_digest(assertion)
    candidate = {
        "trait_id": TRAIT, "record_path": TRAIT_PATH,
        "record_sha256": hashlib.sha256(record_bytes).hexdigest(),
        "protein_id": PROTEIN, "taxon_id": "NCBITaxon:9606", "uniprot_release": "2026_03",
        "sequence_version": 3, "sequence_sha256": PRECURSOR_SHA256,
        "scope": "LOCALIZED", "coordinate_frame": "UNIPROT_CANONICAL",
        "intervals": [], "residue_positions": positions,
        "evidence_source": "WHO Recommended INN", "source_release": "List 75 (2016)",
        "source_trait_id": f"WHO-INN:velmanase-alfa-disulfide-219-224:{assertion_sha}",
        **assertion,
    }
    candidate["candidate_id"] = grounding.derive_candidate_id(candidate)
    candidate["resolution_digest"] = grounding._resolution_digest(candidate)
    return candidate


def decision_template(candidate: dict) -> dict:
    return {
        "candidate_id": candidate["candidate_id"], "resolution_digest": candidate["resolution_digest"],
        "decision": None, "reviewer": None, "reviewed_at": None, "review_notes": None,
    }


def validate_decision(candidate: dict, decision: dict) -> None:
    template = decision_template(candidate)
    if not isinstance(decision, dict) or decision.keys() != template.keys():
        raise ValueError("decision must use the fields in the review template")
    if (decision["candidate_id"] != candidate["candidate_id"]
            or decision["resolution_digest"] != candidate["resolution_digest"]
            or candidate["candidate_id"] != grounding.derive_candidate_id(candidate)
            or candidate["resolution_digest"] != grounding._resolution_digest(candidate)):
        raise ValueError("curator decision refers to a different candidate or resolution")
    if decision["decision"] not in ("APPROVED", "DEFERRED", "REJECTED"):
        raise ValueError("decision must be APPROVED, DEFERRED or REJECTED")
    for key in ("reviewer", "review_notes"):
        if not isinstance(decision[key], str) or not decision[key].strip():
            raise ValueError(f"decision requires {key}")
    stamp = decision["reviewed_at"]
    if not isinstance(stamp, str) or date.fromisoformat(stamp).isoformat() != stamp:
        raise ValueError("decision reviewed_at must be an ISO calendar date (YYYY-MM-DD)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--who-pdf", required=True, type=Path)
    parser.add_argument("--ema-pdf", required=True, type=Path)
    parser.add_argument("--uniprot-entry", required=True, type=Path, help="UniSave human O00754 entry version 235")
    parser.add_argument("--decision", type=Path, help="validate a completed worksheet against the regenerated candidate")
    args = parser.parse_args(argv)
    try:
        candidate = build_candidate(args.who_pdf, args.ema_pdf, args.uniprot_entry)
        if args.decision is None:
            result = {"candidate": candidate, "decision_template": decision_template(candidate)}
        else:
            decision = _load_json_unique(args.decision.read_text(encoding="utf-8"), source=str(args.decision))
            validate_decision(candidate, decision)
            result = decision
        output = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
    except (OSError, ValueError, RegistryBuildError, yaml.YAMLError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"MAN2B1 staging failed: {exc}\n")
    sys.stdout.buffer.write(output + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
