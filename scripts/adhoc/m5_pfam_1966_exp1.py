"""PTM M5 #1966, 2026-12-28. Private EXP1 control of the #1954 discovery evidence.

Read the pinned Git blobs, local source releases, reservations and unchanged
sequence-round-20261228/pfam receipts. Print a plan, control or replay JSON
to stdout. No HMMER call, production output, admission or record write.
Only the EXP1 partition is opened. There is no batch or arbitrary model option.
"""
import argparse
import csv
from datetime import datetime
import gzip
import io
import json
from pathlib import Path
import re
import sys

import yaml

import m5_pfam_private_20261228 as prior
import m5_pfam_scope_20261228 as scope
from m5_pfam_scope_20261228 import ROOT, check, digest, git
import pfam_isa_inputs as isa
from adhoc.verify_plant_carbon_evidence import dat_entries, verified_stream

BASE = "b8a36b1807d7ae83545bb9a35451f3cbcefc7990"
MERGE = "177bdfe93ad2e130ee11c0e90230cc678b11ba11"
SOURCE = scope.W / "sequence-round-20261228/pfam"
LANE = ROOT.parent / "pinned"
EXP1_HIT = "b6d6eb571e8b9c78d9730d30f25f48c2ea37bd7b30e1569d141ddecef50525b4"
KEY, ACC, PID = "PF30011", "PF30011.1", "UniProtKB:Q07541"
TRAIT = "Pfam:" + KEY
STAGE = SOURCE / "runs" / ACC
PART = STAGE / ACC
OLD_PLAN = "79b7ba22496538fc1e2e5be652128949e5eb2ae6276c0f9594be5e6b8f45ced1"
INDEX = "14b7b74af84749ab23bde8a89a5f6c728b3ace8b1f2b99c5d080752b473873b7"
CANARY = "65d20be75c453639fdfcbd9a9a12059aa3cd812d439eee12066567bee2c6fa57"
SCHEMA = "src/proteintraitsmech/schema/isa_occurrence.yaml"
REGISTRY = "data/grounding/protein_registry.jsonl"
BLOCK = "unsupported or mismatched Pfam model " + ACC
FILES = ("receipt.json", "targets.fasta", *(ACC + "/" + n for n in
         ("model.hmm", "hits.domtblout", "main.out", "stderr.log")))


def pinned(path, sha):
    check(path.is_file() and not path.is_symlink() and path.resolve() == path.absolute(), "unsafe input")
    return scope.pin(path, sha)


def blob(path, revision=BASE):
    return git("cat-file", "blob", revision + ":" + path)


def frozen_scope(plan):
    expected = [(key, name, sorted("UniProtKB:" + pid for pid in group))
                for key, (name, _, group) in prior.SCOPE.items()]
    actual = [(m["key"], m["name"], [t["protein_id"] for t in m["targets"]]) for m in plan["models"]]
    check(plan["base"] == scope.BASE and plan["canary"] == KEY and actual == expected
          and len(actual) == plan["model_count"] == 5 and plan["pairs"] == plan["distinct_proteins"] == 8
          and plan["published_isa"] is False, "frozen scope")
    m = plan["models"][0]
    check(m["accession"] == ACC and m["trait_id"] == TRAIT and m["category"] == "SEQ_FAMILY"
          and m["ga"] == ["27", "27"] and m["length"] == 144 and m["targets"][0]["protein_id"] == PID,
          "control identity")
    return m


def admission(models, enum):
    keys = {acc.split(".")[0] for acc in models}
    check(len(keys) == len(models) == 419 and set(enum) == {"Pfam:" + key for key in keys}, "pilot parity")
    check(not keys.intersection(prior.SCOPE), "admission drift")
    return {"pilot_models": len(keys), "schema_values": len(enum), "in_scope_admitted": 0}


def terms(entries):
    model, = [r for r in entries if r.get("local_name") == "pfam/38.2/Pfam-A.hmm.gz"]
    panel, = [r for r in entries if r.get("source") == "uniprot_proteome_panel"
              and r["url"].endswith("/uniprot_sprot.fasta.gz")]
    check(model["license"] == "CC0-1.0" and panel["license"] == "CC BY 4.0 (UniProt Consortium)"
          and panel["status"] == model["status"] == "candidate" and "2026_04" in panel["name"],
          "source terms or disposition changed")
    return {"pfam": model["license"], "panel": panel["license"], "source_status": "candidate",
            "panel_use": "search inputs only"}


