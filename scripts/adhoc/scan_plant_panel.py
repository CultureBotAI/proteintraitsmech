"""Screen the #1838 reference panel for empty plant Pfam traits, 2026-12-19.

Inputs: frozen 2026_04 discovery panel, exact 38.2 HMMs, Git mapping and native
hmmsearch. Output: private evidence, Swiss-Prot representative ISA rows and a
separate discovery ledger. No writes to trait records. Default is a dry run.
"""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from adhoc.verify_pfam_isa_control import control  # noqa: E402
from pfam_isa_hmmer import replay_search, run_search  # noqa: E402
from pfam_isa_inputs import _git_blob, load_models, publication_lock  # noqa: E402
from scan_pfam_isa import (  # noqa: E402
    checked_bytes, compare, json_bytes, normalized_tables, result_table, sha, value_sha256,
)

REVISION = "4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c"
MANIFEST = "17a564a73707b406ddd8f2abf37fc8a1285e8d3b6b477879a2adc29b29549457"
SWISS = "uniprot_sprot.fasta.gz"
NEW = {"PF07444.17", "PF08078.19", "PF10718.15", "PF18240.9", "PF26623.1", "PF30135.1", "PF31141.1"}


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected a regular file: {path}")
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def controls():
    pins = {}
    for case in ("psbx", "zein"):
        proteins, expected = control(case)
        for (acc, pid), domains in expected.items():
            pins[acc] = (pid, *proteins[pid], domains)
    for name in ("photosystem-isa-controls.tsv", "petm-isa-control.tsv"):
        raw = _git_blob(ROOT, REVISION, f"data/methods/{name}")
        for row in csv.DictReader(raw.decode().splitlines(), delimiter="\t"):
            domains = [(int(row["alignment_from"]), int(row["alignment_to"]), row["domain_score_bits"],
                        int(row["hmm_from"]), int(row["hmm_to"]))]
            pins[row["model_accession"]] = (row["protein_id"], int(row["sequence_version"]),
                                             row["sequence_sha256"], domains)
    return pins


def load_panel(folder):
    raw = checked_bytes(folder / "manifest.json")
    if sha(raw) != MANIFEST:
        raise ValueError("expected the pinned 2026_04 eight-proteome panel")
    panel = json.loads(raw)
    for name in ("accessions.tsv", "unique.fasta"):
        if digest(folder / name) != panel["sha256"][name]:
            raise ValueError(f"changed panel input: {name}")
    targets = {}
    with (folder / "unique.fasta").open("rb") as stream:
        for header in stream:
            pid = header[1:].strip().decode("ascii")
            seq = next(stream).strip().decode("ascii")
            targets[pid] = {"sequence": seq, "sequence_length": len(seq)}
    totals = panel["totals"]
    if (len(targets) != totals["unique_sequences"]
            or sum(t["sequence_length"] for t in targets.values()) != totals["unique_residues"]):
        raise ValueError("incomplete representative FASTA")
    return panel, targets


def accession_rows(path, checksum):
    """Hash and parse the same snapshot, even if the source is replaced during a scan."""
    raw = checked_bytes(path)
    if sha(raw) != checksum:
        raise ValueError("accession metadata digest mismatch")
    with io.TextIOWrapper(io.BytesIO(raw), encoding="ascii", newline="") as stream:
        yield from csv.DictReader(stream, delimiter="\t")


def metadata(path, selected, targets, checksum):
    """Keep aliases for accounting only. Never transfer the representative's evidence."""
    result = defaultdict(list)
    for row in accession_rows(path, checksum):
        rep = row["representative_id"]
        if rep not in selected:
            continue
        seq = targets[rep]["sequence"]
        if len(seq) != int(row["length"]) or sha(seq.encode()) != row["sequence_sha256"]:
            raise ValueError(f"sequence differs from representative {rep}")
        result[rep].append(row)
    if result.keys() != selected:
        raise ValueError("missing accession metadata")
    return result


def representative(rows):
    rep, = (r for r in rows if r["protein_id"] == r["representative_id"])
    return rep


def swiss(row):
    return SWISS in row["source_files"].split(",")


def eligible(row):
    return (swiss(row) and row["database"] == "sp" and "-" not in row["protein_id"]
            and row["sequence_version"].isdigit() and int(row["sequence_version"]) > 0)


def verify_control(pin, hits, records):
    pid, version, checksum, domains = pin
    observed = [(h.alignment_from, h.alignment_to, h.domain_score, h.hmm_from, h.hmm_to)
                for h in hits if h.target_name == pid]
    if sorted(observed) != sorted(domains):
        raise ValueError(f"control domain mismatch: {pid}")
    row = representative(records[pid])
    if not eligible(row) or int(row["sequence_version"]) != version or row["sequence_sha256"] != checksum:
        raise ValueError(f"control sequence mismatch: {pid}")
    return pid


def partition(mapping, hits, search, records, run_id):
    selected = {h.target_name for h in hits}
    reviewed, additions = {}, Counter()
    for pid in sorted(selected):
        rows = records[pid]
        rep = representative(rows)
        if eligible(rep):
            reviewed[pid] = {
                "protein_id": pid, "uniprot_release": "2026_04", "sequence_version": int(rep["sequence_version"]),
                "sequence_length": int(rep["length"]), "sequence_sha256": rep["sequence_sha256"],
            }
        elif not any(map(swiss, rows)):
            additions["additional_sequences"] += 1
        for row in rows:
            if not swiss(row):
                additions["additional_accessions"] += 1
                if "-" in row["protein_id"]:
                    additions["additional_isoforms"] += 1
    direct = [h for h in hits if h.target_name in reviewed]
    occurrences, evidence, _ = normalized_tables(direct, mapping, reviewed, search, run_id)
    discovery = [
        {"run_id": run_id, "trait_id": mapping["trait_id"], "representative": representative(records[h.target_name]),
         "native": h.as_dict(), "raw_sha256": search["domtblout_sha256"]}
        for h in hits if h.target_name not in reviewed
    ]
    info = {
        "alignments": len(hits), "sequences": len(selected), "isa_pairs": len(reviewed),
        "isa_occurrences": len(occurrences), "discovery_alignments": len(discovery),
        "accessions_including_aliases": sum(len(records[k]) for k in selected),
        **{k: additions[k] for k in ("additional_sequences", "additional_accessions", "additional_isoforms")},
    }
    return info, {"occurrences": occurrences, "evidence": evidence, "discovery": discovery}


