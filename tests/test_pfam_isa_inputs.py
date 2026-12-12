"""Offline input-contract tests for the bounded Pfam ISA scanner."""

import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pfam_isa_inputs as inputs  # noqa: E402

REVISION = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True).strip()
CONTROL = json.loads((ROOT / "data/methods/enolase-eno2-reference/protein_registry.jsonl").read_bytes())


def registry(tmp_path, rows):
    path = tmp_path / "registry.jsonl"
    raw = "".join(inputs.canonical_json(row) + "\n" for row in rows).encode()
    path.write_bytes(raw)
    return path, hashlib.sha256(raw).hexdigest()


def targets(tmp_path, rows, ids=(), release="2026_03"):
    path, digest = registry(tmp_path, rows)
    return inputs.load_targets(path, digest, ids, release, repo=ROOT, revision=REVISION)


def test_canonical_targets_keep_accessions_with_identical_sequence_and_unknown_fragment(tmp_path):
    other = dict(CONTROL, protein_id="UniProtKB:P00001", fragment=True)
    projected, source = targets(tmp_path, [other, CONTROL])
    assert list(projected) == [other["protein_id"], CONTROL["protein_id"]]
    assert projected[other["protein_id"]]["fragment"] is True
    assert projected[CONTROL["protein_id"]]["fragment"] is None
    assert source["registry_rows"] == 2
    assert set(source["control_pin_files"]) == set(inputs.CONTROLS)
    path = tmp_path / "registry.jsonl"
    assert projected[CONTROL["protein_id"]]["registry_line_sha256"] == hashlib.sha256(
        path.read_bytes().splitlines(keepends=True)[1]
    ).hexdigest()


@pytest.mark.parametrize(("changes", "message"), [
    ({"sequence_version": 100}, "differs from pinned"),
    ({"taxon_id": "NCBITaxon:1"}, "differs from pinned"),
    ({"sequence_sha256": "0" * 64}, "does not match sequence"),
    ({"sequence_length": True}, "positive integer"),
    ({"fragment": 1}, "must be true or false"),
    ({"reviewed": False}, "expected a reviewed canonical"),
    ({"protein_id": "UniProtKB:P09104-2", "isoform": 2}, "expected a reviewed canonical"),
])
def test_target_identity_rejects_tamper(tmp_path, changes, message):
    with pytest.raises(ValueError, match=message):
        targets(tmp_path, [dict(CONTROL, **changes)])


def test_selected_subset_and_full_cohort_have_distinct_release_contracts(tmp_path):
    earlier = dict(CONTROL, protein_id="UniProtKB:P00001", uniprot_release="2026_02")
    rows = [earlier, CONTROL]
    assert list(targets(tmp_path, rows, [CONTROL["protein_id"]])[0]) == [CONTROL["protein_id"]]
    with pytest.raises(ValueError, match="expected a reviewed canonical"):
        targets(tmp_path, rows)
    with pytest.raises(ValueError, match="incomplete"):
        targets(tmp_path, rows, ["UniProtKB:P12345"])
    with pytest.raises(ValueError, match="duplicate"):
        targets(tmp_path, [CONTROL, CONTROL])
    with pytest.raises(ValueError, match="duplicate requested"):
        targets(tmp_path, [CONTROL], [CONTROL["protein_id"]] * 2)


def test_registry_snapshot_pin_and_canonical_encoding(tmp_path):
    path, _ = registry(tmp_path, [CONTROL])
    with pytest.raises(ValueError, match="registry SHA-256 mismatch"):
        inputs.load_targets(path, "0" * 64, [], "2026_03", repo=ROOT, revision=REVISION)
    bad = json.dumps(CONTROL).encode() + b"\n"
    path.write_bytes(bad)
    with pytest.raises(ValueError, match="noncanonical"):
        inputs.load_targets(path, hashlib.sha256(bad).hexdigest(), [], "2026_03", repo=ROOT,
                            revision=REVISION)


@pytest.fixture
def test_model(tmp_path, monkeypatch):
    # Private HMM bytes are unnecessary for contract tests. Trust this miniature
    # only inside pytest; the executable retains its four fixed release digests.
    raw = b"HMMER3/f [test]\nNAME  Enolase_C\nACC   PF00113.29\nLENG  4\nALPH  amino\nGA    5 6;\n//\n"
    path = tmp_path / "test.hmm"
    path.write_bytes(raw)
    slug, _ = inputs.PILOT_MODELS["PF00113.29"]
    monkeypatch.setitem(inputs.PILOT_MODELS, "PF00113.29", (slug, hashlib.sha256(raw).hexdigest()))
    return path


