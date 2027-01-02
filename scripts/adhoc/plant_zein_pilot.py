"""Measure the incremental PF01559.22 yield in two plant reference proteomes (2026-12-12).

For the #1569 sequence-example plan. Inputs are UniProt's release-checked TSV,
the unchanged Pfam 38.2 zein model and HMMER 3.4. Outputs are private native
candidate tables, ordered cohort inputs and replayable receipts. The reviewed
baseline includes every reviewed primary accession for the selected species.
"""

import argparse
import csv
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pfam_isa_hmmer import replay_search, run_search  # noqa: E402
from pfam_isa_inputs import load_models  # noqa: E402
from validate_uniprot_grounding import SEQUENCE_RE, UNIPROT_RE  # noqa: E402

RELEASE = "2026_04"
CONTROL = "A0A1B6PTI3"
PROFILE = "PF01559.22"
TAXA = {"canary": ("4558", "UP000000768"), "sorghum": ("4558", "UP000000768"),
        "maize": ("4577", "UP000007305")}
FIELDS = "accession,reviewed,organism_id,xref_proteomes,sequence_version,fragment,length,sequence"
COLUMNS = ["Entry", "Reviewed", "Organism (ID)", "Proteomes", "Sequence version", "Fragment", "Length", "Sequence"]
API = "https://rest.uniprot.org/uniprotkb"


def digest(path):
    acc = hashlib.sha256()
    with path.open("rb") as inp:
        for block in iter(lambda: inp.read(1024 * 1024), b""):
            acc.update(block)
    return acc.hexdigest()


def save(path, value):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as out:
        json.dump(value, out, sort_keys=True, indent=2)
        out.write("\n")
    os.replace(out.name, path)


def jsonl(rows):
    return "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows)


def query_for(cohort):
    taxon, proteome = TAXA[cohort]
    if cohort == "canary":
        return f"(accession:{CONTROL}) AND (proteome:{proteome}) AND (reviewed:false)"
    return f"(organism_id:{taxon}) AND ((proteome:{proteome}) OR (reviewed:true))"


def fetch(url, target):
    header_path = target.with_suffix(".headers")
    subprocess.run(["curl", "--fail", "--silent", "--show-error", "--retry", "3",
                    "--max-time", "300", "--compressed", "--dump-header", str(header_path),
                    "--output", str(target), url], check=True)
    headers = {}
    for line in header_path.read_text().splitlines():
        if line.startswith("HTTP/"):
            headers = {}
        elif ":" in line:
            key, value = line.split(":", 1)
            headers[key.lower()] = value.strip()
    if headers.get("x-uniprot-release") != RELEASE:
        raise ValueError("source does not identify the selected UniProt release")
    return headers


def read_targets(path, cohort):
    taxon, proteome = TAXA[cohort]
    records = {}
    with path.open(encoding="utf-8", newline="") as inp:
        rows = csv.reader(inp, delimiter="\t")
        if next(rows, None) != COLUMNS:
            raise ValueError("unexpected UniProt TSV columns")
        for accession, status, organism, crossrefs, version, fragment, length, seq in rows:
            pid = "UniProtKB:" + accession
            match = UNIPROT_RE.fullmatch(pid)
            in_proteome = proteome in re.findall(r"\bUP[0-9]{9}\b", crossrefs)
            if (not match or match[2] or pid in records or organism != taxon
                    or status not in {"reviewed", "unreviewed"} or fragment not in {"", "fragment", "fragments"}
                    or not version.isdecimal() or int(version) < 1 or int(length) != len(seq)
                    or not SEQUENCE_RE.fullmatch(seq) or (status == "unreviewed" and not in_proteome)):
                raise ValueError(f"invalid, out-of-scope or duplicate target {pid}")
            records[pid] = dict(protein_id=pid, sequence=seq, sequence_length=len(seq),
                                sequence_sha256=hashlib.sha256(seq.encode("ascii")).hexdigest(),
                                sequence_version=int(version), taxon=taxon, reviewed=status == "reviewed",
                                fragment=bool(fragment), reference_proteome=proteome if in_proteome else None,
                                uniprot_release=RELEASE)
    if not records or (cohort == "canary" and
                       (set(records) != {"UniProtKB:" + CONTROL} or records["UniProtKB:" + CONTROL]["reviewed"])):
        raise ValueError("missing plant targets or incorrect unreviewed control")
    return dict(sorted(records.items()))


