"""M5 PTM #1966, 2026-12-28. Verify the fixed #1954 private Pfam receipts.

Inputs are the accepted EXP1 control, exact Git blobs and local release files
from that control, and the original five immutable discovery partitions. Emit
JSON to stdout only. The modes plan, exp1, seven and repeat enforce that order
with digest-bound receipts. No search, staging, schema changes, ISA generation,
canonical grounding or arbitrary profile selection is supported.
"""
import argparse
import csv
from datetime import datetime
import gzip
import io
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

import m5_pfam_1966_exp1 as one
from m5_pfam_1966_exp1 import BASE, ROOT, SOURCE, blob, check, digest, git, isa, pinned, prior, scope
from adhoc.verify_plant_carbon_evidence import dat_entries, verified_stream

LANE = one.LANE
CONTROL = "ef2b3b564204016a9f686af9a3ffd42892d4b586257b7e27756655761135b3ca"
REPLAY = "1bdead1a4caa20da2c81d07b874392651ae040b3f83c205a809f2518d5f6b71c"
FIRST_PLAN = "487533c8af8124dc51fe39a949db21be8b8128a99a75dc40c387c6a2d900178d"
VERIFY = "968d85b7e242d5ec78038bdb9297cdf825cb5705a6bb4ef51df41600178695d3"
NATIVE_FILES = ("model.hmm", "main.out", "hits.domtblout", "stderr.log")
MODES = {"exp1": (0, 1), "seven": (1, 5), "repeat": (0, 5)}


def read_json(path, sha):
    return json.loads(pinned(path, sha))


def plan():
    first = one.assess()
    check(prior.encode(first) == pinned(LANE / "plan.json", FIRST_PLAN), "accepted preflight drift")
    accepted = read_json(LANE / "control.json", CONTROL)
    replay = read_json(LANE / "replay.json", REPLAY)
    check(accepted["plan_sha256"] == FIRST_PLAN and replay == dict(one.aggregate(accepted), control_sha256=CONTROL,
                                                                  replay="BYTE_IDENTICAL"), "lead control drift")
    source = read_json(SOURCE / "plan.json", one.OLD_PLAN)
    one.frozen_scope(source)
    check(source["lead_census_sha256"] == scope.LEADS and source["archive_38_2_sha256"] == isa.PFAM_SHA256
          and source["dat_2026_03_sha256"] == scope.HASHES["dat"]
          and source["panel_2026_04_sha256"] == scope.MANIFEST, "release pins")
    return dict(base=BASE, accepted_control=CONTROL, accepted_replay=REPLAY, original_plan=one.OLD_PLAN,
                original_members=one.INDEX, original_verification=VERIFY, lead_census=scope.LEADS,
                verifier_sha256=digest(Path(__file__).read_bytes()), first_verifier_sha256=first["verifier_sha256"],
                catalogue=first["gates"], terms=first["terms"], phase_counts={"exp1": [1, 1], "seven": [4, 7],
                "repeat": [5, 8]}, production="HOLD", qualification="HOLD", new_searches=0)


def selected(models, mode):
    one_model = models[0]
    check([m["key"] for m in models] == prior.KEYS and one_model["accession"] == one.ACC, "scope or order")
    begin, end = MODES[mode]
    return models[begin:end]


def mapping(m, record, header):
    """Check the real loader's static preconditions without installing a mapping."""
    key, acc, name = m["key"], m["accession"], m["name"]
    path = Path(m["trait_path"])
    category, slug = path.parts[-3], path.stem
    check(category in {"domain", "family"} and re.fullmatch(r"[a-z0-9-]+-" + key.lower(), slug)
          and str(path) == f"data/traits/sequence/{category}/pfam/{slug}.yaml", "slug or path")
    check((record["identifier"], record["trait_axis"], record["term_kind"], record["trait_category"]) ==
          ("Pfam:" + key, "SEQUENCE", "CLASS", "SEQ_" + category.upper()) and m["category"] == record["trait_category"]
          and record["mapping_status"] == "SEEDED" and not record.get("canonical_examples"), "category or status")
    check(header["ACC"] == acc == key + ".1" and name == header["NAME"] == prior.SCOPE[key][0] and
          any(row.get("synonym_type") == "EXACT_SYNONYM" and row.get("synonym_text") == name
              for row in record.get("synonyms", [])), "model or exact synonym")
    check(header["ALPH"] == "amino" and int(header["LENG"]) == m["length"] > 0
          and header["GA"].removesuffix(";").split() == m["ga"] == ["27", "27"], "model parameters")
    check(record["license"] == "public domain (Pfam / InterPro)", "record terms")
    return dict(slug=slug, category=category, exact_synonym=name, trait_sha256=m["trait_sha256"],
                git_blob=m["git_blob"], record_license=record["license"])