def holds():
    batch = json.loads(pinned(scope.PRIOR / "pfam-batch.json", scope.BATCH))
    reserved = [r for file, sha in batch["tsv_sha256"].items() for r in scope.rows(scope.PRIOR / file, sha)]
    reserved += scope.rows(scope.LAST / "pfam/.temp/shortlist.tsv",
                           "4b7d6ec0af2f4343c6682c6a325d5ffae5e099e7645dbedb8fd5a217a00bade5")
    ledger = json.loads(pinned(scope.W / "registry-stack-20261223/caps1000.json",
                               batch["release_pins"]["reserved"]))["rows"]
    check(len(ledger) == 310 and sum(r["status"] == "held" for r in ledger) == 53, "ledger partition")
    check(all(r["trait_id"] != TRAIT for r in reserved + ledger) and
          all(r["protein_id"] != PID for r in reserved), "reserved control")
    return batch


def expect_rejection(operation, expected):
    try:
        operation()
    except ValueError as exc:
        check(str(exc) == expected, "unexpected gate failure")
        return expected
    raise ValueError("expected production hold")


def assess():
    check(git("rev-parse", "HEAD").decode().strip() == BASE and
          git("branch", "--show-current").strip() == b"m5/pfam-five-1966", "checkout drift")
    check(not git("diff", "--name-only", BASE, "--", "scripts", "src", "data/methods", REGISTRY, "download.yaml"),
          "tracked input changes")
    plan = json.loads(pinned(SOURCE / "plan.json", OLD_PLAN))
    m = frozen_scope(plan)
    models, rows, cohorts = scope.published.tables(BASE, False)
    schema = yaml.safe_load(blob(SCHEMA))
    check(schema["classes"]["PfamISAOccurrence"]["attributes"]["trait_id"]["range"] == "PfamPilotTrait",
          "occurrence range")
    status = admission(isa.PILOT_MODELS, schema["enums"]["PfamPilotTrait"]["permissible_values"])
    check(set(models) | isa.ORIGINAL_MODELS == set(isa.PILOT_MODELS), "catalogue mismatch")
    methods = yaml.safe_load(blob(isa.CATALOGUE))["by_source"]["Pfam"]
    check(sum(x["recipe"] == isa.RECIPE and x["tool"] == "biotools:hmmer" for x in methods) == 1, "recipe")
    pins = {name: digest(blob(name)) for name in (SCHEMA, isa.CATALOGUE, "download.yaml", REGISTRY)}
    check(pins[REGISTRY] == scope.HASHES["registry"], "registry drift")
    registry = ROOT / REGISTRY
    pinned(registry, pins[REGISTRY])
    profile = PART / "model.hmm"
    pinned(profile, m["profile_sha256"])
    status["loader"] = expect_rejection(lambda: isa.load_models(ROOT, BASE, [profile]), BLOCK)
    status["registry"] = expect_rejection(
        lambda: isa.load_targets(registry, pins[REGISTRY], [PID], "2026_04", repo=ROOT, revision=BASE),
        f"empty or incomplete target selection: ['{PID}']")
    check(not any(json.loads(line)["protein_id"] == PID for line in blob(REGISTRY).splitlines()), "registry collision")
    check(all(blob(m["trait_path"], rev) == blob(m["trait_path"]) for rev in (scope.BASE, MERGE)),
          "EXP1 record drift")
    check(digest(blob(m["trait_path"])) == m["trait_sha256"], "trait pin")
    holds()
    return dict(base=BASE, discovery_merge=MERGE, original_plan_sha256=OLD_PLAN, inventory_sha256=INDEX,
                verifier_sha256=digest(Path(__file__).read_bytes()), scope_profiles=5, scope_pairs=8,
                control_model=ACC, control_target=PID, remaining_profiles=4, remaining_pairs=7, production="HOLD",
                qualification="HOLD", gates=status, original_models=len(isa.ORIGINAL_MODELS), expansion_models=len(models),
                published_tables=len(cohorts), published_rows=len(rows), pins=pins, terms=terms(yaml.safe_load(
                    blob("download.yaml"))), trait_sha256=m["trait_sha256"])


