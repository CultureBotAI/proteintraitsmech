"""PTM M5 inventory after #1981, 2026-12-29. One frozen metadata control only.

Inputs: the original census and reviewed #1871 totals, frozen Git catalogues,
one previously reviewed #1968 row, saved panel counts and reservation metadata.
Outputs: aggregate plan, control or readback JSON on stdout in the private lane.
No candidate argument, selection, sequence data, native tools or full-run mode.
Run with the project's offline Python -B from the assigned sparse checkout.
"""
import argparse
import ast
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml


ROOT = Path(__file__).resolve().parents[2]
LANE = ROOT.parent
WORK = LANE.parents[1]
BASE = "6e27a5f50031f6e66b4608cfe4e6560c4b0056ea"
TREE = "9777d80b5982a400d6c1f117b855389c5d8aac40"
BRANCH = "m5/isa-inventory-after-1981"
CHECKPOINT = "1c4783c9acfbd2a0e6348fc1b84c0dc6c75c256d"
HISTORICAL = "data/methods/pfam-multiple-lead-backlog.json"
ADDED = "data/methods/yeast-plant-pfam-expansion.tsv"
BATCH = "sequence-next-1969-20261229/pfam/"
PINS = {
    "baseline": ("pfam-backlog-20261223/review-all-audit.json",
                 "0b54b2048224a45314aee5799cb2415426b69a3836e34642b8356c4022daff06"),
    "census": ("pfam-all-taxa-20261220/leads.json",
               "1fbed781f047656aaa940435ab4ab921dead151e07234e68083102d3596c19e7"),
    "prior": ("sequence-round-20261228/pfam/plan.json",
              "79b7ba22496538fc1e2e5be652128949e5eb2ae6276c0f9594be5e6b8f45ced1"),
    "review": ("sequence-round-20261228/lead/pfam-qa.md",
               "2b8d087ad33923999f0c8c0cebbddb2886271cdc94e6e58dd5e6215b37310240"),
    "reservation": ("sequence-round-20261228/pfam/report.md",
                    "a7090c57f6df5ba6ca8d6dba146ae6ebf2bc19a0a0bceaebb05755617c429b9b"),
    "decisions": ("sequence-round-20261226/accept-pfam.md",
                  "cdb14604687eb4b8745c2b759c5f1d1492252ce7b7106c5de78d52d6308ea1d0"),
    "registry": ("registry-stack-20261223/caps1000.json",
                 "ecdaf87820d9f5afeeb77142f87a9bad24fedd57f105d1be1215f7a0068280db"),
    "first": ("sequence-round-20261226/registry/.temp/holds.tsv",
              "2b7dcfae667d8f6efd0de922cbd99dfb18cc88cd0a6af66c7501f3254ca3523a"),
    "second": ("sequence-round-20261226/registry/.temp/cohort/holds.tsv",
               "0295dc11cf74a94b1a4ee909a4f0c65241bfe2164ca0bd7a2060e1d89c0444b0"),
    "reserved": ("sequence-round-20261226/registry/.temp/cohort/candidates.tsv",
                 "d5073070531981df5c18b11e3e5d826fb56892bfd6a0ee857047b2157cc2b111"),
    "shortlist": ("sequence-round-20261226/pfam/.temp/shortlist.tsv",
                  "4b7d6ec0af2f4343c6682c6a325d5ffae5e099e7645dbedb8fd5a217a00bade5"),
    "index": (BATCH + "SHA256SUMS",
              "5b26244f2f0e125bd0285cf9ee53a95314c3515a0371d72e1877c8f444e731c4"),
    "summary": (BATCH + "four-panel/summary.json",
                "4afefb004b739fdf7dda1bd093e8a8a43fa6e663434aedb270b09cdee71ddfba"),
}
CATALOGUE_SHA = "e89a134d7abf8bd3d2da9d3475c3e1e84797be209290f1e64ff6af7db8d23efb"
MANIFEST_SHA = "17a564a73707b406ddd8f2abf37fc8a1285e8d3b6b477879a2adc29b29549457"
CONTROL_ROW_SHA = "489ffa3f3cd2303c7a574b5a7dc38bb41bdcc88e60c5ac5bfbec26707f1a93c2"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(data):
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", "--no-replace-objects", *args],
                                   cwd=ROOT, stderr=subprocess.DEVNULL)