def check_inventory(root, models):
    partitions = {m["model_accession"] for m, _ in models}
    files = {"model.hmm", "main.out", "hits.domtblout", "stderr.log", "search.json",
             "occurrences.jsonl.gz", "evidence.jsonl.gz", "discovery.jsonl.gz"}
    expected = partitions | {"plan.json", "summary.json", "targets.fasta"}
    expected.update(f"{acc}/{name}" for acc in partitions for name in files)
    if root.is_symlink() or {p.relative_to(root).as_posix() for p in root.rglob("*")} != expected:
        raise ValueError("unexpected or missing paths in plant screen")
    for name in expected:
        path = root / name
        if path.is_symlink() or not (path.is_dir() if name in partitions else path.is_file()):
            raise ValueError(f"wrong file type in plant screen: {name}")


def execute(root, source, models, targets, plan, pins, executable, verify):
    def save(path, data):
        if verify:
            compare(path, json_bytes(data))
        else:
            path.write_bytes(json_bytes(data))

    if verify:
        check_inventory(root, models)
    save(root / "plan.json", plan)
    if not verify:
        shutil.copyfile(source / "unique.fasta", root / "targets.fasta")
    measurements = {}
    selected = set()
    for mapping, profile in models:
        acc = mapping["model_accession"]
        directory = root / acc
        receipt = directory / "search.json"
        args = dict(raw_dir=directory, accession=acc, targets=targets, fasta_sha256=plan["fasta_sha256"])
        if verify:
            search = json.loads(checked_bytes(receipt))
            hits = replay_search(**args, receipt=search)
        else:
            hits, search = run_search(**args, executable=executable, executable_sha256=plan["executable_sha256"],
                                      profile=profile)
        if search["executable_sha256"] != plan["executable_sha256"] or search["model_sha256"] != mapping["model_sha256"]:
            raise ValueError("unplanned executable or model")
        save(receipt, search)
        measurements[acc] = (mapping, hits, search)
        selected.update(h.target_name for h in hits)
    records = metadata(source / "accessions.tsv", selected, targets, plan["accessions_sha256"])
    summaries = {}
    plan_hash = value_sha256(plan)
    receipts = {acc: search for acc, (_, _, search) in measurements.items()}
    run_id = "plant-panel:" + value_sha256({"plan_sha256": plan_hash, "receipts": receipts})
    for acc, (mapping, hits, search) in measurements.items():
        info, tables = partition(mapping, hits, search, records, run_id)
        if acc in pins:
            info["control"] = verify_control(pins[acc], hits, records)
        for key, rows in tables.items():
            result_table(root / acc / f"{key}.jsonl.gz", rows, verify)
        summaries[acc] = info
    summary = {
        "run_id": run_id, "plan_sha256": plan_hash,
        "models": summaries, "distinct_hit_sequences": len(selected),
        "traits_with_isa": sorted(k for k, v in summaries.items() if v["isa_pairs"]),
        "new_models_with_isa": sorted(k for k in NEW & summaries.keys() if summaries[k]["isa_pairs"]),
        "traits_gained_over_swiss": sorted(k for k, v in summaries.items()
                                           if v["sequences"] and v["additional_sequences"] == v["sequences"]),
    }
    save(root / "summary.json", summary)
    return summary


def publish(dest, inputs):
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "panel"
        stage.mkdir(mode=0o700)
        execute(stage, *inputs, verify=False)
        summary = execute(stage, *inputs, verify=True)
        with publication_lock(dest.parent):
            if dest.exists() or dest.is_symlink():
                raise FileExistsError(dest)
            stage.rename(dest)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--model", type=Path, action="append", required=True)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    pins = controls()
    models = load_models(ROOT, REVISION, args.model)
    for mapping, _ in models:
        acc = mapping["model_accession"]
        if acc not in pins and acc not in NEW:
            raise ValueError(f"outside plant panel: {acc}")
        if yaml.safe_load(_git_blob(ROOT, REVISION, mapping["trait_path"])).get("canonical_examples"):
            raise ValueError(f"expected an empty trait: {acc}")
    panel, targets = load_panel(args.panel)
    binary = args.executable.resolve(strict=True)
    plan = {
        "scope": "2026_04 mixed panel, ISA restricted to Swiss-Prot representatives",
        "revision": REVISION, "panel_manifest_sha256": MANIFEST, "panel": panel,
        "fasta_sha256": panel["sha256"]["unique.fasta"], "accessions_sha256": panel["sha256"]["accessions.tsv"],
        "models": [m for m, _ in models], "executable_sha256": digest(binary),
    }
    dest = args.output.absolute()
    if dest.is_symlink() or (not args.verify and dest.exists()):
        raise FileExistsError(dest)
    if not args.apply and not args.verify:
        print(json.dumps({"models": [m["model_accession"] for m, _ in models],
                          "totals": panel["totals"], "plan_sha256": value_sha256(plan)}))
        return
    inputs = args.panel, models, targets, plan, pins, binary
    summary = publish(dest, inputs) if args.apply else execute(dest, *inputs, verify=True)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
