"""M5 PTM private Pfam native discovery, 2026-12-28. No ISA publication.

Inputs are exactly the five manually screened models and eight frozen census
leads below, their pinned PTM Git blobs, 38.2 archive, reviewed DAT and matching
2026_04 panel representatives. The existing ad hoc run_model and native replay
functions are used without changing any catalogue, schema or scanner setting.
Outputs live beside work/ in private plan.json, runs/, canary.json, hits.tsv
and verification.json. Default is a metadata-only plan. Supply its SHA-256
to execute one canary, verify its persisted bytes, then explicitly bind the
verification digest before the remaining four. All receipts are create-only.
"""
import argparse
import csv
from datetime import datetime, timezone
from fnmatch import fnmatchcase
import gzip
import io
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import zipfile

import m5_pfam_scope_20261228 as s
from m5_pfam_scope_20261228 import BASE, ROOT, MAIN, PANEL, check, digest, git, blob
from adhoc import run_enolase_specificity_panel as native
from adhoc.plant_panel_inputs import accession_rows, eligible
from adhoc.verify_plant_carbon_evidence import dat_entries, verified_stream

OUT = ROOT.parent
BIN = Path("/opt/homebrew/bin/hmmsearch").resolve()
BIN_SHA = "7feb5e85de675ba5db6d9abf6e0edeb13b173f8d944de484b157e825b37cce98"
VERSION = "3.4 (Aug 2023)"
PLAN = OUT / "plan.json"
CANARY = OUT / "canary.json"
# Manually confirmed reviewed FUNCTION text, benign taxon, and complete matching lead set.
SCOPE = {
    "PF30011": ("EXP1", "Specific cargo receptor", {"Q07541": "559292"}),
    "PF28735": ("UQCR11", "mitochondrial electron transport", {"P48505": "4113", "Q94K78": "3702"}),
    "PF28697": ("DGAT3_N", "triacylglycerol (TAG) biosynthesis",
                {"I1MRZ6": "3847", "K7LZ65": "3847", "Q9C5W0": "3702"}),
    "PF30744": ("Pex17", "import of peroxisomal cargo", {"P40155": "559292"}),
    "PF30240": ("CIM1", "Mitochondrial HMG-box protein", {"Q12219": "559292"}),
}
KEYS = list(SCOPE)
HISTORY = ("*resolv*.jsonl", "*resolut*.jsonl", "*decision*.jsonl", "*review*.jsonl",
           "*decision*.json", "*decision*.tsv", "*resolv*.tsv", "*resolv*.json")