def materialize(root, cohort):
    query = query_for(cohort)
    parameters = {"query": query, "format": "tsv"}
    count_url = API + "/search?" + urlencode(dict(parameters, fields="accession", size=1))
    count = int(fetch(count_url, root / "count.tsv")["x-total-results"])
    url = API + "/stream?" + urlencode(dict(parameters, fields=FIELDS))
    raw = root / "source.tsv"
    headers = fetch(url, raw)
    targets = read_targets(raw, cohort)
    if len(targets) != count:
        raise ValueError(f"stream returned {len(targets)} unique accessions, expected {count}")
    time = parsedate_to_datetime(headers["date"]).isoformat().replace("+00:00", "Z")
    save(root / "provenance.json", {"provider": "UniProt", "dataset": "UniProtKB",
         "dataset_version": RELEASE, "retrieved_at": time, "source_modified_at": None,
         "request": {"method": "GET", "parameters": parameters, "body_sha256": None,
                     "summary": "Primary accessions, species, proteome, review and fragment flags, sequence versions, lengths and amino acids."}})
    (root / "targets.fasta").write_text("".join(f">{pid}\n{r['sequence']}\n" for pid, r in targets.items()), encoding="ascii")
    (root / "targets.jsonl").write_text(jsonl({k: v for k, v in r.items() if k != "sequence"}
                                              for r in targets.values()), encoding="ascii")
    save(root / "cohort.json", {"cohort": cohort, "uniprot_release": RELEASE, "query": query,
         "target_count": count, "source_url": url,
         "sha256": {name: digest(root / name) for name in
                    ("source.tsv", "count.tsv", "count.headers", "source.headers", "targets.fasta", "targets.jsonl", "provenance.json")}})


def results(hits, targets):
    candidates = []
    pairs = {"reviewed": set(), "unreviewed": set()}
    seen = set()
    for h in hits:
        row = targets[h.target_name]
        key = (h.target_name, h.alignment_from, h.alignment_to)
        if key in seen:
            raise ValueError("duplicate native target interval")
        seen.add(key)
        pairs["reviewed" if row["reviewed"] else "unreviewed"].add(h.target_name)
        candidates.append(dict({k: v for k, v in row.items() if k != "sequence"},
                               trait_id="Pfam:PF01559", model=PROFILE, start=h.alignment_from, end=h.alignment_to,
                               native=h.as_dict(), line=h.line_number))
    reviewed_hashes = {r["sequence_sha256"] for r in targets.values() if r["reviewed"]}
    added_hashes = {targets[pid]["sequence_sha256"] for pid in pairs["unreviewed"]} - reviewed_hashes
    summary = {"targets": len(targets), "reviewed_species_targets": sum(r["reviewed"] for r in targets.values()),
               "reference_proteome_targets": sum(bool(r["reference_proteome"]) for r in targets.values()),
               "unreviewed_reference_targets": sum(not r["reviewed"] for r in targets.values()),
               "fragment_targets": sum(r["fragment"] for r in targets.values()),
               "alignments": dict(Counter("reviewed" if r["reviewed"] else "unreviewed" for r in candidates)),
               "reviewed_trait_accession_pairs": len(pairs["reviewed"]),
               "additional_unreviewed_trait_accession_pairs": len(pairs["unreviewed"]) if reviewed_hashes else None,
               "additional_unreviewed_hit_sequence_hashes_vs_all_reviewed_species_targets": (
                   len(added_hashes) if reviewed_hashes else None),
               "newly_covered_traits_vs_same_species_reviewed": (
                   int(bool(pairs["unreviewed"]) and not pairs["reviewed"]) if reviewed_hashes else None)}
    if not reviewed_hashes:
        summary["observed_unreviewed_hit_accessions"] = len(pairs["unreviewed"])
        summary["observed_unreviewed_hit_sequence_hashes"] = len(added_hashes)
    return jsonl(candidates), summary


def reviewed_baseline(root, targets, model, joint_rows):
    reviewed = {pid: row for pid, row in targets.items() if row["reviewed"]}
    if not reviewed:
        raise ValueError("the comparator requires a complete reviewed species baseline")
    reference = {(row["protein_id"], row["start"], row["end"])
                 for row in map(json.loads, joint_rows.splitlines()) if row["reviewed"]}
    destination = root / "reviewed-baseline"

    def check(directory, calculate):
        fasta = directory / "targets.fasta"
        kwargs = dict(raw_dir=directory / PROFILE, accession=PROFILE, targets=reviewed)
        if calculate:
            fasta.write_text("".join(f">{pid}\n{r['sequence']}\n" for pid, r in reviewed.items()), encoding="ascii")
            binary = Path(shutil.which("hmmsearch") or "hmmsearch").resolve(strict=True)
            hits, native = run_search(**kwargs, fasta_sha256=digest(fasta), executable=binary,
                                      executable_sha256=digest(binary), profile=model)
            save(directory / "native.json", native)
        else:
            hits = replay_search(**kwargs, fasta_sha256=digest(fasta),
                                 receipt=json.loads((directory / "native.json").read_text()))
        actual = {(h.target_name, h.alignment_from, h.alignment_to) for h in hits}
        if len(actual) != len(hits) or actual != reference:
            raise ValueError("reviewed-only HMMER intervals differ from reviewed intervals in the joint run")
        return {"reviewed_targets": len(reviewed), "reviewed_intervals": len(actual),
                "reviewed_pairs": len({pid for pid, _, _ in actual}), "checked_joint_receipt": digest(root / "native.json")}

    if not destination.exists():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp) / "baseline"
            stage.mkdir()
            save(stage / "comparison.json", check(stage, True))
            stage.rename(destination)
    comparison = check(destination, False)
    if json.loads((destination / "comparison.json").read_text()) != comparison:
        raise ValueError("reviewed-only comparator receipt mismatch")
    print(json.dumps(comparison, sort_keys=True))


