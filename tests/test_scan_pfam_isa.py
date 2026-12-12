"""Release publication and replay through the normal CLI with synthetic search inputs."""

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
import scan_pfam_isa as scan  # noqa: E402
from test_pfam_isa_hmmer import search_fixture  # noqa: E402
from test_enolase_specificity_panel import ACCESSION, NEGATIVE  # noqa: E402
import test_pfam_isa_inputs as selector_fixtures  # noqa: E402

reviewed_cohort = selector_fixtures.cohort
enolase_c_model = selector_fixtures.test_model


def _case(tmp_path, monkeypatch, *, hit=True, returncode=0):
    """Use real input/receipt verification with a test-only miniature model and search."""
    slug, _ = inputs.PILOT_MODELS[ACCESSION]
    sample = search_fixture(tmp_path, monkeypatch, hit=hit, returncode=returncode)
    binary = sample["executable"]
    pid = "UniProtKB:P00001"
    # Distinguish the artificial target from a release-pinned human control.
    binary.write_text(binary.read_text().replace(NEGATIVE, pid))
    model = tmp_path / f"{ACCESSION}.hmm"
    model.write_bytes(sample["profile"])
    monkeypatch.setitem(inputs.PILOT_MODELS, ACCESSION, (slug, hashlib.sha256(model.read_bytes()).hexdigest()))
    sequence = "A" * 20
    target = {
        "protein_id": pid, "protein_label": "Synthetic ISA test",
        "taxon_id": "NCBITaxon:9606", "taxon_label": "Homo sapiens",
        "reviewed": True, "fragment": False, "uniprot_release": "2026_03", "sequence_version": 1,
        "sequence": sequence, "sequence_length": len(sequence),
        "sequence_sha256": hashlib.sha256(sequence.encode()).hexdigest(),
    }
    registry = tmp_path / "registry.jsonl"
    registry.write_text(inputs.canonical_json(target) + "\n")
    revision = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True).strip()

    def launch(output, *mode):
        argv = [
            "--registry", str(registry), "--registry-sha256", hashlib.sha256(registry.read_bytes()).hexdigest(),
            "--release", "2026_03", "--revision", revision, "--model", str(model),
            "--output", str(output), "--hmmsearch", str(binary), "--protein-id", pid, *mode,
        ]
        return scan.execute(scan.parser().parse_args(argv))

    return launch


def _rows(path):
    with gzip.open(path, "rt") as stream:
        return [json.loads(line) for line in stream]


def _contents(directory):
    return {p.relative_to(directory): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob("*") if p.is_file()}