def encode(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def save(path, data, *, repeat=False):
    if not (repeat and path.exists()):
        with path.open("xb") as stream:
            stream.write(data)
    check(not path.is_symlink() and path.read_bytes() == data, f"readback mismatch {path}")
    return digest(data)


def review_files(root):
    """Include hidden and ignored ledgers, without following links or scanning Git internals."""
    def failed(error):
        raise error

    pattern = re.compile("|".join(KEYS).encode("ascii"), re.I)
    files = []
    for directory, children, names in os.walk(root, onerror=failed, followlinks=False):
        children[:] = [name for name in children if name != ".git"]
        for name in names:
            if not name.endswith((".jsonl", ".json", ".tsv")) or not any(fnmatchcase(name, g) for g in HISTORY):
                continue
            path = Path(directory) / name
            if not stat.S_ISREG(path.lstat().st_mode):
                continue
            with path.open("rb") as stream:
                check(not any(pattern.search(line) for line in stream), "review history match")
            files.append(b"./" + os.fsencode(path.relative_to(root)))
    check(any(b"ready-local-review-002-s1of3.resolved.jsonl" in p for p in files), "history unavailable")
    return files


def history_check():
    files = review_files(MAIN)
    pattern = "|".join(KEYS)
    bindings = subprocess.run(["git", "--no-replace-objects", "grep", "-ilE", pattern, BASE, "--",
                               "data/grounding/qualified_record_bindings.jsonl.d", "data/methods", "research"],
                              cwd=ROOT, stdout=subprocess.PIPE)
    check(bindings.returncode == 1, "prior binding or method/research match")
    return {"files": len(files), "paths_sha256": digest(b"\n".join(sorted(files)) + b"\n"),
            "ignored_included": True, "trait_matches": 0}


def archive():
    found = {}
    with verified_stream(MAIN / "data/raw/pfam/38.2/Pfam-A.hmm.gz", s.PFAM_SHA256) as raw, gzip.open(raw) as stream:
        for data in native.model_records(stream):
            key = native.profile_header(data.split(b"\nHMM ", 1)[0], "ACC").split(".")[0]
            if key in SCOPE:
                check(key not in found, "duplicate model")
                found[key] = data
    check(found.keys() == SCOPE.keys(), "incomplete Pfam selection")
    return found


def database(ids):
    m = json.loads(s.pin(PANEL / "manifest.json", s.MANIFEST))
    check(m["release"] == "2026_04", "panel release")
    pins = m["sha256"]
    ledger, targets = {}, {}
    for row in accession_rows(PANEL / "accessions.tsv", pins["accessions.tsv"]):
        pid = row["protein_id"]
        if pid in ids:
            check(pid not in ledger and eligible(row) and row["fragment"] == "0"
                  and row["representative_id"] == pid and not row["fragment_files"], "noncanonical/alias")
            ledger[pid] = row
    headers = {f">{pid}\n".encode(): pid for pid in ids}
    with verified_stream(PANEL / "unique.fasta", pins["unique.fasta"]) as stream:
        for header in stream:
            line = next(stream)
            if header in headers:
                pid = headers[header]
                check(pid not in targets and re.fullmatch(rb"[A-Z]+\n", line), "invalid representative")
                targets[pid] = dict(protein_id=pid, sequence=line[:-1].decode("ascii"), sequence_length=len(line) - 1)
    check(targets.keys() == ledger.keys() == ids, "incomplete subset")
    return ledger, targets, {n: pins[n] for n in ("accessions.tsv", "unique.fasta")}


def identity(pid, raw, target, row, key, taxon, role):
    annot, seq = raw.removesuffix(b"//\n").split(b"\nSQ   ")
    residues = b"".join(seq.partition(b"\n")[2].split())
    header = annot.decode()
    function = s.annotations(raw)
    check(function and role in function, f"role check {pid}")
    check(re.search(r"^OX   NCBI_TaxID=" + taxon + r"\b", header, re.M)
          and row["taxon_id"] == "NCBITaxon:" + taxon, "taxon")
    (date, sv), = re.findall(r"^DT   (\S+), sequence version (\d+)\.$", header, re.M)
    check(re.match(r"ID   \S+\s+Reviewed;\s+" + row["length"] + r" AA\.", header)
          and row["sequence_version"] == sv and int(row["length"]) == target["sequence_length"]
          and residues == target["sequence"].encode() and digest(residues) == row["sequence_sha256"],
          "DAT and representative disagree")
    (xref,) = [x for x in header.splitlines() if x.startswith(f"DR   Pfam; {key};")]
    check(re.fullmatch(rf"DR   Pfam; {key}; {re.escape(SCOPE[key][0])}; [1-9]\d*\.", xref), "DAT Pfam membership")
    return dict(protein_id=pid, taxon_id=row["taxon_id"], sequence_version=int(sv), entry=header.split()[1],
                sequence_version_date=date, sequence_length=len(residues), sequence_sha256=digest(residues),
                dat_entry_sha256=digest(raw), dat_xref=xref, reviewed_primary_nonfragment=True,
                verified_representative=True, by_similarity="By similarity" in function, role=role)


def prepare():
    queue, batch, counts = s.sources()
    check(set(KEYS) <= queue.keys() and len(KEYS) == 5, "reserved or absent model")
    check(digest(BIN.read_bytes()) == BIN_SHA, "executable drift")
    previous = history_check()
    records = {k: s.record(k, queue[k]) for k in KEYS}
    gate = s.gate(list(records.values()), batch)
    for key, record in records.items():
        check(not gate.evaluate(record) and not s.EXCLUDE.search(record["label"] + " " + record["definition"]),
              f"held content {key}")
    ids = {"UniProtKB:" + acc for _, _, group in SCOPE.values() for acc in group}
    check(len(ids) == 8, "duplicate primary")
    entries = dat_entries(s.DAT, ids, s.HASHES["dat"])
    meta, targets, pins = database(ids)
    profiles = archive()
    models, private = [], {}
    for key, (name, role, group) in SCOPE.items():
        c, raw, trait = queue[key], profiles[key], records[key]
        acc, member_name, length, alphabet, ga = [native.profile_header(raw, field) for field in
                                                   ("ACC", "NAME", "LENG", "ALPH", "GA")]
        cutoffs = ga.removesuffix(";").split()
        check(acc == c["model"] == key + ".1" and name == c["name"] == member_name and alphabet == "amino"
              and int(length) > 0 and len(cutoffs) == 2 and all(math.isfinite(float(x)) for x in cutoffs), "profile")
        subset = {"UniProtKB:" + a: targets["UniProtKB:" + a] for a in sorted(group)}
        check(sorted(subset) == c["proteins"], "lead list drift")
        refs = [identity(pid, entries[pid], subset[pid], meta[pid], key, group[pid.split(":")[1]], role)
                for pid in subset]
        fasta = native.canonical_registry_fasta(subset.values())
        models.append(dict(key=key, accession=acc, name=name, length=int(length), ga=cutoffs,
                           profile_sha256=digest(raw), trait_id=trait["identifier"], category=trait["trait_category"],
                           trait_path=c["path"], trait_sha256=c["sha256"], canonical_examples=0, content_findings=[],
                           git_blob=git("rev-parse", BASE + ":" + c["path"]).decode().strip(),
                           fasta_sha256=digest(fasta), targets=refs))
        private[key] = raw, subset, fasta
    code = {p.name: digest(p.read_bytes()) for p in (Path(__file__), Path(s.__file__), Path(native.__file__))}
    plan = dict(base=BASE, scope="private exploratory profile matches only", published_isa=False,
                source_counts=counts, prior_reviews=previous, content_inputs=batch["definition_inputs"],
                lead_census_sha256=s.LEADS, dat_2026_03_sha256=s.HASHES["dat"], archive_38_2_sha256=s.PFAM_SHA256,
                panel_2026_04_sha256=s.MANIFEST, panel_files=pins, executable=str(BIN), executable_sha256=BIN_SHA,
                version=VERSION, arguments=native.search_args({"threshold": "GA"}), helper_sha256=code,
                canary=KEYS[0], model_count=len(models), distinct_proteins=len(ids), pairs=sum(len(m["targets"])
                for m in models), models=models)
    return plan, private


def folder(m):
    return OUT / "runs" / m["accession"]


def inputs(m):
    return dict(accession=m["accession"], source="Pfam 38.2", threshold="GA", trait_id=m["trait_id"],
                category=m["category"], record=m["trait_path"].removeprefix("data/traits/"))


def summarize(m, hits):
    return [dict(model=m["accession"], protein_id=h.target_name, alignment_from=h.alignment_from,
                 alignment_to=h.alignment_to, hmm_from=h.hmm_from, hmm_to=h.hmm_to,
                 sequence_bits=h.full_score, domain_bits=h.domain_score, independent_evalue=h.independent_evalue,
                 domain_number=h.domain_number, table_line=h.line_number) for h in hits]


def run(m, data, plan_sha):
    raw, targets, fasta = data
    stage = folder(m)
    stage.mkdir(parents=True, exist_ok=False)
    check(save(stage / "targets.fasta", fasta) == m["fasta_sha256"], "target projection")
    trait = blob(m["trait_path"])
    check(digest(trait) == m["trait_sha256"] and digest(BIN.read_bytes()) == BIN_SHA, "pre-execution drift")
    # Present run_model with a read-only in-memory view of the exact Git record.
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w") as snapshot:
        snapshot.writestr(m["trait_path"], trait)
    started = datetime.now(timezone.utc).isoformat()
    with zipfile.ZipFile(memory) as snapshot:
        hits, measure = native.run_model(stage, zipfile.Path(snapshot), inputs(m), raw, targets, BIN, VERSION)
    check(digest(BIN.read_bytes()) == BIN_SHA, "binary changed during run")
    receipt = dict(plan_sha256=plan_sha, exploratory=True, grounding_eligible=False, published_isa=False,
                   started=started, finished=datetime.now(timezone.utc).isoformat(), exit_code=0, version=VERSION,
                   executable_sha256=BIN_SHA, measurement=measure, targets=m["targets"], fasta_sha256=digest(fasta),
                   hits=summarize(m, hits), coordinates="1-based inclusive", profile_match_only=True)
    print("receipt", m["accession"], save(stage / "receipt.json", encode(receipt)), len(hits), "intervals")


def verify_model(m, plan_sha):
    stage = folder(m)
    acc = m["accession"]
    part = stage / acc
    check({p.name for p in stage.iterdir()} == {"targets.fasta", "receipt.json", acc}
          and {p.name for p in part.iterdir()} == {"main.out", "hits.domtblout", "stderr.log", "model.hmm"}
          and not any(p.is_symlink() for p in stage.rglob("*")), "artifact inventory")
    receipt = (stage / "receipt.json").read_bytes()
    r = json.loads(receipt)
    check(encode(r) == receipt and r["plan_sha256"] == plan_sha and r["targets"] == m["targets"]
          and r["exit_code"] == 0 and r["exploratory"] and r["profile_match_only"]
          and not r["grounding_eligible"] and not r["published_isa"] and r["version"] == VERSION
          and r["executable_sha256"] == BIN_SHA and r["coordinates"] == "1-based inclusive"
          and datetime.fromisoformat(r["started"]) <= datetime.fromisoformat(r["finished"]), "receipt")
    fasta = s.pin(stage / "targets.fasta", m["fasta_sha256"])
    check(digest(fasta) == r["fasta_sha256"], "receipt FASTA")
    stream = io.BytesIO(fasta)
    targets = {}
    for t in m["targets"]:
        pid = t["protein_id"]
        check(stream.readline() == f">{pid}\n".encode(), "primary")
        seq = stream.readline().removesuffix(b"\n")
        check(len(seq) == t["sequence_length"] and digest(seq) == t["sequence_sha256"], "residues")
        targets[pid] = dict(protein_id=pid, sequence=seq.decode(), sequence_length=len(seq))
    check(not stream.read(), "unexpected target")
    z = r["measurement"]
    source, archive_sha = native.SOURCES["Pfam 38.2"]
    expected = dict(accession=acc, model_name=m["name"], model_length=m["length"], model_sha256=m["profile_sha256"],
                    source_release="Pfam 38.2", source_file=source, source_sha256=archive_sha, threshold="GA",
                    sequence_cutoff_bits=m["ga"][0], domain_cutoff_bits=m["ga"][1], trait_id=m["trait_id"],
                    record_path=m["trait_path"], record_sha256=m["trait_sha256"], raw_directory=acc,
                    arguments=[str(BIN), *native.search_args(inputs(m))], cwd=str(part))
    for label, name in (("main", "main.out"), ("domtblout", "hits.domtblout"), ("stderr", "stderr.log")):
        expected[label + "_sha256"] = digest((part / name).read_bytes())
    check(z == expected and (part / "stderr.log").stat().st_size == 0, "native hashes or settings")
    s.pin(part / "model.hmm", m["profile_sha256"])
    check(digest(blob(m["trait_path"])) == m["trait_sha256"], "current trait")
    hits = native.validate_search_output(
        (part / "main.out").read_text(), (part / "hits.domtblout").read_text(), model=inputs(m),
        model_name=m["name"], model_length=m["length"], sequence_cutoff=m["ga"][0], domain_cutoff=m["ga"][1],
        targets=targets, executable=BIN, cwd=part, version_label=VERSION)
    check(summarize(m, hits) == r["hits"], "persisted intervals")
    for h in hits:
        check(1 <= h.alignment_from <= h.alignment_to <= h.target_length and 1 <= h.hmm_from <= h.hmm_to <= m["length"]
              and float(h.full_score) >= float(m["ga"][0]) and float(h.domain_score) >= float(m["ga"][1]), "GA or bounds")
    return dict(model=acc, receipt_sha256=digest(receipt), fasta_sha256=digest(fasta),
                model_sha256=z["model_sha256"], main_sha256=z["main_sha256"], table_sha256=z["domtblout_sha256"],
                hits=r["hits"], no_hit=sorted(set(targets) - {h.target_name for h in hits}))


def verify(models, plan_sha):
    parts = [verify_model(m, plan_sha) for m in models]
    first = parts[0]
    check(first["model"] == "PF30011.1" and len(first["hits"]) == 1
          and first["hits"][0]["protein_id"] == "UniProtKB:Q07541"
          and (first["hits"][0]["alignment_from"], first["hits"][0]["alignment_to"]) == (1, 149),
          "canary failed")
    hits = [h for part in parts for h in part["hits"]]
    pairs = {(h["model"], h["protein_id"]) for h in hits}
    summary = dict(plan_sha256=plan_sha, state="VERIFIED_PRIVATE", models=len(parts), intervals=len(hits),
                   hit_traits=len({k for k, _ in pairs}), hit_proteins=len({p for _, p in pairs}),
                   hit_pairs=len(pairs), no_hit_pairs=sum(len(p["no_hit"]) for p in parts), partitions=parts)
    check(summary["hit_pairs"] + summary["no_hit_pairs"] == sum(len(m["targets"]) for m in models), "coverage")
    return summary


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("history", "plan", "canary", "verify-canary", "remaining", "verify-all"),
                        default="plan", nargs="?")
    parser.add_argument("--plan-sha256")
    parser.add_argument("--canary-sha256")
    a = parser.parse_args()
    if a.mode == "history":
        print(json.dumps(history_check(), sort_keys=True))
        return
    if a.mode == "plan":
        plan, _ = prepare()
        print("plan", save(PLAN, encode(plan), repeat=True), plan["model_count"], plan["pairs"])
        return
    raw = s.pin(PLAN, a.plan_sha256)
    plan = json.loads(raw)
    models = plan["models"]
    check(plan["base"] == BASE and git("rev-parse", "HEAD").decode().strip() == BASE
          and [m["key"] for m in models] == KEYS, "wrong plan")
    if a.mode in ("remaining", "verify-all"):
        check(s.pin(CANARY, a.canary_sha256) == encode(verify(models[:1], a.plan_sha256)), "canary pin")
    if a.mode in ("canary", "remaining"):
        rebuilt, private = prepare()
        check(encode(rebuilt) == raw, "regenerated plan drift")
        for m in (models[:1] if a.mode == "canary" else models[1:]):
            run(m, private[m["key"]], a.plan_sha256)
        return
    if a.mode == "verify-canary":
        result = verify(models[:1], a.plan_sha256)
        print("verified canary", save(CANARY, encode(result), repeat=True), result["partitions"][0]["hits"])
        return
    check({p.name for p in (OUT / "runs").iterdir()} == {m["accession"] for m in models}, "unexpected search")
    result = verify(models, a.plan_sha256)
    hits = [h for part in result["partitions"] for h in part["hits"]]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(hits[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(hits)
    result["hits_sha256"] = save(OUT / "hits.tsv", buf.getvalue().encode(), repeat=True)
    result["canary_sha256"] = a.canary_sha256
    print("verified all", save(OUT / "verification.json", encode(result), repeat=True),
          result["hit_pairs"], "pairs", result["intervals"], "intervals")


if __name__ == "__main__":
    main()
