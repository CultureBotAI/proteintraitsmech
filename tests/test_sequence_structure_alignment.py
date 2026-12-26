"""Offline residue overlaps for stored UniProt features and the profile sidecar."""

import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_sequence_structure_alignment as align  # noqa: E402


@pytest.mark.parametrize("source", ["stored", "legacy-profile", "profile"])
def test_disulfide_overlap_uses_only_endpoints_and_preserves_spans(source, tmp_path, monkeypatch):
    pid = "UniProtKB:P00001"
    bond = "STRUCT_DISULFIDE"
    signal = "SEQ_SIGNAL_PEPTIDE"
    example = {
        "protein_id": pid,
        "sequence_length": 9,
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


def stored_record(bounds, **example_fields):
    category = "SEQ_MOTIF"
    features = [{"feature_type": "MOTIF", "trait_category": category, "start": start, "end": end}
                for start, end in bounds]
    return {"identifier": "test:motif", "trait_axis": "SEQUENCE", "trait_category": category,
            "canonical_examples": [{"protein_id": "UniProtKB:P00001", "features": features,
                                    **example_fields}]}


@pytest.mark.parametrize(("start", "end", "reason"), [
    (4, 2, "reversed"),
    (5, 7, "exceeds sequence length 6"),
    (7, 7, "exceeds sequence length 6"),
    (0, 2, "positive"),
    (1, 2.5, "integer"),
    (2.0, 2, "integer"),
    (True, 2, "integer"),
    (1, "2", "integer"),
    (1, None, "integer"),
])
def test_malformed_stored_feature_has_no_residue_match(start, end, reason, capsys):
    record = stored_record([(start, end)], sequence="MACDEF")
    assert align.located_residues(record) == {}
    diagnostic = capsys.readouterr().err
    assert "test:motif" in diagnostic and "UniProtKB:P00001" in diagnostic
    assert "skipped" in diagnostic and reason in diagnostic


@pytest.mark.parametrize("sequence_fields", [
    {"sequence": "MACDEF", "sequence_length": 6},
    {"sequence_length": 6},
    {"sequence": "", "sequence_length": 6},
])
def test_stored_bounds_check_whole_feature_and_keep_valid_siblings(sequence_fields, capsys):
    record = stored_record([(1, 1), (4, 6), (2, 7)], **sequence_fields)
    assert align.located_residues(record) == {"UniProtKB:P00001": {1, 4, 5, 6}}
    assert "exceeds sequence length 6" in capsys.readouterr().err


@pytest.mark.parametrize(("sequence_fields", "reason"), [
    ({}, "no sequence or sequence_length"),
    ({"sequence": ""}, "no sequence or sequence_length"),
    ({"sequence_length": 0}, "invalid sequence_length"),
    ({"sequence_length": -1}, "invalid sequence_length"),
    ({"sequence_length": True}, "invalid sequence_length"),
    ({"sequence": "MACDEF", "sequence_length": 6.0}, "invalid sequence_length"),
    ({"sequence_length": "6"}, "invalid sequence_length"),
    ({"sequence": ["M", "A"]}, "non-string sequence"),
    ({"sequence": "MACDEF", "sequence_length": 8}, "disagrees"),
    ({"sequence": "MACDEF", "sequence_length": 5}, "disagrees"),
])
def test_unusable_length_withholds_only_affected_example(sequence_fields, reason, capsys):
    record = stored_record([(1, 1)], **sequence_fields)
    # A valid example on the same accession cannot supply the first example's length.
    valid = stored_record([(3, 4)], sequence_length=6)
    record["canonical_examples"].extend(valid["canonical_examples"])
    assert align.located_residues(record) == {"UniProtKB:P00001": {3, 4}}
    diagnostic = capsys.readouterr().err
    assert "test:motif" in diagnostic and "UniProtKB:P00001" in diagnostic
    assert "skipped" in diagnostic and reason in diagnostic


@pytest.mark.parametrize("sequence", ["MA C", " \t", "MAC\n", "MA-C", "MA1C", "MaC", "MÅC"])
def test_invalid_inline_sequence_skips_features_and_pattern_hits(sequence, capsys):
    """#1547: even a matching declared length cannot make separators into residues."""
    end = len(sequence)
    record = stored_record([(end, end)], sequence=sequence, sequence_length=end)
    record["sequence_pattern"] = "M."
    record["canonical_examples"].extend(stored_record([(8, 8)], sequence_length=8)["canonical_examples"])
    assert align.located_residues(record) == {"UniProtKB:P00001": {8}}
    diagnostic = capsys.readouterr().err
    assert "test:motif UniProtKB:P00001" in diagnostic and "invalid inline sequence" in diagnostic


def test_stored_inline_alphabet_matches_schema_and_accepts_extended_residues():
    schema = Path(__file__).resolve().parents[1] / "src/proteintraitsmech/schema/proteintraitsmech.yaml"
    example = yaml.safe_load(schema.read_text())["classes"]["CanonicalExample"]
    assert align._STORED_SEQUENCE_RE.pattern == example["attributes"]["sequence"]["pattern"]
    sequence = "ACDEFGHIKLMNPQRSTVWYUOBZJX*"
    record = stored_record([(1, len(sequence))], sequence=sequence)
    assert align.located_residues(record) == {"UniProtKB:P00001": set(range(1, len(sequence) + 1))}


def test_invalid_bond_drops_both_ends_and_preserves_independent_pattern_hit(capsys):
    record = stored_record([(1, 5), (2, 7)], sequence="CAADCA")
    record["sequence_pattern"] = "D."
    for feature in record["canonical_examples"][0]["features"]:
        feature["feature_type"] = "DISULFID"
    assert align.located_residues(record) == {"UniProtKB:P00001": {1, 4, 5}}
    assert "2..7" in capsys.readouterr().err


@pytest.mark.parametrize(("fields", "end", "reason"), [
    ({"sequence": "MACDEF"}, 7, "exceeds sequence length 6"),
    ({"sequence": "MACD F", "sequence_length": 6}, 6, "invalid inline sequence"),
    ({}, 6, "no sequence or sequence_length"),
    ({"sequence": "MACDEF", "sequence_length": 8}, 6, "disagrees"),
])
def test_stored_overlay_excludes_false_edge_and_reports_its_cause(
    fields, end, reason, tmp_path, monkeypatch, capsys,
):
    motif = stored_record([(1, 1), (5, end)], **fields)
    site = {"identifier": "test:site", "trait_axis": "STRUCTURE",
            "trait_category": "STRUCT_ACTIVE_SITE", "canonical_examples": [{
                "protein_id": "UniProtKB:P00001", "sequence": "MACDEF", "features": [{
                    "trait_category": "STRUCT_ACTIVE_SITE", "feature_type": "ACT_SITE",
                    "start": 6, "end": 6}]}]}
    (tmp_path / "motif.yaml").write_text(yaml.safe_dump(motif))
    (tmp_path / "site.yaml").write_text(yaml.safe_dump(site))
    monkeypatch.setattr(align, "TRAITS", tmp_path)
    monkeypatch.setattr(align, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(align, "OUT_BASE", tmp_path / "alignment.tsv")
    sites = tmp_path / "sites.tsv"
    monkeypatch.setattr(align, "OUT_FUNC", sites)
    monkeypatch.setattr(sys, "argv", ["align"])
    assert align.main() == 0
    assert sites.read_text().splitlines() == ["subject\tpredicate\tobject\trelation_source"]
    assert reason in capsys.readouterr().err

    motif = stored_record([(1, 1), (5, 6)], sequence_length=6)
    (tmp_path / "motif.yaml").write_text(yaml.safe_dump(motif))
    assert align.main() == 0
    _, row = sites.read_text().splitlines()
    subject, predicate, obj, _ = row.split("\t")
    assert {subject, obj} == {"test:motif", "test:site"} and predicate == "biolink:overlaps"