def check_records(models, census, batch):
    records = {}
    for m in models:
        key, path = m["key"], m["trait_path"]
        c = census["candidates"][key]
        raw = blob(path)
        check(key not in census["excluded"] and c["path"] == path and c["name"] == m["name"]
              and c["model"] == m["accession"] and c["proteins"] == [r["protein_id"] for r in m["targets"]]
              and c["sha256"] == m["trait_sha256"] == digest(raw) and raw == blob(path, one.MERGE)
              and raw == blob(path, scope.BASE) and git("rev-parse", BASE + ":" + path).decode().strip() == m["git_blob"],
              "census, lead list or Git drift")
        check(not scope.published.canonical_proteins(m["accession"], raw, Path(path).parts[-3]), "nonempty trait")
        records[key] = yaml.safe_load(raw)
    gate = scope.gate(list(records.values()), batch)
    for rec in records.values():
        check(not gate.evaluate(rec) and not scope.EXCLUDE.search(rec["label"] + " " + rec["definition"]),
              "definition or scope hold")
    return records


def check_reservations(batch, keys, ids):
    frozen = [r for name, sha in batch["tsv_sha256"].items() for r in scope.rows(scope.PRIOR / name, sha)]
    check(not ids.intersection(r["protein_id"] for r in frozen), "prior Pfam target")
    ledger = read_json(scope.W / "registry-stack-20261223/caps1000.json", batch["release_pins"]["reserved"])["rows"]
    for name, sha in (
        ("holds.tsv", "2b7dcfae667d8f6efd0de922cbd99dfb18cc88cd0a6af66c7501f3254ca3523a"),
        ("cohort/holds.tsv", "0295dc11cf74a94b1a4ee909a4f0c65241bfe2164ca0bd7a2060e1d89c0444b0"),
        ("cohort/candidates.tsv", "d5073070531981df5c18b11e3e5d826fb56892bfd6a0ee857047b2157cc2b111"),
    ):
        ledger.extend(scope.rows(scope.LAST / "registry/.temp" / name, sha))
    reserved = {r["trait_id"] for r in frozen + ledger}
    check(not {"Pfam:" + k for k in keys}.intersection(reserved), "reserved profile")
    files = prior.review_files(scope.MAIN)
    query = ["git", "--no-replace-objects", "grep", "-ilF", *[v for k in sorted(keys) for v in ("-e", k)],
             BASE, "--", "data/grounding/qualified_record_bindings.jsonl.d", "data/methods", "research"]
    result = subprocess.run(query, cwd=ROOT, stdout=subprocess.PIPE)
    check(result.returncode == 1, "binding, method or prior research match, or failed lookup")
    return len(files)


def members(keys):
    found = {}
    with verified_stream(scope.MAIN / "data/raw/pfam/38.2/Pfam-A.hmm.gz", isa.PFAM_SHA256) as raw, gzip.open(raw) as stream:
        for data in prior.native.model_records(stream):
            key = prior.native.profile_header(data.split(b"\nHMM ", 1)[0], "ACC").split(".")[0]
            if key in keys:
                check(key not in found, "duplicate archive member")
                found[key] = data
    check(found.keys() == keys, "missing archive member")
    return found


def saved_partition(stage, acc, manifest):
    part = stage / acc
    check(not stage.is_symlink() and not part.is_symlink()
          and {p.name for p in stage.iterdir()} == {"receipt.json", "targets.fasta", acc}
          and {p.name for p in part.iterdir()} == set(NATIVE_FILES), "partition inventory")
    files = ["receipt.json", "targets.fasta", *[acc + "/" + name for name in NATIVE_FILES]]
    return {name: pinned(stage / name, manifest[f"runs/{acc}/{name}"]) for name in files}


def coverage(hits, acc, ids):
    check(len(ids) == len(hits) and {h["protein_id"] for h in hits} == set(ids)
          and all(h["model"] == acc and h["domain_number"] == 1 for h in hits), "pair or domain coverage")
    check(len({h["table_line"] for h in hits}) == len(hits), "duplicate native line")