def test_normal_replay_preserves_result_bytes_and_independent_run_has_new_evidence(tmp_path, monkeypatch):
    launch = _case(tmp_path, monkeypatch)
    first, second = tmp_path / "first", tmp_path / "second"
    launch(first)
    assert not first.exists()
    launch(first, "--apply")
    before = _contents(first)
    with monkeypatch.context() as patch:
        patch.setattr(scan, "run_search", lambda **_: pytest.fail("repeat re-executed the search"))
        launch(first, "--verify")
        launch(first, "--apply")
    assert _contents(first) == before

    launch(second, "--apply")
    runs = [json.loads((root / "manifest.json").read_bytes()) for root in (first, second)]
    assert runs[0]["run_id"] != runs[1]["run_id"]
    occurrences, evidence = [], []
    for root, run in zip((first, second), runs):
        partition = root / ACCESSION
        occurrence, = _rows(partition / "occurrences.jsonl.gz")
        observation, = _rows(partition / "evidence.jsonl.gz")
        coverage, = _rows(partition / "coverage.jsonl.gz")
        assert occurrence["intervals"] == [{"start": 2, "end": 7}]
        assert coverage["status"] == "ISA_HIT" and coverage["occurrence_ids"] == [occurrence["occurrence_id"]]
        assert observation["occurrence_id"] == occurrence["occurrence_id"]
        assert observation["run_id"] == coverage["run_id"] == run["run_id"]
        native = observation["native"]
        assert (native["alignment_from"], native["alignment_to"]) == (2, 7)
        assert (native["envelope_from"], native["envelope_to"]) == (1, 8)
        assert (native["hmm_from"], native["hmm_to"]) == (1, 6)
        assert (observation["search_space_z"], observation["domain_search_space_domz"]) == (1, 1)
        raw = (root / observation["raw_file"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == observation["raw_sha256"]
        assert raw.splitlines()[observation["line"] - 1].decode().split()[0] == occurrence["protein_id"]
        index, = _rows(root / "index.jsonl.gz")
        assert (index["occurrence_id"], index["partition"], index["line"]) == (
            occurrence["occurrence_id"], ACCESSION, 1,
        )
        assert run["state"] == "COMPLETE"
        occurrences.append(occurrence)
        evidence.append(observation["evidence_id"])
    assert occurrences[0] == occurrences[1]
    assert evidence[0] != evidence[1]

    pinned_binary = json.loads((second / "plan.json").read_bytes())["executable_sha256"]
    (tmp_path / "synthetic-hmmsearch").unlink()
    relocated = tmp_path / "relocated"
    second.rename(relocated)
    launch(relocated, "--verify", "--executable-sha256", pinned_binary)


def test_interrupted_generation_can_retry_without_publishing_no_hits(tmp_path, monkeypatch):
    launch = _case(tmp_path, monkeypatch, hit=False)
    output = tmp_path / "release"
    original = scan.run_search

    def interrupt(**kwargs):
        original(**kwargs)
        raise InterruptedError("simulated interruption after raw output")

    with monkeypatch.context() as patch:
        patch.setattr(scan, "run_search", interrupt)
        with pytest.raises(InterruptedError):
            launch(output, "--apply")
    assert not output.exists()

    launch(output, "--apply")
    coverage, = _rows(output / ACCESSION / "coverage.jsonl.gz")
    assert coverage["status"] == "NO_REPORTED_HIT" and coverage["occurrence_ids"] == []
    assert _rows(output / ACCESSION / "occurrences.jsonl.gz") == []
    assert _rows(output / ACCESSION / "evidence.jsonl.gz") == []
    assert json.loads((output / "manifest.json").read_bytes())["totals"] == {
        "targets": 1, "occurrences": 0, "hit_targets": 0, "no_hits": 1, "residues": 20,
    }
    launch(output, "--verify")


def test_failed_search_cannot_publish_a_negative(tmp_path, monkeypatch):
    launch = _case(tmp_path, monkeypatch, hit=False, returncode=1)
    output = tmp_path / "failed"
    with pytest.raises(subprocess.CalledProcessError):
        launch(output, "--apply")
    assert not output.exists()


@pytest.mark.parametrize("mode", [(), ("--apply",), ("--verify",)])
def test_supplied_empty_executable_digest_is_rejected(tmp_path, monkeypatch, mode):
    launch = _case(tmp_path, monkeypatch)
    output = tmp_path / "result"
    with pytest.raises(ValueError, match="invalid executable SHA-256"):
        launch(output, *mode, "--executable-sha256", "")
    assert not output.exists()


def test_lone_empty_collection_pin_is_rejected(tmp_path, monkeypatch):
    launch = _case(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="collection manifest requires"):
        launch(tmp_path / "result", "--collection-manifest-sha256", "")


@pytest.mark.parametrize("file", ["manifest.json", f"{ACCESSION}/search.json"])
def test_replay_requires_json_objects_for_receipts(tmp_path, monkeypatch, file):
    launch = _case(tmp_path, monkeypatch)
    output = tmp_path / "result"
    launch(output, "--apply")
    (output / file).write_bytes(b"[]\n")
    with pytest.raises(ValueError, match="expected a JSON object"):
        launch(output, "--verify")


@pytest.mark.parametrize("field", ["started_at", "finished_at"])
def test_replay_requires_utc_for_both_run_timestamps(tmp_path, monkeypatch, field):
    from datetime import datetime, timedelta, timezone

    launch = _case(tmp_path, monkeypatch)
    output = tmp_path / "result"
    launch(output, "--apply")
    path = output / "manifest.json"
    manifest = json.loads(path.read_bytes())
    instant = datetime.fromisoformat(manifest[field])
    manifest[field] = instant.astimezone(timezone(timedelta(hours=1))).isoformat()
    path.write_bytes(scan.json_bytes(manifest))
    with pytest.raises(ValueError, match="UTC run timestamps"):
        launch(output, "--verify")


@pytest.mark.parametrize("leaf", [ACCESSION + "/occurrences.jsonl.gz", "index.jsonl.gz"])
def test_corrupt_published_output_is_rejected_and_retained(tmp_path, monkeypatch, leaf):
    launch = _case(tmp_path, monkeypatch)
    output = tmp_path / "published"
    launch(output, "--apply")
    corrupted = output / leaf
    corrupted.write_bytes(gzip.compress(b'{"tampered":true}\n', mtime=0))
    # Repairing the file inventory's digest cannot repair a scientific projection.
    manifest = output / "manifest.json"
    altered = json.loads(manifest.read_bytes())
    altered["files"][leaf] = hashlib.sha256(corrupted.read_bytes()).hexdigest()
    manifest.write_text(inputs.canonical_json(altered) + "\n")
    evidence = _contents(output)
    for mode in ("--verify", "--apply"):
        with pytest.raises(ValueError):
            launch(output, mode)
        assert _contents(output) == evidence


def test_replay_accepts_identical_rows_with_different_pinned_gzip_bytes(tmp_path, monkeypatch):
    launch = _case(tmp_path, monkeypatch)
    output = tmp_path / "repacked"
    launch(output, "--apply")
    leaf = f"{ACCESSION}/occurrences.jsonl.gz"
    table = output / leaf
    manifest = output / "manifest.json"
    original_manifest_pin = hashlib.sha256(manifest.read_bytes()).hexdigest()
    original = table.read_bytes()
    repacked = gzip.compress(gzip.decompress(original), mtime=123)
    assert repacked != original
    table.write_bytes(repacked)

    with pytest.raises(ValueError):
        launch(output, "--verify")  # Historical manifest still pins the original gzip bytes.

    resealed = json.loads(manifest.read_bytes())
    resealed["files"][leaf] = hashlib.sha256(repacked).hexdigest()
    manifest.write_text(inputs.canonical_json(resealed) + "\n")
    with pytest.raises(ValueError, match="manifest SHA-256"):
        launch(output, "--verify", "--manifest-sha256", original_manifest_pin)
    launch(output, "--verify", "--manifest-sha256", hashlib.sha256(manifest.read_bytes()).hexdigest())
    assert table.read_bytes() == repacked


def test_cli_plans_one_reviewed_control_cohort_for_two_models(
    reviewed_cohort, enolase_c_model, monkeypatch, capsys,
):
    directory, manifest, registry_digest, _, targets = reviewed_cohort
    # Both miniature profiles use their real, distinct trait mappings from Git.
    n_model = directory / "enolase-n.hmm"
    n_model.write_bytes(enolase_c_model.read_bytes()
                        .replace(b"Enolase_C", b"Enolase_N").replace(b"PF00113.29", b"PF03952.22"))
    slug, _ = inputs.PILOT_MODELS[ACCESSION]
    monkeypatch.setitem(inputs.PILOT_MODELS, ACCESSION, (slug, hashlib.sha256(n_model.read_bytes()).hexdigest()))
    monkeypatch.setattr(scan, "run_search", lambda **_: pytest.fail("plan executed HMMER"))
    destination = directory / "unused" / "result"
    manifest_path = directory / "manifest.json"

    def plan():
        manifest_path.write_text(inputs.canonical_json(manifest) + "\n")
        monkeypatch.setattr(sys, "argv", ["scan_pfam_isa.py",
            "--collection-manifest", str(manifest_path),
            "--collection-manifest-sha256", hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            "--registry", str(directory / "protein_registry.jsonl"), "--registry-sha256", registry_digest,
            "--release", "2026_03", "--revision", selector_fixtures.REVISION, "--output", str(destination),
            "--hmmsearch", sys.executable, "--model", str(enolase_c_model), "--model", str(n_model),
        ])
        before = _contents(directory)
        status = scan.main()
        assert _contents(directory) == before and not destination.parent.exists()
        return status

    assert plan() == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["state"] == "PLANNED" and summary["models"] == ["PF00113.29", ACCESSION]
    assert summary["targets"] == len(targets)
    assert summary["residues"] == sum(target["sequence_length"] for target in targets.values())
    collection = summary["collection"]
    assert collection["source_scope"] == "control" and collection["complete_input"] is False
    assert collection["algorithm"] == "taxon-round-robin-sha256-v1"
    assert collection["source"] == manifest["source"] and collection["cohort"] == manifest["cohort"]

    manifest["source_scope"] = "release"
    assert plan() == 1
    failure = capsys.readouterr()
    assert not failure.out and "source" in failure.err