def blob(path, revision=BASE):
    return git("cat-file", "blob", f"{revision}:{path}")


def pinned(path, digest):
    require(path.is_file() and path.resolve() == path.absolute(), "expected regular pinned input")
    raw = path.read_bytes()
    require(sha(raw) == digest, "pinned input changed")
    return raw


def literal(path, name):
    """Read a static constant from the pinned source without importing selectors."""
    node, = [stmt for stmt in ast.parse(blob(path)).body if isinstance(stmt, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == name for t in stmt.targets)]
    return ast.literal_eval(node.value)


def baseline(raw):
    audit = json.loads(raw)
    require(audit["base"] == CHECKPOINT and audit["control"] is None, "wrong audit")
    tiers = audit["tiers"]
    for metric in ("profiles", "lead_pairs"):
        for group in tiers.values():
            require(group["before"][metric] == group["selected"][metric] + group["remaining"][metric],
                    "baseline conservation")
        for stage in ("before", "selected", "remaining"):
            require(sum(group[stage][metric] for key, group in tiers.items() if key != "all")
                    == tiers["all"][stage][metric], "tier total")
    require(audit["profiles"] == tiers["all"]["before"]["profiles"] == 1748
            and tiers["all"]["remaining"]["profiles"] == 1720, "historical size")
    return {stage: {k: row[k] for k in ("profiles", "lead_pairs", "distinct_proteins")}
            for stage, row in tiers["all"].items()}


def prepare():
    require(Path.cwd() == ROOT and git("branch", "--show-current").decode().strip() == BRANCH
            and git("rev-parse", "HEAD", "HEAD^{tree}").decode().splitlines() == [BASE, TREE],
            "wrong working directory or revision")
    raw = {key: pinned(WORK / name, digest) for key, (name, digest) in PINS.items()}
    require(raw["baseline"] == blob(HISTORICAL), "baseline is not the reviewed Git artefact")
    require(sha(blob(ADDED)) == CATALOGUE_SHA, "catalogue drift")
    require(PINS["summary"][1] + "  four-panel/summary.json" in raw["index"].decode().splitlines(),
            "missing private receipt pin")
    plan = dict(base=BASE, tree=TREE, checkpoint=CHECKPOINT, control_rows=1, full_run=False,
                inputs={key: sha(value) for key, value in raw.items()}, catalogue_sha256=CATALOGUE_SHA,
                helper_sha256=sha(Path(__file__).read_bytes()), historical=baseline(raw["baseline"]))
    return raw, plan


def reviewed_row(data):
    """Only the first row of the digest-bound, already reviewed addition table."""
    header, first, *_ = data.splitlines(keepends=True)
    require(sha(data) == CATALOGUE_SHA and sha(first) == CONTROL_ROW_SHA, "control changed")
    return next(csv.DictReader(io.StringIO((header + first).decode()), delimiter="\t"))


def catalogue(key):
    source = "scripts/pfam_isa_inputs.py"
    original = literal(source, "PILOT_MODELS")
    supported = {acc.split(".")[0] for acc in original}
    older = set(supported)
    for group in ("PLANT", "STRUCTURE", "ALL_TAXA", "PAIRED", "REFERENCE",
                  "YEAST_MAIZE", "CELLULAR", "YEAST_PLANT"):
        raw = blob(literal(source, group + "_CATALOGUE"))
        require(sha(raw) == literal(source, group + "_CATALOGUE_SHA256"), "catalogue changed")
        keys = [line.split(b".", 1)[0].decode() for line in raw.splitlines()[1:]]
        require(len(set(keys)) == len(keys) and supported.isdisjoint(keys), "catalogue collision")
        supported.update(keys)
        if group != "YEAST_PLANT":
            older.update(keys)
    enum = yaml.safe_load(blob("src/proteintraitsmech/schema/isa_occurrence.yaml"))
    permitted = enum["enums"]["PfamPilotTrait"]["permissible_values"]
    require(len(older) == 419 and len(supported) == 424
            and {"Pfam:" + k for k in supported} == set(permitted), "schema drift")
    rows = 0
    tables = literal("scripts/adhoc/audit_pfam_isa_coverage.py", "EXAMPLES")
    hits = 0
    for group, pin in tables.items():
        data = blob(f"data/methods/{group}-pfam-examples.tsv")
        require(sha(data) == pin, "public table drift")
        lines = data.splitlines()[1:]
        rows += len(lines)
        hits += sum(line.startswith(f"Pfam:{key}\t".encode()) for line in lines)
    require(len(tables) == 7 and rows == 508, "published table scope")
    return dict(catalogue_previous=len(older), catalogue_current=len(supported),
                public_tables=len(tables), published_selection_rows=rows), key in older, hits


