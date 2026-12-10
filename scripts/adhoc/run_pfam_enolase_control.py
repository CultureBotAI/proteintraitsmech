#!/usr/bin/env python3
"""Run the human alpha-enolase Pfam positive control (sequence pilot, 2026-12-09).

Inputs are a ProteinReference registry, the Pfam 38.2 HMM archive, HMMER 3.4
and the two PTM domain records. A fresh directory receives the input FASTA,
registry projection, both native reports, and the selected and additional domain matches.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import yaml

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from adhoc.project_sequence_registry import project_registry  # noqa: E402
from validate_sfld_hmmsearch_receipt import (  # noqa: E402
    DEFAULT_REGISTRY,
    SUPPORTED_HMMER_VERSION,
    _hmmer_version,
    _require_hmmer_fields,
    canonical_registry_fasta,
    parse_domtblout,
)

PROTEIN = "UniProtKB:P06733"
UNIPROT_RELEASE = "2026_03"
SEQUENCE_VERSION = 2
SEQUENCE_SHA256 = "d3863c07c0d7ffb1d5896e3c8b8065851acf5ff3f4d9bd7e2cd1601071a9e3f4"
PFAM_BYTES = 418160514
# https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam38.2/md5_checksums
PFAM_MD5 = "7ab3c4e215d0daaea3004e37c4e24f8a"
PFAM_SHA256 = "2d82087b6c5c60d762cc767f98e8260b273134c215ab7efccf7440614a4e5dab"
# Release roster: gzip -dc Pfam-A.hmm.gz | awk '$1=="ACC"{print $2}' | LC_ALL=C sort | shasum -a 256
PFAM_ACCESSIONS_SHA256 = "2a14c6f450461e0ae6b7d5d73351fe5aaf96740e201acd69d4e0e87d9a1c7ec6"
DOMAIN_RECORDS = {
    "PF03952.22": "sequence/domain/pfam/enolase-n-pf03952.yaml",
    "PF00113.29": "sequence/domain/pfam/enolase-c-pf00113.yaml",
}


def archive_digest(stream):
    if os.fstat(stream.fileno()).st_size != PFAM_BYTES:
        raise ValueError("incorrect Pfam 38.2 archive size")
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        sha.update(chunk)
        md5.update(chunk)
    if md5.hexdigest() != PFAM_MD5 or sha.hexdigest() != PFAM_SHA256:
        raise ValueError("incorrect Pfam 38.2 archive digest")
    stream.seek(0)
    return sha.hexdigest()


def domain_inventory(table, target_length, traits, searched_accessions):
    rows = parse_domtblout(table).values()
    selected = {}
    additional = []
    for row in rows:
        if row.target_name != PROTEIN or row.target_length != target_length:
            raise ValueError("domain table contains an unexpected target")
        if row.query_accession not in searched_accessions:
            raise ValueError(
                f"domain table query absent from native main report: {row.query_accession}"
            )
        if row.query_accession in DOMAIN_RECORDS:
            if (row.domain_number, row.domain_count) != (1, 1):
                raise ValueError(f"expected domain 1 of 1 for {row.query_accession}")
            if row.query_accession in selected:
                raise ValueError(f"multiple domains for expected model {row.query_accession}")
            selected[row.query_accession] = row
        else:
            additional.append(row.as_dict())
    missing = DOMAIN_RECORDS.keys() - selected.keys()
    if missing:
        raise ValueError(f"expected Pfam domain missing: {', '.join(sorted(missing))}")
    if selected["PF03952.22"].alignment_to >= selected["PF00113.29"].alignment_from:
        raise ValueError("expected distinct N-terminal and C-terminal alignments in sequence order")

    matches = []
    for accession, relative in DOMAIN_RECORDS.items():
        raw = (traits / relative).read_bytes()
        record = yaml.safe_load(raw)
        trait_id = "Pfam:" + accession.split(".")[0]
        if (
            not isinstance(record, dict)
            or record.get("identifier") != trait_id
            or record.get("trait_category") != "SEQ_DOMAIN"
        ):
            raise ValueError(f"mismatched Pfam trait record: {relative}")
        matches.append(
            {
                "trait_id": trait_id,
                "record_path": f"data/traits/{relative}",
                "record_sha256": hashlib.sha256(raw).hexdigest(),
                **selected[accession].as_dict(),
            }
        )
    return matches, additional


def native_query_inventory(path):
    """Hash the native report and collect the accession of each completed Pfam query."""
    digest = hashlib.sha256()
    searched = set()
    in_query = False
    accession = None
    previous = b""
    with path.open("rb") as stream:
        for line in stream:
            digest.update(line)
            if previous == b"[ok]\n":
                raise ValueError("unexpected content after the Pfam main report completion marker")
            if line.startswith(b"Query:"):
                if in_query:
                    raise ValueError("incomplete query in the Pfam main report")
                in_query = True
            elif line.startswith(b"Accession:"):
                fields = line.split()
                if not in_query or accession is not None or len(fields) != 2:
                    raise ValueError("invalid query accession in the Pfam main report")
                accession = fields[1].decode("ascii")
            elif line == b"//\n":
                if accession is None or accession in searched:
                    raise ValueError("missing or duplicate query accession in the Pfam main report")
                searched.add(accession)
                in_query = False
                accession = None
            elif line == b"[ok]\n" and previous != b"//\n":
                raise ValueError("incomplete Pfam main report before completion marker")
            previous = line
    if previous != b"[ok]\n" or in_query or not searched:
        raise ValueError("incomplete Pfam main report")
    roster = ("\n".join(sorted(searched)) + "\n").encode("ascii")
    if hashlib.sha256(roster).hexdigest() != PFAM_ACCESSIONS_SHA256:
        raise ValueError("native query inventory differs from the released Pfam profiles")
    return searched, digest.hexdigest()


def require_search_footer(table, executable, cwd, version_label):
    """Check HMMER's trailing effective options before publishing the control."""
    _, separator, footer = table.rpartition("\n#\n")
    if (
        not separator
        or not table.endswith("\n# [ok]\n")
        or any(not line.startswith("#") for line in footer.splitlines())
    ):
        raise ValueError("domain table lacks a complete HMMER search footer")
    # HMMER prints options in its declaration order, irrespective of argv order.
    _require_hmmer_fields(
        footer,
        {
            "Program": "hmmsearch",
            "Version": version_label,
            "Pipeline mode": "SEARCH",
            "Query file": "-",
            "Target file": "target.fasta",
            "Option settings": (
                f"{executable} --domtblout hits.domtblout --noali --cut_ga "
                "--seed 42 --cpu 0 - target.fasta"
            ),
            "Current dir": str(cwd),
        },
        label="Pfam domain table",
    )


