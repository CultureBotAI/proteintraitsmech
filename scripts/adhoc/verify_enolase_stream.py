"""Compare captured M5 enolase searches with a local panel run (PR #1453 follow-up, 2026-12-09).

Inputs are the two run directories. Print the verified target and model counts.
"""

import argparse
import csv
from datetime import datetime
import io
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_enolase_specificity_panel as panel  # noqa: E402
from validate_sfld_hmmsearch_receipt import _hmmer_field, _require_hmmer_fields  # noqa: E402

M5_BINARY_SHA = "7feb5e85de675ba5db6d9abf6e0edeb13b173f8d944de484b157e825b37cce98"
VERSION = "3.4 (Aug 2023)"


def checked_bytes(path, digest):
    data = path.read_bytes()
    if panel.sha256(data) != digest:
        raise ValueError(f"SHA-256 mismatch for {path}")
    return data


def model_index(receipt):
    entries = receipt["models"]
    index = {entry["accession"]: entry for entry in entries}
    if len(index) != len(entries) or index.keys() != panel.MODELS.keys():
        raise ValueError("expected exactly one entry for each of the four enolase models")
    return index


def scientific_main(text, target, table):
    """Retain all native scientific output, allowing the two I/O names and timing to differ."""
    fields = {"target sequence database": target, "per-dom hits tabular output": table}
    _require_hmmer_fields(text, fields, label="main output")
    for name in fields:
        text = re.sub(rf"^# {name}:.*$", f"# {name}:", text, flags=re.M)
    trailer = re.search(r"^# CPU time: [^\n]+\n# Mc/sec: [^\n]+\n//\n\[ok\]\n\Z", text, re.M)
    if not trailer:
        raise ValueError("incomplete native timing and completion trailer")
    return text[: trailer.start()]


def compare_native(local_main, local_table, remote_main, remote_table, argv, cwd):
    if scientific_main(local_main, "../targets.fasta", "hits.domtblout") != scientific_main(
        remote_main, "-", "/dev/stderr"
    ):
        raise ValueError("native HMMER main reports differ")
    local_body, _, _ = local_table.rpartition("\n#\n")
    remote_body, marker, footer = remote_table.rpartition("\n#\n")
    if not marker or not footer.endswith("# [ok]\n") or remote_body != local_body:
        raise ValueError("native domain table or completion differs")
    _require_hmmer_fields(
        footer,
        {
            "Program": "hmmsearch",
            "Version": VERSION,
            "Pipeline mode": "SEARCH",
            "Query file": "model.hmm",
            "Target file": "-",
            "Option settings": " ".join(argv),
            "Current dir": str(cwd),
        },
        label="streamed domain table",
    )
    datetime.strptime(_hmmer_field(footer, "Date", label="domain table"), "%a %b %d %H:%M:%S %Y")
    if len(footer.splitlines()) != 9:
        raise ValueError("unexpected content in native domain-table footer")


def verified_targets(local_run, receipt):
    rows = receipt["targets"]
    ids = [row["protein_id"] for row in rows]
    if not ids or ids != sorted(set(ids)):
        raise ValueError("expected unique targets in canonical protein ID order")
    manifest = local_run / "controls.tsv"
    checked_bytes(manifest, receipt["controls"]["file_sha256"])
    controls = panel.read_controls(manifest, ids)
    if panel.canonical_json(list(controls.values())) != panel.canonical_json(
        receipt["controls"]["selected"]
    ):
        raise ValueError("selected control rows disagree with registered manifest")
    fasta = checked_bytes(local_run / "targets.fasta", receipt["fasta_sha256"])
    lines = fasta.decode("ascii").splitlines()
    if len(lines) != 2 * len(rows):
        raise ValueError("expected one FASTA header and sequence per target")
    projection = []
    for target, sequence in zip(rows, lines[1::2], strict=True):
        pid = target["protein_id"]
        control = controls[pid]
        if (
            target["reviewed"] is not True
            or target["taxon_id"] != "NCBITaxon:9606"
            or type(target["sequence_version"]) is not int
            or any(target[key] != control[key] for key in panel.SEQUENCE_PIN_FIELDS)
            or type(target["sequence_length"]) is not int
            or target["sequence_length"] != len(sequence)
            or panel.sha256(sequence.encode("ascii")) != control["sequence_sha256"]
        ):
            raise ValueError(f"target identity differs from the pinned control {pid}")
        projection.append({"protein_id": pid, "sequence": sequence})
    if panel.canonical_registry_fasta(projection) != fasta:
        raise ValueError("FASTA headers, order or encoding differ from selected targets")
    return {row["protein_id"]: row for row in rows}, controls