def source_check(m, plan, saved):
    batch = holds()
    census = json.loads(pinned(scope.HISTORY / "leads.json", scope.LEADS))
    candidate = census["candidates"][KEY]
    check(KEY not in census["excluded"] and candidate["model"] == ACC and candidate["proteins"] == [PID]
          and candidate["path"] == m["trait_path"] and candidate["sha256"] == m["trait_sha256"], "census")
    raw = blob(m["trait_path"])
    check(not scope.published.canonical_proteins(ACC, raw, "family"), "existing examples")
    record = yaml.safe_load(raw)
    check(record["mapping_status"] == "SEEDED" and record["term_kind"] == "CLASS"
          and record["license"] == "public domain (Pfam / InterPro)"
          and {"synonym_text": "EXP1", "synonym_type": "EXACT_SYNONYM"} in record["synonyms"]
          and not scope.EXCLUDE.search(record["label"] + " " + record["definition"]), "trait scope")
    check(not scope.gate([record], batch).evaluate(record), "content finding")
    history = prior.review_files(scope.MAIN)
    check(not git("ls-tree", "--name-only", BASE, "--", "data/grounding/qualified_record_bindings.jsonl.d")
          == b"", "binding inventory")
    bindings = "data/grounding/qualified_record_bindings.jsonl.d"
    paths = git("ls-tree", "-r", "--name-only", BASE, "--", bindings).decode().splitlines()
    check(paths and not any(KEY.encode() in blob(name) for name in paths), "prior binding")
    check(isa.PFAM_SHA256 == census["archive_sha256"] == plan["archive_38_2_sha256"]
          and scope.HASHES["dat"] == census["dat_sha256"] == plan["dat_2026_03_sha256"]
          and scope.MANIFEST == census["panel_sha256"] == plan["panel_2026_04_sha256"], "source release")
    path = scope.MAIN / "data/raw/pfam/38.2/Pfam-A.hmm.gz"
    with verified_stream(path, isa.PFAM_SHA256) as compressed, gzip.open(compressed) as stream:
        member, = (r for r in prior.native.model_records(stream)
                   if prior.native.profile_header(r.split(b"\nHMM ", 1)[0], "ACC").split(".")[0] == KEY)
    fields = [prior.native.profile_header(member, k) for k in ("ACC", "NAME", "ALPH", "LENG", "GA")]
    check(member == saved[ACC + "/model.hmm"] and digest(member) == m["profile_sha256"]
          and fields[:4] == [ACC, "EXP1", "amino", "144"] and fields[4].removesuffix(";").split() == m["ga"],
          "archive member")
    entry = dat_entries(scope.DAT, {PID}, scope.HASHES["dat"])[PID]
    meta, targets, pins = prior.database({PID})
    ref = prior.identity(PID, entry, targets[PID], meta[PID], KEY, "559292", prior.SCOPE[KEY][1])
    check(pins == plan["panel_files"] and [ref] == m["targets"] and ref["sequence_version"] == 1
          and ref["sequence_length"] == 149 and not ref["by_similarity"], "reference drift")
    check(prior.native.canonical_registry_fasta(targets.values()) == saved["targets.fasta"], "target projection")
    return targets, dict(review_files=len(history), binding_files=len(paths), record_findings=0, canonical_examples=0,
                         dat_entry_sha256=digest(entry), residues_sha256=ref["sequence_sha256"],
                         member_sha256=digest(member), trait_license=record["license"], releases=["2026_03", "2026_04"])


def partition(folder, manifest):
    part = folder / ACC
    check(not folder.is_symlink() and not part.is_symlink() and
          {p.name for p in folder.iterdir()} == {"targets.fasta", "receipt.json", ACC}
          and {p.name for p in part.iterdir()} == {Path(f).name for f in FILES if "/" in f}, "partition inventory")
    return {name: pinned(folder / name, manifest[f"runs/{ACC}/{name}"]) for name in FILES}


def check_hit(hits):
    check(len(hits) == 1, "one EXP1 alignment required")
    hit = hits[0]
    check(digest(prior.encode(hit)) == EXP1_HIT, "EXP1 measurements")
    return hit


def check_private(r):
    check(r["exploratory"] is True and r["profile_match_only"] is True and r["published_isa"] is False
          and r["grounding_eligible"] is False and r["exit_code"] == 0, "private status")


