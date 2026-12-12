"""Offline UniProt coordinate extraction and a one-protein, same-release round trip."""

import csv
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_cross_mech_inventory as inventory  # noqa: E402
import build_sequence_structure_alignment as alignment  # noqa: E402
import fetch_residue_frame as fetch  # noqa: E402


def test_frame_writes_one_feature_per_bond_and_preserves_spans():
    features = [
        {"type": label, "location": {"start": {"value": start}, "end": {"value": end}}}
        for label, start, end in [
            ("Disulfide bond", 1, 6), ("Disulfide bond", 2, 4),
            ("Disulfide bond", 7, 7), ("Motif", 1, 6),
        ]
    ]
    assert fetch.entry_intervals({"sequence": {"value": "CCACACC"}, "features": features}) == [
        {"trait_category": "STRUCT_DISULFIDE", "residue_positions": [1, 6]},
        {"trait_category": "STRUCT_DISULFIDE", "residue_positions": [2, 4]},
        {"trait_category": "STRUCT_DISULFIDE", "residue_positions": [7]},
        [1, 6, "SEQ_MOTIF"],
    ]


@pytest.mark.parametrize("location", [
    {"start": {"value": 1, "modifier": "OUTSIDE"}, "end": {"value": 6}},
    {"start": {"value": 1}, "end": {"value": 6, "modifier": "UNSURE"}},
    {"start": {"value": 1}, "end": {"modifier": "UNKNOWN"}},
    {"sequence": "P12345-2", "start": {"value": 1}, "end": {"value": 6}},
    {"start": {"value": 1}, "end": {"value": 7}},
])
def test_frame_excludes_uncertain_or_off_sequence_features(location):
    entry = {"sequence": {"value": "CAAAAC"},
             "features": [{"type": label, "location": location} for label in ("Disulfide bond", "Motif")]}
    assert fetch.entry_intervals(entry) == []


@pytest.fixture
def o00754_bond():
    protein = "UniProtKB:O00754"
    coverage = json.loads((ROOT / "data/cross_mech/coverage.json").read_text())
    assert coverage["schema_version"] == 2
    with (ROOT / "data/cross_mech/protein_sequences.jsonl").open() as stream:
        tracked = next(row for row in map(json.loads, stream) if row["protein_id"] == protein)
    sequence = tracked["sequence"]
    assert hashlib.sha256(sequence.encode("ascii")).hexdigest() == tracked["sequence_sha256"]
    assert sequence[267] == sequence[272] == "C"
    track = next(track for track in tracked["generic_features"]
                 if (source := track.get("source_feature", {})).get("type") == "Disulfide bond"
                 and source["location"]["start"]["value"] == 268)
    source = track["source_feature"]
    assert track["residue_positions"] == [268, 273] and "start" not in track and "end" not in track
    assert source["location"]["end"]["value"] == 273
    assert track["source_release"] == tracked["uniprot_release"]
    return tracked, track


def test_o00754_offline_round_trip(monkeypatch, o00754_bond):
    tracked, track = o00754_bond
    protein, sequence = tracked["protein_id"], tracked["sequence"]
    source = track["source_feature"]

    entry = {"sequence": {"value": sequence}, "features": [source]}
    frame = {"O00754": {"seq": sequence, "ft": fetch.entry_intervals(entry)}}
    monkeypatch.setattr(alignment, "_FRAME", frame)
    stored = {"trait_category": "STRUCT_DISULFIDE", "feature_type": "DISULFID",
              "start": 268, "end": 273}
    record = {"trait_category": "STRUCT_DISULFIDE",
              "canonical_examples": [{"protein_id": protein, "sequence": sequence, "features": [stored]}]}
    for provider in ("stored", "profile"):
        assert alignment.located_residues(record, providers=(provider,)) == {protein: {268, 273}}

    payload = inventory.sequence_payload(protein, None, frame, {"release": track["source_release"]})
    result = inventory.add_discovery_annotations(protein, payload, {**tracked, "entry": entry})
    assert result["annotation_limitations"] == []
    assert [f["residue_positions"] for f in result["generic_features"]] == [[268, 273], [268, 273]]
    assert all("start" not in f and "end" not in f for f in result["generic_features"])
    assert result["generic_features"][1]["source_feature"] == source


def test_o00754_stored_alignment_cli(tmp_path, o00754_bond):
    """Match six synthetic point probes against the tracked bond in the written TSV."""
    tracked, track = o00754_bond
    protein, sequence = tracked["protein_id"], tracked["sequence"]
    # The normal CLI resolves its data and output paths relative to its own file.
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in ("build_sequence_structure_alignment.py", "http_cache.py", "residue_coordinates.py"):
        shutil.copyfile(ROOT / "scripts" / name, scripts / name)
    traits = tmp_path / "data" / "traits"
    traits.mkdir(parents=True)

    def write_record(name, feature, **length_evidence):
        record = {"identifier": f"test:{name}", "trait_axis": "STRUCTURE",
                  "trait_category": feature["trait_category"], "canonical_examples": [{
                      "protein_id": protein, "features": [feature], **length_evidence}]}
        (traits / f"{name}.yaml").write_text(yaml.safe_dump(record))

    start, end = track["residue_positions"]
    bond = {"trait_category": "STRUCT_DISULFIDE", "feature_type": "DISULFID",
            "start": start, "end": end}
    write_record("bond", bond, sequence=sequence)
    write_record("missing-length", bond)
    write_record("conflicting-length", bond, sequence=sequence, sequence_length=len(sequence) + 1)
    for position in range(268, 274):
        point = {"trait_category": "STRUCT_ACTIVE_SITE", "feature_type": "ACT_SITE",
                 "start": position, "end": position}
        write_record(f"probe{position}", point, sequence_length=len(sequence))

    run = subprocess.run([sys.executable, scripts / "build_sequence_structure_alignment.py",
                          "--providers", "stored"], cwd=tmp_path, check=True, capture_output=True, text=True)
    for name, reason in (("missing-length", "no sequence or sequence_length"),
                         ("conflicting-length", "disagrees")):
        assert any(f"test:{name} {protein}" in line and reason in line for line in run.stderr.splitlines())
    with (tmp_path / "data/equivalence/seq_struct_func_sites.tsv").open() as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert len(rows) == 2
    assert {tuple(sorted((row["subject"], row["object"]))) for row in rows} == {
        ("test:bond", "test:probe268"), ("test:bond", "test:probe273"),
    }
    assert all(row["predicate"] == "biolink:overlaps" and protein in row["relation_source"] for row in rows)
