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
from merge_enolase_control_registry import REGISTRY, REFERENCE, merged_registry  # noqa: E402
import run_enolase_specificity_panel as panel  # noqa: E402
from validate_sfld_hmmsearch_receipt import _hmmer_field, _require_hmmer_fields  # noqa: E402

M5_BINARY_SHA = "7feb5e85de675ba5db6d9abf6e0edeb13b173f8d944de484b157e825b37cce98"
VERSION = "3.4 (Aug 2023)"
METHODS = Path(__file__).resolve().parents[2] / "data" / "methods"
REGISTERED_MANIFESTS = (
    METHODS / "enolase-specificity-controls.tsv",
    METHODS / "enolase-family-additional-controls.tsv",
)
# SHA-256 of the individual HMM records extracted from panel.SOURCES, including "//\n".
PROFILE_SHA256 = {
    "SFLDF00002": "066a0c86168ba0f16333ee8ee55834aefe3c8c8d3b4a5b7c218121b5faafedd5",
    "PF03952.22": "6f83d04c85f6b332568cf1a6005d1ca03fa8a274501c34d7fbd7a5459a6c0992",
    "PF00113.29": "1018f64c6025a3916ba36786ecfa792b1b7ad4c721005d02f323ea309a1cf5e1",
    "TIGR01060.2": panel.SOURCES["PGAP 20.0"][1],
}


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
        remote_main, "-", argv[2]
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


def verified_targets(local_run, receipt, expected_manifests, protein_ids, expected_registry):
    expected = {}
    for path in expected_manifests:
        registered = panel.read_controls(path, [])
        if expected.keys() & registered.keys():
            raise ValueError("duplicate protein in independent control manifests")
        expected.update(registered)
    rows = receipt["targets"]
    ids = [row["protein_id"] for row in rows]
    cohort = sorted(protein_ids or expected)
    if not ids or ids != cohort or len(set(ids)) != len(ids) or not set(ids) <= expected.keys():
        raise ValueError("target identities or order differ from the requested control cohort")
    manifest = local_run / "controls.tsv"
    checked_bytes(manifest, receipt["controls"]["file_sha256"])
    controls = panel.read_controls(manifest, ids)
    if controls != {pid: expected[pid] for pid in ids}:
        raise ValueError("control rows differ from the independent control manifests")
    if panel.canonical_json(list(controls.values())) != panel.canonical_json(
        receipt["controls"]["selected"]
    ):
        raise ValueError("selected control rows disagree with registered manifest")
    fasta = checked_bytes(local_run / "targets.fasta", receipt["fasta_sha256"])
    if expected_registry is None:
        projected, registry_meta = panel.project_target_rows(
            merged_registry(REGISTRY, REFERENCE), REGISTRY, controls
        )
    else:
        projected, registry_meta = panel.project_targets(expected_registry, controls)
    if panel.canonical_json(receipt.get("registry")) != panel.canonical_json(registry_meta):
        raise ValueError("receipt differs from the independent registry digest or row count")
    if panel.canonical_json(rows) != panel.canonical_json(panel.receipt_targets(projected)):
        raise ValueError("target identity or registry row provenance differs")
    if panel.canonical_registry_fasta(projected.values()) != fasta:
        raise ValueError("FASTA differs from the independently projected target sequences")
    return projected, controls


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


