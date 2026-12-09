"""Regression tests for comparing diskless M5 searches with the local HMMER panel."""

import hashlib
import json
from pathlib import Path
import sys

import pytest

from test_enolase_specificity_panel import (
    ACCESSION,
    EMPTY_MAIN,
    EMPTY_TABLE,
    EXECUTABLE,
    HIT_MAIN,
    HIT_TABLE,
    NEGATIVE,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
import verify_enolase_stream as verifier  # noqa: E402


def save(path, data):
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def pair(tmp_path):
    local, stream = tmp_path / "local", tmp_path / "stream"
    local.mkdir()
    stream.mkdir()
    profiles = Path("/m5/models")
    executable = "/m5/bin/hmmsearch"
    fasta_sha = save(local / "targets.fasta", f">{NEGATIVE}\nACDEFGHIKLMNPQRSTVWY\n".encode())
    receipt = {
        "schema_version": 1,
        "hmmsearch_sha256": verifier.M5_BINARY_SHA,
        "targets": [{"protein_id": NEGATIVE, "sequence_length": 20}],
        "controls": {"file_sha256": save(local / "controls.tsv", b"controls\n")},
        "results_sha256": save(local / "results.tsv", b"results\n"),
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
    for acc, spec in verifier.panel.MODELS.items():
        (local / acc).mkdir()
        (stream / acc).mkdir()
        local_args = [str(EXECUTABLE), *verifier.panel.search_args(spec)]
        remote_args = [executable, *local_args[1:]]
        remote_args[2], remote_args[-1] = "/dev/stderr", "-"
        main, table = (HIT_MAIN, HIT_TABLE) if acc == ACCESSION else (EMPTY_MAIN, EMPTY_TABLE)
        cutoff = spec["threshold"]
        main = main.replace(ACCESSION, acc).replace("GA cutoffs", f"{cutoff} cutoffs")
        table = table.replace(ACCESSION, acc).replace("--cut_ga", f"--cut_{cutoff.lower()}")
        main = main.replace(
            "//\n[ok]\n",
            "# CPU time: 0.00u 0.00s 00:00:00.00 Elapsed: 00:00:00.00\n# Mc/sec: 1.01\n//\n[ok]\n",
        )
        model_sha = save(local / acc / "model.hmm", acc.encode())
        reference = {
            "accession": acc,
            "model_name": "Enolase_N",
            "model_length": 6,
            "model_sha256": model_sha,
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
    streamed["local_receipt_sha256"] = save(local / "receipt.json", json.dumps(receipt).encode())
    (stream / "stream-receipt.json").write_text(json.dumps(streamed))
    return local, stream


def test_agreement_with_changed_io_paths_timing_and_true_empty_hits(pair):
    assert verifier.verify(*pair) == 1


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
