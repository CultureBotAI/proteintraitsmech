#!/usr/bin/env python3
"""Purpose: verify a published Pfam ISA control against its frozen scientific expectations.
Inputs: canary/panel/luciferase/zein/psbx, one completed scan directory and this repository's tracked controls.
Output: a JSON summary with run and occurrence IDs. Reads local files only.
Issue/design: PR #1569, Swiss-Prot ISA contract and canary. Date: 2026-12-12.
"""

import argparse
import csv
import gzip
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from pfam_isa_inputs import CONTROLS, load_models  # noqa: E402
from scan_pfam_isa import checked_bytes, json_bytes, sha, verify_generation  # noqa: E402

ZEIN_MODEL_SHA256 = "409fce1149d0d26694b01971aa437d15c13c530cef5e06152e8df78bfe53d334"


def control(case):
    """Return target SV/digest and each expected model/protein domain list."""
    if case == "psbx":
        pid = "UniProtKB:P51197"
        return {pid: (1, "9c31295dc615b7f174143ecdcc1ecea8d9d9e387015304c2f01918bb6417e8c1")}, {
            ("PF06596.17", pid): [(1, 39, "65.9", 1, 39)],
        }
    if case == "zein":
        pid = "UniProtKB:P02859"
        return {pid: (1, "71873aff92383572461c6a58978c671f5de9ff32bbbac1b2c0b736c6ecfbc41f")}, {
            ("PF01559.22", pid): [(23, 146, "172.9", 1, 133), (147, 234, "124.4", 159, 246)],
        }
    if case == "luciferase":
        pid = "UniProtKB:O77206"
        # Canonical Swiss-Prot 2026_03/SV1; independent Pfam 38.2 HMMER 3.4 control.
        return {pid: (1, "eb5cf0590448c500958ebd69120512c2e9c7ff6d413bfa940c52fab8f8505f44")}, {
            ("PF05295.17", pid): [(1, 83, "130.7")],
            ("PF10285.15", pid): [(191, 486, "657.4"), (568, 863, "657.9"), (944, 1239, "640.7")],
        }
    if case not in ("canary", "panel"):
        raise ValueError(f"unknown control: {case}")
    pairs = {}
    with (ROOT / "data/methods/enolase-family-results.tsv").open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            model, pid = row["model_accession"], row["protein_id"]
            if model not in ("PF00113.29", "PF03952.22"):
                continue
            if case == "canary" and (model, pid) != ("PF00113.29", "UniProtKB:P06733"):
                continue
            domains = pairs.setdefault((model, pid), [])
            if row["status"] == "MODEL_MATCH":
                domains.append((int(row["alignment_from"]), int(row["alignment_to"]), row["domain_score"]))
            elif row["status"] != "NO_REPORTED_HIT":
                raise ValueError("invalid status in the retained control")
    targets = {pid for _, pid in pairs}
    pins = {}
    for path in CONTROLS:
        with (ROOT / path).open() as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                if row["protein_id"] in targets and row["uniprot_release"] == "2026_03":
                    pins[row["protein_id"]] = (int(row["sequence_version"]), row["sequence_sha256"])
    if set(pins) != targets or len(pairs) != (1 if case == "canary" else 10):
        raise ValueError("incomplete tracked enolase control")
    return pins, pairs


def rows(path):
    return [json.loads(line) for line in gzip.decompress(checked_bytes(path)).splitlines()]


def verify_control(case: str, result: Path):
    pins, expected = control(case)
    plan = json.loads(checked_bytes(result / "plan.json"))
    fasta = checked_bytes(result / "targets.fasta")
    lines = fasta.decode("ascii").splitlines()
    if plan["release"] != "2026_03" or len(lines) != 2 * len(pins) or len(plan["targets"]) != len(pins):
        raise ValueError("control requires the exact reviewed 2026_03 cohort")
    targets = {}
    for idx, target in enumerate(plan["targets"]):
        pid = target["protein_id"]
        sequence = lines[2 * idx + 1]
        if (lines[2 * idx] != ">" + pid or pins.get(pid) != (target["sequence_version"], target["sequence_sha256"])
                or len(sequence) != target["sequence_length"] or sha(sequence.encode()) != target["sequence_sha256"]
                or target["reviewed"] is not True or target["uniprot_release"] != plan["release"]):
            raise ValueError(f"control target differs from its frozen sequence identity: {pid}")
        if case == "zein" and (target.get("taxon_id"), target.get("taxon_label")) != ("NCBITaxon:4577", "Zea mays"):
            raise ValueError(f"zein control target differs from the frozen maize taxon: {pid}")
        if case == "psbx" and (target.get("taxon_id"), target.get("taxon_label")) != ("NCBITaxon:2787", "Porphyra purpurea"):
            raise ValueError(f"PsbX control target differs from the frozen red-algal taxon: {pid}")
        targets[pid] = dict(target, sequence=sequence)
    accessions = sorted({acc for acc, _ in expected})
    revisions = {model["revision"] for model in plan["models"]}
    if len(revisions) != 1 or set(targets) != set(pins):
        raise ValueError("control requires one PTM revision and every expected accession")
    models = load_models(ROOT, revisions.pop(), [result / acc / "model.hmm" for acc in accessions])
    if json_bytes(plan["models"]) != json_bytes([model for model, _ in models]):
        raise ValueError("control mapping differs from the pinned PTM trait, catalogue or HMM")
    # The run's complete mapping was replayed above at its recorded revision.
    # The same scientific control remains valid across catalogue-only edits.
    if case == "zein" and models[0][0]["model_sha256"] != ZEIN_MODEL_SHA256:
        raise ValueError("zein model differs from its frozen scientific control")
    # Normal offline replay reconstructs all four native digests, evidence/coverage
    # tables, occurrence coordinates and index lines before accepting completion counts.
    manifest = verify_generation(result, plan, targets, models, fasta, None)
    observed = {}
    for acc in accessions:
        part = result / acc
        for row in rows(part / "coverage.jsonl.gz"):
            observed[(acc, row["protein_id"])] = []
        evidence = {row["occurrence_id"]: row for row in rows(part / "evidence.jsonl.gz")}
        for occ in rows(part / "occurrences.jsonl.gz"):
            interval, = occ["intervals"]
            native = evidence[occ["occurrence_id"]]["native"]
            alignment = (interval["start"], interval["end"], native["domain_score_bits"])
            if case in {"zein", "psbx"}:
                alignment += (native["hmm_from"], native["hmm_to"])
            observed[(acc, occ["protein_id"])].append(alignment)
    if observed != expected:
        raise ValueError(f"{case} coordinates, domain bits, model spans or completed model/protein pairs differ from control")
    return {"control": case, "run_id": manifest["run_id"], "counts": manifest["totals"],
            "occurrence_ids": [row["occurrence_id"] for row in rows(result / "index.jsonl.gz")]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    ap.add_argument("control", choices=("canary", "panel", "luciferase", "zein", "psbx"))
    ap.add_argument("result", type=Path)
    args = ap.parse_args()
    try:
        print(json.dumps(verify_control(args.control, args.result), sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, EOFError, subprocess.SubprocessError) as exc:
        print(f"control verification failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