def membership(row, source, older):
    acc = row["model_accession"]
    path = f"data/traits/sequence/{row['category']}/pfam/{row['slug']}.yaml"
    leads = row["lead_ids"].split(",")
    require(source["model"] == acc and source["path"] == path and source["sha256"] == row["trait_sha256"]
            and sorted(set(leads)) == source["proteins"] == leads, "identity or lead set drift")
    return not older and len(leads) >= 2


def reference_counts(targets):
    # The saved reviewed control already carries the reconciled taxon metadata.
    groups = blob("scripts/adhoc/select_pfam_species_pairs.py").split(b"def lead_taxa", 1)[0]
    taxa = set(re.findall(r"NCBITaxon:\d+", groups.decode()))
    require(len(taxa) == 13 and all(t["verified_representative"] and t["reviewed_primary_nonfragment"]
                                   for t in targets), "unverified metadata")
    return sum(t["taxon_id"] in taxa for t in targets)


def hold_flags(key, raw, census):
    """Use only the recorded exclusions. Missing or ambiguous evidence stops the check."""
    held = literal("scripts/adhoc/select_all_taxa_pfam.py", "HELD")
    require(set(held.values()) == {1850, 1851, 1852}
            and all(census["excluded"][k] == "source_hold" for k in held), "source holds")
    line, = [s for s in raw["reservation"].decode().splitlines()
             if s.startswith("- Preserved the prior reservations")]
    reserved = set(re.findall(r"\bPF\d{5}\b", line))
    issues = re.findall(r"\b(PF\d{5}) (?:held )?under #(188[89])", raw["decisions"].decode())
    require(len(reserved) == 7 and {issue for _, issue in issues} == {"1888", "1889"}
            and all(k in reserved for k, _ in issues), "review hold scope")
    ledger = json.loads(raw["registry"])["rows"]
    require(len(ledger) == 310 and sum(r["status"] == "held" for r in ledger) == 53, "quarantine")
    flags = {"source_review": key in held, "reserved_or_excluded": key in reserved,
             "registry": any(r["trait_id"] == "Pfam:" + key for r in ledger)}
    for name in ("first", "second", "reserved", "shortlist"):
        rows = csv.DictReader(io.StringIO(raw[name].decode()), delimiter="\t")
        flags[name] = any(r["trait_id"] == "Pfam:" + key for r in rows)
    # The spelling issue names an earlier structure model, tracked independently.
    name, = re.findall(rb"\[([A-Za-z0-9_]+) spelling issue\]\([^)]*/1853\)",
                       blob("research/structure-pfam-expansion.md"))
    slug = name.lower().replace(b"_", b"-") + b"-pf"
    model, = [r for r in blob("data/methods/structure-pfam-expansion.tsv").splitlines()
              if r.split(b"\t")[2].startswith(slug)]
    flags["spelling_review"] = model.split(b".")[0].decode() == key
    require(b"No selected model overlaps" in raw["review"], "missing prior exclusion review")
    return flags


def partition(member, covered, holds, examples):
    """Only count a historical row once, even where coverage and exclusions coincide."""
    if not member:
        return "outside_baseline"
    if covered:
        return "catalogued"
    if any(holds.values()):
        return "held"
    if examples:
        return "already_populated"
    return "unresolved"


