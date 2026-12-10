#!/usr/bin/env python3
"""Measure four enolase profiles on a predefined human control panel (#960, 2026-12-09).

Read local release HMMs, PTM records, a ProteinReference registry and a control TSV.
Write the complete search evidence and the model-by-target results in a new directory.
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "adhoc"))

from run_pfam_enolase_control import DOMAIN_RECORDS, PFAM_SHA256  # noqa: E402
from sfld_release import SFLD_4_HMM_SHA256, SFLD_4_HMM_SOURCE_ARTIFACT  # noqa: E402
from validate_sfld_hmmsearch_receipt import (  # noqa: E402
    SUPPORTED_HMMER_VERSION,
    _MAX_BYTES,
    _capture_regular_file,
    _hmmer_version,
    _require_hmmer_fields,
    _rounded_score_consistent,
    canonical_json,
    canonical_registry_fasta,
    parse_domtblout,
)
from validate_uniprot_grounding import (  # noqa: E402
    RELEASE_RE,
    SHA256_RE,
    UNIPROT_RE,
    validate_protein_reference,
)

SOURCES = {
    "SFLD 4": (SFLD_4_HMM_SOURCE_ARTIFACT, SFLD_4_HMM_SHA256),
    "Pfam 38.2": ("data/raw/pfam/38.2/Pfam-A.hmm.gz", PFAM_SHA256),
    "PGAP 20.0": (
        "data/raw/ncbifam/20.0/TIGR01060.2.HMM",
        "0971ed766819f2fa39f6576ef0c45a7327ae2bb25be5952e39e5ab2fc5913216",
    ),
}

MODELS = {
    "SFLDF00002": {
        "accession": "SFLDF00002",
        "source": "SFLD 4",
        "threshold": "GA",
        "trait_id": "SFLD:SFLDF00002",
        "category": "FUNC_PROTEIN_FAMILY",
        "record": "function/protein_family/sfld/enolase-sfldf00002.yaml",
    },
    **{
        accession: {
            "accession": accession,
            "source": "Pfam 38.2",
            "threshold": "GA",
            "trait_id": f"Pfam:{accession.split('.')[0]}",
            "category": "SEQ_DOMAIN",
            "record": pathname,
        }
        for accession, pathname in DOMAIN_RECORDS.items()
    },
    "TIGR01060.2": {
        "accession": "TIGR01060.2",
        "source": "PGAP 20.0",
        "threshold": "TC",
        "trait_id": "NCBIfam:TIGR01060",
        "category": "FUNC_PROTEIN_FAMILY",
        "record": "function/protein_family/ncbifam/phosphopyruvate-hydratase-tigr01060.yaml",
    },
}

SEQUENCE_PIN_FIELDS = ("uniprot_release", "sequence_version", "sequence_sha256")
CONTROL_FIELDS = ["protein_id", "expected", "label", "rationale", *SEQUENCE_PIN_FIELDS]
DOMAIN_FIELDS = [
    "domain_number",
    "domain_count",
    "alignment_from",
    "alignment_to",
    "envelope_from",
    "envelope_to",
    "hmm_from",
    "hmm_to",
    "domain_score",
    "independent_evalue",
]
RESULT_FIELDS = [
    "protein_id",
    "expected",
    "model_accession",
    "trait_id",
    "status",
    *DOMAIN_FIELDS,
    "domtblout_line",
]


def read_controls(path: Path, protein_ids: list[str]) -> dict:
    reader = csv.DictReader(io.StringIO(path.read_text(encoding="utf-8")), delimiter="\t")
    if reader.fieldnames != CONTROL_FIELDS:
        raise ValueError(f"expected control TSV columns {CONTROL_FIELDS}")
    controls = {}
    for row in reader:
        if set(row) != set(CONTROL_FIELDS) or any(not v or not v.strip() for v in row.values()):
            raise ValueError(f"malformed control at line {reader.line_num}")
        pid = row["protein_id"]
        if not UNIPROT_RE.fullmatch(pid) or pid in controls:
            raise ValueError(f"invalid or duplicate control protein_id: {pid}")
        if row["expected"] not in {"positive", "negative"}:
            raise ValueError(f"invalid expectation for {pid}")
        if not RELEASE_RE.fullmatch(row["uniprot_release"]):
            raise ValueError(f"invalid uniprot_release for {pid}")
        if not re.fullmatch(r"[1-9][0-9]*", row["sequence_version"]):
            raise ValueError(f"invalid sequence_version for {pid}")
        if not SHA256_RE.fullmatch(row["sequence_sha256"]):
            raise ValueError(f"invalid sequence_sha256 for {pid}")
        row["sequence_version"] = int(row["sequence_version"])
        controls[pid] = row
    if not controls:
        raise ValueError("empty control panel")
    if len(set(protein_ids)) != len(protein_ids):
        raise ValueError("duplicate requested protein ID")
    if missing := set(protein_ids) - controls.keys():
        raise ValueError(f"unknown control IDs: {sorted(missing)}")
    return {pid: controls[pid] for pid in sorted(protein_ids or controls)}


def project_targets(registry: Path, controls: dict) -> tuple[dict, dict]:
    capture = _capture_regular_file(
        registry.resolve(strict=True), label="registry", max_bytes=_MAX_BYTES["registry"]
    )
    targets = {}
    previous = ""
    rows = capture.raw.splitlines(keepends=True)
    for number, raw in enumerate(rows, 1):
        row = json.loads(raw)
        if not isinstance(row, dict) or (canonical_json(row) + "\n").encode("ascii") != raw:
            raise ValueError(f"noncanonical registry line {number}")
        pid = row.get("protein_id")
        if not isinstance(pid, str) or not UNIPROT_RE.fullmatch(pid):
            raise ValueError(f"invalid registry protein_id at line {number}")
        if pid <= previous:
            raise ValueError(f"duplicate or out-of-order registry protein_id at line {number}")
        previous = pid
        if pid in controls:
            findings = validate_protein_reference(row, path=capture.path, line=number)
            if findings:
                raise ValueError(f"invalid registry line {number}: {findings[0].message}")
            if row["taxon_id"] != "NCBITaxon:9606" or row["reviewed"] is not True:
                raise ValueError(f"expected a reviewed human registry sequence for {pid}")
            for field in SEQUENCE_PIN_FIELDS:
                if row.get(field) != controls[pid][field]:
                    raise ValueError(f"registry {field} does not match control pin for {pid}")
            targets[pid] = dict(row, registry_line=number, registry_line_sha256=sha256(raw))
    if missing := controls.keys() - targets.keys():
        raise ValueError(f"control IDs absent from registry: {sorted(missing)}")
    return targets, {"sha256": capture.sha256, "rows": len(rows)}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_models(source_root: Path) -> dict:
    selected = {}
    for provider, (relative, checksum) in SOURCES.items():
        path = source_root / relative
        wanted = {acc for acc, spec in MODELS.items() if spec["source"] == provider}
        with path.open("rb") as source:
            before = os.fstat(source.fileno())
            digest = hashlib.sha256()
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
            if digest.hexdigest() != checksum:
                raise ValueError(f"unexpected {provider} source SHA-256: {path}")
            source.seek(0)
            # The gzip CRC and the complete unique model inventory are checked through EOF.
            stream = gzip.GzipFile(fileobj=source) if path.suffix == ".gz" else source
            try:
                for profile in model_records(stream):
                    accession = re.search(rb"^ACC[ \t]+(\S+)[ \t]*$", profile, re.MULTILINE)
                    if not accession:
                        raise ValueError(f"model without accession in {provider}")
                    acc = accession[1].decode("ascii")
                    if acc in wanted:
                        if acc in selected:
                            raise ValueError(f"duplicate model {acc}")
                        selected[acc] = profile
            finally:
                if stream is not source:
                    stream.close()
            after = os.fstat(source.fileno())
            if (before.st_size, before.st_ctime_ns) != (after.st_size, after.st_ctime_ns):
                raise ValueError(f"source changed during model extraction: {path}")
        if missing := wanted - selected.keys():
            raise ValueError(f"missing models from {provider}: {sorted(missing)}")
    return selected


def model_records(stream):
    marker = b"\n//\n"
    tail = b""
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        *records, tail = (tail + chunk).split(marker)
        for record in records:
            if not record.startswith(b"HMMER3/"):
                raise ValueError("invalid HMM record header")
            yield record + marker
    if tail:
        raise ValueError("incomplete HMM record at end of source")


def profile_header(raw, key):
    values = re.findall(rb"^" + key.encode("ascii") + rb"[ \t]+([^\n]+)$", raw, re.MULTILINE)
    if len(values) != 1:
        raise ValueError(f"expected exactly one model field {key}")
    return values[0].decode("ascii").strip()


def search_args(model):
    return [
        "--domtblout",
        "hits.domtblout",
        "--noali",
        f"--cut_{model['threshold'].lower()}",
        "--seed",
        "42",
        "--cpu",
        "0",
        "model.hmm",
        "../targets.fasta",
    ]


def verify_domain_annotation(columns, row, number):
    """Compare the printed HMMER domain measurements and endpoint flags."""

    def endpoints(start, end, length):
        flag = ("[" if start == 1 else ".") + ("]" if end == length else ".")
        return [str(start), str(end), flag]

    # With GA and TC, reporting and inclusion use the same cutoffs.
    if columns != [
        str(number),
        "!",
        row.domain_score,
        row.domain_bias,
        row.conditional_evalue,
        row.independent_evalue,
        *endpoints(row.hmm_from, row.hmm_to, row.query_length),
        *endpoints(row.alignment_from, row.alignment_to, row.target_length),
        *endpoints(row.envelope_from, row.envelope_to, row.target_length),
        row.accuracy,
    ]:
        raise ValueError(f"domain {number} measurements disagree for {row.target_name}")


def verify_reported_targets(main_text, targets, by_target, sequence_cutoff, domain_cutoff):
    """Reconcile the three native HMMER 3.4 reports before classifying domain hits."""
    _, scores = main_text.split("\nScores for complete sequences (score includes all domains):\n")
    scores, annotations = scores.split("\nDomain annotation for each sequence:\n")
    annotations, statistics = annotations.split("\nInternal pipeline statistics summary:\n")
    lines = [" ".join(line.split()) for line in scores.splitlines() if line.strip()]
    if lines[:3] != [
        "--- full sequence --- --- best 1 domain --- -#dom-",
        "E-value score bias E-value score bias exp N Sequence Description",
        "------- ------ ----- ------- ------ ----- ---- -- -------- -----------",
    ]:
        raise ValueError("incomplete HMMER sequence score table")
    score_rows = {}
    rows = lines[3:]
    if rows != ["[No hits detected that satisfy reporting thresholds]"]:
        if not rows:
            raise ValueError("missing complete-sequence hit or no-hit report")
        for line in rows:
            fields = line.split()
            if len(fields) < 9 or fields[8] not in targets or fields[8] in score_rows:
                raise ValueError("unexpected row in complete-sequence score table")
            if not _rounded_score_consistent(fields[1], sequence_cutoff):
                raise ValueError(f"sequence score below curated cutoff for {fields[8]}")
            score_rows[fields[8]] = fields
    reported = re.findall(
        r"^Domain search space[ \t]+\(domZ\):[ \t]+(\d+)[ \t]+"
        r"\[number of targets reported over threshold\][ \t]*$",
        statistics,
        re.M,
    )
    if reported != [str(len(score_rows))]:
        raise ValueError("domain search space disagrees with reported sequence count")

    # Even a sequence crossing its cutoff may have zero reported domains.
    # HMMER explicitly marks this case under the individual target heading.
    preamble, *blocks = re.split(r"^>>[ \t]+(\S+)[^\n]*\n", annotations, flags=re.M)
    if not score_rows:
        if (
            by_target
            or blocks
            or preamble.strip() != "[No targets detected that satisfy reporting thresholds]"
        ):
            raise ValueError("contradictory no-hit sequence and domain reports")
        return
    if (
        preamble.strip()
        or sorted(blocks[::2]) != sorted(score_rows)
        or not by_target.keys() <= score_rows.keys()
    ):
        raise ValueError("sequence, domain annotation and table targets disagree")
    for target, block in zip(blocks[::2], blocks[1::2]):
        domains = sorted(by_target.get(target, []), key=lambda row: row.domain_number)
        summary = score_rows[target]
        if summary[7] != str(len(domains)):
            raise ValueError(f"reported domain count disagrees for {target}")
        if not domains:
            if (
                block.strip()
                != "[No individual domains that satisfy reporting thresholds (although complete target did)]"
            ):
                raise ValueError(f"missing no-domain report for {target}")
            continue
        if len(domains) == 1:
            only = domains[0]
            if summary[3:6] != [only.independent_evalue, only.domain_score, only.domain_bias]:
                raise ValueError(f"best-domain measurements disagree for {target}")
        native = [
            line.split()
            for line in block.splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "---"))
        ]
        if len(native) != len(domains):
            raise ValueError(f"incomplete domain annotation for {target}")
        for number, (columns, row) in enumerate(zip(native, domains), 1):
            if row.domain_number != number or row.domain_count != len(domains):
                raise ValueError(f"incomplete or duplicate domain in table for {target}")
            if summary[:3] != [row.full_evalue, row.full_score, row.full_bias]:
                raise ValueError(f"full sequence scores disagree for {target}")
            if not _rounded_score_consistent(row.domain_score, domain_cutoff):
                raise ValueError(f"domain {number} score below curated cutoff for {target}")
            verify_domain_annotation(columns, row, number)


def validate_search_output(
    main_text,
    table_text,
    *,
    model,
    model_name,
    model_length,
    sequence_cutoff,
    domain_cutoff,
    targets,
    executable,
    cwd,
    version_label,
):
    """Bind a single-query search to all targets before returning domains or calling a miss."""
    if not main_text.endswith("//\n[ok]\n") or not table_text.endswith("\n# [ok]\n"):
        raise ValueError("incomplete HMMER output")
    if _hmmer_version(main_text, label="hmmsearch output") != SUPPORTED_HMMER_VERSION:
        raise ValueError("unexpected HMMER version in search output")
    _require_hmmer_fields(
        main_text,
        {
            "query HMM file": "model.hmm",
            "target sequence database": "../targets.fasta",
            "per-dom hits tabular output": "hits.domtblout",
            "model-specific thresholding": f"{model['threshold']} cutoffs",
        },
        label="main output",
    )
    _, footer_marker, footer = table_text.rpartition("\n#\n")
    if not footer_marker or any(not line.startswith("#") for line in footer.splitlines()):
        raise ValueError("incomplete HMMER domain table footer")
    _require_hmmer_fields(
        footer,
        {
            "Program": "hmmsearch",
            "Version": version_label,
            "Pipeline mode": "SEARCH",
            "Query file": "model.hmm",
            "Target file": "../targets.fasta",
            "Option settings": " ".join([str(executable), *search_args(model)]),
            "Current dir": str(cwd),
        },
        label="domain table",
    )
    if re.findall(r"^Query:[ \t]+(\S+)[ \t]+\[M=(\d+)\][ \t]*$", main_text, re.M) != [
        (model_name, str(model_length))
    ] or re.findall(r"^Accession:[ \t]+(\S+)[ \t]*$", main_text, re.M) != [model["accession"]]:
        raise ValueError("hmmsearch query does not match selected model")
    query_totals = re.findall(
        r"^Query model\(s\):[ \t]+(\d+)[ \t]+\((\d+) nodes\)[ \t]*$",
        main_text,
        re.M,
    )
    if query_totals != [("1", str(model_length))]:
        raise ValueError("incomplete query count or model length in search statistics")
    searched = re.findall(
        r"^Target sequences:[ \t]+(\d+)[ \t]+\((\d+) residues searched\)[ \t]*$",
        main_text,
        re.M,
    )
    if searched != [
        (str(len(targets)), str(sum(row["sequence_length"] for row in targets.values())))
    ]:
        raise ValueError("incomplete target count or residue count")
    if not re.search(r"^# target name[ \t]+accession[ \t]+tlen[ \t]+query name", table_text, re.M):
        raise ValueError("missing domain table header")
    data_rows = [line for line in table_text.splitlines() if line and not line.startswith("#")]
    hits = list(parse_domtblout(table_text).values()) if data_rows else []
    by_target = {}
    for row in hits:
        if (
            row.query_accession != model["accession"]
            or row.query_name != model_name
            or row.query_length != model_length
            or row.target_name not in targets
            or row.target_length != targets[row.target_name]["sequence_length"]
        ):
            raise ValueError("unexpected model, target or sequence length in domain table")
        by_target.setdefault(row.target_name, []).append(row)
    verify_reported_targets(main_text, targets, by_target, sequence_cutoff, domain_cutoff)
    return hits


def result_rows(model, targets, controls, hits):
    by_target = {}
    for row in hits:
        by_target.setdefault(row.target_name, []).append(row)
    for pid in sorted(targets):
        base = {
            "protein_id": pid,
            "expected": controls[pid]["expected"],
            "model_accession": model["accession"],
            "trait_id": model["trait_id"],
        }
        if pid not in by_target:
            yield {
                **base,
                "status": "NO_REPORTED_HIT",
                **dict.fromkeys(DOMAIN_FIELDS, ""),
                "domtblout_line": "",
            }
        for hit in by_target.get(pid, []):
            yield {
                **base,
                "status": "MODEL_MATCH",
                **{key: getattr(hit, key) for key in DOMAIN_FIELDS},
                "domtblout_line": hit.line_number,
            }


def run_model(stage, source_root, model, profile, targets, binary, version_label):
    acc = model["accession"]
    cwd = stage / acc
    cwd.mkdir()
    (cwd / "model.hmm").write_bytes(profile)
    name, length = profile_header(profile, "NAME"), int(profile_header(profile, "LENG"))
    cutoff = profile_header(profile, model["threshold"]).rstrip(";").split()
    if len(cutoff) != 2 or profile_header(profile, "ACC") != acc:
        raise ValueError(f"invalid model metadata for {acc}")
    relative = f"data/traits/{model['record']}"
    trait_raw = (source_root / relative).read_bytes()
    trait = yaml.safe_load(trait_raw)
    if trait["identifier"] != model["trait_id"] or trait["trait_category"] != model["category"]:
        raise ValueError(f"incorrect PTM record for {acc}")
    argv = [str(binary), *search_args(model)]
    with (cwd / "main.out").open("wb") as out, (cwd / "stderr.log").open("wb") as err:
        subprocess.run(argv, cwd=cwd, stdout=out, stderr=err, check=True)
    main, table = (cwd / "main.out").read_bytes(), (cwd / "hits.domtblout").read_bytes()
    hits = validate_search_output(
        main.decode("ascii"),
        table.decode("ascii"),
        model=model,
        model_name=name,
        model_length=length,
        sequence_cutoff=cutoff[0],
        domain_cutoff=cutoff[1],
        targets=targets,
        executable=binary,
        cwd=cwd,
        version_label=version_label,
    )
    source_file, source_sha = SOURCES[model["source"]]
    return hits, {
        "accession": acc,
        "model_name": name,
        "model_length": length,
        "model_sha256": sha256(profile),
        "source_release": model["source"],
        "source_file": source_file,
        "source_sha256": source_sha,
        "threshold": model["threshold"],
        "sequence_cutoff_bits": cutoff[0],
        "domain_cutoff_bits": cutoff[1],
        "trait_id": model["trait_id"],
        "record_path": relative,
        "record_sha256": sha256(trait_raw),
        "arguments": argv,
        "cwd": str(cwd),
        "raw_directory": acc,
        "main_sha256": sha256(main),
        "domtblout_sha256": sha256(table),
        "stderr_sha256": sha256((cwd / "stderr.log").read_bytes()),
    }


def run_panel(*, controls, registry, source_root, output, protein_ids, executable):
    output = output.absolute()
    if os.path.lexists(output):
        raise FileExistsError(f"output directory already exists: {output}")
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp).resolve() / "run"
        stage.mkdir(mode=0o700)
        control_file = stage / "controls.tsv"
        control_raw = controls.read_bytes()
        control_file.write_bytes(control_raw)
        selected = read_controls(control_file, protein_ids)
        targets, registry_meta = project_targets(registry, selected)
        fasta = canonical_registry_fasta(targets.values())
        (stage / "targets.fasta").write_bytes(fasta)
        binary = Path(temp).resolve() / "hmmsearch"
        shutil.copy2(executable.resolve(strict=True), binary)
        version_text = subprocess.check_output([binary, "-h"], text=True)
        version = _hmmer_version(version_text, label="hmmsearch -h")
        if version != SUPPORTED_HMMER_VERSION:
            raise ValueError(f"expected HMMER {SUPPORTED_HMMER_VERSION}, found {version}")
        version_label = next(
            line.removeprefix("# HMMER ").split(";", 1)[0]
            for line in version_text.splitlines()
            if line.startswith("# HMMER ")
        )
        profiles = extract_models(source_root)
        rows, measurements = [], []
        for acc, model in MODELS.items():
            hits, measure = run_model(
                stage, source_root, model, profiles[acc], targets, binary, version_label
            )
            rows.extend(result_rows(model, targets, selected, hits))
            measurements.append(measure)
        results = stage / "results.tsv"
        with results.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=RESULT_FIELDS, delimiter="\t", lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(rows)
        receipt = {
            "schema_version": 1,
            "method": "HMMER hmmsearch",
            "hmmer_version": version,
            "hmmsearch_sha256": sha256(binary.read_bytes()),
            "coordinate_system": "1-based inclusive",
            "profile_match_only": True,
            "grounding_eligible": False,
            "controls": {"file_sha256": sha256(control_raw), "selected": list(selected.values())},
            "registry": registry_meta,
            "targets": [
                {
                    key: row[key]
                    for key in (
                        "protein_id",
                        "taxon_id",
                        "reviewed",
                        "sequence_length",
                        "sequence_sha256",
                        "sequence_version",
                        "uniprot_release",
                        "registry_line",
                        "registry_line_sha256",
                    )
                    if key in row
                }
                for row in targets.values()
            ],
            "fasta_sha256": sha256(fasta),
            "models": measurements,
            "results_sha256": sha256(results.read_bytes()),
            "expected_matches_observed": all(
                (r["expected"] == "positive") == (r["status"] == "MODEL_MATCH") for r in rows
            ),
        }
        (stage / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        output.mkdir(mode=0o700)
        try:
            stage.replace(output)
        except OSError:
            output.rmdir()
            raise
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("controls", "registry", "source-root", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--protein-id", action="append", default=[])
    parser.add_argument("--hmmsearch", type=Path)
    args = parser.parse_args(argv)
    try:
        executable = args.hmmsearch or shutil.which("hmmsearch")
        if not executable:
            raise ValueError("hmmsearch is required")
        receipt = run_panel(
            controls=args.controls,
            registry=args.registry,
            source_root=args.source_root,
            output=args.output,
            protein_ids=args.protein_id,
            executable=Path(executable),
        )
    except (OSError, ValueError, subprocess.SubprocessError, yaml.YAMLError) as error:
        parser.exit(1, f"enolase panel failed: {error}\n")
    print(
        f"Verified {len(receipt['targets'])} targets with {len(receipt['models'])} models in {args.output}"
    )
    return 0 if receipt["expected_matches_observed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