def verify(
    local_run, remote_run, *, expected_manifests=None, protein_ids=(), expected_registry=None
):
    remote = json.loads((remote_run / "stream-receipt.json").read_bytes())
    local = json.loads(checked_bytes(local_run / "receipt.json", remote["local_receipt_sha256"]))
    version = remote["schema_version"]
    if (
        type(version) is not int
        or version not in (1, 2)
        or type(local["schema_version"]) is not int
        or local["schema_version"] != 1
    ):
        raise ValueError("unsupported receipt version")
    if (
        local.get("method") != "HMMER hmmsearch"
        or local.get("hmmer_version") != panel.SUPPORTED_HMMER_VERSION
        or local.get("profile_match_only") is not True
        or local.get("grounding_eligible") is not False
        or local.get("coordinate_system") != "1-based inclusive"
    ):
        raise ValueError(
            "local receipt disagrees with the method, evidence scope or coordinate system"
        )
    if (
        remote["hmmsearch_sha256"] != M5_BINARY_SHA
        or local["hmmsearch_sha256"] != M5_BINARY_SHA
        or remote["fasta_sha256"] != local["fasta_sha256"]
    ):
        raise ValueError("streamed binary or target FASTA differs from pin")
    targets, controls = verified_targets(
        local_run, local, expected_manifests or REGISTERED_MANIFESTS, protein_ids, expected_registry
    )
    baseline, streamed = model_index(local), model_index(remote)
    profiles = Path(remote["profiles"])
    executable = remote["executable"]
    if not profiles.is_absolute() or not Path(executable).is_absolute():
        raise ValueError("expected absolute M5 executable and model paths")
    rows = []
    for acc, model in panel.MODELS.items():
        reference, capture = baseline[acc], streamed[acc]
        pin = PROFILE_SHA256[acc]
        if capture["model_sha256"] != pin or reference["model_sha256"] != pin:
            raise ValueError(f"model digest differs from the release pin for {acc}")
        profile = checked_bytes(local_run / acc / "model.hmm", pin)
        name = panel.profile_header(profile, "NAME")
        length = int(panel.profile_header(profile, "LENG"))
        cutoffs = panel.profile_header(profile, model["threshold"]).rstrip(";").split()
        source_path, source_sha = panel.SOURCES[model["source"]]
        if (
            panel.profile_header(profile, "ACC") != acc
            or reference["model_name"] != name
            or type(reference["model_length"]) is not int
            or reference["model_length"] != length
            or reference["threshold"] != model["threshold"]
            or cutoffs != [reference["sequence_cutoff_bits"], reference["domain_cutoff_bits"]]
            or reference["source_release"] != model["source"]
            or reference["source_file"] != source_path
            or reference["source_sha256"] != source_sha
        ):
            raise ValueError(f"model metadata differs from the pinned release for {acc}")
        arguments = reference["arguments"]
        if (
            not isinstance(arguments, list)
            or not arguments
            or not isinstance(arguments[0], str)
            or not Path(arguments[0]).is_absolute()
            or arguments[1:] != panel.search_args(model)
        ):
            raise ValueError(f"unexpected local invocation for {acc}")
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
            model_name=name,
            model_length=length,
            sequence_cutoff=cutoffs[0],
            domain_cutoff=cutoffs[1],
            targets=targets,
            executable=arguments[0],
            cwd=reference["cwd"],
            version_label=VERSION,
        )
        table_path = "/dev/stderr"
        if version == 2:
            recorded = capture["arguments"]
            if (
                not isinstance(recorded, list)
                or len(recorded) < 3
                or not isinstance(recorded[2], str)
            ):
                raise ValueError(f"missing streamed domain-table argument for {acc}")
            table_path = recorded[2]
            descriptor = re.fullmatch(r"/dev/fd/([1-9][0-9]*)", table_path)
            if descriptor is None or int(descriptor[1]) < 3:
                raise ValueError(f"expected a separate domain-table descriptor for {acc}")
            checked_bytes(remote_run / acc / "stderr.log", capture["stderr_sha256"])
        argv = [
            executable,
            "--domtblout",
            table_path,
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
    parser.add_argument(
        "--expected-registry",
        type=Path,
        help="Independent registry used by the local run. Defaults to the registered ENO2 panel registry.",
    )
    parser.add_argument(
        "--expected-controls",
        action="append",
        type=Path,
        help="Independent control manifest (repeatable). Defaults to the registered five proteins.",
    )
    parser.add_argument(
        "--protein-id",
        action="append",
        default=[],
        help="Require this selected protein (repeatable). By default require the complete cohort.",
    )
    args = parser.parse_args(argv)
    try:
        count = verify(
            args.local_run,
            args.remote_run,
            expected_manifests=args.expected_controls,
            protein_ids=args.protein_id,
            expected_registry=args.expected_registry,
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"enolase stream verification failed: {error}\n")
    print(f"Verified all {len(panel.MODELS)} streamed models. Target sequences searched: {count}.")


if __name__ == "__main__":
    main()
