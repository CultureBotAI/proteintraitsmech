"""Run and replay the Pfam pilot's native, single-model HMMER 3.4 search."""

from __future__ import annotations

import hashlib
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from adhoc.run_enolase_specificity_panel import search_args, validate_search_output
from pfam_isa_inputs import profile_metadata
from validate_sfld_hmmsearch_receipt import (
    SUPPORTED_HMMER_VERSION,
    DomtblRow,
    _capture_regular_file,
    _hmmer_field,
    _hmmer_version,
    _MAX_BYTES,
    _PIPELINE_STATISTICS,
    canonical_json,
)

ADAPTER = "pfam-hmmsearch-cut-ga-v1"
FILES = {"model": ("model.hmm", "hmm"), "main": ("main.out", "main_output"),
         "domtblout": ("hits.domtblout", "domtblout"), "stderr": ("stderr.log", "stderr_output")}


def _check_fasta(path, targets, expected_sha256):
    """Reconcile every target, including unreported accessions, with the ordered search input."""
    if path.is_symlink() or not path.is_file() or not targets:
        raise ValueError("expected a regular canonical FASTA and a nonempty collection")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for protein_id in sorted(targets):
            target = targets[protein_id]
            header, sequence = stream.readline(), stream.readline()
            if (header != f">{protein_id}\n".encode("ascii")
                    or sequence != (target["sequence"] + "\n").encode("ascii")
                    or target["sequence_length"] != len(sequence) - 1):
                raise ValueError(f"canonical FASTA differs from verified target {protein_id}")
            digest.update(header)
            digest.update(sequence)
        if stream.read(1) or digest.hexdigest() != expected_sha256:
            raise ValueError("canonical FASTA digest or target inventory mismatch")


def _capture(path, role, allow_empty=False):
    return _capture_regular_file(path, label=role, max_bytes=_MAX_BYTES[role], allow_empty=allow_empty)


def _inspect(raw_dir, accession, targets, fasta_sha256, started_at, finished_at):
    """Reconstruct measurements from native files without consulting historical filesystem paths."""
    captures = {key: _capture(raw_dir / name, role, key == "stderr") for key, (name, role) in FILES.items()}
    name, length, (seq_ga, dom_ga) = profile_metadata(captures["model"].raw, accession)
    _check_fasta(raw_dir.parent / "targets.fasta", targets, fasta_sha256)
    main, table = (captures[key].raw.decode("utf-8") for key in ("main", "domtblout"))
    model = {"accession": accession, "threshold": "GA"}
    args = search_args(model)
    settings = _hmmer_field(table, "Option settings", label="domain table")
    executable = Path(settings.removesuffix(" " + " ".join(args)))
    # The basename and digest-named directory travel in HMMER's own command footer.
    if (not executable.is_absolute() or executable.name != "hmmsearch"
            or not re.fullmatch(r"[a-f0-9]{64}", executable.parent.name)):
        raise ValueError("native command does not identify the pinned hmmsearch executable")
    cwd = Path(_hmmer_field(table, "Current dir", label="domain table"))
    version = _hmmer_version(main, label="main output")
    version_label = next(line.removeprefix("# HMMER ").split(";", 1)[0]
                         for line in main.splitlines() if line.startswith("# HMMER "))
    hits = validate_search_output(
        main, table, model=model, model_name=name, model_length=length, sequence_cutoff=seq_ga,
        domain_cutoff=dom_ga, targets=targets, executable=executable, cwd=cwd, version_label=version_label,
    )
    if any(row.target_accession != "-" or row.description != "-" or float(row.accuracy) > 1 for row in hits):
        raise ValueError("domain row contradicts canonical target header or alignment accuracy")
    stats = main.split("\nInternal pipeline statistics summary:\n")[1].removesuffix("\n//\n[ok]\n")
    census = _PIPELINE_STATISTICS.fullmatch(stats)
    if census is None or int(census[5]) != len(targets):
        raise ValueError("incomplete native statistics or incorrect initial search space")
    hit_targets = len({row.target_name for row in hits})
    return hits, {
        "adapter": ADAPTER, "accession": accession, "model_name": name, "model_length": length,
        "hmmer_version": version, "executable_sha256": executable.parent.name,
        "arguments": [str(executable), *args], "cwd": str(cwd), "exit_status": 0,
        "started_at": started_at, "finished_at": finished_at, "state": "COMPLETED",
        "fasta_sha256": fasta_sha256, "sequence_cutoff_bits": seq_ga, "domain_cutoff_bits": dom_ga,
        "target_count": len(targets), "target_residues": int(census[4]),
        "search_space_z": int(census[5]), "domain_search_space_domz": int(census[6]),
        "hit_count": len(hits), "hit_target_count": hit_targets, "no_hit_count": len(targets) - hit_targets,
        **{f"{key}_sha256": capture.sha256 for key, capture in captures.items()},
    }