def account(raw):
    row = reviewed_row(blob(ADDED))
    acc = row["model_accession"]
    key = acc.split(".")[0]
    context, older, published = catalogue(key)
    census = json.loads(raw["census"])
    require(census["panel_sha256"] == MANIFEST_SHA and not census["only"]
            and key not in census["excluded"], "frozen census scope")
    source = census["candidates"][key]
    member = membership(row, source, older)
    history = blob(source["path"], CHECKPOINT)
    current = blob(source["path"])
    require(sha(history) == source["sha256"] and not yaml.safe_load(history).get("canonical_examples"),
            "historical trait changed")
    record = yaml.safe_load(current)
    require(record["identifier"] == "Pfam:" + key and record["trait_axis"] == "SEQUENCE"
            and record["trait_category"] == "SEQ_" + row["category"].upper(), "current identity")
    examples = len(record.get("canonical_examples") or [])
    prior = json.loads(raw["prior"])
    require(prior["lead_census_sha256"] == PINS["census"][1] and prior["prior_reviews"]["ignored_included"]
            and prior["prior_reviews"]["trait_matches"] == 0, "missing prior review")
    saved, = [m for m in prior["models"] if m["accession"] == acc]
    require(saved["trait_sha256"] == row["trait_sha256"] and saved["profile_sha256"] == row["model_sha256"]
            and [t["protein_id"] for t in saved["targets"]] == source["proteins"], "prior metadata")
    references = reference_counts(saved["targets"])
    flags = hold_flags(key, raw, census)
    summary = json.loads(raw["summary"])
    require(summary["plan_sha256"].encode() in blob("research/yeast-plant-pfam-panel.md"),
            "unlinked panel plan")
    counts = summary["models"][acc]
    require(counts["lead_pairs"] == counts["recovered_pairs"] == len(source["proteins"])
            and not counts["missing_leads"], "inconsistent lead counts")
    return dict(reference=context, rows_checked=1, historical_members=int(member),
                prior_lead_pairs=len(source["proteins"]), previous_catalogue=int(older),
                reference_pairs=references, added_catalogue=1, public_isa_rows=published, private_isa_pairs=counts["isa_pairs"],
                private_isa_intervals=counts["isa_occurrences"], discovery_intervals=counts["discovery_alignments"],
                changed_traits=int(history != current), canonical_examples=examples,
                hold_union=int(any(flags.values())), disposition=partition(member, True, flags, examples),
                full_run=False, eligibility_decisions=0)


def validate(result):
    require(result["reference"] == dict(catalogue_previous=419, catalogue_current=424,
                                        public_tables=7, published_selection_rows=508)
            and 0 <= result["reference_pairs"] <= result["prior_lead_pairs"], "reference mismatch")
    require(result["rows_checked"] == result["historical_members"] == result["added_catalogue"] == 1
            and result["previous_catalogue"] == result["public_isa_rows"] == result["hold_union"] == 0
            and result["canonical_examples"] == result["changed_traits"] == 0
            and result["private_isa_pairs"] == result["private_isa_intervals"] == result["prior_lead_pairs"] == 3
            and result["discovery_intervals"] == 1 and result["disposition"] == "catalogued"
            and result["full_run"] is False and result["eligibility_decisions"] == 0, "control mismatch")


def run(mode, plan_sha, receipt_sha):
    require(mode in {"plan", "control", "verify"}, "unsupported scope")
    raw, plan = prepare()
    if mode == "plan":
        require(not plan_sha and not receipt_sha, "unexpected pins")
        return plan
    require(pinned(LANE / "plan.json", plan_sha) == encoded(plan), "plan mismatch")
    if mode == "control":
        require(not receipt_sha, "unexpected receipt")
        result = account(raw)
        validate(result)
        return dict(plan_sha256=plan_sha, result=result)
    receipt = pinned(LANE / "control.json", receipt_sha)
    data = json.loads(receipt)
    require(encoded(data) == receipt and set(data) == {"plan_sha256", "result"}
            and data["plan_sha256"] == plan_sha, "stored control mismatch")
    validate(data["result"])
    return dict(control_sha256=receipt_sha, plan_sha256=plan_sha, verified_rows=1, full_run=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "control", "verify"))
    parser.add_argument("--plan-sha256")
    parser.add_argument("--control-sha256")
    args = parser.parse_args()
    try:
        response = run(args.mode, args.plan_sha256, args.control_sha256)
    except (ValueError, KeyError, TypeError, IndexError, OSError, subprocess.SubprocessError,
            yaml.YAMLError, csv.Error):
        raise SystemExit("Inventory stopped. Check frozen pins, permissions and metadata.") from None
    sys.stdout.buffer.write(encoded(response))


if __name__ == "__main__":
    main()