def verify_results(local_run, receipt, rows):
    observed = checked_bytes(local_run / "results.tsv", receipt["results_sha256"])
    expected = io.StringIO(newline="")
    writer = csv.DictWriter(
        expected, fieldnames=panel.RESULT_FIELDS, delimiter="\t", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(rows)
    if expected.getvalue().encode("utf-8") != observed:
        raise ValueError(
            "results.tsv disagrees with verified HMMER outputs and control expectations"
        )
    agree = all((r["expected"] == "positive") == (r["status"] == "MODEL_MATCH") for r in rows)
    if receipt["expected_matches_observed"] is not agree:
        raise ValueError("receipt agreement differs from verified HMMER results")


def verify(local_run, remote_run):
    remote = json.loads((remote_run / "stream-receipt.json").read_bytes())
    local = json.loads(checked_bytes(local_run / "receipt.json", remote["local_receipt_sha256"]))
    if remote["schema_version"] != 1 or local["schema_version"] != 1:
        raise ValueError("unsupported receipt version")
    if (
        remote["hmmsearch_sha256"] != M5_BINARY_SHA
        or local["hmmsearch_sha256"] != M5_BINARY_SHA
        or remote["fasta_sha256"] != local["fasta_sha256"]
    ):
        raise ValueError("streamed binary or target FASTA differs from pin")
    targets, controls = verified_targets(local_run, local)
    baseline, streamed = model_index(local), model_index(remote)
    profiles = Path(remote["profiles"])
    executable = remote["executable"]
    if not profiles.is_absolute() or not Path(executable).is_absolute():
        raise ValueError("expected absolute M5 executable and model paths")
    rows = []
    for acc, model in panel.MODELS.items():
        reference, capture = baseline[acc], streamed[acc]
        if capture["model_sha256"] != reference["model_sha256"]:
            raise ValueError(f"M5 model digest differs for {acc}")
        checked_bytes(local_run / acc / "model.hmm", reference["model_sha256"])
        old_main = checked_bytes(local_run / acc / "main.out", reference["main_sha256"]).decode(
            "ascii"
        )
        old_table = checked_bytes(
            local_run / acc / "hits.domtblout", reference["domtblout_sha256"]
        ).decode("ascii")
        hits = panel.validate_search_output(
            old_main,
            old_table,
            model=model,
            model_name=reference["model_name"],
            model_length=reference["model_length"],
            targets=targets,
            executable=reference["arguments"][0],
            cwd=reference["cwd"],
            version_label=VERSION,
        )
        argv = [
            executable,
            "--domtblout",
            "/dev/stderr",
            "--noali",
            f"--cut_{model['threshold'].lower()}",
            "--seed",
            "42",
            "--cpu",
            "0",
            "model.hmm",
            "-",
        ]
        cwd = profiles / acc
        if capture["arguments"] != argv or capture["cwd"] != str(cwd):
            raise ValueError(f"unexpected streamed invocation for {acc}")
        main = checked_bytes(remote_run / acc / "main.out", capture["main_sha256"]).decode("ascii")
        table = checked_bytes(
            remote_run / acc / "hits.domtblout", capture["domtblout_sha256"]
        ).decode("ascii")
        compare_native(old_main, old_table, main, table, argv, cwd)
        rows.extend(panel.result_rows(model, targets, controls, hits))
    verify_results(local_run, local, rows)
    return len(targets)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-run", required=True, type=Path)
    parser.add_argument("--remote-run", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        count = verify(args.local_run, args.remote_run)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"enolase stream verification failed: {error}\n")
    print(f"Verified all {len(panel.MODELS)} streamed models. Target sequences searched: {count}.")


if __name__ == "__main__":
    main()