def run_control(*, archive, executable, registry, traits, output_dir):
    if os.path.lexists(output_dir):
        raise FileExistsError(f"output directory already exists: {output_dir}")
    argv = [
        "--cut_ga",
        "--cpu",
        "0",
        "--seed",
        "42",
        "--noali",
        "--domtblout",
        "hits.domtblout",
        "-",
        "target.fasta",
    ]
    with tempfile.TemporaryDirectory(dir=output_dir.parent) as temporary:
        # Version, identify and execute the same snapshot through both invocations.
        snapshot = Path(temporary).resolve() / "hmmsearch"
        shutil.copy2(executable.resolve(strict=True), snapshot)
        binary_sha = hashlib.sha256(snapshot.read_bytes()).hexdigest()
        help_text = subprocess.check_output([snapshot, "-h"], text=True)
        version = _hmmer_version(help_text, label="hmmsearch -h")
        if version != SUPPORTED_HMMER_VERSION:
            raise ValueError(f"expected HMMER {SUPPORTED_HMMER_VERSION}, found {version}")
        stage = Path(temporary) / "run"
        stage.mkdir(mode=0o700)
        cohort = stage / "cohort"
        projection = project_registry(registry, PROTEIN, cohort)
        reference = json.loads((cohort / "protein_registry.jsonl").read_bytes())
        if (
            reference["taxon_id"] != "NCBITaxon:9606"
            or reference["uniprot_release"] != UNIPROT_RELEASE
            or reference.get("sequence_version") != SEQUENCE_VERSION
            or reference["sequence_sha256"] != SEQUENCE_SHA256
            or not reference["reviewed"]
        ):
            raise ValueError("registry target differs from the reviewed human ENO1 control")
        fasta = canonical_registry_fasta([reference])
        (stage / "target.fasta").write_bytes(fasta)
        # Keep the checked archive open for the complete search. gzip verifies
        # its CRC at EOF. Both process statuses must succeed before publication.
        with archive.open("rb") as compressed:
            before = os.fstat(compressed.fileno())
            checksum = archive_digest(compressed)
            with subprocess.Popen(["gzip", "-dc"], stdin=compressed, stdout=subprocess.PIPE) as gz:
                try:
                    with (stage / "hmmsearch.stdout").open("wb") as main_output:
                        subprocess.run(
                            [snapshot, *argv],
                            stdin=gz.stdout,
                            stdout=main_output,
                            cwd=stage,
                            check=True,
                        )
                finally:
                    gz.stdout.close()
                if gz.wait() != 0:
                    raise ValueError("could not decompress the complete Pfam archive")
            after = os.fstat(compressed.fileno())
            if (before.st_size, before.st_ctime_ns) != (after.st_size, after.st_ctime_ns):
                raise ValueError("Pfam archive changed during the scan")

        table = (stage / "hits.domtblout").read_bytes()
        table_text = table.decode("ascii")
        version_label = next(
            line.removeprefix("# HMMER ").split(";", 1)[0]
            for line in help_text.splitlines()
            if line.startswith("# HMMER ")
        )
        require_search_footer(table_text, snapshot, stage.resolve(), version_label)
        searched, main_sha = native_query_inventory(stage / "hmmsearch.stdout")
        matches, additional = domain_inventory(
            table_text, reference["sequence_length"], traits, searched
        )
        summary = {
            "schema_version": 1,
            "method": "HMMER hmmsearch",
            "hmmer_version": version,
            "hmmsearch_sha256": binary_sha,
            "arguments": argv,
            "pfam_release": "38.2",
            "archive_sha256": checksum,
            "archive_md5": PFAM_MD5,
            "protein_id": PROTEIN,
            "uniprot_release": reference["uniprot_release"],
            "sequence_version": reference["sequence_version"],
            "sequence_sha256": reference["sequence_sha256"],
            "sequence_length": reference["sequence_length"],
            "parent_registry_sha256": projection["parent_registry_sha256"],
            "fasta_sha256": hashlib.sha256(fasta).hexdigest(),
            "domtblout_sha256": hashlib.sha256(table).hexdigest(),
            "main_output_sha256": main_sha,
            "searched_profile_count": len(searched),
            "profile_accessions_sha256": PFAM_ACCESSIONS_SHA256,
            "coordinate_system": "1-based inclusive",
            "control_accessions": list(DOMAIN_RECORDS),
            "matches": matches,
            "additional_domains": additional,
            "grounding_eligible": False,
        }
        (stage / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="ascii")
        output_dir.mkdir(mode=0o700)
        try:
            stage.replace(output_dir)
        except OSError:
            output_dir.rmdir()
            raise
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument(
        "--executable", type=Path, default=Path(shutil.which("hmmsearch") or "hmmsearch")
    )
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--traits", type=Path, default=SCRIPTS.parent / "data" / "traits")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        run_control(**vars(args))
    except (OSError, ValueError, RuntimeError, yaml.YAMLError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Pfam control failed: {error}\n")
    print(args.output_dir / "summary.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
