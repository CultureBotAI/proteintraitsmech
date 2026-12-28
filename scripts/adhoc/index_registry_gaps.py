"""PTM after #1947, 2026-12-28. Index registry matches once from committed records.

The control and full run use the same reader and pool. JSON on stdout is
private inventory, not evidence of identity, association or approval. No raw
sequences, downloads, record writes or selection of a preferred accession.
"""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import io
import json
import multiprocessing
from pathlib import Path
import sys

import yaml

import m5_registry_context_audit as audit
from m5_registry_batch_qa import check, digest, git, serialized, validate_protein_reference
from plant_registry_coverage import sequence_backed
from build_docs_index import SAFE_YAML_LOADER, infer_source

CONTROL = "data/traits/sequence/domain/cdd/kow-motif-of-ribosomal-protein-s4-rps4-rps4-plays-a-critical-role-in-t-cd06087.yaml"
REFERENCES = {}
EXPECTED = {"manual": 18078, "InterPro": 9401, "Pfam": 8596, "CDD": 3426, "CATH": 3335,
            "NCBIfam": 2498, "LinkML LSF": 1645, "ExPASy ENZYME": 1072, "PROSITE": 43}


def initialize():
    registry = audit.q.REGISTRY
    raw = git("cat-file", "blob", f"{audit.BASE}:{registry}")
    check(digest(raw) == audit.q.HASHES["registry"], "registry digest drift")
    for n, line in enumerate(raw.splitlines(), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in REFERENCES and not validate_protein_reference(ref, path=Path(registry), line=n),
              "invalid or duplicate reference")
        REFERENCES[pid] = ref


def entry(record, path, oid, refs):
    """Count the trait once and retain *all* matched positions, including duplicate carriers."""
    examples = record.get("canonical_examples") or []
    if sequence_backed(record, path, refs):
        return "backed", None
    trait = record["identifier"]
    matches = []
    for n, ex in enumerate(examples, 1):
        pid = ex.get("protein_id")
        if pid not in refs:
            continue
        matches.append({"number": n, "protein_id": pid,
                        "profile": ex.get("source") == "SWISSPROT_PROFILE",
                        "stored": trait in (ex.get("family_classifications") or [])})
    if not matches:
        return "other_gap", None
    return "match", {"trait_id": trait, "path": path, "blob": oid,
                     "source": infer_source(trait, Path(path)), "matches": matches}


def read_part(part):
    raw = git("cat-file", "--batch", data="".join(oid + "\n" for _, oid in part).encode())
    stream = io.BytesIO(raw)
    results = []
    for path, oid in part:
        key, kind, size = stream.readline().split()
        check(key.decode() == oid and kind == b"blob", "unexpected Git object")
        data = stream.read(int(size))
        check(stream.read(1) == b"\n", "truncated blob")
        doc = yaml.load(data, Loader=SAFE_YAML_LOADER)
        results.append((doc["identifier"], *entry(doc, path, oid, REFERENCES)))
    check(not stream.read(), "unexpected object")
    return results


def collect(parts):
    counts, sources, seen, rows = Counter(), Counter(), set(), []
    for part in parts:
        for trait, status, row in part:
            check(trait not in seen, "duplicate trait identifier")
            seen.add(trait)
            counts[status] += 1
            if row:
                rows.append(row)
                sources[row["source"]] += 1
    return {"counts": dict(counts), "by_source": dict(sources), "records": len(seen), "rows": rows,
            "positions": sum(len(r["matches"]) for r in rows),
            "distinct_proteins": len({m["protein_id"] for r in rows for m in r["matches"]}),
            "stored_profile_traits": sum(any(m["profile"] and m["stored"] for m in r["matches"])
                                         for r in rows)}


def inventory(stage, meta, files, reader, expected):
    if stage == "plan":
        return serialized({**meta, "stage": stage})
    control = collect(reader([[(CONTROL, files[CONTROL])]]))
    check(control["counts"] == {"match": 1} and control["stored_profile_traits"] == 1,
          "control is not a stored profile match")
    one = serialized({**meta, "stage": "control", **control})
    if stage == "control":
        return one
    check(stage == "full" and expected == one, "control replay differs")
    ordered = list(files.items())
    result = collect(reader([ordered[i:i + 256] for i in range(0, len(ordered), 256)]))
    check(result["records"] == len(files) and result["by_source"] == EXPECTED
          and result["counts"] == {"match": 48094, "backed": 29829, "other_gap": 351498}
          and [r for r in result["rows"] if r["path"] == CONTROL] == control["rows"],
          "index differs from census or control")
    return serialized({**meta, "stage": stage, "control_sha256": digest(one), **result})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "full"))
    parser.add_argument("--control", type=Path)
    parser.add_argument("--control-sha256")
    args = parser.parse_args()
    expected = None
    if args.stage == "full":
        check(args.control and args.control_sha256, "verified control required")
        expected = audit.install.pinned(args.control, args.control_sha256)
    else:
        check(not args.control and not args.control_sha256, "unexpected control")
    code = audit.checkpoint()
    paths = git("ls-tree", "-r", "-z", audit.BASE, "--", "data/traits").decode().split("\0")
    files = {}
    for line in paths:
        if line.endswith(".yaml"):
            header, path = line.split("\t", 1)
            mode, kind, oid = header.split()
            check(mode == "100644" and kind == "blob" and path not in files, "unexpected tree entry")
            files[path] = oid
    check(len(files) == 429421 and CONTROL in files, "wrong input tree")
    meta = {"base": audit.BASE, "file_count": len(files), "inventory_only": True,
            "registry_sha256": audit.q.HASHES["registry"], "audit_sha256": code,
            "helper_sha256": digest(Path(__file__).read_bytes()), "workers": 4}
    with ProcessPoolExecutor(max_workers=meta["workers"], initializer=initialize,
                             mp_context=multiprocessing.get_context("spawn")) as pool:
        result = inventory(args.stage, meta, files, lambda parts: pool.map(read_part, parts), expected)
    check(audit.checkpoint() == code, "checkout changed")
    sys.stdout.buffer.write(result)


if __name__ == "__main__":
    main()