def replay_native(saved, m, targets):
    r = json.loads(saved["receipt.json"])
    check_private(r)
    check(r["plan_sha256"] == OLD_PLAN and r["version"] == prior.VERSION and r["targets"] == m["targets"]
          and r["executable_sha256"] == prior.BIN_SHA and r["coordinates"] == "1-based inclusive" and
          datetime.fromisoformat(r["started"]) <= datetime.fromisoformat(r["finished"]), "receipt binding")
    z = r["measurement"]
    check(z["arguments"] == [str(prior.BIN), *prior.native.search_args(prior.inputs(m))]
          and z["cwd"] == str(PART) and z["threshold"] == "GA" and z["record_sha256"] == m["trait_sha256"]
          and z["source_sha256"] == isa.PFAM_SHA256 and z["model_sha256"] == m["profile_sha256"]
          and [z["sequence_cutoff_bits"], z["domain_cutoff_bits"]] == m["ga"]
          and digest(saved["targets.fasta"]) == r["fasta_sha256"] == m["fasta_sha256"], "measurement binding")
    check(pinned(prior.BIN, prior.BIN_SHA) and not re.fullmatch("[0-9a-f]{64}", prior.BIN.parent.name),
          "unexpected executable binding")
    for k, name in (("main", "main.out"), ("domtblout", "hits.domtblout"), ("stderr", "stderr.log")):
        check(digest(saved[ACC + "/" + name]) == z[k + "_sha256"], "native file binding")
    main = saved[ACC + "/main.out"].decode()
    table = saved[ACC + "/hits.domtblout"].decode()
    check(saved[ACC + "/stderr.log"] == b"" and re.search(r"^Initial search space \(Z\):\s+1\s", main, re.M),
          "search integrity")
    parsed = prior.native.validate_search_output(
        main, table, model=prior.inputs(m), model_name=m["name"], model_length=m["length"],
        sequence_cutoff=m["ga"][0], domain_cutoff=m["ga"][1], targets=targets,
        executable=prior.BIN, cwd=PART, version_label=prior.VERSION)
    hits = prior.summarize(m, parsed)
    check(hits == r["hits"], "native table/receipt mismatch")
    return check_hit(hits)


def control(plan_sha):
    plan = json.loads(pinned(SOURCE / "plan.json", OLD_PLAN))
    model = frozen_scope(plan)
    manifest = {path: sha for sha, path in (line.split("  ", 1) for line in
                pinned(SOURCE / "SHA256SUMS", INDEX).decode().splitlines())}
    saved = partition(STAGE, manifest)
    targets, checks = source_check(model, plan, saved)
    hit = replay_native(saved, model, targets)
    old = json.loads(pinned(SOURCE / "canary.json", CANARY))
    first, = old["partitions"]
    check(old["plan_sha256"] == OLD_PLAN and first["hits"] == [hit] and
          first["receipt_sha256"] == digest(saved["receipt.json"]), "original canary")
    table = pinned(SOURCE / "hits.tsv", manifest["hits.tsv"])
    row, = (r for r in csv.DictReader(io.StringIO(table.decode()), delimiter="\t") if r["model"] == ACC)
    check(row == {k: str(v) for k, v in hit.items()}, "original table")
    return dict(base=BASE, plan_sha256=plan_sha, original_canary_sha256=CANARY, state="PRIVATE_REPLAY_VERIFIED",
                source_checks=checks, hit=hit, sha256={key: digest(raw) for key, raw in saved.items()},
                production="HOLD", qualification="HOLD", new_searches=0, isa_rows=0, remaining_pairs=7)


def aggregate(result):
    check(result["production"] == result["qualification"] == "HOLD"
          and result["state"] == "PRIVATE_REPLAY_VERIFIED" and result["isa_rows"] == 0, "control status")
    check_hit([result["hit"]])
    return dict(base=BASE, evidence="private exploratory alignment", verified_profiles=1,
                verified_proteins=1, verified_pairs=1, verified_intervals=1, remaining_profiles=4,
                remaining_pairs=7, production_eligible=0, published_isa_rows=0, canonical_gains=0,
                new_searches=0, status="STOP_FOR_LEAD")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["plan", "control", "replay"], nargs="?", default="plan")
    parser.add_argument("--plan-sha256")
    parser.add_argument("--control-sha256")
    args = parser.parse_args()
    plan = assess()
    if args.mode == "plan":
        result = plan
    else:
        check(pinned(LANE / "plan.json", args.plan_sha256) == prior.encode(plan), "plan mismatch")
        result = control(args.plan_sha256)
        if args.mode == "replay":
            check(pinned(LANE / "control.json", args.control_sha256) == prior.encode(result), "replay drift")
            result = dict(aggregate(result), control_sha256=args.control_sha256, replay="BYTE_IDENTICAL")
    sys.stdout.buffer.write(prior.encode(result))


if __name__ == "__main__":
    main()
