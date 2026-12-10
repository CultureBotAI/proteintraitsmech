"""Regression tests for comparing diskless M5 searches with the local HMMER panel."""

import hashlib
import json
from pathlib import Path
import sys

import pytest

from test_enolase_specificity_panel import (
    ACCESSION,
    ANNOTATION,
    EMPTY_MAIN,
    EMPTY_TABLE,
    EXECUTABLE,
    HIT_MAIN,
    HIT_ROW,
    HIT_TABLE,
    NEGATIVE,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
import verify_enolase_stream as verifier  # noqa: E402


def save(path, data):
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def pair(tmp_path, monkeypatch):
    local, stream = tmp_path / "local", tmp_path / "stream"
    local.mkdir()
    stream.mkdir()
    profiles = Path("/m5/models")
    executable = "/m5/bin/hmmsearch"
    sequence = "ACDEFGHIKLMNPQRSTVWY"
    fasta_sha = save(local / "targets.fasta", f">{NEGATIVE}\n{sequence}\n".encode())
    control = dict(
        protein_id=NEGATIVE,
        expected="negative",
        label="PGK1",
        rationale="Different family",
        uniprot_release="2026_03",
        sequence_version=1,
        sequence_sha256=hashlib.sha256(sequence.encode()).hexdigest(),
    )
    fields = verifier.panel.CONTROL_FIELDS
    raw_manifest = "\t".join(fields) + "\n" + "\t".join(str(control[k]) for k in fields) + "\n"
    registered = tmp_path / "independent-controls.tsv"
    registered.write_text(raw_manifest)
    monkeypatch.setattr(verifier, "REGISTERED_MANIFESTS", (registered,))
    fixture_pins = {}
    monkeypatch.setattr(verifier, "PROFILE_SHA256", fixture_pins)
    target = {k: control[k] for k in ("protein_id", *verifier.panel.SEQUENCE_PIN_FIELDS)}
    target.update(reviewed=True, taxon_id="NCBITaxon:9606", sequence_length=len(sequence))
    row = dict(target, sequence=sequence, protein_label="PGK1", taxon_label="Homo sapiens")
    registry = tmp_path / "independent-registry.jsonl"
    registry.write_text(verifier.panel.canonical_json(row) + "\n")
    monkeypatch.setattr(verifier, "REGISTRY", registry)
    full_registry = registry.read_bytes() + verifier.REFERENCE.read_bytes()
    target.update(
        registry_line=1, registry_line_sha256=hashlib.sha256(registry.read_bytes()).hexdigest()
    )
    receipt = {
        "schema_version": 1,
        "method": "HMMER hmmsearch",
        "hmmer_version": "3.4",
        "profile_match_only": True,
        "grounding_eligible": False,
        "coordinate_system": "1-based inclusive",
        "hmmsearch_sha256": verifier.M5_BINARY_SHA,
        "targets": [target],
        "registry": {"rows": 2, "sha256": hashlib.sha256(full_registry).hexdigest()},
        "controls": {
            "file_sha256": save(local / "controls.tsv", raw_manifest.encode()),
            "selected": [control],
        },
        "expected_matches_observed": False,
        "fasta_sha256": fasta_sha,
        "models": [],
    }
    streamed = {
        "schema_version": 1,
        "host": "m5",
        "profiles": str(profiles),
        "executable": executable,
        "hmmsearch_sha256": verifier.M5_BINARY_SHA,
        "fasta_sha256": fasta_sha,
        "models": [],
    }
    result_lines = ["\t".join(verifier.panel.RESULT_FIELDS)]
    for acc, spec in verifier.panel.MODELS.items():
        (local / acc).mkdir()
        (stream / acc).mkdir()
        local_args = [str(EXECUTABLE), *verifier.panel.search_args(spec)]
        remote_args = [executable, *local_args[1:]]
        remote_args[2], remote_args[-1] = "/dev/stderr", "-"
        base = [NEGATIVE, "negative", acc, spec["trait_id"]]
        if acc == ACCESSION:
            main = HIT_MAIN.replace("1.1 1 ", "1.1 2 ").replace(
                ANNOTATION,
                ANNOTATION + "\n   2 ! 20.1 0.0 2e-06 3e-06 1 6 [] 11 16 .. 10 17 .. 0.96",
            )
            table = HIT_TABLE.replace(
                HIT_ROW,
                HIT_ROW.replace("1 1 1e-06", "1 2 1e-06")
                + "\n"
                + f"{NEGATIVE} - 20 Enolase_N {ACCESSION} 6 1e-08 43.2 0.0 "
                + "2 2 2e-06 3e-06 20.1 0.0 1 6 11 16 10 17 0.96 -",
            )
            for measurements in (
                "1 2 2 7 1 8 1 6 22.0 2e-06 2",
                "2 2 11 16 10 17 1 6 20.1 3e-06 3",
            ):
                result_lines.append("\t".join([*base, "MODEL_MATCH", *measurements.split()]))
        else:
            main, table = EMPTY_MAIN, EMPTY_TABLE
            result_lines.append("\t".join([*base, "NO_REPORTED_HIT", *([""] * 11)]))
        cutoff = spec["threshold"]
        main = main.replace(ACCESSION, acc).replace("GA cutoffs", f"{cutoff} cutoffs")
        table = table.replace(ACCESSION, acc).replace("--cut_ga", f"--cut_{cutoff.lower()}")
        main = main.replace(
            "//\n[ok]\n",
            "# CPU time: 0.00u 0.00s 00:00:00.00 Elapsed: 00:00:00.00\n# Mc/sec: 1.01\n//\n[ok]\n",
        )
        # Miniature model headers isolate the native-output checks from the release archives.
        profile = (
            f"HMMER3/f\nNAME  Enolase_N\nACC  {acc}\nLENG  6\n{cutoff}  40.0 20.0;\n//\n".encode()
        )
        model_sha = save(local / acc / "model.hmm", profile)
        fixture_pins[acc] = model_sha
        source_file, source_sha = verifier.panel.SOURCES[spec["source"]]
        reference = {
            "accession": acc,
            "model_name": "Enolase_N",
            "model_length": 6,
            "model_sha256": model_sha,
            "source_release": spec["source"],
            "source_file": source_file,
            "source_sha256": source_sha,
            "threshold": cutoff,
            "sequence_cutoff_bits": "40.0",
            "domain_cutoff_bits": "20.0",
            "cwd": f"/fixture/run/{acc}",
            "arguments": local_args,
            "main_sha256": save(local / acc / "main.out", main.encode()),
            "domtblout_sha256": save(local / acc / "hits.domtblout", table.encode()),
        }
        receipt["models"].append(reference)
        cwd = profiles / acc
        main = (
            main.replace("../targets.fasta", "-")
            .replace("hits.domtblout", "/dev/stderr")
            .replace("1.01\n", "3.45\n")
        )
        table = (
            table.replace(" ".join(local_args), " ".join(remote_args))
            .replace("../targets.fasta", "-")
            .replace(reference["cwd"], str(cwd))
        )
        streamed["models"].append(
            {
                "accession": acc,
                "model_sha256": model_sha,
                "arguments": remote_args,
                "cwd": str(cwd),
                "main_sha256": save(stream / acc / "main.out", main.encode()),
                "domtblout_sha256": save(stream / acc / "hits.domtblout", table.encode()),
            }
        )
    receipt["results_sha256"] = save(
        local / "results.tsv", ("\n".join(result_lines) + "\n").encode()
    )
    streamed["local_receipt_sha256"] = save(local / "receipt.json", json.dumps(receipt).encode())
    (stream / "stream-receipt.json").write_text(json.dumps(streamed))
    return local, stream


def test_agreement_with_changed_io_paths_timing_and_true_empty_hits(pair):
    assert verifier.verify(*pair) == 1


def test_stream_with_dedicated_descriptor_authenticates_its_diagnostics(pair):
    _, stream = pair
    receipt_path = stream / "stream-receipt.json"
    receipt = json.loads(receipt_path.read_bytes())
    receipt["schema_version"] = 2
    for model in receipt["models"]:
        directory = stream / model["accession"]
        model["arguments"][2] = "/dev/fd/8"
        for name, key in (("main.out", "main_sha256"), ("hits.domtblout", "domtblout_sha256")):
            path = directory / name
            model[key] = save(path, path.read_bytes().replace(b"/dev/stderr", b"/dev/fd/8"))
        model["stderr_sha256"] = save(directory / "stderr.log", b"diagnostic\n")
    receipt_path.write_text(json.dumps(receipt))
    assert verifier.verify(*pair) == 1
    (stream / ACCESSION / "stderr.log").write_bytes(b"")
    with pytest.raises(ValueError, match="stderr.log"):
        verifier.verify(*pair)


@pytest.mark.parametrize(
    ("name", "before", "after"),
    [
        ("main.out", "2e-06", "3e-06"),
        ("main.out", "(20 residues searched)", "(21 residues searched)"),
        ("main.out", "GA cutoffs", "TC cutoffs"),
        ("main.out", "[ok]", "[incomplete]"),
        ("hits.domtblout", "2 7 1 8", "3 7 1 8"),
        ("hits.domtblout", "# Date:", "# Other:"),
        ("hits.domtblout", "--seed 42", "--seed 4"),
        ("hits.domtblout", "/m5/models/", "/other/"),
        ("hits.domtblout", "# [ok]", "# [pending]"),
    ],
)
def test_rejects_inconsistent_native_evidence_even_when_capture_digest_matches(
    pair, name, before, after
):
    local, stream = pair
    path = stream / ACCESSION / name
    content = path.read_text()
    assert before in content
    receipt_path = stream / "stream-receipt.json"
    receipt = json.loads(receipt_path.read_text())
    model = next(m for m in receipt["models"] if m["accession"] == ACCESSION)
    model["main_sha256" if name == "main.out" else "domtblout_sha256"] = save(
        path, content.replace(before, after).encode()
    )
    receipt_path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError):
        verifier.verify(local, stream)


