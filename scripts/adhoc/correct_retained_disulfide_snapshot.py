"""Replay the Dec 5, 2026 disulfide correction for the DisMech integration PR.

Inputs are the two tracked cross-Mech files from 8ba82ad0647 or 4aa3be57dd9.
The later manifest includes the historical TIGRFAMs attribution corrections.
Outputs are
protein_sequences.jsonl and coverage.json in a separate staging directory.
Run with --canary to project only O00754, inspect it, then repeat without that
flag to produce the full snapshot. Both runs read the same pinned originals.
"""

import argparse
import hashlib
import json
from pathlib import Path


SEQUENCES = "protein_sequences.jsonl"
COVERAGE = "coverage.json"
SEQUENCES_SHA = "2be14ffe471e41090604ce2f056a16de319b474af5b5771286c5ee2a70035011"
COVERAGE_DIGESTS = (
    "6e71ba6aac95acf99f2271c4bcb5c5052feb2cf31b5e6ee09335ab42c1369c31",
    "7729eef741b63b715f1c60fef22292a3582d5ee9f231cf8499f0a707fc201ab3",
)
CANARY = "UniProtKB:O00754"


def pinned_bytes(path: Path, *expected_digests: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() not in expected_digests:
        raise ValueError(f"{path} differs from the retained snapshot")
    return data


def project_bond(feature: dict, row: dict) -> dict:
    raw = feature.get("source_feature", {})
    frame_bond = feature.get("trait_category") == "STRUCT_DISULFIDE"
    if not frame_bond and raw.get("type") != "Disulfide bond":
        return feature

    start, end = feature["start"], feature["end"]
    sequence = row["sequence"]
    if not (
        type(start) is int and type(end) is int and 1 <= start <= end <= len(sequence)
        and sequence[start - 1] == sequence[end - 1] == "C"
        and feature["source_release"] == row["uniprot_release"] == "2026_03"
        and feature["evidence_role"] == "GENERIC_ANNOTATION_NOT_TRAIT_EVIDENCE"
        and "residue_positions" not in feature
    ):
        raise ValueError(f"unexpected retained disulfide on {row['protein_id']}")
    if frame_bond:
        if feature["source"] != "UniProt residue-frame" or raw:
            raise ValueError(f"unexpected residue-frame feature on {row['protein_id']}")
    else:
        location = raw["location"]
        if (location.get("sequence") or location["start"] != {"value": start, "modifier": "EXACT"}
                or location["end"] != {"value": end, "modifier": "EXACT"}):
            raise ValueError(f"source coordinates disagree on {row['protein_id']}")

    projected = {k: v for k, v in feature.items() if k not in {"start", "end"}}
    projected["residue_positions"] = [start] if start == end else [start, end]
    return projected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--canary", action="store_true")
    args = parser.parse_args()
    if args.source_dir.resolve() == args.output_dir.resolve():
        parser.error("choose a separate staging directory")
    original = pinned_bytes(args.source_dir / SEQUENCES, SEQUENCES_SHA)
    coverage = json.loads(pinned_bytes(args.source_dir / COVERAGE, *COVERAGE_DIGESTS))
    if coverage["artifact_sha256"][SEQUENCES] != SEQUENCES_SHA:
        raise ValueError("coverage does not attest the starting sequence export")

    rows, features_changed, proteins_changed = [], 0, 0
    for line in original.splitlines(keepends=True):
        row = json.loads(line)
        if not args.canary or row["protein_id"] == CANARY:
            features = row["generic_features"]
            projection = [project_bond(feature, row) for feature in features]
            if features != projection:
                proteins_changed += 1
                features_changed += sum(a != b for a, b in zip(features, projection, strict=True))
                row["generic_features"] = projection
                line = (json.dumps(row, sort_keys=True, separators=(",", ":"),
                                   ensure_ascii=False) + "\n").encode()
        rows.append(line)
    if not proteins_changed or (args.canary and proteins_changed != 1):
        raise ValueError("did not find the expected records for this run")
    corrected = b"".join(rows)
    if args.canary:
        # Only O00754 has moved to v2; label this working file as a preview.
        coverage = {"kind": "disulfide-coordinate-migration-canary", "protein_id": CANARY,
                    "source_sequences_sha256": SEQUENCES_SHA, "artifact_sha256": {}}
    else:
        coverage["schema_version"] = 2
    coverage["artifact_sha256"][SEQUENCES] = hashlib.sha256(corrected).hexdigest()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / SEQUENCES).write_bytes(corrected)
    (args.output_dir / COVERAGE).write_text(json.dumps(coverage, indent=2, sort_keys=True) + "\n")
    print(f"Projected {features_changed} disulfide features in {proteins_changed} proteins")


if __name__ == "__main__":
    main()
