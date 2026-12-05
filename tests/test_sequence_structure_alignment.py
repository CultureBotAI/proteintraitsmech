"""Offline residue overlaps for stored UniProt features and the profile sidecar."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_sequence_structure_alignment as align  # noqa: E402


@pytest.mark.parametrize("source", ["stored", "legacy-profile", "profile"])
def test_disulfide_overlap_uses_only_endpoints_and_preserves_spans(source, tmp_path, monkeypatch):
    pid = "UniProtKB:P00001"
    bond = "STRUCT_DISULFIDE"
    signal = "SEQ_SIGNAL_PEPTIDE"
    example = {
        "protein_id": pid,
        "features": [
            {"feature_type": "DISULFID", "trait_category": bond, "start": 2, "end": 7},
            {"feature_type": "DISULFID", "trait_category": bond, "start": 9, "end": 9},
            {"feature_type": "SIGNAL", "trait_category": signal, "start": 2, "end": 7},
        ],
    }
    provider = "stored"
    if source != "stored":
        provider = "profile"
        # Both a stamped legacy frame and an endpoint-aware frame are offline inputs.
        bonds = ([[2, 7, bond], [9, 9, bond]] if source == "legacy-profile" else [
            {"trait_category": bond, "residue_positions": [2, 7]},
            {"trait_category": bond, "residue_positions": [9]},
        ])
        path = tmp_path / "residue_frame.json"
        meta = {"source": "UniProt", "release": "2026_03"}
        if source == "profile":
            meta["feature_schema_version"] = 2
        path.write_text(json.dumps({
            "_meta": meta,
            "proteins": {"P00001": {"ft": [*bonds, [2, 7, signal]]}},
        }))
        monkeypatch.setattr(align, "_FRAME", {})
        monkeypatch.setattr(align, "_FRAME_META", {})
        align.load_residue_frame(path)
        example = {"protein_id": pid}

    def residues(category):
        record = {"trait_category": category, "canonical_examples": [example]}
        return align.located_residues(record, [provider])[pid]

    endpoints = residues(bond)
    assert endpoints == {2, 7, 9}
    assert residues(signal) == set(range(2, 8))
    for position in endpoints:
        assert align.classify(endpoints, {position}, bond, "STRUCT_ACTIVE_SITE")
    assert align.classify(endpoints, {3, 4, 5, 6}, bond, "STRUCT_ACTIVE_SITE") is None


def test_unsupported_feature_schema_is_not_cached(tmp_path, monkeypatch):
    path = tmp_path / "frame.json"
    path.write_text(json.dumps({"_meta": {"feature_schema_version": 3},
                                "proteins": {"P00001": {"ft": []}}}))
    monkeypatch.setattr(align, "_FRAME", {})
    with pytest.raises(ValueError, match="unsupported residue-frame feature schema"):
        align.load_residue_frame(path)
    assert align._FRAME == {}
