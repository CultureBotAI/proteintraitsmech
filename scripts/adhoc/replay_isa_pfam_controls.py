"""Independently replay the Pfam ISA controls with native HMMER 3.4.

Purpose: compare ENO1, the five-protein enolase panel and repeated O77206
domains with the registered control expectations, independently of the scanner.
Inputs: the PTM Git repository containing the pinned plan commit, Pfam 38.2
archive, Swiss-Prot 2026_03 canonical FASTA member, O77206 registry row, and
optionally the previously extracted models. Use --help for path arguments.
Output: verified inputs, native reports and reference.json in a new private directory.
Provenance: M5 independent QA for PRs #1569 and #1573, 2026-12-12.
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
from pathlib import Path

PLAN = "56e5fbbe83ead69200a2958a7622d474d44e79a8"
PFAM = "2d82087b6c5c60d762cc767f98e8260b273134c215ab7efccf7440614a4e5dab"
SWISSPROT = "a9c3496aa727e61d25d9e1291c9ba28d2c2ad19c0e26569dc083d53ec4169536"
MODELS = {
    "PF00113.29": (
        "Enolase_C",
        296,
        21.5,
        "1018f64c6025a3916ba36786ecfa792b1b7ad4c721005d02f323ea309a1cf5e1",
    ),
    "PF03952.22": (
        "Enolase_N",
        131,
        35,
        "6f83d04c85f6b332568cf1a6005d1ca03fa8a274501c34d7fbd7a5459a6c0992",
    ),
    "PF05295.17": (
        "Luciferase_N",
        82,
        25,
        "daec1c5b7e0efd7a859d4bf532b26c2abc9f073f1b537854cde846187f362dc3",
    ),
    "PF10285.15": (
        "Luciferase_cat",
        296,
        25,
        "3da53f30d6c6d55b8127ebeba9fcf527b7b5f5556afa06f5bc11f3554b52564e",
    ),
}
ENO1 = "UniProtKB:P06733"
LUC = "UniProtKB:O77206"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as src:
        while block := src.read(64 * 1024):
            digest.update(block)
    return digest.hexdigest()


def check_sources(args, inputs):
    def blob(path):
        return subprocess.check_output(["git", "-C", args.repo, "show", f"{PLAN}:{path}"])

    def table(name):
        return list(
            csv.DictReader(io.StringIO(blob("data/methods/" + name).decode()), delimiter="\t")
        )

    expected = {
        (r["protein_id"], r["model_accession"]): r
        for r in table("enolase-family-results.tsv")
        if r["model_accession"] in MODELS
    }
    controls = {
        r["protein_id"]: r
        for name in ("enolase-specificity-controls.tsv", "enolase-family-additional-controls.tsv")
        for r in table(name)
    }
    require(len(controls) == 5 and len(expected) == 10, "Invalid legacy matrix")
    selected = {}
    for path in (
        "data/grounding/protein_registry.jsonl",
        "data/methods/enolase-eno2-reference/protein_registry.jsonl",
    ):
        for line in blob(path).splitlines(keepends=True):
            row = json.loads(line)
            pid = row["protein_id"]
            if pid in controls:
                require(pid not in selected, f"Duplicate {pid}")
                selected[pid] = line
    require(set(selected) == set(controls), "Incomplete legacy registry")
    selected[LUC] = args.luciferase_registry.read_bytes()
    records = {pid: json.loads(line) for pid, line in selected.items()}
    require(
        records[LUC]["sequence_sha256"]
        == "eb5cf0590448c500958ebd69120512c2e9c7ff6d413bfa940c52fab8f8505f44",
        "Wrong luciferase control",
    )
    require(file_sha(args.swissprot_fasta_gz) == SWISSPROT, "Wrong release FASTA")
    seen = set()
    with gzip.open(args.swissprot_fasta_gz, "rt") as fasta:
        sequence, header, pid = [], "", None

        def finish():
            if pid not in records:
                return
            seq = "".join(sequence)
            row = records[pid]
            taxon = "160621" if pid == LUC else "9606"
            require(
                pid not in seen and row["protein_id"] == pid and row["reviewed"] is True,
                f"Invalid identity {pid}",
            )
            require(
                row["uniprot_release"] == "2026_03" and row["taxon_id"] == "NCBITaxon:" + taxon,
                f"Invalid release/taxon {pid}",
            )
            require(
                f" OX={taxon} " in header and header.endswith(f" SV={row['sequence_version']}"),
                f"Wrong archive taxon/version {pid}",
            )
            require(
                seq == row["sequence"]
                and len(seq) == row["sequence_length"]
                and sha(seq.encode()) == row["sequence_sha256"],
                f"Sequence mismatch {pid}",
            )
            if pid in controls:
                ref = controls[pid]
                require(
                    ref["sequence_sha256"] == row["sequence_sha256"]
                    and int(ref["sequence_version"]) == row["sequence_version"]
                    and ref["uniprot_release"] == row["uniprot_release"],
                    f"Control metadata mismatch {pid}",
                )
            seen.add(pid)

        for line in fasta:
            if line.startswith(">"):
                finish()
                header = line.rstrip()
                pid = "UniProtKB:" + header.split("|")[1] if line.startswith(">sp|") else None
                sequence = []
            elif pid in records:
                sequence.append(line.strip())
        finish()
    require(seen == set(selected), "Missing canonical accession")
    for label, ids in (("canary", [ENO1]), ("panel", sorted(controls)), ("repeat", [LUC])):
        (inputs / (label + ".jsonl")).write_bytes(
            b"".join(selected[pid].rstrip(b"\n") + b"\n" for pid in ids)
        )
        (inputs / (label + ".fasta")).write_text(
            "".join(f">{pid}\n{records[pid]['sequence']}\n" for pid in ids)
        )
    return expected, records


def extract_models(args, inputs):
    require(file_sha(args.pfam_gz) == PFAM, "Wrong Pfam 38.2 archive")
    found = set()
    marker = b"\n//\n"
    with gzip.open(args.pfam_gz, "rb") as src:
        tail = b""
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            *blocks, tail = (tail + chunk).split(marker)
            for block in blocks:
                header = block.split(b"\nHMM ", 1)[0]
                acc_match = re.search(rb"^ACC\s+(\S+)", header, re.M)
                model = acc_match[1].decode() if acc_match else ""
                if model not in MODELS:
                    continue
                name, length, cutoff, pin = MODELS[model]
                fields = dict(
                    line.split(maxsplit=1)
                    for line in header.decode().splitlines()
                    if re.match(r"^(ACC|NAME|LENG|ALPH|GA)\s", line)
                )
                raw = block + marker
                require(
                    model not in found
                    and sha(raw) == pin
                    and fields["NAME"] == name
                    and int(fields["LENG"]) == length
                    and fields["ALPH"] == "amino",
                    f"Wrong profile {model}",
                )
                require(
                    list(map(float, fields["GA"].rstrip(";").split())) == [cutoff, cutoff],
                    f"Wrong GA {model}",
                )
                if args.legacy_models and model in ("PF00113.29", "PF03952.22"):
                    require(
                        raw == (args.legacy_models / model / "model.hmm").read_bytes(),
                        f"Legacy model differs {model}",
                    )
                if args.luciferase_models and model in ("PF05295.17", "PF10285.15"):
                    require(
                        raw == (args.luciferase_models / (model + ".raw.hmm")).read_bytes(),
                        f"Supplied model differs {model}",
                    )
                (inputs / (model + ".hmm")).write_bytes(raw)
                found.add(model)
        require(not tail and found == MODELS.keys(), "Incomplete Pfam extraction")


def search(binary, out, model, cohort, ids, records):
    folder = out / cohort / model
    folder.mkdir(parents=True)
    inputs = out / "inputs"
    args = [
        str(binary),
        "--cpu",
        "0",
        "--seed",
        "42",
        "--cut_ga",
        "--domtblout",
        "domains.tbl",
        str(inputs / (model + ".hmm")),
        str(inputs / (cohort + ".fasta")),
    ]
    with (folder / "main.out").open("w") as stdout, (folder / "stderr.log").open("w") as stderr:
        subprocess.run(args, cwd=folder, stdout=stdout, stderr=stderr, check=True)
    report = (folder / "main.out").read_text()
    table = (folder / "domains.tbl").read_text()
    require(
        report.rstrip().endswith("[ok]") and table.rstrip().endswith("# [ok]"),
        "Incomplete native report",
    )
    counts = re.search(r"Target sequences:\s+(\d+)\s+\(([\d,]+) residues searched\)", report)
    res = sum(records[pid]["sequence_length"] for pid in ids)
    require(
        counts and [int(n.replace(",", "")) for n in counts.groups()] == [len(ids), res],
        "Wrong native search space",
    )
    result = {pid: [] for pid in ids}
    for number, line in enumerate(table.splitlines(keepends=True), 1):
        if line.startswith("#") or not line.strip():
            continue
        f = line.split()
        pid = f[0]
        require(
            pid in ids
            and int(f[2]) == records[pid]["sequence_length"]
            and f[4] == model
            and int(f[5]) == MODELS[model][1],
            "Wrong domain identity",
        )
        result[pid].append(
            dict(
                alignment=list(map(int, f[17:19])),
                envelope=list(map(int, f[19:21])),
                hmm=list(map(int, f[15:17])),
                ordinal=int(f[9]),
                total=int(f[10]),
                domain_bits=float(f[13]),
                independent_evalue=f[12],
                conditional_evalue=f[11],
                sequence_bits=float(f[7]),
                sequence_evalue=f[6],
                raw_line=number,
                raw_line_sha256=sha(line.encode()),
            )
        )
    return dict(
        model=model,
        cohort=cohort,
        command=args,
        sequences=len(ids),
        residues=res,
        rows=result,
        sha256={p.name: file_sha(p) for p in sorted(folder.iterdir())},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "pfam-gz", "swissprot-fasta-gz", "luciferase-registry", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument(
        "--legacy-models", type=Path, help="Optional legacy per-accession model.hmm directory"
    )
    parser.add_argument(
        "--luciferase-models", type=Path, help="Optional external extracted *.raw.hmm directory"
    )
    parser.add_argument("--hmmsearch", default="hmmsearch")
    args = parser.parse_args()
    binary = Path(shutil.which(args.hmmsearch) or args.hmmsearch).resolve(strict=True)
    require(
        "HMMER 3.4 " in subprocess.check_output([binary, "-h"], text=True), "Expected HMMER 3.4"
    )
    out = args.out.resolve()
    out.mkdir(mode=0o700)
    inputs = out / "inputs"
    inputs.mkdir()
    expected, records = check_sources(args, inputs)
    extract_models(args, inputs)
    searches = []
    canary = search(binary, out, "PF00113.29", "canary", [ENO1], records)
    hits = canary["rows"][ENO1]
    require(
        len(hits) == 1
        and (
            hits[0]["alignment"],
            hits[0]["envelope"],
            hits[0]["hmm"],
            hits[0]["domain_bits"],
            float(hits[0]["independent_evalue"]),
        )
        == ([143, 430], [142, 432], [2, 294], 497.3, 7.8e-154),
        "Canary mismatch",
    )
    searches.append(canary)
    panel = sorted(set(records) - {LUC})
    for model in ("PF00113.29", "PF03952.22"):
        run = search(binary, out, model, "panel", panel, records)
        for pid, matches in run["rows"].items():
            ref = expected[pid, model]
            require(
                len(matches) == int(ref["status"] == "MODEL_MATCH"),
                f"Legacy call mismatch {pid} {model}",
            )
            if matches:
                hit = matches[0]
                require(
                    hit["alignment"] == [int(ref["alignment_from"]), int(ref["alignment_to"])]
                    and hit["domain_bits"] == float(ref["domain_score"])
                    and float(hit["independent_evalue"]) == float(ref["independent_evalue"]),
                    f"Legacy alignment/statistics mismatch {pid} {model}",
                )
        searches.append(run)
    repeat_calls = {
        "PF05295.17": [(1, 83, 130.7)],
        "PF10285.15": [(191, 486, 657.4), (568, 863, 657.9), (944, 1239, 640.7)],
    }
    for model, spans in repeat_calls.items():
        run = search(binary, out, model, "repeat", [LUC], records)
        hits = run["rows"][LUC]
        require(
            [(*h["alignment"], h["domain_bits"]) for h in hits] == spans, f"Repeat mismatch {model}"
        )
        for index, h in enumerate(hits, 1):
            require(
                h["hmm"] == [1, MODELS[model][1]]
                and h["envelope"] == h["alignment"]
                and (h["ordinal"], h["total"]) == (index, len(spans)),
                f"Repeat provenance mismatch {model}",
            )
        searches.append(run)
    pins = {pid: {k: v for k, v in row.items() if k != "sequence"} for pid, row in records.items()}
    receipt = dict(
        plan=PLAN,
        pfam_38_2=PFAM,
        swissprot_2026_03_member=SWISSPROT,
        hmmsearch_sha256=file_sha(binary),
        inputs={p.name: file_sha(p) for p in sorted(inputs.iterdir())},
        targets=pins,
        searches=searches,
    )
    (out / "reference.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(
        "PASS: ENO1 canary, 10 model/target pairs (4 aligned and 6 no-hit), O77206 (1 N-terminal and 3 catalytic matches)."
    )


if __name__ == "__main__":
    main()
