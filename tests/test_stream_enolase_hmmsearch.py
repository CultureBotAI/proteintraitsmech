"""Check how the diskless worker binds each HMMER cwd to its remote profile root (#1463)."""

import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
import stream_enolase_hmmsearch as stream  # noqa: E402


@pytest.fixture
def replay(tmp_path, monkeypatch):
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    alias = tmp_path / "current"
    alias.symlink_to(profiles, target_is_directory=True)
    binary = tmp_path / "hmmsearch"
    binary.write_bytes(b"test binary")
    monkeypatch.setattr(stream, "M5_BINARY_SHA256", stream.sha(binary.read_bytes()))
    fasta = b">control\nACDE\n"
    (profiles / "targets.fasta").write_bytes(fasta)
    models = []
    calls = []
    for accession, threshold in stream.CUTOFFS.items():
        directory = profiles / accession
        directory.mkdir()
        payload = accession.encode()
        (directory / "model.hmm").write_bytes(payload)
        models.append(
            dict(accession=accession, threshold=threshold, model_sha256=stream.sha(payload))
        )
    (profiles / "receipt.json").write_text(
        json.dumps(
            {
                "hmmsearch_sha256": stream.M5_BINARY_SHA256,
                "fasta_sha256": stream.sha(fasta),
                "models": models,
            }
        )
    )

    def run(argv, *, input, **kwargs):
        if argv[0] == "ssh":
            response = stream.measure(json.loads(input))
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(response).encode())
        calls.append(kwargs["cwd"])
        (descriptor,) = kwargs["pass_fds"]
        assert argv[2] == f"/dev/fd/{descriptor}"
        os.write(descriptor, b"# native table\n# [ok]\n")
        return subprocess.CompletedProcess(
            argv, 0, stdout=b"//\n[ok]\n", stderr=b"diagnostic on stderr\n"
        )

    monkeypatch.setattr(subprocess, "run", run)
    args = SimpleNamespace(
        output=tmp_path / "out",
        local_run=profiles,
        executable=str(binary),
        profiles=str(alias),
        host="m5",
        host_key_alias=None,
    )
    return args, calls


def test_aliased_root_records_physical_native_search_directories(replay):
    args, calls = replay
    stream.replay(args)
    receipt = json.loads((args.output / "stream-receipt.json").read_bytes())
    root = Path(args.profiles).resolve(strict=True)
    assert receipt["profiles"] == str(root)
    assert calls == [str(root / accession) for accession in stream.CUTOFFS]
    assert [m["cwd"] for m in receipt["models"]] == calls


def test_redirected_model_directory_stops_before_any_search(replay, tmp_path):
    args, calls = replay
    directory = args.local_run / "TIGR01060.2"
    outside = tmp_path / "outside"
    directory.rename(outside)
    directory.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="remote model directory"):
        stream.replay(args)
    assert calls == []
    assert not args.output.exists()


def test_receipt_records_the_executable_used_for_each_search(replay):
    args, _ = replay
    binary = Path(args.executable)
    args.executable = f"{binary.parent}/./{binary.name}"
    stream.replay(args)
    receipt = json.loads((args.output / "stream-receipt.json").read_bytes())
    assert receipt["executable"] == str(binary)
    assert all(model["arguments"][0] == receipt["executable"] for model in receipt["models"])


def test_successful_diagnostic_is_retained_apart_from_native_outputs(replay):
    args, _ = replay
    stream.replay(args)
    receipt = json.loads((args.output / "stream-receipt.json").read_bytes())
    assert receipt["schema_version"] == 2
    for model in receipt["models"]:
        dest = args.output / model["accession"]
        assert (dest / "hits.domtblout").read_bytes() == b"# native table\n# [ok]\n"
        assert (dest / "stderr.log").read_bytes() == b"diagnostic on stderr\n"
        assert model["stderr_sha256"] == stream.sha((dest / "stderr.log").read_bytes())
