#!/usr/bin/env python3
"""Verify the PGAP 20.0 model inventory searched on ENO1 (#1489, 2026-12-09).

Read the pinned single model or tarball and ENO1 FASTA. Retain native domain
output, completed query accessions and a summary in a fresh output directory.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validate_sfld_hmmsearch_receipt import parse_domtblout  # noqa: E402

ACCESSION = "TIGR01060.2"
FASTA_SHA256 = "9149f8db87a367bfd3604b72604d12074ddd5a9605baf087559c4253d806c04f"
SOURCES = {
    "single": ("0971ed766819f2fa39f6576ef0c45a7327ae2bb25be5952e39e5ab2fc5913216", 1),
    "full": ("dda5bf4a12916704374b04254e296ded647a89429d26d5bba6d16b149d7e50cc", 18950),
}


def query_inventory(stream, expected_count):
    accessions = {}
    in_query = complete = False
    accession = None
    for raw in stream:
        if complete:
            raise ValueError("unexpected output after HMMER completion")
        if raw.startswith(b"Query:"):
            if in_query:
                raise ValueError("incomplete native query block")
            in_query = True
        elif raw.startswith(b"Accession:"):
            fields = raw.split()
            if not in_query or accession or len(fields) != 2:
                raise ValueError("unexpected native query accession")
            accession = fields[1].decode("ascii")
        elif raw == b"//\n":
            if not in_query or not accession or accession in accessions:
                raise ValueError("missing or duplicate completed native query accession")
            accessions[accession] = None
            in_query = False
            accession = None
        elif raw == b"[ok]\n":
            complete = True
    if not complete or in_query or len(accessions) != expected_count or ACCESSION not in accessions:
        raise ValueError(f"expected {expected_count} complete PGAP queries including {ACCESSION}")
    return list(accessions)


def run(mode, executable, source, fasta, output):
    if os.path.lexists(output):
        raise FileExistsError(f"output already exists: {output}")
    expected_sha, count = SOURCES[mode]
    fasta_bytes = fasta.read_bytes()
    if hashlib.sha256(fasta_bytes).hexdigest() != FASTA_SHA256:
        raise ValueError("target FASTA differs from the pinned ENO1 sequence")
    with source.open("rb") as archive, tempfile.TemporaryDirectory(dir=output.parent) as temp:
        before = os.fstat(archive.fileno())
        digest = hashlib.sha256()
        for chunk in iter(lambda: archive.read(1024 * 1024), b""):
            digest.update(chunk)
        if digest.hexdigest() != expected_sha:
            raise ValueError(f"{mode} PGAP 20.0 source differs from release SHA-256")
        archive.seek(0)
        stage = Path(temp) / "run"
        stage.mkdir(mode=0o700)
        (stage / "targets.fasta").write_bytes(fasta_bytes)
        producer = ["tar", "-xOzf", "-"] if mode == "full" else ["cat"]
        args = [
            str(executable.resolve(strict=True)),
            "--cut_tc",
            "--cpu",
            "0",
            "--seed",
            "42",
            "--noali",
            "--domtblout",
            "hits.domtblout",
            "-",
            "targets.fasta",
        ]
        with subprocess.Popen(producer, stdin=archive, stdout=subprocess.PIPE) as models:
            with subprocess.Popen(
                args, cwd=stage, stdin=models.stdout, stdout=subprocess.PIPE
            ) as search:
                models.stdout.close()
                with search.stdout:
                    inventory = query_inventory(search.stdout, count)
                if search.wait() or models.wait():
                    raise ValueError("model stream or hmmsearch failed")
        after = os.fstat(archive.fileno())
        if (before.st_size, before.st_ctime_ns) != (after.st_size, after.st_ctime_ns):
            raise ValueError("PGAP source changed during the search")
        table = (stage / "hits.domtblout").read_text(encoding="ascii")
        if not table.endswith("\n# [ok]\n"):
            raise ValueError("incomplete native domain table")
        hits = [
            r
            for r in parse_domtblout(table).values()
            if r.target_name == "UniProtKB:P06733" and r.query_accession == ACCESSION
        ]
        if len(hits) != 1 or (
            hits[0].domain_number,
            hits[0].domain_count,
            hits[0].alignment_from,
            hits[0].alignment_to,
        ) != (1, 1, 3, 429):
            raise ValueError("expected one TIGR01060.2 domain on ENO1 at residues 3–429")
        (stage / "query-accessions.txt").write_text("\n".join(inventory) + "\n", encoding="ascii")
        summary = {
            "mode": mode,
            "source_sha256": expected_sha,
            "fasta_sha256": FASTA_SHA256,
            "completed_queries": len(inventory),
            "selected_domain": hits[0].as_dict(),
        }
        (stage / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="ascii")
        output.mkdir(mode=0o700)
        try:
            stage.replace(output)
        except OSError:
            output.rmdir()
            raise
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=SOURCES)
    for argument in ("executable", "source", "fasta", "output"):
        parser.add_argument("--" + argument, type=Path, required=True)
    args = parser.parse_args()
    try:
        summary = run(**vars(args))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"PGAP enolase control failed: {error}\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