def run_search(*, raw_dir: Path, executable: Path, executable_sha256: str, profile: bytes, accession: str,
               targets: dict, fasta_sha256: str) -> tuple[list[DomtblRow], dict]:
    """Run one verified model against the complete ordered targets.fasta in raw_dir's parent."""
    profile_metadata(profile, accession)
    _check_fasta(raw_dir.parent / "targets.fasta", targets, fasta_sha256)
    captured = _capture(executable.resolve(strict=True), "executable")
    if captured.sha256 != executable_sha256:
        raise ValueError("captured hmmsearch executable differs from its planned SHA-256")
    raw_dir.mkdir(mode=0o700)
    (raw_dir / "model.hmm").write_bytes(profile)
    with tempfile.TemporaryDirectory(dir=raw_dir) as temp:
        binary = Path(temp).resolve() / captured.sha256 / "hmmsearch"
        binary.parent.mkdir()
        binary.write_bytes(captured.raw)
        binary.chmod(0o500)
        started_at = datetime.now(timezone.utc).isoformat()
        with (raw_dir / "main.out").open("xb") as main, (raw_dir / "stderr.log").open("xb") as err:
            subprocess.run([str(binary), *search_args({"threshold": "GA"})], cwd=raw_dir,
                           stdout=main, stderr=err, check=True)
        finished_at = datetime.now(timezone.utc).isoformat()
        hits, receipt = _inspect(raw_dir, accession, targets, fasta_sha256, started_at, finished_at)
        if (receipt["executable_sha256"] != captured.sha256 or receipt["arguments"][0] != str(binary)
                or receipt["cwd"] != str(raw_dir.resolve()) or receipt["hmmer_version"] != SUPPORTED_HMMER_VERSION
                or receipt["model_sha256"] != hashlib.sha256(profile).hexdigest()):
            raise ValueError("native receipt does not match the executed profile, program or working directory")
    return hits, receipt


def replay_search(*, raw_dir: Path, accession: str, targets: dict, fasta_sha256: str,
                  receipt: dict) -> list[DomtblRow]:
    """Verify retained native evidence after relocation, without reexecuting HMMER."""
    if not isinstance(receipt, dict):
        raise ValueError("expected a JSON object for the ISA search receipt")
    start, finish = receipt.get("started_at"), receipt.get("finished_at")
    if not all(isinstance(value, str) for value in (start, finish)):
        raise ValueError("missing execution timestamps")
    times = [datetime.fromisoformat(value) for value in (start, finish)]
    if any(t.tzinfo is None or t.utcoffset().total_seconds() != 0 for t in times) or times[0] > times[1]:
        raise ValueError("invalid UTC execution timestamps")
    hits, derived = _inspect(raw_dir, accession, targets, fasta_sha256, start, finish)
    if canonical_json(receipt) != canonical_json(derived):
        raise ValueError("retained native evidence differs from its search receipt")
    return hits
