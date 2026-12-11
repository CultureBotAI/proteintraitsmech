#!/usr/bin/env python3
"""Replay the enolase control panel on M5 using a prior run's installed models.

Inputs are a local reference run, an M5 executable and a remote profile directory.
All native output and checksums are saved in a new local directory (#1453, 2026-12-09).
"""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


M5_BINARY_SHA256 = "7feb5e85de675ba5db6d9abf6e0edeb13b173f8d944de484b157e825b37cce98"
CUTOFFS = {"SFLDF00002": "GA", "PF03952.22": "GA", "PF00113.29": "GA", "TIGR01060.2": "TC"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def measured_hash(raw, expected, label):
    digest = sha(raw)
    if digest != expected:
        raise ValueError(f"{label} checksum mismatch")
    return digest


def search(binary, cwd, cutoff, fasta):
    """Drain the domain table independently of the process's stdout and stderr."""
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, "rb") as reader, ThreadPoolExecutor(max_workers=1) as pool:
        with os.fdopen(write_fd, "wb") as writer:
            table = pool.submit(reader.read)
            arguments = [
                str(binary),
                "--domtblout",
                f"/dev/fd/{writer.fileno()}",
                "--noali",
                f"--cut_{cutoff.lower()}",
                "--seed",
                "42",
                "--cpu",
                "0",
                "model.hmm",
                "-",
            ]
            process = subprocess.run(
                arguments, cwd=cwd, input=fasta, capture_output=True, pass_fds=(writer.fileno(),)
            )
        return arguments, process, table.result()


def measure(request):
    """Remote worker. Read fixed files and pass the target FASTA directly to HMMER."""
    binary = Path(request["executable"])
    profiles = Path(request["profiles"])
    if not binary.is_absolute() or not profiles.is_absolute():
        raise ValueError("remote executable and profiles must be absolute paths")
    profiles = profiles.resolve(strict=True)
    digest = measured_hash(binary.read_bytes(), M5_BINARY_SHA256, "M5 hmmsearch")
    fasta = base64.b64decode(request["fasta"], validate=True)
    fasta_hash = measured_hash(fasta, request["fasta_sha256"], "transferred FASTA")
    if set(request["model_hashes"]) != CUTOFFS.keys():
        raise ValueError("expected exactly four enolase models")
    models = []
    for accession in CUTOFFS:
        cwd = profiles / accession
        if cwd.resolve(strict=True) != cwd:
            raise ValueError(f"remote model directory must resolve to {cwd}")
        model_sha = measured_hash(
            (cwd / "model.hmm").read_bytes(), request["model_hashes"][accession], accession
        )
        models.append(dict(accession=accession, cwd=str(cwd), model_sha256=model_sha))

    for model in models:
        arguments, run, table = search(binary, model["cwd"], CUTOFFS[model["accession"]], fasta)
        if run.returncode:
            raise ValueError(
                f"{model['accession']} hmmsearch failed: {run.stderr.decode(errors='replace')}"
            )
        if not run.stdout.endswith(b"//\n[ok]\n") or not table.endswith(b"\n# [ok]\n"):
            raise ValueError(f"{model['accession']} has incomplete native HMMER output")
        measured_hash(
            (Path(model["cwd"]) / "model.hmm").read_bytes(),
            model["model_sha256"],
            model["accession"],
        )
        model.update(
            arguments=arguments,
            main=run.stdout.decode("ascii"),
            table=table.decode("ascii"),
            stderr_b64=base64.b64encode(run.stderr).decode("ascii"),
            main_sha256=sha(run.stdout),
            domtblout_sha256=sha(table),
            stderr_sha256=sha(run.stderr),
        )
    measured_hash(binary.read_bytes(), digest, "M5 hmmsearch after search")
    return {
        "hmmsearch_sha256": digest,
        "executable": str(binary),
        "fasta_sha256": fasta_hash,
        "profiles": str(profiles),
        "models": models,
    }


