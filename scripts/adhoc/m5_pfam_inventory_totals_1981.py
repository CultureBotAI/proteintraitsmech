"""PTM M5 after #1981, 2026-12-29. Aggregate metadata accounting for #1871.

Read only the approved control or the original remainder, using the frozen
census, taxon ledger, Git metadata, reservation records and saved totals.
Emit aggregate JSON on stdout. No row selectors, sequences or screening.
Use the project Python -B. Full mode requires the new verified control and
identical repeat. The original helper and its accepted files stay immutable.
"""
import argparse
import csv
import io
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

import m5_pfam_inventory_1981 as old
from m5_pfam_inventory_1981 import LANE, blob, encoded, pinned, require, sha


PLAN1 = "ea69f5b3f55f605c74a502c3ba2502d6a3610a6e4736f0766f806a53d554309a"
CONTROL1 = "e2baf6ae83692d3e35771334d27286ae99d252a7baf59691c874fed06c4f1748"
PANEL = "swissprot-proteomes-20261217/release-2026_04/"
EXTRA = {
    "manifest": (PANEL + "manifest.json", old.MANIFEST_SHA),
    "ledger": (PANEL + "accessions.tsv", "40aadee8267b460fe74da0d71ca4454bc6364e4a38618a8289e91c7fc0640669"),
    "first_panel": (old.BATCH + "exp1-panel/summary.json",
                    "69e1bb30e5e6617be243ec11b1a88189ac521aff446b8eb3faca2cbe9a17502d"),
    "priorities": ("registry-priorities-1971-20261229/final/full.json",
                   "eea2227583d5dee62b56d3884c17853d3cd823f9931bbcfb388caeac191d766a"),
    "decision": ("sequence-workers-20261224/accept-pfam-results.md",
                 "888743f047919cb39fc17cb6a07b0fcbdbb22bbae8f8960e873d213e36536226"),
}
TIERS = ("outside_reference", "one_reference", "multiple_reference")
METHOD = "scripts/pfam_isa_inputs.py"


def prepare():
    raw, previous = old.prepare()
    require(pinned(LANE / "plan.json", PLAN1) == encoded(previous), "prior plan drift")
    for key, (path, digest) in EXTRA.items():
        raw[key] = pinned(old.WORK / path, digest)
    require(json.loads(raw["manifest"])["sha256"]["accessions.tsv"] == EXTRA["ledger"][1]
            and EXTRA["first_panel"][1] + "  exp1-panel/summary.json" in raw["index"].decode().splitlines(),
            "metadata binding")
    raw["accepted"] = pinned(LANE / "control.json", CONTROL1)
    require(raw["accepted"] == pinned(LANE / "repeat.json", CONTROL1), "prior repeat")
    return raw, dict(base=old.BASE, tree=old.TREE, helper_sha256=sha(Path(__file__).read_bytes()),
                     prior_plan_sha256=PLAN1, inputs={k: sha(v) for k, v in raw.items()},
                     evaluated=0, control_rows=1, historical_limit=1720, full_run=False)


def rows(raw):
    return csv.DictReader(io.StringIO(raw.decode()), delimiter="\t")


def catalogues():
    original = old.literal(METHOD, "PILOT_MODELS")
    older = {a.split(".")[0] for a in original}
    for group in ("PLANT", "STRUCTURE", "ALL_TAXA", "PAIRED", "REFERENCE", "YEAST_MAIZE", "CELLULAR"):
        data = blob(old.literal(METHOD, group + "_CATALOGUE"))
        require(sha(data) == old.literal(METHOD, group + "_CATALOGUE_SHA256"), "catalogue drift")
        older.update(r["model_accession"].split(".")[0] for r in rows(data))
    published = set()
    for group, digest in old.literal("scripts/adhoc/audit_pfam_isa_coverage.py", "EXAMPLES").items():
        data = blob(f"data/methods/{group}-pfam-examples.tsv")
        require(sha(data) == digest, "public table drift")
        published.update(r["trait_id"].removeprefix("Pfam:") for r in rows(data))
    require(len(older) == 419 and len(published) == 402 and published <= older, "public scope")
    return older, published


