#!/usr/bin/env python3
"""Check the PsaM canary or the three-profile Swiss-Prot 2026_03 panel after scanner replay.

Inputs are a verified scan directory, tracked native controls and optional plain or gzipped prior occurrence JSONL.
Output is a private JSON receipt of control intervals, new hits and cumulative coverage.
ProteinTraitsMech sequence example triage following PR #1594, 2026-12-12.
"""

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from pfam_isa_inputs import _check_selection  # noqa: E402
from pfam_isa_occurrence import validate_occurrence  # noqa: E402

CONTROL_TABLE = ROOT / "data/methods/photosystem-isa-controls.tsv"
FULL_MANIFEST_SHA256 = "50609835d1e0487cb2e807d173d1b0b82816b33895e1d741fbfec1f9d164d1f5"
NATIVE_FIELDS = (
    "full_sequence_score_bits", "domain_score_bits", "alignment_from", "alignment_to",
    "hmm_from", "hmm_to", "envelope_from", "envelope_to",
)


def read_rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def check_full_collection(plan):
    collection = plan.get("collection")
    if not isinstance(collection, dict) or collection.get("manifest_sha256") != FULL_MANIFEST_SHA256:
        raise ValueError("full panel requires the frozen Swiss-Prot 2026_03 collection manifest")

    # Reconstruct the selector's original manifest bytes from the scanner's binding.
    original = {k: v for k, v in collection.items() if k != "manifest_sha256"}
    raw = (json.dumps(original, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if hashlib.sha256(raw).hexdigest() != FULL_MANIFEST_SHA256:
        raise ValueError("full panel collection differs from the frozen selector manifest")
    _check_selection(collection, plan["release"], len(plan["targets"]))
    if (collection["source_scope"] != "release" or collection["complete_input"] is not True
            or plan["fasta_sha256"] != collection["outputs"]["targets.fasta"]
            or plan["registry"]["registry_sha256"] != collection["outputs"]["protein_registry.jsonl"]):
        raise ValueError("full panel requires the complete frozen Swiss-Prot FASTA and registry")


def counts(rows):
    return {
        "occurrences": len({r["occurrence_id"] for r in rows}),
        "protein_trait_pairs": len({(r["protein_id"], r["trait_id"]) for r in rows}),
        "unique_proteins": len({r["protein_id"] for r in rows}),
        "traits": len({r["trait_id"] for r in rows}),
    }


def verify(result, mode, prior):
    with CONTROL_TABLE.open() as stream:
        controls = {r["model_accession"]: r for r in csv.DictReader(stream, delimiter="\t")}
    if mode == "canary":
        controls = {"PF07465.19": controls["PF07465.19"]}
    with (result / "plan.json").open() as stream:
        plan = json.load(stream)
    manifest = json.loads((result / "manifest.json").read_bytes())
    expected_targets = 1 if mode == "canary" else 575748
    if (plan["release"] != "2026_03" or len(plan["targets"]) != expected_targets
            or set(controls) != set(manifest["partitions"])
            or set(controls) != {m["model_accession"] for m in plan["models"]}):
        raise ValueError("unexpected collection, model set or partition count")
    if mode == "full":
        check_full_collection(plan)
    target_ids = {r["protein_id"] for r in controls.values()}
    targets = {t["protein_id"]: t for t in plan["targets"] if t["protein_id"] in target_ids}
    index = read_rows(result / "index.jsonl.gz")
    all_rows = []
    checked = {}
    for model, ctl in controls.items():
        pid = ctl["protein_id"]
        part = result / model
        occurrences = read_rows(part / "occurrences.jsonl.gz")
        evidence = read_rows(part / "evidence.jsonl.gz")
        part_index = [r for r in index if r["partition"] == model]
        expected_index = [
            {"partition": model, "line": i, **{k: row[k] for k in ("trait_id", "protein_id", "occurrence_id")}}
            for i, row in enumerate(occurrences, 1)
        ]
        if (part_index != expected_index
                or [r["occurrence_id"] for r in evidence] != [r["occurrence_id"] for r in occurrences]
                or len(occurrences) != manifest["partitions"][model]["occurrences"]):
            raise ValueError(f"occurrence/evidence/index mismatch for {model}")
        (ordinal, hit), = [(i, r) for i, r in enumerate(occurrences) if r["protein_id"] == pid]
        ev = evidence[ordinal]
        target = targets[pid]
        identity = ("sequence_length", "sequence_sha256", "sequence_version")
        if (any(str(obj[k]) != ctl[k] for obj in (target, hit) for k in identity)
                or any(target[k] != ctl[k] for k in ("taxon_id", "taxon_label"))
                or target["reviewed"] is not True or hit["evidence_class"] != "ISA"
                or hit["intervals"] != [{"start": int(ctl["alignment_from"]), "end": int(ctl["alignment_to"])}]
                or any(str(ev["native"][k]) != ctl[k] for k in NATIVE_FIELDS)
                or any(float(ctl[k]) != ev[k] for k in ("sequence_ga", "domain_ga"))):
            raise ValueError(f"{model} {pid} differs from the independent sequence or HMMER control")
        checked[model] = {"protein_id": pid, "occurrence_id": hit["occurrence_id"],
                          **{k: ev["native"][k] for k in NATIVE_FIELDS}}
        all_rows.extend(occurrences)
    if counts(all_rows)["occurrences"] != len(index) or len(index) != manifest["totals"]["occurrences"]:
        raise ValueError("duplicate occurrence ID or unexpected global index size")
    prior_rows = []
    for path in prior:
        for row in read_rows(path):
            validate_occurrence(row)
            if row["uniprot_release"] != plan["release"]:
                raise ValueError(f"{path}: prior occurrence release differs from {plan['release']}")
            prior_rows.append(row)
    return {"run_id": manifest["run_id"], "mode": mode, "controls": checked, "partitions": manifest["partitions"],
            "panel": counts(all_rows), "new_traits_vs_prior": sorted(
                {r["trait_id"] for r in all_rows} - {r["trait_id"] for r in prior_rows}
            ), "including_prior": counts(all_rows + prior_rows)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["canary", "full"])
    parser.add_argument("result", type=Path)
    parser.add_argument("--prior", action="append", type=Path, default=[])
    args = parser.parse_args()
    print(json.dumps(verify(args.result, args.mode, args.prior), sort_keys=True))