def replay(args):
    output = args.output.absolute()
    if os.path.lexists(output):
        raise FileExistsError(f"output already exists: {output}")
    raw = (args.local_run / "receipt.json").read_bytes()
    receipt = json.loads(raw)
    fasta = (args.local_run / "targets.fasta").read_bytes()
    fasta_hash = measured_hash(fasta, receipt["fasta_sha256"], "local FASTA")
    if receipt["hmmsearch_sha256"] != M5_BINARY_SHA256:
        raise ValueError(
            "local run used a different hmmsearch binary than the pinned M5 executable"
        )
    models = {m["accession"]: m for m in receipt["models"]}
    if set(models) != CUTOFFS.keys() or len(receipt["models"]) != len(CUTOFFS):
        raise ValueError("local run must contain each of the four enolase models exactly once")
    for acc, model in models.items():
        if model["threshold"] != CUTOFFS[acc]:
            raise ValueError(f"unexpected local threshold for {acc}")
        measured_hash((args.local_run / acc / "model.hmm").read_bytes(), model["model_sha256"], acc)
    request = {
        "executable": args.executable,
        "profiles": args.profiles,
        "fasta": base64.b64encode(fasta).decode("ascii"),
        "fasta_sha256": fasta_hash,
        "model_hashes": {acc: m["model_sha256"] for acc, m in models.items()},
    }
    ssh = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]
    if args.host_key_alias:
        ssh.extend(["-o", f"HostKeyAlias={args.host_key_alias}"])
    # Send the worker as a quoted Python command; only the JSON request travels over stdin.
    # The helper and HMMER never create a target file or a temporary file on M5.
    worker = shlex.join(["python3", "-I", "-B", "-c", Path(__file__).read_text(), "--worker"])
    process = subprocess.run(
        [*ssh, "--", args.host, worker],
        input=json.dumps(request).encode(),
        stdout=subprocess.PIPE,
        check=True,
    )
    result = json.loads(process.stdout)
    if (
        result["hmmsearch_sha256"] != M5_BINARY_SHA256
        or result["fasta_sha256"] != fasta_hash
        or result["executable"] != str(Path(args.executable))
    ):
        raise ValueError("returned binary or FASTA identity disagrees with the reference")
    if [m["accession"] for m in result["models"]] != list(CUTOFFS):
        raise ValueError("incomplete remote model panel")
    profiles = Path(result["profiles"])
    if not profiles.is_absolute() or any(
        m["cwd"] != str(profiles / m["accession"]) for m in result["models"]
    ):
        raise ValueError("returned model directories disagree with the remote profile root")
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "run"
        stage.mkdir(mode=0o700)
        for model in result["models"]:
            acc = model["accession"]
            if model["model_sha256"] != models[acc]["model_sha256"]:
                raise ValueError(f"returned model identity disagrees for {acc}")
            dest = stage / acc
            dest.mkdir()
            for key, name, field in (
                ("main", "main.out", "main_sha256"),
                ("table", "hits.domtblout", "domtblout_sha256"),
            ):
                data = model.pop(key).encode("ascii")
                measured_hash(data, model[field], f"{acc}/{name}")
                (dest / name).write_bytes(data)
            diagnostics = base64.b64decode(model.pop("stderr_b64"), validate=True)
            measured_hash(diagnostics, model["stderr_sha256"], f"{acc}/stderr.log")
            (dest / "stderr.log").write_bytes(diagnostics)
        result.update(
            schema_version=2,
            host=args.host,
            local_receipt_sha256=sha(raw),
        )
        (stage / "stream-receipt.json").write_text(json.dumps(result, indent=2) + "\n")
        output.mkdir(mode=0o700)
        try:
            stage.replace(output)
        except OSError:
            output.rmdir()
            raise


def main():
    if sys.argv[1:] == ["--worker"]:
        json.dump(measure(json.load(sys.stdin)), sys.stdout)
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--host-key-alias")
    parser.add_argument("--executable", required=True)
    parser.add_argument("--profiles", required=True)
    parser.add_argument("--local-run", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    try:
        replay(parser.parse_args())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"enolase stream replay failed: {exc}\n")


if __name__ == "__main__":
    main()