@pytest.mark.parametrize("key", ["fasta_sha256", "hmmsearch_sha256", "local_receipt_sha256"])
def test_rejects_unbound_or_changed_inputs(pair, key):
    local, stream = pair
    path = stream / "stream-receipt.json"
    receipt = json.loads(path.read_text())
    receipt[key] = "0" * 64
    path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError):
        verifier.verify(local, stream)


def test_rejects_omitted_model_even_when_other_models_agree(pair):
    local, stream = pair
    path = stream / "stream-receipt.json"
    receipt = json.loads(path.read_text())
    receipt["models"].pop()
    path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="four enolase models"):
        verifier.verify(local, stream)


def local_receipt(pair):
    return json.loads((pair[0] / "receipt.json").read_bytes())


def assert_rehashed_evidence_rejected(pair, receipt):
    local, remote = pair
    stream = json.loads((remote / "stream-receipt.json").read_bytes())
    stream["local_receipt_sha256"] = save(local / "receipt.json", json.dumps(receipt).encode())
    stream["fasta_sha256"] = receipt["fasta_sha256"]
    (remote / "stream-receipt.json").write_text(json.dumps(stream))
    with pytest.raises(ValueError):
        verifier.verify(local, remote)


def test_rehashed_model_substitution_in_both_receipts_is_rejected(pair):
    local, remote = pair
    receipt = local_receipt(pair)
    model = receipt["models"][0]
    acc = model["accession"]
    model["model_sha256"] = save(local / acc / "model.hmm", acc.encode())
    captured = remote / "stream-receipt.json"
    metadata = json.loads(captured.read_bytes())
    metadata["models"][0]["model_sha256"] = model["model_sha256"]
    captured.write_text(json.dumps(metadata))
    assert_rehashed_evidence_rejected(pair, receipt)