def reservations(raw, census, control):
    # The pinned acceptance contains the original five decisions. The later
    # report retains these plus both context exclusions.
    old.hold_flags(control, raw, census)
    line, = [s for s in raw["reservation"].decode().splitlines() if s.startswith("- Preserved the prior")]
    prior = set(re.findall(r"\bPF\d{5}\b", line))
    reviewed = set(re.findall(r"(?m)^\| [\x60]*(PF\d{5})\b", raw["decision"].decode()))
    require(len(reviewed) == 5 and reviewed <= prior, "review decisions")
    reviews = dict((issue, {k}) for k, issue in re.findall(r"\b(PF\d{5}) (?:held )?under #(188[89])",
                                                           raw["decisions"].decode()))
    registry = json.loads(raw["registry"])["rows"]

    def keys(records):
        return {r["trait_id"][5:] for r in records if r["trait_id"].startswith("Pfam:")}

    current = {r["trait_id"][5:] for r in json.loads(raw["priorities"])["private_review_order"]
               if (r["source"], r["route"], r["name"]) == ("Pfam", "source_review", "current")}
    require(len(current) == 35, "source review reservations")
    holds = dict(source_review=set(old.literal("scripts/adhoc/select_all_taxa_pfam.py", "HELD")),
                 prior_discovery=reviewed, context=prior - reviewed, registry=keys(registry),
                 quarantine=keys(r for r in registry if r["status"] == "held"), current_review=current)
    holds.update({name: keys(rows(raw[name])) for name in ("first", "second", "reserved", "shortlist")})
    holds.update({"issue_" + n: keys for n, keys in reviews.items()})
    require(holds["shortlist"] <= reviewed and set().union(*reviews.values()) <= reviewed,
            "shortlist or hold drift")
    return holds


def taxon_map(ledger, wanted):
    result = {}
    for line in io.BytesIO(ledger):
        if line.partition(b"\t")[0].decode() not in wanted:
            continue
        pid, rep, taxon, db, version, fragment, _, _, files, _ = line.decode().rstrip("\n").split("\t")
        require(pid == rep and pid not in result and db == "sp" and int(version) > 0
                and fragment == "0" and "uniprot_sprot.fasta.gz" in files.split(","), "ledger mismatch")
        result[pid] = taxon
    require(result.keys() == wanted, "missing ledger row")
    return result


def traits(sources):
    """Batch only the two Git revisions of these historical paths, never the corpus."""
    request = "".join(f"{rev}:{s['path']}\n" for s in sources.values() for rev in (old.CHECKPOINT, old.BASE))
    output = subprocess.check_output(["git", "--no-optional-locks", "--no-replace-objects", "cat-file", "--batch"],
                                     input=request.encode(), cwd=old.ROOT, stderr=subprocess.DEVNULL)
    stream = io.BytesIO(output)

    def read():
        _, kind, size = stream.readline().split()
        data = stream.read(int(size))
        require(kind == b"blob" and stream.read(1) == b"\n", "invalid trait blob")
        return data

    counts = {}
    for key, source in sources.items():
        before, now = read(), read()
        require(sha(before) == source["sha256"], "historical digest")
        # Unchanged records inherit the pinned audit's zero-example result.
        n = 0
        if before != now or len(sources) == 1:
            record = yaml.safe_load(now)
            require(record["identifier"] == "Pfam:" + key and record["trait_axis"] == "SEQUENCE"
                    and record["trait_category"] == "SEQ_" + source["path"].split("/")[-3].upper(),
                    "trait identity drift")
            n = len(record.get("canonical_examples") or [])
        counts[key] = (before != now, n)
    require(not stream.read(), "extra blob")
    return counts


