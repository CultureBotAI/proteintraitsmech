#!/usr/bin/env python3
"""Check the PsaM canary or the three-profile Swiss-Prot 2026_03 panel after scanner replay.

Inputs are a verified scan directory, tracked native controls and optional prior occurrence JSONL.
Output is a private JSON receipt of control intervals, new hits and cumulative coverage.
ProteinTraitsMech sequence example triage following PR #1594, 2026-12-12.
"""

import argparse
import csv
import gzip
import json
from pathlib import Path

CONTROL_TABLE = Path(__file__).resolve().parents[2] / "data/methods/photosystem-isa-controls.tsv"
NATIVE_FIELDS = (
    "full_sequence_score_bits", "domain_score_bits", "alignment_from", "alignment_to",
    "hmm_from", "hmm_to", "envelope_from", "envelope_to",
)


def read_rows(path):
    with gzip.open(path, "rt") as stream:
        return [json.loads(line) for line in stream]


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
    with_prior = list(all_rows)
    for path in prior:
        with path.open() as stream:
            with_prior.extend(json.loads(line) for line in stream)
    return {"run_id": manifest["run_id"], "mode": mode, "controls": checked, "partitions": manifest["partitions"],
            "panel": counts(all_rows), "new_traits_vs_prior": sorted(
                {r["trait_id"] for r in all_rows} - {r["trait_id"] for r in with_prior[len(all_rows):]}
            ), "including_prior": counts(with_prior)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["canary", "full"])
    parser.add_argument("result", type=Path)
    parser.add_argument("--prior", action="append", type=Path, default=[])
    args = parser.parse_args()
    print(json.dumps(verify(args.result, args.mode, args.prior), sort_keys=True))