@pytest.mark.parametrize(
    ("key", "replacement"),
    [("sequence_cutoff_bits", "0"), ("model_length", 7), ("source_release", "Pfam 1")],
)
def test_validated_model_metadata_comes_from_release(pair, key, replacement):
    receipt = local_receipt(pair)
    receipt["models"][0][key] = replacement
    assert_rehashed_evidence_rejected(pair, receipt)


@pytest.mark.parametrize("argv", [[], ["/fixture/hmmsearch"], ["hmmsearch", "--cut_ga"]])
def test_rejects_incomplete_local_invocation(pair, argv):
    receipt = local_receipt(pair)
    receipt["models"][0]["arguments"] = argv
    assert_rehashed_evidence_rejected(pair, receipt)


def test_rejects_local_threshold_argument_that_disagrees_with_the_native_table(pair):
    receipt = local_receipt(pair)
    receipt["models"][0]["arguments"][4] = "--cut_nc"
    assert_rehashed_evidence_rejected(pair, receipt)


def test_registered_pgk1_cannot_be_replaced_by_a_consistent_synthetic_bundle(pair):
    manifest = verifier.METHODS / "enolase-specificity-controls.tsv"
    with pytest.raises(ValueError, match="independent control manifests"):
        verifier.verify(*pair, expected_manifests=[manifest], protein_ids=[NEGATIVE])


