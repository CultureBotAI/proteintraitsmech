"""Screen the #1838 reference panel for empty Pfam traits, 2026-12-19.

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
from adhoc.plant_panel_inputs import MANIFEST, SWISS as SWISS, accession_rows, eligible, swiss  # noqa: E402
from adhoc.summarize_all_taxa_pfam import PAIRED_TAXA, summarize  # noqa: E402
from adhoc.verify_pfam_isa_control import control  # noqa: E402
from pfam_isa_hmmer import replay_search, run_search  # noqa: E402
from pfam_isa_inputs import (  # noqa: E402
    EXPANSION_MODELS, PLANT_CATALOGUE_SHA256, PLANT_MODELS, STRUCTURE_CATALOGUE_SHA256,
    STRUCTURE_MODELS, SUMMARY_COHORTS, _git_blob, load_models, publication_lock,
)
from scan_pfam_isa import (  # noqa: E402
    checked_bytes, compare, json_bytes, normalized_tables, result_table, sha, value_sha256,
)
from validate_uniprot_grounding import TAXON_RE  # noqa: E402

REVISION = "4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c"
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
    if mapping["model_accession"] in EXPANSION_MODELS:
        leads = set(EXPANSION_MODELS[mapping["model_accession"]]["lead_ids"])
        info.update(
            lead_pairs=len(leads),
            recovered_pairs=len(leads.intersection(reviewed)),
            missing_leads=sorted(leads.difference(reviewed)),
            other_reviewed_pairs=len(reviewed.keys() - leads),
        )
    return info, {"occurrences": occurrences, "evidence": evidence, "discovery": discovery}


def check_inventory(root, models):
    partitions = {m["model_accession"] for m, _ in models}
    files = {"model.hmm", "main.out", "hits.domtblout", "stderr.log", "search.json",
             "occurrences.jsonl.gz", "evidence.jsonl.gz", "discovery.jsonl.gz"}
    expected = partitions | {"plan.json", "summary.json", "targets.fasta"}
    expected.update(f"{acc}/{name}" for acc in partitions for name in files)
    if root.is_symlink() or {p.relative_to(root).as_posix() for p in root.rglob("*")} != expected:
        raise ValueError("unexpected or missing paths in Pfam screen")
    for name in expected:
        path = root / name
        if path.is_symlink() or not (path.is_dir() if name in partitions else path.is_file()):
            raise ValueError(f"wrong file type in Pfam screen: {name}")


def example_metadata(occurrence, records):
    """Bind the reported taxon to the same representative and sequence as the ISA row."""
    pid = occurrence["protein_id"]
    record = representative(records[pid])
    if (record["protein_id"] != pid or not eligible(record)
            or record["sequence_version"] != str(occurrence["sequence_version"])
            or record["length"] != str(occurrence["sequence_length"])
            or record.get("sequence_sha256") != occurrence["sequence_sha256"]
            or not TAXON_RE.fullmatch(record.get("taxon_id") or "")):
        raise ValueError(f"representative metadata disagrees with occurrence for {pid}")
    return record["taxon_id"], occurrence["sequence_sha256"]


def example_row(mapping, info, tables, records, *, include_metadata=False, target_taxon=None):
    """Report one directly measured, nonfragment lead per profile, or leave the example blank."""
    acc = mapping["model_accession"]
    leads = EXPANSION_MODELS[acc]["lead_ids"]
    options = []
    for occurrence, evidence in zip(tables["occurrences"], tables["evidence"], strict=True):
        pid = occurrence["protein_id"]
        native = evidence["native"]
        interval = {"start": native["alignment_from"], "end": native["alignment_to"]}
        if (evidence["occurrence_id"] != occurrence["occurrence_id"]
                or native["target_name"] != pid or native["target_length"] != occurrence["sequence_length"]
                or native["query_accession"] != acc or occurrence["model_accession"] != acc
                or native["query_length"] != mapping["model_length"]
                or occurrence["trait_id"] != mapping["trait_id"] or occurrence["intervals"] != [interval]):
            raise ValueError(f"evidence disagrees with occurrence for {acc} and {pid}")
        if pid in leads and representative(records[pid])["fragment"] == "0":
            if target_taxon is not None and example_metadata(occurrence, records)[0] != target_taxon:
                continue
            rank = (native["hmm_from"] - native["hmm_to"], -float(native["domain_score_bits"]),
                    pid, native["alignment_from"], native["alignment_to"])
            options.append((rank, occurrence, native))
    example = dict.fromkeys((
        "evidence_class", "protein_id", "uniprot_release", "sequence_version", "sequence_length",
        "alignment_from", "alignment_to", "hmm_from", "hmm_to", "domain_score_bits", "occurrence_id",
    ), "")
    taxon_id = sequence_sha256 = ""
    if options:
        _, occurrence, native = min(options, key=lambda option: option[0])
        if include_metadata or target_taxon is not None:
            taxon_id, sequence_sha256 = example_metadata(occurrence, records)
        for key in example:
            example[key] = occurrence[key] if key in occurrence else native[key]
    if target_taxon is not None:
        # Two species share a model. Export its counts once via --counts.
        return {
            "trait_id": mapping["trait_id"], "model_accession": acc, "model_name": mapping["model_name"],
            "model_length": mapping["model_length"], "target_taxon_id": target_taxon,
            "taxon_id": taxon_id, "sequence_sha256": sequence_sha256, **example,
        }
    if include_metadata:
        example["missing_lead_ids"] = ",".join(info["missing_leads"])
        example["taxon_id"] = taxon_id
        example["sequence_sha256"] = sequence_sha256
    return {
        "trait_id": mapping["trait_id"], "model_accession": acc, "model_name": mapping["model_name"],
        "model_length": mapping["model_length"], "lead_pairs": info["lead_pairs"],
        "recovered_pairs": info["recovered_pairs"], "isa_pairs": info["isa_pairs"],
        "isa_occurrences": info["isa_occurrences"], "additional_sequences": info["additional_sequences"],
        "discovery_alignments": info["discovery_alignments"], **example,
    }


def catalogue_pins(models):
    """Keep each new cohort separate and preserve the historical plant runs."""
    accessions = {mapping["model_accession"] for mapping, _ in models}
    for cohort, (key, checksum, catalogue) in SUMMARY_COHORTS.items():
        if accessions.intersection(catalogue):
            if not accessions.issubset(catalogue):
                raise ValueError(f"run {cohort} models separately from other cohorts")
            return {key: checksum}
    if accessions.intersection(STRUCTURE_MODELS):
        if not accessions.issubset(STRUCTURE_MODELS):
            raise ValueError("run cell architecture models separately from plant models and controls")
        return {"structure_catalogue_sha256": STRUCTURE_CATALOGUE_SHA256}
    if accessions.intersection(PLANT_MODELS):
        return {"plant_catalogue_sha256": PLANT_CATALOGUE_SHA256}
    return {}


def cohort_name(catalogues):
    for name, (key, _, _) in SUMMARY_COHORTS.items():
        if key in catalogues:
            return name
    return "structure" if "structure_catalogue_sha256" in catalogues else "plant"


def example_tsv(report):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(report[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(report)
    return stream.getvalue()


def execute(root, source, models, targets, plan, pins, executable, verify, report=None, summarize_from=None,
            *, per_model=False):
    catalogues = catalogue_pins(models)
    if {k: v for k, v in plan.items() if k.endswith("_catalogue_sha256")} != catalogues:
        raise ValueError("panel catalogue pins disagree with the selected models")
    cohort = cohort_name(catalogues)
    if per_model and summarize_from is None:
        raise ValueError("profile counts require an example table")
    if summarize_from is not None and (not verify or cohort not in SUMMARY_COHORTS or report is None):
        raise ValueError("summary requires verified examples from a supported cohort")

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
    prefix = f"{cohort}-panel:"
    run_id = prefix + value_sha256({"plan_sha256": plan_hash, "receipts": receipts})
    verified = {}
    for acc, (mapping, hits, search) in measurements.items():
        info, tables = partition(mapping, hits, search, records, run_id)
        if acc in pins:
            info["control"] = verify_control(pins[acc], hits, records)
        for key, rows in tables.items():
            result_table(root / acc / f"{key}.jsonl.gz", rows, verify)
        if summarize_from is not None:
            verified[acc] = (search, tables)
        if report is not None and cohort == "human-mouse":
            report.extend(example_row(mapping, info, tables, records, target_taxon=taxon) for taxon in PAIRED_TAXA)
        elif report is not None:
            report.append(example_row(mapping, info, tables, records, include_metadata=cohort != "plant"))
        summaries[acc] = info
    summary = {
        "run_id": run_id, "plan_sha256": plan_hash,
        "models": summaries, "distinct_hit_sequences": len(selected),
        "traits_with_isa": sorted(k for k, v in summaries.items() if v["isa_pairs"]),
        "new_models_with_isa": sorted(k for k in summaries if (k in NEW or k in EXPANSION_MODELS)
                                      and summaries[k]["isa_pairs"]),
        "traits_gained_over_swiss": sorted(k for k, v in summaries.items()
                                           if v["sequences"] and v["additional_sequences"] == v["sequences"]),
    }
    save(root / "summary.json", summary)
    if summarize_from is not None:
        compare(summarize_from, example_tsv(report).encode("ascii"))
        return summarize(root, summary, verified, report, records=records, per_model=per_model)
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


def check_panel_trait(mapping):
    """Enforce the reviewed trait bytes only for the historical panel."""
    acc = mapping["model_accession"]
    if acc in EXPANSION_MODELS and mapping["trait_sha256"] != EXPANSION_MODELS[acc]["trait_sha256"]:
        raise ValueError(f"trait differs from the reviewed panel mapping: {acc}")
    if yaml.safe_load(_git_blob(ROOT, REVISION, mapping["trait_path"])).get("canonical_examples"):
        raise ValueError(f"expected an empty trait: {acc}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--model", type=Path, action="append", required=True)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--verify", action="store_true")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--examples", action="store_true",
                        help="with --verify, print a TSV of representative leads after full replay")
    output.add_argument("--summarize", type=Path, metavar="EXAMPLES_TSV",
                        help="with --verify, check the entire example TSV and summarize the replay")
    output.add_argument("--counts", type=Path, metavar="EXAMPLES_TSV",
                        help="with --verify, check the entire example TSV and print one TSV count row per profile")
    args = parser.parse_args()
    examples_path = args.summarize or args.counts
    if examples_path and not args.verify:
        parser.error("--summarize and --counts require --verify")
    pins = controls()
    models = load_models(ROOT, REVISION, args.model)
    try:
        catalogues = catalogue_pins(models)
    except ValueError as exc:
        parser.error(str(exc))
    if args.examples and (not args.verify or any(m["model_accession"] not in EXPANSION_MODELS for m, _ in models)):
        parser.error("--examples requires --verify with only expansion models")
    if examples_path and cohort_name(catalogues) not in SUMMARY_COHORTS:
        parser.error("--summarize and --counts require one of these cohorts: " + ", ".join(SUMMARY_COHORTS))
    for mapping, _ in models:
        acc = mapping["model_accession"]
        if acc not in pins and acc not in NEW and acc not in EXPANSION_MODELS:
            raise ValueError(f"outside reference panel: {acc}")
        check_panel_trait(mapping)
    panel, targets = load_panel(args.panel)
    binary = args.executable.resolve(strict=True)
    plan = {
        "scope": "2026_04 mixed panel, ISA restricted to Swiss-Prot representatives",
        "revision": REVISION, "panel_manifest_sha256": MANIFEST, "panel": panel,
        "fasta_sha256": panel["sha256"]["unique.fasta"], "accessions_sha256": panel["sha256"]["accessions.tsv"],
        "models": [m for m, _ in models], "executable_sha256": digest(binary),
        **catalogues,
    }
    dest = args.output.absolute()
    if dest.is_symlink() or (not args.verify and dest.exists()):
        raise FileExistsError(dest)
    if not args.apply and not args.verify:
        print(json.dumps({"models": [m["model_accession"] for m, _ in models],
                          "totals": panel["totals"], "plan_sha256": value_sha256(plan)}))
        return
    inputs = args.panel, models, targets, plan, pins, binary
    if args.examples:
        report = []
        execute(dest, *inputs, verify=True, report=report)
        sys.stdout.write(example_tsv(report))
        return
    if examples_path:
        summary = execute(dest, *inputs, verify=True, report=[], summarize_from=examples_path,
                          per_model=args.counts is not None)
        if args.counts:
            sys.stdout.write(example_tsv(summary))
            return
    else:
        summary = publish(dest, inputs) if args.apply else execute(dest, *inputs, verify=True)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