def test_mapping_binds_hmm_and_git_blobs_in_sparse_checkout(test_model):
    (mapping, raw), = inputs.load_models(ROOT, REVISION, [test_model])
    assert mapping["trait_id"] == "Pfam:PF00113" and mapping["model_accession"] == "PF00113.29"
    assert mapping["sequence_ga"] == 5 and mapping["domain_ga"] == 6
    for key in ("trait", "catalogue"):
        blob = subprocess.check_output(["git", "-C", ROOT, "show", f"{REVISION}:{mapping[key + '_path']}"])
        assert hashlib.sha256(blob).hexdigest() == mapping[key + "_sha256"]
    assert hashlib.sha256(raw).hexdigest() == mapping["model_sha256"]
    assert mapping["mapping_id"] == "isa-mapping:" + mapping["mapping_sha256"]
    assert mapping["mapping_sha256"] == inputs.value_sha256(
        {k: v for k, v in mapping.items() if k not in {"revision", "mapping_id", "mapping_sha256"}}
    )
    with pytest.raises(ValueError, match="duplicate"):
        inputs.load_models(ROOT, REVISION, [test_model] * 2)
    with pytest.raises(ValueError, match="full Git commit"):
        inputs.load_models(ROOT, "HEAD", [test_model])
    test_model.write_bytes(raw.replace(b"5 6", b"1 2"))
    with pytest.raises(ValueError, match="differs from pinned"):
        inputs.load_models(ROOT, REVISION, [test_model])


@pytest.mark.parametrize(("field", "old", "new", "error"), [
    ("catalogue", b"hmmsearch --cut_ga Pfam-A.hmm", b"hmmsearch --cut_nc Pfam-A.hmm", "gathering-cutoff"),
    ("trait", b"identifier: Pfam:PF00113", b"identifier: Pfam:PF03952", "map exactly"),
])
def test_changed_method_or_trait_cannot_borrow_signature(test_model, monkeypatch, field, old, new, error):
    original = inputs._git_blob

    def changed(repo, revision, path):
        raw = original(repo, revision, path)
        return raw.replace(old, new) if (path == inputs.CATALOGUE) == (field == "catalogue") else raw

    monkeypatch.setattr(inputs, "_git_blob", changed)
    with pytest.raises(ValueError, match=error):
        inputs.load_models(ROOT, REVISION, [test_model])


def test_rejects_truncated_archive_even_after_selected_member(tmp_path, monkeypatch, test_model):
    # Exercise publication and EOF verification independently of the large release download.
    monkeypatch.setattr(inputs, "archive_digest", lambda source: None)
    archive = tmp_path / "test.gz"
    output = tmp_path / "profiles"
    archive.write_bytes(gzip.compress(test_model.read_bytes() + b"HMMER3/f unfinished"))
    with pytest.raises(ValueError, match="incomplete HMM"):
        inputs.extract_profiles(archive, ["PF00113"], output)
    assert not output.exists()
    archive.write_bytes(gzip.compress(test_model.read_bytes()))
    inputs.extract_profiles(archive, ["PF00113"], output)
    assert (output / "PF00113.29.hmm").read_bytes() == test_model.read_bytes()
    with pytest.raises(FileExistsError):
        inputs.extract_profiles(archive, ["PF00113"], output)


def test_unknown_signature_or_unverified_archive_cannot_produce_models(tmp_path):
    bad = tmp_path / "other.hmm"
    bad.write_bytes(b"HMMER3/f\nACC   PF12345.1\n//\n")
    with pytest.raises(ValueError, match="unsupported"):
        inputs.load_models(ROOT, REVISION, [bad])
    output = tmp_path / "profiles"
    with pytest.raises(ValueError, match="archive size"):
        inputs.extract_profiles(bad, ["PF00113"], output)
    assert not output.exists()
    with pytest.raises(ValueError, match="distinct Pfam"):
        inputs.extract_profiles(bad, ["PF12345"], output)
    assert not output.exists()