def test_full_registered_cohort_cannot_be_replaced_by_a_canary(pair):
    manifest = verifier.METHODS / "enolase-specificity-controls.tsv"
    with pytest.raises(ValueError, match="requested control cohort"):
        verifier.verify(*pair, expected_manifests=[manifest])


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("registry", "rows", 1),
        ("registry", "sha256", "0" * 64),
        ("target", "registry_line", True),
        ("target", "registry_line", 5),
        ("target", "registry_line_sha256", "0" * 64),
    ],
)
def test_rehashed_registry_provenance_is_checked_against_source(pair, section, field, value):
    receipt = local_receipt(pair)
    metadata = receipt["registry"] if section == "registry" else receipt["targets"][0]
    metadata[field] = value
    assert_rehashed_evidence_rejected(pair, receipt)


def test_explicit_independent_registry_matches_default_projection(pair, tmp_path):
    registry = tmp_path / "combined.jsonl"
    registry.write_bytes(verifier.REGISTRY.read_bytes() + verifier.REFERENCE.read_bytes())
    assert verifier.verify(*pair, expected_registry=registry) == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("profile_match_only", 1),
        ("grounding_eligible", True),
        ("coordinate_system", "0-based"),
        ("hmmer_version", "3.1"),
        ("method", "hmmscan"),
    ],
)
def test_replay_preserves_the_scientific_scope_and_method(pair, field, value):
    receipt = local_receipt(pair)
    receipt[field] = value
    assert_rehashed_evidence_rejected(pair, receipt)


def test_replay_requires_the_original_eligibility_declaration(pair):
    receipt = local_receipt(pair)
    del receipt["grounding_eligible"]
    assert_rehashed_evidence_rejected(pair, receipt)


@pytest.mark.parametrize(
    ("before", "after"),
    [(b"ACDEF", b"CCDEF"), (NEGATIVE.encode(), b"UniProtKB:P06733"), (b"\n", b"\r\n")],
)
def test_rejects_rehashed_fasta_substitution(pair, before, after):
    receipt = local_receipt(pair)
    path = pair[0] / "targets.fasta"
    receipt["fasta_sha256"] = save(path, path.read_bytes().replace(before, after))
    assert_rehashed_evidence_rejected(pair, receipt)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("sequence_length", 21),
        ("uniprot_release", "2026_04"),
        ("sequence_version", 2),
        ("sequence_sha256", "0" * 64),
    ],
)
def test_rejects_inconsistent_target_metadata(pair, field, value):
    receipt = local_receipt(pair)
    receipt["targets"][0][field] = value
    assert_rehashed_evidence_rejected(pair, receipt)


@pytest.mark.parametrize("extra", [NEGATIVE, "UniProtKB:P00338"])
def test_rejects_duplicate_or_misordered_target(pair, extra):
    receipt = local_receipt(pair)
    receipt["targets"].append(dict(receipt["targets"][0], protein_id=extra))
    assert_rehashed_evidence_rejected(pair, receipt)


def test_rejects_substituted_selected_expectation(pair):
    receipt = local_receipt(pair)
    receipt["controls"]["selected"][0]["expected"] = "positive"
    assert_rehashed_evidence_rejected(pair, receipt)


def test_rejects_rehashed_manifest_with_other_release(pair):
    receipt = local_receipt(pair)
    path = pair[0] / "controls.tsv"
    receipt["controls"]["file_sha256"] = save(
        path, path.read_bytes().replace(b"2026_03", b"2026_04")
    )
    assert_rehashed_evidence_rejected(pair, receipt)


@pytest.mark.parametrize("marker", [b"\tNO_REPORTED_HIT\t", b"\t20.1\t"])
def test_rejects_rehashed_results_missing_a_no_hit_or_repeat(pair, marker):
    receipt = local_receipt(pair)
    path = pair[0] / "results.tsv"
    rows = path.read_bytes().splitlines(keepends=True)
    rows.remove(next(row for row in rows if marker in row))
    receipt["results_sha256"] = save(path, b"".join(rows))
    assert_rehashed_evidence_rejected(pair, receipt)


def test_rejects_rehashed_results_with_changed_interval(pair):
    receipt = local_receipt(pair)
    path = pair[0] / "results.tsv"
    receipt["results_sha256"] = save(path, path.read_bytes().replace(b"\t11\t16\t", b"\t12\t16\t"))
    assert_rehashed_evidence_rejected(pair, receipt)


@pytest.mark.parametrize("wrong", [True, 0])
def test_rejects_incorrect_or_nonboolean_agreement(pair, wrong):
    receipt = local_receipt(pair)
    receipt["expected_matches_observed"] = wrong
    assert_rehashed_evidence_rejected(pair, receipt)
