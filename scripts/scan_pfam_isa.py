"""Run and replay a release-pinned Pfam ISA search on one ordered reviewed cohort.

Default is a read-only plan. --apply publishes one complete result directory;
repeating it verifies the installed generation. --verify only reads.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from pfam_isa_hmmer import ADAPTER, replay_search, run_search
from pfam_isa_inputs import bind_cohort, load_models, load_targets, publication_lock
from pfam_isa_occurrence import make_occurrence
from validate_sfld_hmmsearch_receipt import canonical_json, canonical_registry_fasta, value_sha256

ROOT = Path(__file__).resolve().parents[1]
SEARCH_FILES = ("model.hmm", "hits.domtblout", "main.out", "stderr.log", "search.json",
                "occurrences.jsonl.gz", "evidence.jsonl.gz", "coverage.jsonl.gz")


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def json_bytes(value) -> bytes:
    return (canonical_json(value) + "\n").encode("ascii")


def checked_bytes(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected regular result file: {path}")
    return path.read_bytes()


def compare(path: Path, expected: bytes) -> None:
    if checked_bytes(path) != expected:
        raise ValueError(f"installed result differs from reconstruction: {path}")


def result_table(path: Path, rows: list[dict], verify: bool) -> None:
    if verify:
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"expected a regular result table: {path}")
        # Reconstruct the canonical JSONL. Compressor versions can differ across
        # machines; the manifest separately pins the exact compressed bytes.
        try:
            with gzip.open(path, "rb") as stream:
                for row in rows:
                    expected = json_bytes(row)
                    if stream.read(len(expected)) != expected:
                        raise ValueError(f"installed row differs from native reconstruction: {path}")
                if stream.read(1):
                    raise ValueError(f"unexpected additional rows: {path}")
        except (gzip.BadGzipFile, EOFError, zlib.error) as error:
            raise ValueError(f"corrupt gzip during native reconstruction: {path}") from error
        return
    with path.open("xb") as dest, gzip.GzipFile(filename="", mode="wb", fileobj=dest, mtime=0) as stream:
        for row in rows:
            stream.write(json_bytes(row))


def normalized_tables(hits, mapping, targets, search, run_id):
    occurrences, evidence = [], []
    by_target = {pid: [] for pid in targets}
    seen = set()
    for hit in sorted(hits, key=lambda h: (h.target_name, h.alignment_from, h.alignment_to, h.domain_number)):
        target = targets[hit.target_name]
        occ = make_occurrence(
            trait_id=mapping["trait_id"], mapping_sha256=mapping["mapping_sha256"],
            model_accession=mapping["model_accession"], model_sha256=mapping["model_sha256"],
            protein_id=target["protein_id"], uniprot_release=target["uniprot_release"],
            sequence_version=target["sequence_version"], sequence_sha256=target["sequence_sha256"],
            sequence_length=target["sequence_length"], start=hit.alignment_from, end=hit.alignment_to,
        )
        oid = occ["occurrence_id"]
        if oid in seen:
            raise ValueError("duplicate normalized occurrence within a model partition")
        seen.add(oid)
        occurrences.append(occ)
        by_target[hit.target_name].append(oid)
        ev = {
            "occurrence_id": oid, "run_id": run_id, "adapter": search["adapter"],
            "model_sha256": mapping["model_sha256"], "executable_sha256": search["executable_sha256"],
            "method": "hmmsearch --cut_ga", "score_units": "bits",
            "sequence_ga": mapping["sequence_ga"], "domain_ga": mapping["domain_ga"],
            "search_space_z": search["search_space_z"], "domain_search_space_domz": search["domain_search_space_domz"],
            "raw_file": f"{mapping['model_accession']}/hits.domtblout",
            "raw_sha256": search["domtblout_sha256"], "line": hit.line_number,
            "native": hit.as_dict(),
        }
        evidence.append(dict(ev, evidence_id="isa-evidence:" + value_sha256(ev)))
    coverage = [
        {"protein_id": pid, "trait_id": mapping["trait_id"], "run_id": run_id,
         "status": "ISA_HIT" if ids else "NO_REPORTED_HIT", "occurrence_ids": ids}
        for pid, ids in by_target.items()
    ]
    return occurrences, evidence, coverage


def materialize(root, plan, targets, models, fasta, executable, *, run_id, verify):
    def output(relpath, raw):
        if verify:
            compare(root / relpath, raw)
        else:
            (root / relpath).write_bytes(raw)

    output("plan.json", json_bytes(plan))
    output("targets.fasta", fasta)
    index = []
    partitions = {}
    paths = ["plan.json", "targets.fasta", "index.jsonl.gz"]
    for mapping, profile in models:
        acc = mapping["model_accession"]
        part = root / acc
        kwargs = dict(raw_dir=part, accession=acc, targets=targets, fasta_sha256=plan["fasta_sha256"])
        if verify:
            if part.is_symlink() or not part.is_dir():
                raise ValueError(f"invalid partition: {part}")
            search = json.loads(checked_bytes(part / "search.json"))
            compare(part / "search.json", json_bytes(search))
            compare(part / "model.hmm", profile)
            hits = replay_search(**kwargs, receipt=search)
        else:
            hits, search = run_search(**kwargs, executable=executable, profile=profile,
                                      executable_sha256=plan["executable_sha256"])
            output(f"{acc}/search.json", json_bytes(search))
        if (plan["adapter"] != search["adapter"] or plan["executable_sha256"] != search["executable_sha256"]
                or mapping["model_sha256"] != search["model_sha256"]
                or mapping["sequence_ga"] != float(search["sequence_cutoff_bits"])
                or mapping["domain_ga"] != float(search["domain_cutoff_bits"])):
            raise ValueError(f"search differs from pinned method, executable or model: {acc}")
        occurrences, evidence, coverage = normalized_tables(hits, mapping, targets, search, run_id)
        for name, rows in (("occurrences", occurrences), ("evidence", evidence), ("coverage", coverage)):
            result_table(part / f"{name}.jsonl.gz", rows, verify)
        index.extend({"trait_id": occ["trait_id"], "protein_id": occ["protein_id"],
                      "occurrence_id": occ["occurrence_id"], "partition": acc, "line": number}
                     for number, occ in enumerate(occurrences, 1))
        hit_targets = sum(bool(row["occurrence_ids"]) for row in coverage)
        counts = {"targets": len(coverage), "occurrences": len(occurrences), "hit_targets": hit_targets,
                  "no_hits": len(coverage) - hit_targets, "residues": sum(t["sequence_length"] for t in targets.values())}
        if (counts["occurrences"], counts["hit_targets"], counts["no_hits"]) != (
                search["hit_count"], search["hit_target_count"], search["no_hit_count"]):
            raise ValueError(f"native and normalized completion counts disagree: {acc}")
        partitions[acc] = counts
        paths.extend(f"{acc}/{name}" for name in SEARCH_FILES)
    index.sort(key=lambda r: (r["trait_id"], r["protein_id"], r["line"]))
    result_table(root / "index.jsonl.gz", index, verify)
    totals = Counter()
    for counts in partitions.values():
        totals.update(counts)
    # Whitelist the result inventory; stale or partial partitions cannot enter an index.
    expected = set(paths) | set(partitions)
    if verify:
        expected.add("manifest.json")
    if {p.relative_to(root).as_posix() for p in root.rglob("*")} != expected:
        raise ValueError("unexpected or missing paths in ISA generation")
    return {"schema_version": 1, "state": "COMPLETE", "run_id": run_id,
            "plan_sha256": sha(json_bytes(plan)), "partitions": partitions, "totals": dict(totals),
            "files": {p: sha(checked_bytes(root / p)) for p in sorted(paths)}}


def verify_generation(root, plan, targets, models, fasta, executable):
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"missing or invalid ISA generation {root}")
    manifest = json.loads(checked_bytes(root / "manifest.json"))
    if not isinstance(manifest, dict):
        raise ValueError("expected a JSON object for the ISA generation manifest")
    run_id = manifest["run_id"]
    if not re.fullmatch(r"isa-run:[0-9a-f]{32}", run_id):
        raise ValueError("invalid ISA execution identity")
    start = datetime.fromisoformat(manifest["started_at"])
    finish = datetime.fromisoformat(manifest["finished_at"])
    if any(t.tzinfo is None or t.utcoffset().total_seconds() != 0 for t in (start, finish)) or finish < start:
        raise ValueError("inconsistent UTC run timestamps")
    expected = materialize(root, plan, targets, models, fasta, executable, run_id=run_id, verify=True)
    expected.update(started_at=manifest["started_at"], finished_at=manifest["finished_at"])
    compare(root / "manifest.json", json_bytes(expected))
    return expected


def publish(output: Path, plan, targets, models, fasta, executable, *, verify_only: bool):
    """Publish one immutable generation or verify the existing one. Never repair it in place."""
    output = output.absolute()
    if verify_only or output.exists() or output.is_symlink():
        return verify_generation(output, plan, targets, models, fasta, executable)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Serialize the final existence check and rename across competing publishers.
    # The lock is on the directory inode, without an additional persistent lock file.
    with tempfile.TemporaryDirectory(prefix=".pfam-isa-", dir=output.parent) as scratch:
        stage = Path(scratch) / "generation"
        stage.mkdir(mode=0o700)
        started = datetime.now(timezone.utc).isoformat()
        run_id = "isa-run:" + uuid4().hex
        manifest = materialize(stage, plan, targets, models, fasta, executable, run_id=run_id, verify=False)
        manifest.update(started_at=started, finished_at=datetime.now(timezone.utc).isoformat())
        (stage / "manifest.json").write_bytes(json_bytes(manifest))
        verify_generation(stage, plan, targets, models, fasta, executable)
        with publication_lock(output.parent):
            if output.exists() or output.is_symlink():
                return verify_generation(output, plan, targets, models, fasta, executable)
            stage.rename(output)
    return manifest


def parser():
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    ap.add_argument("--registry", type=Path, required=True, help="ordered canonical PTM ProteinReference JSONL")
    ap.add_argument("--registry-sha256", required=True)
    ap.add_argument("--release", required=True, help="Swiss-Prot release, e.g. 2026_03")
    ap.add_argument("--protein-id", action="append", default=[], help="repeat for a subset; default searches every row")
    ap.add_argument("--fasta", type=Path, help="optional cohort FASTA, must exactly match the selected registry projection")
    ap.add_argument("--collection-manifest", type=Path, help="bind the cohort selector's full FASTA, registry and fragment table")
    ap.add_argument("--collection-manifest-sha256", help="expected digest of the supplied cohort manifest")
    ap.add_argument("--model", type=Path, action="append", required=True, help="exact pilot Pfam 38.2 HMM, repeatable")
    ap.add_argument("--repo", type=Path, default=ROOT, help="Git repository with pinned PTM records and method catalogue")
    ap.add_argument("--revision", required=True, help="full PTM catalogue/record Git commit SHA")
    ap.add_argument("--hmmsearch", type=Path, default=shutil.which("hmmsearch"))
    ap.add_argument("--executable-sha256", help="pin HMMER binary; with --verify, permits replay without the executable")
    ap.add_argument("--output", type=Path, required=True, help="immutable result directory")
    ap.add_argument("--manifest-sha256", help="with --verify, require the original result manifest bytes")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--verify", action="store_true")
    return ap


def execute(args):
    if args.manifest_sha256 is not None:
        if not args.verify or sha(checked_bytes(args.output / "manifest.json")) != args.manifest_sha256:
            raise ValueError("expected --verify with the original result manifest SHA-256")
    models = load_models(args.repo, args.revision, args.model)
    targets, registry = load_targets(args.registry, args.registry_sha256, args.protein_id,
                                     args.release, repo=args.repo, revision=args.revision)
    fasta = canonical_registry_fasta(targets.values())
    if args.fasta and args.fasta.read_bytes() != fasta:
        raise ValueError("supplied cohort FASTA differs from selected registry rows")
    collection = None
    if args.collection_manifest is not None or args.collection_manifest_sha256 is not None:
        if not (args.collection_manifest and args.collection_manifest_sha256) or args.protein_id:
            raise ValueError("a collection manifest requires its SHA-256 and the complete cohort")
        collection = bind_cohort(args.collection_manifest, args.collection_manifest_sha256,
                                 args.registry_sha256, fasta, targets, args.release)
    exe = args.hmmsearch
    exe_sha = args.executable_sha256
    if exe_sha is not None and not re.fullmatch(r"[a-f0-9]{64}", exe_sha):
        raise ValueError("invalid executable SHA-256")
    if not (args.verify and exe_sha is not None):
        if exe is None:
            raise ValueError("hmmsearch is required for this execution")
        actual = sha(Path(exe).read_bytes())
        if exe_sha is not None and actual != exe_sha:
            raise ValueError("hmmsearch executable SHA-256 mismatch")
        exe_sha = actual
    plan = {
        "schema_version": 1, "adapter": ADAPTER, "release": args.release,
        "registry": registry, "fasta_sha256": sha(fasta), "executable_sha256": exe_sha,
        "models": [m for m, _ in models],
        "targets": [{k: v for k, v in t.items() if k != "sequence"} for t in targets.values()],
    }
    if collection is not None:
        plan["collection"] = collection
    if not (args.apply or args.verify):
        summary = {"state": "PLANNED", "plan_sha256": sha(json_bytes(plan)),
                   "models": [m["model_accession"] for m, _ in models], "targets": len(targets),
                   "residues": sum(t["sequence_length"] for t in targets.values()), "fasta_sha256": sha(fasta)}
        if collection is not None:
            summary["collection"] = {key: collection[key] for key in (
                "release", "source_scope", "complete_input", "algorithm", "seed", "input_sha256",
                "manifest_sha256", "source", "cohort")}
        return summary
    result = publish(args.output, plan, targets, models, fasta, exe, verify_only=args.verify)
    if args.manifest_sha256 is not None and sha(json_bytes(result)) != args.manifest_sha256:
        raise ValueError("verified manifest differs from pinned receipt")
    return result


def main():
    try:
        result = execute(parser().parse_args())
    except (OSError, ValueError, KeyError, TypeError, EOFError, subprocess.SubprocessError) as error:
        print(f"Pfam ISA scan failed: {error}", file=sys.stderr)
        return 1
    print(canonical_json(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