def tally(sources, taxa, references, coverage, flags, records):
    """Report gross sets, non-additive overlaps and one disjoint partition."""
    leads = {k: set(s["proteins"]) for k, s in sources.items()}
    refs = {k: sum(taxa[p] in references for p in ids) for k, ids in leads.items()}

    def totals(keys):
        ids = {p for k in keys for p in leads[k]}
        return dict(profiles=len(keys), lead_pairs=sum(len(leads[k]) for k in keys),
                    distinct_proteins=len(ids), reference_pairs=sum(refs[k] for k in keys))

    def tiers(keys):
        return {name: totals({k for k in keys if TIERS[min(2, refs[k])] == name}) for name in TIERS}

    pool = set(sources)
    gross = pool - coverage
    excluded = {k for k in gross if refs[k] >= 2}
    reserved = gross.intersection(set().union(*flags.values()))
    held = excluded | reserved
    populated = {k for k in gross - held if records[k][1]}
    unresolved = gross - held - populated
    buckets = dict(catalogued=pool & coverage, multiple_reference_excluded=excluded,
                   other_holds=reserved - excluded, populated=populated, unresolved=unresolved)
    require(set().union(*buckets.values()) == pool and sum(map(len, buckets.values())) == len(pool),
            "non-disjoint accounting")
    return dict(at_419=totals(pool), at_424=totals(gross), tiers_419=tiers(pool), tiers_424=tiers(gross),
                partition={name: totals(group) for name, group in buckets.items()},
                overlaps={name: totals(gross & keys) for name, keys in flags.items()},
                reserved_union=totals(reserved), held_union=totals(held),
                held_in_excluded_tier=totals(excluded & reserved),
                covered_with_flags=totals((pool & coverage) & set().union(*flags.values())),
                changed_traits=sum(records[k][0] for k in pool),
                traits_with_examples=sum(bool(records[k][1]) for k in pool),
                canonical_examples=sum(records[k][1] for k in pool))


def account(raw, full=False):
    table = blob(old.ADDED)
    fixed = old.reviewed_row(table)
    control = fixed["model_accession"].split(".")[0]
    context, older_hit, public = old.catalogue(control)
    older, published = catalogues()
    census = json.loads(raw["census"])
    require(not census["only"] and census["panel_sha256"] == old.MANIFEST_SHA, "census scope")
    pool = census["candidates"]
    flags = reservations(raw, census, control)
    prior = json.loads(raw["prior"])
    require(prior["lead_census_sha256"] == old.PINS["census"][1] and prior["prior_reviews"]["ignored_included"]
            and prior["prior_reviews"]["trait_matches"] == 0, "prior review binding")
    selected = {k: s for k, s in pool.items() if k not in older and len(set(s["proteins"])) >= 2} if full else {
        control: pool[control]}
    require(len(selected) == (1720 if full else 1) and not selected.keys() & (older | published)
            and not selected.keys() & census["excluded"].keys(), "baseline scope")
    targets = {p for s in selected.values() for p in s["proteins"]}
    taxa = taxon_map(raw["ledger"], targets)
    references = set(re.findall(r"NCBITaxon:\d+", blob("scripts/adhoc/select_pfam_species_pairs.py")
                                .split(b"def lead_taxa", 1)[0].decode()))
    require(len(references) == 13, "reference scope")
    records = traits(selected)
    counts, additions = {}, set()
    for row in (rows(table) if full else [fixed]):
        acc = row["model_accession"]
        key = acc.split(".")[0]
        source = pool[key]
        member = old.membership(row, source, key in older)
        require(member == (key in selected) and key not in additions, "addition membership")
        additions.add(key)
        saved, = [m for m in prior["models"] if m["accession"] == acc]
        require(saved["trait_sha256"] == source["sha256"] and saved["profile_sha256"] == row["model_sha256"]
                and [t["protein_id"] for t in saved["targets"]] == source["proteins"], "prior mismatch")
        if not member:
            continue
        require(old.reference_counts(saved["targets"]) == sum(taxa[p] in references for p in source["proteins"])
                and all(taxa[t["protein_id"]] == t["taxon_id"] for t in saved["targets"]), "taxon drift")
        summary, = [s for s in (json.loads(raw["summary"]), json.loads(raw["first_panel"])) if acc in s["models"]]
        require(summary["plan_sha256"].encode() in blob("research/yeast-plant-pfam-panel.md"), "panel link")
        hit = summary["models"][acc]
        require(hit["lead_pairs"] == hit["recovered_pairs"] == len(source["proteins"])
                and not hit["missing_leads"], "panel counts")
        counts[key] = hit
    require(len(additions) == (5 if full else 1) and not older & additions, "catalogue delta")
    report = tally(selected, taxa, references, additions, flags, records)
    report.update(reference=context, public_traits=len(published), public_isa_rows=0,
                  private_isa_traits=len(counts),
                  added_models=len(additions), additions_outside_baseline=len(additions - selected.keys()),
                  private_isa_pairs=sum(r["isa_pairs"] for r in counts.values()),
                  private_isa_intervals=sum(r["isa_occurrences"] for r in counts.values()),
                  discovery_intervals=sum(r["discovery_alignments"] for r in counts.values()),
                  full_run=full, eligibility_decisions=0)
    if full:
        require(len(counts) == report["partition"]["catalogued"]["profiles"], "catalogue coverage")
        baseline = json.loads(raw["baseline"])["tiers"]
        for name, metrics in {"all": report["at_419"], **report["tiers_419"]}.items():
            require(all(baseline[name]["remaining"][k] == n for k, n in metrics.items()), "tier drift")
        # The earlier verified union includes control references. A gap remains
        # unresolved, never credited as clearance by the available hold sources.
        prior_union = older.union(*(v for k, v in flags.items() if k != "current_review"))
        report["prior_exclusion_gap"] = len(pool.keys() - prior_union) - prior["source_counts"]["after_exclusions"]
        require(report["prior_exclusion_gap"] >= 0, "prior exclusions disagree")
    else:
        base = report["at_419"]
        result = dict(reference=context, rows_checked=base["profiles"], historical_members=int(member),
                      prior_lead_pairs=base["lead_pairs"], reference_pairs=base["reference_pairs"],
                      previous_catalogue=int(older_hit), added_catalogue=report["partition"]["catalogued"]["profiles"],
                      public_isa_rows=public, hold_union=report["covered_with_flags"]["profiles"],
                      disposition=old.partition(member, control in additions, {}, report["canonical_examples"]))
        result.update({k: report[k] for k in ("private_isa_pairs", "private_isa_intervals", "discovery_intervals",
                                             "changed_traits", "canonical_examples", "full_run", "eligibility_decisions")})
        require(result == json.loads(raw["accepted"])["result"] and result["reference_pairs"] == 1
                and report["at_424"]["profiles"] == report["at_424"]["lead_pairs"] == 0, "control changed")
        report["prior_accounting"] = result
    return report


