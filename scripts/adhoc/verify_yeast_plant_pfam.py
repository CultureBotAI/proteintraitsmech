"""PTM #1954 follow-up, 2026-12-28. Test the proposed ISA inputs on eight known pairs.

Use the private #1954 directory, Swiss-Prot 2026_03 FASTA archive, HMMER and
a private output directory. Plan one, apply with the printed plan digest,
verify, then repeat for rest with the original control manifest digest.
Only private scanner generations and an aggregate stdout receipt are produced.
"""

import argparse
import csv
import gzip
import io
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adhoc.m5_registry_batch_qa import check, fasta_index, RELEASE  # noqa: E402
from pfam_isa_inputs import YEAST_PLANT_MODELS  # noqa: E402
import scan_pfam_isa as scanner  # noqa: E402
from select_swiss_prot_pilot import canonical_json, parse_record  # noqa: E402

BASE = "b8a36b1807d7ae83545bb9a35451f3cbcefc7990"
SOURCE = "79b7ba22496538fc1e2e5be652128949e5eb2ae6276c0f9594be5e6b8f45ced1"
HITS = "e8af4ce8c38b601aa369502d6ca0a0693c6de01bae69bc9e78e8b55b6bb809b9"
CONTROL = "PF30011.1"


def pinned(path, digest):
    raw = scanner.checked_bytes(path)
    check(scanner.sha(raw) == digest, f"changed input {path.name}")
    return raw


def project(model, sequences):
    """Rebuild the exact single-model registry subset. Never scan a cross product."""
    targets = {r["protein_id"]: r for r in model["targets"]}
    item = YEAST_PLANT_MODELS[model["accession"]]
    check(len(targets) == len(model["targets"]) and tuple(sorted(targets)) == item["lead_ids"]
          and item["model_sha256"] == model["profile_sha256"]
          and item["trait_sha256"] == model["trait_sha256"], "catalogue drift")
    lines = []
    for pid in sorted(targets):
        header, *parts = b"".join(sequences[pid]).decode("utf-8").splitlines()
        row, fragment = parse_record(header, parts, RELEASE)
        check(not fragment and row["protein_id"] == pid and targets[pid]["reviewed_primary_nonfragment"]
              and all(row[k] == targets[pid][k] for k in
                      ("taxon_id", "sequence_length", "sequence_version", "sequence_sha256")), "target drift")
        lines.append(canonical_json(row) + "\n")
    return "".join(lines).encode("ascii")


def compare(rows, expected):
    actual = {}
    for evidence in rows:
        native = evidence["native"]
        pid = native["target_name"]
        check(pid not in actual, "repeated interval")
        actual[pid] = (native["alignment_from"], native["alignment_to"], native["hmm_from"], native["hmm_to"],
                       float(native["domain_score_bits"]), float(native["full_sequence_score_bits"]))
    wanted = {hit["protein_id"]: (int(hit["alignment_from"]), int(hit["alignment_to"]),
                                   int(hit["hmm_from"]), int(hit["hmm_to"]), float(hit["domain_bits"]),
                                   float(hit["sequence_bits"]))
              for hit in expected}
    check(actual == wanted and len(actual) == len(expected) > 0, "unexpected interval or score")
    return len(actual)


def verify(command, folder, digest, expected):
    scanner.execute(scanner.parser().parse_args([*command, "--verify", "--manifest-sha256", digest]))
    with gzip.open(folder / folder.name / "evidence.jsonl.gz", "rt") as handle:
        pairs = compare([json.loads(line) for line in handle], expected)
    return dict(model=folder.name, verified_pairs=pairs, manifest_sha256=digest)


def execute(args, tmp):
    original = json.loads(pinned(args.source / "plan.json", SOURCE))
    hits = list(csv.DictReader(io.StringIO(pinned(args.source / "hits.tsv", HITS).decode()), delimiter="\t"))
    models = {m["accession"]: m for m in original["models"]}
    check(set(models) == YEAST_PLANT_MODELS.keys() and len(models) == 5 and len(hits) == 8
          and RELEASE == "2026_03", "wrong source scope")
    order = [CONTROL] + (sorted(set(models) - {CONTROL}) if args.stage == "rest" else [])
    ids = {pid for acc in order for pid in YEAST_PLANT_MODELS[acc]["lead_ids"]}
    sequences = fasta_index(args.fasta, ids)
    plans, pending, verified = [], [], []
    for acc in order:
        model = models[acc]
        folder = args.out / acc
        registry = tmp / (acc + ".jsonl")
        data = project(model, sequences)
        registry.write_bytes(data)
        profile = args.source / "runs" / acc / acc / "model.hmm"
        command = ["--registry", str(registry), "--registry-sha256", scanner.sha(data), "--release", RELEASE,
                   "--model", str(profile), "--revision", BASE, "--hmmsearch", str(args.hmmsearch),
                   "--executable-sha256", original["executable_sha256"], "--output", str(folder)]
        expected = [r for r in hits if r["model"] == acc]
        if args.stage == "rest" and acc == CONTROL:
            verified.append(verify(command, folder, args.control_sha256, expected))
            continue
        plan = scanner.execute(scanner.parser().parse_args(command))
        check(plan["targets"] == len(expected) and plan["models"] == [acc], "unexpected scan size")
        plans.append(plan)
        pending.append((command, folder, expected))
    plan_hash = scanner.sha(scanner.json_bytes(dict(source=SOURCE, plans=plans, control=args.control_sha256)))
    if not (args.apply or args.verify):
        return dict(plan_sha256=plan_hash, models=len(plans), pairs=sum(p["targets"] for p in plans))
    check(plan_hash == args.plan_sha256, "plan mismatch")
    for command, folder, expected in pending:
        if args.apply:
            scanner.execute(scanner.parser().parse_args([*command, "--apply"]))
        digest = scanner.sha(scanner.checked_bytes(folder / "manifest.json"))
        verified.append(verify(command, folder, digest, expected))
    return dict(plan_sha256=plan_hash, partitions=verified, pairs=sum(v["verified_pairs"] for v in verified))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("one", "rest"))
    for name in ("source", "out", "fasta", "hmmsearch"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--control-sha256")
    parser.add_argument("--receipt-sha256")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--apply", action="store_true")
    action.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    check(args.verify == bool(args.receipt_sha256), "verification requires the original receipt digest")
    check((args.stage == "rest") == bool(args.control_sha256)
          and (args.apply or args.verify) == bool(args.plan_sha256), "missing or unexpected digest")
    check(args.out.is_dir() and args.out == args.out.resolve(), "use a private absolute output directory")
    with tempfile.TemporaryDirectory(dir=args.out) as scratch:
        report = canonical_json(execute(args, Path(scratch))) + "\n"
        if args.verify:
            check(scanner.sha(report.encode()) == args.receipt_sha256, "original receipt mismatch")
        sys.stdout.write(report)


if __name__ == "__main__":
    main()