def run(args):
    root = args.output.resolve()
    if args.action == "plan":
        print(json.dumps({"cohort": args.cohort, "query": query_for(args.cohort), "release": RELEASE, "model": PROFILE}))
        return
    if args.action == "prepare":
        root.parent.mkdir(parents=True, exist_ok=True)
        if root.exists():
            raise ValueError("cohort directory already exists")
        with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
            stage = Path(tmp) / "cohort"
            stage.mkdir()
            materialize(stage, args.cohort)
            stage.rename(root)
        return
    receipt = json.loads((root / "cohort.json").read_text())
    if (receipt["cohort"] != args.cohort or receipt["uniprot_release"] != RELEASE
            or receipt["query"] != query_for(args.cohort)):
        raise ValueError("cohort identity mismatch")
    for name in ("source.tsv", "count.tsv", "count.headers", "source.headers", "targets.fasta", "targets.jsonl", "provenance.json"):
        if digest(root / name) != receipt["sha256"][name]:
            raise ValueError(f"cohort input changed: {name}")
    targets = read_targets(root / "source.tsv", args.cohort)
    if len(targets) != receipt["target_count"]:
        raise ValueError("cohort size changed")
    (mapping, model), = load_models(args.repo, args.revision, [args.model])
    if mapping["model_accession"] != PROFILE:
        raise ValueError("plant pilot requires pinned PF01559.22")
    raw = root / PROFILE
    fasta_sha = receipt["sha256"]["targets.fasta"]
    # A summary is the completion marker. Recover interrupted writes while
    # retaining the old native files for inspection. Completed runs are replayed.
    new = args.action == "scan" and not (root / "summary.json").exists()
    if new:
        partial = [p for p in (raw, root / "native.json", root / "candidates.jsonl") if p.exists()]
        if partial:
            saved = Path(tempfile.mkdtemp(prefix="interrupted-", dir=root))
            for path in partial:
                path.rename(saved / path.name)
        binary = Path(shutil.which("hmmsearch") or "hmmsearch").resolve(strict=True)
        hits, native = run_search(raw_dir=raw, executable=binary, executable_sha256=digest(binary),
                                  profile=model, accession=PROFILE, targets=targets, fasta_sha256=fasta_sha)
    else:
        native = json.loads((root / "native.json").read_text())
        hits = replay_search(raw_dir=raw, accession=PROFILE, targets=targets, fasta_sha256=fasta_sha, receipt=native)
    candidates, counts = results(hits, targets)
    if args.cohort == "canary" and not hits:
        raise ValueError("unreviewed alpha kafirin control returned no hit")
    summary = dict(counts, cohort=args.cohort, release=RELEASE, model=PROFILE, mapping=mapping,
                   source_sha256=digest(root / "source.tsv"), domtblout_sha256=native["domtblout_sha256"],
                   fasta_sha256=fasta_sha, candidate_sha256=hashlib.sha256(candidates.encode()).hexdigest())
    if new:
        save(root / "native.json", native)
        (root / "candidates.jsonl").write_text(candidates)
        save(root / "summary.json", summary)
    elif (json.loads((root / "summary.json").read_text()) != summary
          or (root / "candidates.jsonl").read_text() != candidates):
        raise ValueError("candidate output differs from source and native evidence")
    if args.action == "baseline":
        reviewed_baseline(root, targets, model, candidates)
    print(json.dumps(counts, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "prepare", "scan", "verify", "baseline"))
    parser.add_argument("--cohort", choices=TAXA, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--revision", default="d06673b4c7e4416e2351020d99fd540e058a02b5")
    parser.add_argument("--model", type=Path)
    args = parser.parse_args()
    if args.action in ("scan", "verify", "baseline") and args.model is None:
        parser.error("--model required for a native run or replay")
    if args.action in ("scan", "verify", "baseline"):
        with (args.output / ".run.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            run(args)
    else:
        run(args)


if __name__ == "__main__":
    main()
