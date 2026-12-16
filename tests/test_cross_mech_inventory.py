"""Protein-first coverage does not turn discovery or generic tracks into evidence."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_cross_mech_inventory as inventory  # noqa: E402
import grounding_registry_layout as layout  # noqa: E402


@pytest.fixture
def reference():
    sequence = "ACDEFG"
    return {"protein_id": "UniProtKB:P12345", "protein_label": "Test protein",
            "taxon_id": "NCBITaxon:9606", "taxon_label": "Homo sapiens",
            "sequence": sequence, "sequence_length": len(sequence),
            "sequence_sha256": hashlib.sha256(sequence.encode()).hexdigest(),
            "uniprot_release": "2026_03", "reviewed": True}


def test_frame_tracks_require_same_sequence_and_release(reference):
    frame = {"P12345": {"seq": reference["sequence"], "ft": [[2, 3, "SEQ_DOMAIN"]]}}
    row = inventory.sequence_payload(reference["protein_id"], reference, frame, {"release": "2026_02"})
    assert not row["generic_features"]
    assert row["annotation_limitations"] == ["residue_frame_sequence_or_release_mismatch"]
    row = inventory.sequence_payload(reference["protein_id"], reference, frame, {"release": "2026_03"})
    assert row["generic_features"][0]["evidence_role"] == "GENERIC_ANNOTATION_NOT_TRAIT_EVIDENCE"
    assert "trait_occurrences" not in row
    frame["P12345"]["seq"] = "AAAAAA"
    assert not inventory.sequence_payload(reference["protein_id"], reference, frame, {"release": "2026_03"})["generic_features"]


def test_discovery_sequence_does_not_get_a_qualified_label():
    row = inventory.sequence_payload("UniProtKB:P12345", None,
                                     {"P12345": {"seq": "ACD", "ft": [[0, 10, "BAD"]]}},
                                     {"release": "2026_03"})
    assert row["sequence_source"] == "UniProt residue-frame discovery"
    assert not row["generic_features"]
    assert row["annotation_limitations"] == ["invalid_residue_frame_feature"]
    assert "qualification_status" not in row
    assert inventory.sequence_payload("UniProtKB:P12345-2", None, {"P12345": {"seq": "ACD"}}, {}) is None


def test_exact_entry_annotations_preserve_evidence_and_reject_uncertain_bounds(reference):
    exact = {"type": "Active site", "location": {
        "start": {"value": 2, "modifier": "EXACT"}, "end": {"value": 2, "modifier": "EXACT"}},
        "evidences": [{"evidenceCode": "ECO:0000269", "source": "PubMed", "id": "123"}]}
    uncertain = {"type": "Region", "location": {
        "start": {"value": 1, "modifier": "OUTSIDE"}, "end": {"value": 6}}}
    entry = {**reference, "entry": {"sequence": {"value": reference["sequence"]},
                                   "features": [exact, uncertain]}}
    result = inventory.add_discovery_annotations(reference["protein_id"], None, entry)
    assert result["sequence_source"] == "UniProt exact-entry discovery"
    assert len(result["generic_features"]) == 1
    assert result["generic_features"][0]["source_feature"] == exact
    assert result["annotation_limitations"] == ["uncertain_or_invalid_exact_entry_feature"]
    assert "qualification_status" not in result
    result["uniprot_release"] = "2026_02"
    result["generic_features"] = []
    inventory.add_discovery_annotations(reference["protein_id"], result, entry)
    assert not result["generic_features"]
    assert "exact_entry_sequence_or_release_mismatch" in result["annotation_limitations"]


def test_disulfide_projection_keeps_bonds_together_in_both_generic_tracks(reference):
    sequence = "CADECC"
    reference.update(sequence=sequence, sequence_sha256=hashlib.sha256(sequence.encode()).hexdigest())
    protein = reference["protein_id"]
    release = reference["uniprot_release"]
    frame = {"P12345": {"seq": reference["sequence"], "ft": [
        [1, 5, "STRUCT_DISULFIDE"], [6, 6, "STRUCT_DISULFIDE"],
        [1, 5, "SEQ_MOTIF", "trailing column"],
    ]}}
    payload = inventory.sequence_payload(protein, reference, frame, {"release": release})
    features = [
        {"type": label, "location": {"start": {"value": start}, "end": {"value": end}},
         "evidences": [{"evidenceCode": "ECO:0000269"}]}
        for label, start, end in [("Disulfide bond", 1, 5), ("Disulfide bond", 6, 6), ("Motif", 1, 5)]
    ]
    entry = {**reference, "entry": {"features": features}}
    result = inventory.add_discovery_annotations(protein, payload, entry)
    tracks = result["generic_features"]
    assert result["annotation_limitations"] == []
    assert [track.get("residue_positions") for track in tracks] == [[1, 5], [6], None] * 2
    spans = [track for track in tracks if "start" in track or "end" in track]
    assert [(span["start"], span["end"]) for span in spans] == [(1, 5)] * 2
    assert [track["source_feature"] for track in tracks if "source_feature" in track] == features
    assert all(track["evidence_role"] == "GENERIC_ANNOTATION_NOT_TRAIT_EVIDENCE" for track in tracks)
    assert "trait_occurrences" not in result


def test_discovery_entry_loader_requires_receipt_and_exact_accession(tmp_path, reference):
    path = tmp_path / "discovery.entries.json"
    receipt = tmp_path / "discovery.receipt.json"
    row = {**reference, "entry": {"primaryAccession": "P12345", "sequence": {
        "value": reference["sequence"], "length": len(reference["sequence"])}}}
    document = {"kind": "cross-mech-uniprot-discovery-entries", "schema_version": 1,
                "uniprot_release": "2026_03", "entries": [row],
                "requested": [reference["protein_id"]], "missing": [], "unavailable": [], "responses": []}
    provenance = {key: document[key] for key in ("requested", "missing", "unavailable", "responses")}
    path.write_text(json.dumps(document))
    receipt.write_text(json.dumps({**provenance, "discovered": 1,
        "expected_release": "2026_03", "entries_sha256": inventory.digest(path)}))
    assert set(inventory.load_discovery_entries(path)) == {reference["protein_id"]}
    row["entry"]["primaryAccession"] = "Q12345"
    path.write_text(json.dumps(document))
    with pytest.raises(inventory.cm.CrossMechError, match="fetch receipt"):
        inventory.load_discovery_entries(path)
    receipt.write_text(json.dumps({**provenance, "discovered": 1,
        "expected_release": "2026_03", "entries_sha256": inventory.digest(path)}))
    with pytest.raises(inventory.cm.CrossMechError, match="identity/sequence/release"):
        inventory.load_discovery_entries(path)
    row["entry"]["primaryAccession"] = "P12345"
    document["missing"] = [reference["protein_id"]]
    path.write_text(json.dumps(document))
    receipt.write_text(json.dumps({**provenance, "missing": document["missing"], "discovered": 1,
        "expected_release": "2026_03", "entries_sha256": inventory.digest(path)}))
    with pytest.raises(inventory.cm.CrossMechError, match="close over"):
        inventory.load_discovery_entries(path)


def test_frame_rejects_unstamped_or_missing_inputs(tmp_path):
    path = tmp_path / "frame.json"
    with pytest.raises(FileNotFoundError):
        inventory.load_frame(path)
    path.write_text('{"P12345":{"seq":"ACD"}}')
    with pytest.raises(inventory.cm.CrossMechError, match="release-stamped"):
        inventory.load_frame(path)

    blob = {"_meta": {"source": "UniProt", "schema": 1, "release": "2026_03"}, "proteins": {}}
    for version in (None, 2, 3):
        if version is not None:
            blob["_meta"]["feature_schema_version"] = version
        path.write_text(json.dumps(blob))
        if version == 3:
            with pytest.raises(inventory.cm.CrossMechError, match="unsupported residue-frame"):
                inventory.load_frame(path)
        else:
            assert inventory.load_frame(path) == ({}, blob["_meta"])


def test_search_includes_ignored_and_hidden_records(tmp_path):
    (tmp_path / ".gitignore").write_text("ignored.yaml\n.hidden/\n")
    (tmp_path / ".hidden").mkdir()
    paths = [tmp_path / "ignored.yaml", tmp_path / ".hidden/a.yaml"]
    for path in paths:
        path.write_text("protein_id: UniProtKB:P12345\n")
    assert inventory.matching_records(tmp_path, {"UniProtKB:P12345"}) == sorted(paths)


@pytest.mark.skipif(shutil.which("rg") is None, reason="real ripgrep configuration test")
def test_search_ignores_user_ripgrep_configuration(tmp_path, monkeypatch):
    records = tmp_path / "traits"
    records.mkdir()
    record = records / "example.yaml"
    record.write_text("protein_id: UniProtKB:P12345\n")
    config = tmp_path / "ripgrep.conf"
    config.write_text("--max-filesize=1\n")
    monkeypatch.setenv("RIPGREP_CONFIG_PATH", str(config))
    assert inventory.matching_records(records, {"UniProtKB:P12345"}) == [record]


def test_search_without_ripgrep_includes_hidden_ignored_yaml(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    (tmp_path / ".gitignore").write_text("ignored.yaml\n.hidden/\n")
    (tmp_path / ".hidden").mkdir()
    paths = [tmp_path / "ignored.yaml", tmp_path / ".hidden/a.yml"]
    for path in paths:
        path.write_text("protein_id: UniProtKB:P12345\n")
    (tmp_path / "other.yaml").write_text("protein_id: UniProtKB:Q54321\n")
    (tmp_path / "not-a-record.txt").write_text("protein_id: UniProtKB:P12345\n")
    (tmp_path / "linked.yaml").symlink_to(paths[0])
    assert inventory.matching_records(tmp_path, {"UniProtKB:P12345"}) == sorted(paths)
    assert inventory.matching_records(tmp_path, set()) == []


def test_search_without_ripgrep_reports_missing_input(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(inventory.cm.CrossMechError, match="trait search failed"):
        inventory.matching_records(tmp_path / "missing", {"UniProtKB:P12345"})


def test_search_without_ripgrep_reports_unreadable_record(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    (tmp_path / "example.yaml").write_text("protein_id: UniProtKB:P12345\n")

    def denied(path):
        raise PermissionError("record is not readable")

    monkeypatch.setattr(Path, "read_bytes", denied)
    with pytest.raises(inventory.cm.CrossMechError, match="record is not readable"):
        inventory.matching_records(tmp_path, {"UniProtKB:P12345"})


@pytest.fixture
def inventory_inputs(tmp_path, monkeypatch, reference):
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / "manifest.json").write_text("{}")
    registry = tmp_path / "registry.jsonl"
    registry.write_text(json.dumps(reference) + "\n")
    traits = tmp_path / "traits"
    traits.mkdir()
    record = {"identifier": "GO:0000001", "label": "Test trait", "trait_axis": "FUNCTION",
              "canonical_examples": [{"protein_id": reference["protein_id"]}]}
    (traits / "example.yaml").write_text(yaml.safe_dump(record))
    mentions = [{"protein_id": protein, "mech": "a", "record_path": "data/one.yaml",
                 "pointer": "/target", "text_span": None, "role": "TARGET",
                 "relation": "target", "annotations": []}
                for protein in ["UniProtKB:P12345", "UniProtKB:P12345-2"]]
    manifest = {"mechs": [{"key": "a", "github": "owner/repo", "commit": "a" * 40}],
                "mentions_sha256": "b" * 64}
    monkeypatch.setattr(inventory.cm, "load_snapshot", lambda path: (mentions, manifest))
    monkeypatch.setattr(inventory.cm, "audit", lambda *a, **k: {
        "pairs": [], "summary": {"pairs_by_status": {}}})
    return snapshot, traits, registry


def test_inventory_keeps_targets_and_legacy_separate(inventory_inputs):
    snapshot, traits, registry = inventory_inputs
    before = (traits / "example.yaml").read_bytes()
    result = inventory.build(snapshot, traits, registry, None)
    assert json.loads(result["coverage.json"])["schema_version"] == 2
    rows = [json.loads(line) for line in result["protein_inventory.jsonl"].splitlines()]
    assert len(rows) == 2
    assert rows[0]["status"] == "LEGACY_EXAMPLES_ONLY"
    assert rows[0]["ptm_examples"][0]["qualification_status"] == "LEGACY_UNVERIFIED"
    assert rows[0]["ptm_examples"][0]["label"] == "Test trait"
    assert rows[1]["status"] == "DISCOVERY_ONLY" and rows[1]["sequence_key"] is None
    assert "/blob/" + "a" * 40 + "/" in rows[0]["sibling_mentions"][0]["url"]
    assert (traits / "example.yaml").read_bytes() == before
    assert inventory.build(snapshot, traits, registry, None) == result


def test_record_pin_matches_bytes_used_for_the_example(inventory_inputs, monkeypatch):
    snapshot, traits, registry = inventory_inputs
    path = traits / "example.yaml"
    original = path.read_bytes()
    load_yaml = inventory.yaml.load

    def replace_after_read(stream, **kwargs):
        value = load_yaml(stream, **kwargs)
        if isinstance(value, dict) and value.get("identifier") == "GO:0000001":
            path.write_bytes(original.replace(b"Test trait", b"Changed trait"))
        return value

    monkeypatch.setattr(inventory.yaml, "load", replace_after_read)
    outputs = inventory.build(snapshot, traits, registry, None)
    example = json.loads(outputs["protein_inventory.jsonl"].splitlines()[0])["ptm_examples"][0]
    pins = json.loads(outputs["coverage.json"])["record_sha256"]
    assert path.read_bytes() != original
    assert example["label"] == "Test trait"
    assert pins[example["record_path"]] == hashlib.sha256(original).hexdigest()


def test_publish_excludes_competing_record_writers_until_all_outputs_are_installed(
        inventory_inputs, tmp_path, monkeypatch):
    import fcntl
    import os

    snapshot, traits, registry = inventory_inputs
    source_grounding = traits.parent / "grounding"
    source_grounding.mkdir()
    out = tmp_path / "other-project" / "data" / "cross_mech"
    output_grounding = out.parent / "grounding"
    output_grounding.mkdir(parents=True)
    out.mkdir()
    output_alias = tmp_path / "published-projection"
    output_alias.symlink_to(out, target_is_directory=True)
    directory = traits / "function/protein_family/ncbifam"
    directory.mkdir(parents=True)
    record = (traits / "example.yaml").rename(directory / "example.yaml")
    args = ["--snapshot", str(snapshot), "--traits", str(traits), "--registry", str(registry),
            "--out", str(output_alias), "--apply"]
    for grounding in (source_grounding, output_grounding):
        with layout.registry_lock(grounding):
            with pytest.raises(layout.RegistryLayoutError, match="another writer"):
                inventory.main(args)
            assert list(out.iterdir()) == []
    record.write_bytes(record.read_bytes().replace(b"Test trait", b"Updated trait"))

    def assert_writers_excluded():
        for grounding in (source_grounding, output_grounding):
            with pytest.raises(layout.RegistryLayoutError, match="another writer"):
                with layout.registry_lock(grounding):
                    pass
        descriptor = os.open(directory, os.O_RDONLY)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(descriptor)

    match_records = inventory.matching_records
    atomic_write = inventory.cm._atomic_write

    def match_while_locked(*args):
        assert_writers_excluded()
        return match_records(*args)

    def write_while_locked(path, text):
        assert_writers_excluded()
        atomic_write(path, text)

    monkeypatch.setattr(inventory, "matching_records", match_while_locked)
    monkeypatch.setattr(inventory.cm, "_atomic_write", write_while_locked)
    assert inventory.main(args) == 0
    assert {p.name for p in out.iterdir()} == set(inventory.OUTPUTS)
    row = json.loads((out / "protein_inventory.jsonl").read_text().splitlines()[0])
    example = row["ptm_examples"][0]
    assert example["label"] == "Updated trait"
    pins = json.loads((out / "coverage.json").read_text())["record_sha256"]
    assert pins[example["record_path"]] == hashlib.sha256(record.read_bytes()).hexdigest()


def test_current_inactive_resolution_does_not_substitute_a_sequence(reference):
    reason = {"inactiveReasonType": "DEMERGED", "mergeDemergeTo": ["Q12345", "Q12346"]}
    receipt = {"expected_release": "2026_03", "missing": [reference["protein_id"]],
               "unavailable": [{"protein_id": reference["protein_id"],
                                "reason": "INACTIVE_ACCESSION", "inactive_reason": reason}]}
    assert inventory.discovery_resolution(reference["protein_id"], {}, receipt) == {
        "status": "INACTIVE_ACCESSION", "release": "2026_03", "inactive_reason": reason}
    assert inventory.sequence_payload(reference["protein_id"], reference, {}, {})["sequence"] == reference["sequence"]
    assert inventory.discovery_resolution("UniProtKB:Q12345", {}, receipt)["status"] == "NOT_FETCHED"
    receipt["unavailable"] = []
    assert inventory.discovery_resolution(reference["protein_id"], {}, receipt)["status"] == "NOT_RETURNED"


def test_candidate_links_are_snapshot_bound_discovery_only(tmp_path):
    path = tmp_path / "candidates.jsonl"
    row = {"candidate_id": "ug-test", "protein_id": "UniProtKB:P12345", "trait_id": "GO:0000001",
           "record_path": "data/traits/test.yaml", "qualification_status": "CANDIDATE_PROTEIN",
           "scope": "WHOLE_PROTEIN", "mapping_method": "SOURCE_ANNOTATION", "source_release": "2026_03",
           "cross_mech_provenance": {"snapshot_mentions_sha256": "a" * 64,
                                     "trait_link_origin": "UNIPROT_EXACT_ENTRY_DISCOVERY"}}
    path.write_text(json.dumps(row) + "\n")
    manifest = {"mentions_sha256": "a" * 64}
    result = inventory.discovery_candidates(path, manifest, {"UniProtKB:P12345"})
    candidate = result["UniProtKB:P12345"][0]
    assert candidate["status"] == "DISCOVERY_CANDIDATE_NOT_CANONICAL"
    assert candidate["url"].endswith("data/traits/test.yaml")
    assert "qualification_status" not in candidate
    row["qualification_status"] = "QUALIFIED"
    path.write_text(json.dumps(row) + "\n")
    with pytest.raises(inventory.cm.CrossMechError, match="does not match"):
        inventory.discovery_candidates(path, manifest, {"UniProtKB:P12345"})


def test_review_dispositions_use_native_digests_but_do_not_prove_installation(tmp_path):
    import ground_uniprot_examples as ground
    import finalize_uniprot_review_batch as finalizer

    prefix = tmp_path / "batch"
    resolved = tmp_path / "batch.resolved.jsonl"
    decisions = tmp_path / "batch.review-decisions.jsonl"
    row = {"candidate_id": "ug-test", "protein_id": "UniProtKB:P12345", "trait_id": "GO:0000001",
           "record_path": "data/traits/test.yaml", "source_namespace": "GO",
           "source_release": "2026_03", "qualification_status": "QUALIFIED"}
    row["resolution_digest"] = ground._resolution_digest(row)
    resolved.write_text(json.dumps(row) + "\n")
    decision = {"candidate_id": "ug-test", "resolution_digest": row["resolution_digest"],
                "record_key": {"trait_id": row["trait_id"], "record_path": row["record_path"]},
                "decision": "APPROVED", "primary_review_candidate_id": "ug-test",
                "reviewer": "synthetic test", "reviewed_at": "2026-10-10", "review_notes": "Test only"}
    decisions.write_text(json.dumps(decision) + "\n")
    result, inputs = inventory.review_dispositions([prefix])
    disposition = result["UniProtKB:P12345"][0]
    assert disposition["decision"] == "APPROVED"
    assert disposition["evidence_role"] == "REVIEW_DISPOSITION_NOT_INSTALLATION_PROOF"
    assert "qualification_status" not in disposition
    assert len(inputs) == 2
    row["source_release"] = "2026_02"
    resolved.write_text(json.dumps(row) + "\n")
    with pytest.raises(finalizer.FinalizationError, match="stale resolution_digest"):
        inventory.review_dispositions([prefix])


def test_rebuild_cannot_silently_drop_annotations_or_review_history(tmp_path):
    (tmp_path / "coverage.json").write_text(json.dumps({
        "uniprot_discovery_sha256": "a" * 64,
        "review_input_sha256": {"reports/b.resolved.jsonl": "b" * 64,
                               "reports/b.review-decisions.jsonl": "c" * 64}}))
    with pytest.raises(inventory.cm.CrossMechError, match="refusing to discard"):
        inventory.preserve_projection_inputs(tmp_path, set(), [])
    with pytest.raises(inventory.cm.CrossMechError, match="previous review batches"):
        inventory.preserve_projection_inputs(tmp_path, {"uniprot_discovery_sha256"}, [])
    inventory.preserve_projection_inputs(tmp_path, {"uniprot_discovery_sha256"}, [Path("reports/b")])
    (tmp_path / "coverage.json").write_text('{"schema_version":3}')
    with pytest.raises(inventory.cm.CrossMechError, match="unsupported published inventory schema"):
        inventory.preserve_projection_inputs(tmp_path, set(), [])