def readback(lane, plan_sha, control_sha, accepted, repeat):
    data = pinned(lane / "control2.json", control_sha)
    control = json.loads(data)
    result = control["result"]
    require(result["at_419"] == dict(profiles=1, lead_pairs=3, distinct_proteins=3, reference_pairs=1)
            and not any(result["at_424"].values()) and result["partition"]["catalogued"] == result["at_419"]
            and not any(result["held_union"].values()), "stored subtraction changed")
    require(data == encoded(control) and control["plan_sha256"] == plan_sha
            and control["result"]["prior_accounting"] == json.loads(accepted)["result"]
            and control["result"]["full_run"] is False, "prior comparison")
    if repeat:
        require(pinned(lane / "repeat2.json", control_sha) == data, "repeat mismatch")
    return dict(plan_sha256=plan_sha, control_sha256=control_sha, prior_sha256=CONTROL1,
                identical_repeat=repeat, prior_accounting_equal=True, verified_rows=1)


def run(mode, plan_sha=None, control_sha=None):
    require(mode in {"plan", "control", "verify", "compare", "full"}, "scope")
    raw, plan = prepare()
    if mode == "plan":
        require(not plan_sha and not control_sha, "plan flags")
        return plan
    require(pinned(LANE / "plan2.json", plan_sha) == encoded(plan), "plan drift")
    if mode == "control":
        require(not control_sha, "unexpected receipt")
        return dict(plan_sha256=plan_sha, result=account(raw))
    check = readback(LANE, plan_sha, control_sha, raw["accepted"], mode != "verify")
    if mode != "full":
        return check
    pinned(LANE / "compare2.json", sha(encoded(check)))
    return dict(verified_control=check, result=account(raw, full=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "control", "verify", "compare", "full"))
    parser.add_argument("--plan-sha256")
    parser.add_argument("--control-sha256")
    args = parser.parse_args()
    try:
        sys.stdout.buffer.write(encoded(run(args.mode, args.plan_sha256, args.control_sha256)))
    except (ValueError, OSError, KeyError, TypeError, IndexError, subprocess.SubprocessError, yaml.YAMLError, csv.Error):
        raise SystemExit("Inventory stopped at the frozen metadata or receipt gate.") from None