@pytest.fixture
def cohort(tmp_path):
    rows = [dict(CONTROL, protein_id="UniProtKB:P00001", fragment=False), CONTROL]
    path, digest = registry(tmp_path, rows)
    path = path.rename(tmp_path / "protein_registry.jsonl")
    projected, _ = inputs.load_targets(path, digest, [], "2026_03", repo=ROOT, revision=REVISION)
    fasta = inputs.canonical_registry_fasta(projected.values())
    flags = b"protein_id\tfragment\nUniProtKB:P00001\tfalse\nUniProtKB:P09104\ttrue\n"
    (tmp_path / "targets.fasta").write_bytes(fasta)
    (tmp_path / "fragments.tsv").write_bytes(flags)
    length = CONTROL["sequence_length"]
    manifest = {
        "algorithm": "taxon-round-robin-sha256-v1", "seed": "test", "release": "2026_03",
        "requested_entries": 2, "input_sha256": "a" * 64,
        "source": {"entries": 3, "taxa": 2, "fragments": 1, "residues": length * 3},
        "cohort": {"entries": 2, "taxa": 1, "fragments": 1, "residues": length * 2,
                   "shortest": length, "longest": length},
        "outputs": {"protein_registry.jsonl": digest, "targets.fasta": hashlib.sha256(fasta).hexdigest(),
                    "fragments.tsv": hashlib.sha256(flags).hexdigest()},
    }
    return tmp_path, manifest, digest, fasta, projected


def bind_fixture(cohort, *, pin=None):
    directory, manifest, digest, fasta, projected = cohort
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode()
    path = directory / "manifest.json"
    path.write_bytes(raw)
    return inputs.bind_cohort(path, pin or hashlib.sha256(raw).hexdigest(), digest, fasta, projected, "2026_03")


def test_verified_cohort_attaches_consistent_flags_after_full_replay(cohort):
    *_, targets = cohort
    assert targets[CONTROL["protein_id"]]["fragment"] is None
    proof = bind_fixture(cohort)
    assert targets[CONTROL["protein_id"]]["fragment"] is True
    assert targets["UniProtKB:P00001"]["fragment"] is False
    assert proof == {**cohort[1], "manifest_sha256": hashlib.sha256((cohort[0] / "manifest.json").read_bytes()).hexdigest()}
    assert bind_fixture(cohort) == proof


@pytest.mark.parametrize(("file", "error"), [
    ("targets.fasta", "FASTA"), ("fragments.tsv", "extra rows"), ("protein_registry.jsonl", "extra rows"),
])
def test_changed_cohort_file_withholds_all_fragment_updates(cohort, file, error):
    directory, *_, targets = cohort
    with (directory / file).open("ab") as stream:
        stream.write(b"extra\n")
    with pytest.raises(ValueError, match=error):
        bind_fixture(cohort)
    assert targets[CONTROL["protein_id"]]["fragment"] is None


@pytest.mark.parametrize("section,key,value,error", [
    ("cohort", "entries", 2.0, "cohort census"), ("cohort", "residues", 10, "cohort census"),
    ("cohort", "taxa", 0, "cohort census"), ("cohort", "shortest", 1, "cohort census"),
    ("cohort", "longest", 5, "cohort census"), ("cohort", "fragments", False, "cohort census"),
    ("source", "fragments", 100, "source census"), ("outputs", "../other", "a" * 64, "output paths"),
    ("outputs", "protein_registry.jsonl", "0" * 64, "full cohort"),
    ("outputs", "fragments.tsv", "1" * 64, "SHA-256 mismatch"),
])
def test_repinned_invalid_cohort_declaration_is_rejected(cohort, section, key, value, error):
    cohort[1][section][key] = value
    with pytest.raises(ValueError, match=error):
        bind_fixture(cohort)
    assert cohort[-1][CONTROL["protein_id"]]["fragment"] is None


def test_cohort_rejects_wrong_pin_subset_and_conflicting_flag(cohort):
    with pytest.raises(ValueError, match="manifest SHA-256"):
        bind_fixture(cohort, pin="f" * 64)
    with pytest.raises(ValueError, match="full cohort"):
        bind_fixture((*cohort[:-1], {CONTROL["protein_id"]: cohort[-1][CONTROL["protein_id"]]}))
    path = cohort[0] / "fragments.tsv"
    data = path.read_bytes().replace(b"P00001\tfalse", b"P00001\ttrue")
    path.write_bytes(data)
    cohort[1]["outputs"]["fragments.tsv"] = hashlib.sha256(data).hexdigest()
    with pytest.raises(ValueError, match="flag conflicts"):
        bind_fixture(cohort)
    assert cohort[-1][CONTROL["protein_id"]]["fragment"] is None


def test_cohort_rechecks_registry_identity_and_consistency_of_source_counts(cohort):
    _, manifest, *_, targets = cohort
    manifest["source"]["entries"] = manifest["cohort"]["entries"]
    with pytest.raises(ValueError, match="source census"):
        bind_fixture(cohort)
    manifest["source"]["entries"] += 1
    targets[CONTROL["protein_id"]]["sequence_version"] += 1
    with pytest.raises(ValueError, match="metadata disagrees"):
        bind_fixture(cohort)
    assert targets[CONTROL["protein_id"]]["fragment"] is None