def native_check(m, saved, targets):
    acc, stage = m["accession"], SOURCE / "runs" / m["accession"]
    part = stage / acc
    receipt = json.loads(saved["receipt.json"])
    one.check_private(receipt)
    check(receipt["plan_sha256"] == one.OLD_PLAN and receipt["executable_sha256"] == prior.BIN_SHA
          and receipt["targets"] == m["targets"] and receipt["version"] == prior.VERSION
          and receipt["coordinates"] == "1-based inclusive"
          and datetime.fromisoformat(receipt["started"]) <= datetime.fromisoformat(receipt["finished"]),
          "receipt identity")
    z = receipt["measurement"]
    check(z["arguments"] == [str(prior.BIN), *prior.native.search_args(prior.inputs(m))]
          and z["cwd"] == str(part) and z["source_sha256"] == isa.PFAM_SHA256
          and z["accession"] == acc and z["record_sha256"] == m["trait_sha256"] and z["trait_id"] == m["trait_id"]
          and z["model_sha256"] == m["profile_sha256"] and z["threshold"] == "GA"
          and z["model_name"] == m["name"] and z["model_length"] == m["length"]
          and [z["sequence_cutoff_bits"], z["domain_cutoff_bits"]] == m["ga"], "native settings")
    check(prior.native.canonical_registry_fasta(targets.values()) == saved["targets.fasta"]
          and digest(saved["targets.fasta"]) == receipt["fasta_sha256"] == m["fasta_sha256"], "representative subset")
    for k, name in (("main", "main.out"), ("domtblout", "hits.domtblout"), ("stderr", "stderr.log")):
        check(digest(saved[acc + "/" + name]) == z[k + "_sha256"], "native output digest")
    text = saved[acc + "/main.out"].decode()
    table = saved[acc + "/hits.domtblout"].decode()
    check(not saved[acc + "/stderr.log"] and re.search(r"^Initial search space \(Z\):\s+" + str(len(targets))
          + r"\s", text, re.M), "incomplete or unexpected search")
    parsed = prior.native.validate_search_output(
        text, table, model=prior.inputs(m), model_name=m["name"], model_length=m["length"],
        sequence_cutoff=m["ga"][0], domain_cutoff=m["ga"][1], targets=targets, executable=prior.BIN,
        cwd=part, version_label=prior.VERSION)
    for h in parsed:
        check(1 <= h.alignment_from <= h.alignment_to <= h.target_length and 1 <= h.hmm_from <= h.hmm_to <= m["length"]
              and float(h.full_score) >= float(m["ga"][0]) and float(h.domain_score) >= float(m["ga"][1]), "GA or bounds")
    hits = prior.summarize(m, parsed)
    coverage(hits, acc, targets)
    check(receipt["hits"] == hits, "native replay drift")
    return hits


def compare_control(row, accepted):
    one.check_hit(row["hits"])
    check(row["hits"] == [accepted["hit"]] and row["sha256"] == accepted["sha256"]
          and row["targets"][0]["sequence_sha256"] == accepted["source_checks"]["residues_sha256"]
          and row["targets"][0]["dat_entry_sha256"] == accepted["source_checks"]["dat_entry_sha256"],
          "accepted EXP1 mismatch")


def run(models, old):
    keys = {m["key"] for m in models}
    ids = {r["protein_id"] for m in models for r in m["targets"]}
    check(len(ids) == sum(len(m["targets"]) for m in models), "duplicate primary")
    batch = one.holds()
    history = check_reservations(batch, keys, ids)
    census = read_json(scope.HISTORY / "leads.json", scope.LEADS)
    records = check_records(models, census, batch)
    panel = read_json(scope.PANEL / "manifest.json", scope.MANIFEST)
    check(panel["totals"]["unique_sequences"] == 1_006_274, "panel inventory")
    ledger, targets, pins = prior.database(ids)
    check(pins == old["panel_files"], "panel source drift")
    entries = dat_entries(scope.DAT, ids, scope.HASHES["dat"])
    archive = members(keys)
    registry = {r["protein_id"] for r in map(json.loads, blob(one.REGISTRY).splitlines())}
    check(not ids.intersection(registry), "registry applicability changed")
    pinned(prior.BIN, prior.BIN_SHA)
    check(not re.fullmatch("[0-9a-f]{64}", prior.BIN.parent.name), "executable binding changed")
    manifest = {name: sha for sha, name in (line.split("  ", 1) for line in
                pinned(SOURCE / "SHA256SUMS", one.INDEX).decode().splitlines())}
    original = read_json(SOURCE / "verification.json", VERIFY)
    table = pinned(SOURCE / "hits.tsv", manifest["hits.tsv"])
    rows = list(csv.DictReader(io.StringIO(table.decode()), delimiter="\t"))
    check(original["plan_sha256"] == one.OLD_PLAN and original["hits_sha256"] == digest(table), "old verification")
    results = []
    for m in models:
        key, acc = m["key"], m["accession"]
        stage = SOURCE / "runs" / acc
        saved = saved_partition(stage, acc, manifest)
        check(archive[key] == saved[acc + "/model.hmm"] and digest(archive[key]) == m["profile_sha256"], "member")
        header = {f: prior.native.profile_header(archive[key], f) for f in ("ACC", "NAME", "LENG", "ALPH", "GA")}
        facts = mapping(m, records[key], header)
        one.expect_rejection(lambda: isa.load_models(ROOT, BASE, [stage / acc / "model.hmm"]),
                             "unsupported or mismatched Pfam model " + acc)
        group = {t["protein_id"]: targets[t["protein_id"]] for t in m["targets"]}
        _, role, taxa = prior.SCOPE[key]
        refs = [prior.identity(pid, entries[pid], group[pid], ledger[pid], key, taxa[pid.split(":")[1]], role)
                for pid in group]
        check(refs == m["targets"], "DAT or representative identity")
        hits = native_check(m, saved, group)
        original_part, = [r for r in original["partitions"] if r["model"] == acc]
        check(original_part["hits"] == hits and not original_part["no_hit"]
              and original_part["receipt_sha256"] == digest(saved["receipt.json"])
              and [r for r in rows if r["model"] == acc] == [{k: str(v) for k, v in h.items()} for h in hits],
              "original verification or TSV mismatch")
        targets_out = [{k: r[k] for k in ("protein_id", "taxon_id", "sequence_version", "sequence_length",
                       "sequence_sha256", "dat_entry_sha256", "by_similarity")} for r in refs]
        result = dict(model=acc, mapping=facts, hits=hits, targets=targets_out, ga=m["ga"],
                      sha256={name: digest(raw) for name, raw in saved.items()}, registry_rows=0,
                      direct_panel_representatives=len(refs), content_findings=0, canonical_examples=0,
                      production="HOLD", qualification="HOLD")
        if key == one.KEY:
            compare_control(result, read_json(LANE / "control.json", CONTROL))
        results.append(result)
    return results, history


def summary(results):
    targets = [t for m in results for t in m["targets"]]
    hits = [h for m in results for h in m["hits"]]
    pairs = {(h["model"], h["protein_id"]) for h in hits}
    check(len(pairs) == len(hits) == len(targets) and len({pid for _, pid in pairs}) == len(pairs)
          and len({acc for acc, _ in pairs}) == len(results), "aggregate multiplicity")
    return dict(profiles=len(results), proteins=len(targets), pairs=len(pairs), intervals=len(hits),
                taxa=len({t["taxon_id"] for t in targets}), multi_lead_profiles=sum(len(m["targets"]) > 1 for m in results),
                family_profiles=sum(m["mapping"]["category"] == "family" for m in results),
                domain_profiles=sum(m["mapping"]["category"] == "domain" for m in results),
                by_similarity_functions=sum(t["by_similarity"] for t in targets),
                residues=sum(t["sequence_length"] for t in targets), panel_representatives=len(targets),
                registry_rows=0, admitted=0, production_eligible=0, published_isa_rows=0, new_searches=0,
                canonical_gains=0, qualification="HOLD", production="HOLD")


def previous(name, sha, plan_sha):
    receipt = read_json(LANE / f"batch-{name}.json", sha)
    check(receipt["phase"] == name and receipt["plan_sha256"] == plan_sha
          and receipt["summary"] == summary(receipt["results"]), "previous receipt")
    return receipt


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("plan", *MODES), default="plan", nargs="?")
    ap.add_argument("--plan-sha256")
    ap.add_argument("--exp1-sha256")
    ap.add_argument("--seven-sha256")
    args = ap.parse_args()
    planned = plan()
    if args.mode == "plan":
        sys.stdout.buffer.write(prior.encode(planned))
        return
    check(prior.encode(planned) == pinned(LANE / "batch-plan.json", args.plan_sha256), "batch plan")
    old = read_json(SOURCE / "plan.json", one.OLD_PLAN)
    models = selected(old["models"], args.mode)
    if args.mode != "exp1":
        first = previous("exp1", args.exp1_sha256, args.plan_sha256)
        check(len(first["results"]) == 1, "canary cardinality")
        compare_control(first["results"][0], read_json(LANE / "control.json", CONTROL))
    if args.mode == "repeat":
        seven = previous("seven", args.seven_sha256, args.plan_sha256)
        check(seven["exp1_sha256"] == args.exp1_sha256, "wrong EXP1 predecessor")
    results, history = run(models, old)
    totals = summary(results)
    check([totals["profiles"], totals["pairs"]] == planned["phase_counts"][args.mode], "phase size")
    result = dict(phase=args.mode, base=BASE, plan_sha256=args.plan_sha256, history_files=history,
                  summary=totals, results=results, result_sha256=digest(prior.encode(results)))
    if args.mode != "exp1":
        result["exp1_sha256"] = args.exp1_sha256
    if args.mode == "repeat":
        check(prior.encode(results) == prior.encode(first["results"] + seven["results"]), "full repeat drift")
        result.update(seven_sha256=args.seven_sha256, replay="BYTE_IDENTICAL_RESULTS")
    sys.stdout.buffer.write(prior.encode(result))


if __name__ == "__main__":
    main()
