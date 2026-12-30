"""PTM M5 #1987, 2026-12-30. Reconcile only #1985's frozen single-reference metadata.

Run offline with Python -B in the isolated inventory checkout. Supply --archive
(the archived #1985 inventory directory with its original sibling layout).
Save plan, control, repeat and separately authorized full JSON on private stdout.
Only census keys and ledger membership are joined for scope. No live selector,
model, sequence, text classification, biological review or eligibility decisions.
"""
import argparse
from collections import Counter
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import yaml

import m5_pfam_inventory_1981 as old
import m5_pfam_inventory_totals_1981 as prior
from m5_pfam_inventory_1981 import LANE, ROOT, encoded, git, pinned, require, sha

BASE = "3c17229e591f6ec8beaf43ab8633ade45e6719e7"
TREE = "69597330700ff96808520743bd8a614276017f61"
BRANCH = "m5/isa-reference-metadata-after-1987"
FILES = ("scripts/adhoc/m5_pfam_reference_metadata_1987.py", "tests/test_m5_pfam_reference_metadata_1987.py")
PLAN = "d7d9cc2eecbf78aac8d896f76932b25fa1293161c408fda915274049cc9f2197"
FULL = "f2cd50222657e3e4498d3bd7d111b6d3a9a33e5584bbaebdd2547e7290bb4ddd"
QA = "f8045bcb34bf48e2c63d8876d4efae3a0d6d9dac41b0b715402fe53520eb91ed"
VOCAB = "062ab713e2c67e1bb8788112fc6b45c9731681fd9efab0a4957fd004297a4562"
GROUPS = ("animals", "plants", "yeasts")
SCHEMA = "src/proteintraitsmech/schema/isa_occurrence.yaml"
SPECIES = "scripts/adhoc/select_pfam_species_pairs.py"


def guard():
    require(sys.dont_write_bytecode and Path.cwd() == ROOT and Path(__file__).absolute() == ROOT / FILES[0]
            and os.getenv("GIT_NO_LAZY_FETCH") == os.getenv("GIT_NO_REPLACE_OBJECTS") == "1"
            and os.getenv("GIT_OPTIONAL_LOCKS") == "0"
            and git("rev-parse", "HEAD", "HEAD^{tree}", "--show-toplevel").decode().splitlines()
            == [BASE, TREE, str(ROOT)] and git("branch", "--show-current").decode().strip() == BRANCH,
            "checkout drift")
    require(not git("diff", "--no-ext-diff", "--no-textconv", "--name-only", BASE)
            and not git("diff", "--cached", "--name-only", BASE)
            and set(git("ls-files", "--others").decode().splitlines()) == set(FILES), "unexpected changes")
    for module in (old, prior):
        path = Path(module.__file__)
        require(path.read_bytes() == old.blob(path.relative_to(ROOT), BASE), "inventory code drift")
    return {f: sha((ROOT / f).read_bytes()) for f in FILES}


def archives(folder):
    plan = json.loads(pinned(folder / "plan2.json", PLAN))
    raw = pinned(folder / "full.json", FULL)
    require(raw == pinned(folder / "full-repeat.json", FULL)
            and FULL.encode() in pinned(folder.parent / "lead/inventory-qa.md", QA), "archive drift")
    receipt = json.loads(raw)
    verified = receipt["verified_control"]
    require(verified["plan_sha256"] == PLAN and verified["identical_repeat"] is True
            and pinned(folder / "control2.json", verified["control_sha256"])
            == pinned(folder / "repeat2.json", verified["control_sha256"])
            and (plan["base"], plan["tree"]) == (old.BASE, old.TREE), "prior control drift")
    root = folder.parents[1]
    pins = {**old.PINS, **prior.EXTRA}
    needed = ("census", "manifest", "ledger", "registry", "reservation", "decisions", "decision",
              "review", "first", "second", "reserved", "shortlist", "priorities")
    data = {k: pinned(root / pins[k][0], plan["inputs"][k]) for k in needed}
    panel = json.loads(data["manifest"])
    require(all(pins[k][1] == plan["inputs"][k] for k in needed)
            and panel["release"] == "2026_04" and panel["sha256"]["accessions.tsv"] == sha(data["ledger"])
            and panel["license"], "metadata binding")
    vocab = root / "review-after-1973-20261229/vocabulary/assessments"
    data["vocabulary"] = pinned(vocab / "full.json", VOCAB)
    require(data["vocabulary"] == pinned(vocab / "repeat.json", VOCAB), "reservation drift")
    return data, receipt["result"]


def catalogue():
    # Prove the historical static tables and definitions are the current ones.
    require(not git("diff", "--no-ext-diff", "--no-textconv", "--name-only", old.BASE, BASE, "--",
                    prior.METHOD, SCHEMA, "data/methods", SPECIES, "scripts/adhoc/select_all_taxa_pfam.py",
                    "scripts/adhoc/audit_pfam_isa_coverage.py"), "catalogue inputs changed")
    table = old.blob(old.ADDED, BASE)
    anchor = old.reviewed_row(table)["model_accession"].split(".")[0]
    context, _, _ = old.catalogue(anchor)
    older, public = prior.catalogues()
    catalogued = older | {r["model_accession"].split(".")[0] for r in prior.rows(table)}
    enum = yaml.safe_load(old.blob(SCHEMA, BASE))["enums"]["PfamPilotTrait"]["permissible_values"]
    require(len(catalogued) == 424 and public <= catalogued
            and {"Pfam:" + key for key in catalogued} == set(enum), "catalogue mismatch")
    return catalogued, context, anchor


def reference_groups():
    # Read only the static group declarations, never import a selector.
    header = old.blob(SPECIES, BASE).decode().split("def lead_taxa", 1)[0]
    groups = {}
    for name in GROUPS:
        line, = [s for s in header.splitlines() if s.strip().startswith(f'"{name}":')]
        taxa = set(re.findall(r"NCBITaxon:\d+", line))
        if "PAIR" in line:
            taxa |= old.literal(SPECIES, "PAIR")
        require(not groups.keys() & taxa, "overlapping reference taxa")
        groups.update(dict.fromkeys(taxa, name))
    require(len(groups) == 13 and set(groups.values()) == set(GROUPS), "reference definition drift")
    return groups


def carrier_sets(raw):
    choices = json.loads(raw["priorities"])["private_review_order"]
    pfam = [r for r in choices if r["source"] == "Pfam"]
    notes = json.loads(raw["vocabulary"])["rows"]
    require(len(pfam) == 55 and len(notes) == 60, "parallel scope drift")
    sets = {"pfam_" + name: {o[0] for r in pfam if r["name"] == name for o in r["options"]}
            for name in ("current", "earlier")}
    sets["interpro"] = {j["protein_id"] for r in notes for j in r["judgments"]}
    require([len(sets[k]) for k in ("pfam_current", "pfam_earlier", "interpro")] == [32, 20, 96],
            "parallel carriers changed")
    sets["registry"] = {r["protein_id"] for r in json.loads(raw["registry"])["rows"]}
    for name in ("first", "second", "reserved", "shortlist"):
        sets[name] = {r["protein_id"] for r in prior.rows(raw[name])}
    return sets, {r["trait_id"].removeprefix("Pfam:") for r in pfam}


def membership(pool, catalogue_keys, reserved, ledger, groups):
    """Project the archived key/lead relation only. Do not open other trait records."""
    multi = {k: r["proteins"] for k, r in pool.items()
             if k not in catalogue_keys and len(set(r["proteins"])) >= 2}
    wanted = {p.encode() for ids in multi.values() for p in ids}
    taxa, lines = {}, {}
    for n, line in enumerate(io.BytesIO(ledger), 1):
        if line.partition(b"\t")[0] not in wanted:
            continue
        pid, _, taxon, _ = line.split(b"\t", 3)
        key = pid.decode()
        require(key not in taxa, "duplicate accession metadata")
        taxa[key], lines[key] = taxon.decode(), (n, line)
    require(len(taxa) == len(wanted), "incomplete ledger join")
    one = {k: ids for k, ids in multi.items() if sum(taxa[p] in groups for p in set(ids)) == 1}
    scope = {k: ids for k, ids in one.items() if k not in reserved}
    other = {p for k, ids in multi.items() if k not in scope for p in ids}
    counts = Counter(p for ids in scope.values() for p in ids)
    gross = dict(profiles=len(one), lead_pairs=sum(map(len, one.values())),
                 distinct_proteins=len({p for ids in one.values() for p in ids}), reference_pairs=len(one))
    return scope, {p: lines[p] for p in counts}, counts, other, gross


def prepare(folder):
    code = guard()
    raw, report = archives(folder)
    keys, context, anchor = catalogue()
    census = json.loads(raw["census"])
    require(not census["only"] and census["panel_sha256"] == old.MANIFEST_SHA
            and census["revision"] == old.literal("scripts/adhoc/select_all_taxa_pfam.py", "BASE")
            and census["archive_sha256"] == old.literal("scripts/adhoc/run_pfam_enolase_control.py", "PFAM_SHA256")
            and census["dat_sha256"] == old.literal("scripts/adhoc/select_plant_pfam.py", "DAT")
            and context == report["reference"], "prior catalogue or provenance changed")
    flags = prior.reservations(raw, census, anchor)
    held = set().union(*flags.values())
    groups = reference_groups()
    pool = census["candidates"]
    scope, lines, counts, others, gross = membership(pool, keys, held, raw["ledger"], groups)
    sets, parallel = carrier_sets(raw)
    sets["outside_slice"] = others
    require(gross == report["tiers_424"]["one_reference"] and len(scope) == 57 and gross["profiles"] - len(scope) == 1
            and len(scope) == report["partition"]["unresolved"]["reference_pairs"]
            and gross["lead_pairs"] - sum(counts.values()) == 2 and sum(counts.values()) == 249 and list(scope) == sorted(scope)
            and not scope.keys() & (held | keys | parallel | census["excluded"].keys())
            and len({pool[k]["path"] for k in scope}) == len(scope), "frozen scope mismatch")
    plan = dict(base=BASE, tree=TREE, code=code, archive_plan=PLAN, archive_full=FULL, archive_qa=QA,
                inputs={k: sha(v) for k, v in raw.items()}, catalogue=context, before_reservations=gross,
                profiles=len(scope), lead_pairs=sum(counts.values()), distinct_leads=len(counts),
                shared_leads=sum(n > 1 for n in counts.values()), reference_pairs=len(scope),
                intersections={k: len(counts.keys() & ids) for k, ids in sets.items()},
                membership_sha256=sha(encoded(list(scope.items()))), control_rank=1, evaluated=0)
    return plan, {k: pool[k] for k in scope}, (lines, groups, counts, sets)


def complete(pid, line):
    key, rep, taxon, db, ver, fragment, length, digest, files, _ = line.decode().rstrip("\n").split("\t")
    return bool(pid == key == rep and re.fullmatch(r"UniProtKB:[A-Z0-9]+", pid)
                and re.fullmatch(r"NCBITaxon:[1-9][0-9]*", taxon) and db == "sp" and fragment == "0"
                and "uniprot_sprot.fasta.gz" in files.split(",") and re.fullmatch("[a-f0-9]{64}", digest)
                and ver.isdigit() and int(ver) > 0 and length.isdigit() and int(length) > 0)


def unit(rank, key, row, context):
    """Same bounded metadata checks for the singleton and every subsequent position."""
    lines, groups, counts, sets = context
    path, ids = row["path"], row["proteins"]
    match = re.fullmatch(r"data/traits/sequence/(family|domain)/pfam/[^/]+-(pf[0-9]{5})\.yaml", path)
    require(match and match[2].upper() == key and len(ids) >= 2 and ids == sorted(set(ids)), "identity drift")
    raw = old.blob(path, BASE)
    require(raw == old.blob(path, old.BASE) and sha(raw) == row["sha256"], "record changed")
    record = yaml.safe_load(raw)
    require(record["identifier"] == "Pfam:" + key and record["trait_axis"] == "SEQUENCE"
            and record["trait_category"] == "SEQ_" + match[1].upper()
            and record.get("canonical_examples", []) == [], "record identity or example drift")
    names = [s["synonym_text"] for s in record.get("synonyms", []) if s["synonym_type"] == "EXACT_SYNONYM"]
    issues = []
    if not re.fullmatch(key + r"\.[1-9][0-9]*", row.get("model") or ""):
        issues.append("version_metadata")
    if not (row.get("name") and row["name"] in names and names == row.get("names") and record["label"] == row.get("label")):
        issues.append("archive_mapping")
    if record.get("definition_source") != "Pfam" or not record.get("license"):
        issues.append("record_provenance")
    metadata = [lines[p][1] for p in ids]
    missing = sum(not complete(p, line) for p, line in zip(ids, metadata, strict=True))
    if missing:
        issues.append("ledger_metadata")
    taxa = [line.split(b"\t", 3)[2].decode() for line in metadata]
    ref, = [p for p, t in zip(ids, taxa, strict=True) if t in groups]
    hits = {name: len(set(ids) & carriers) for name, carriers in sets.items()}
    return dict(rank=rank, path=path, record_sha256=sha(raw), source_sha256=sha(encoded(row)),
                ledger_lines=[lines[p][0] for p in ids], ledger_sha256=sha(b"".join(metadata)),
                category=match[1], group=groups[taxa[ids.index(ref)]], lead_pairs=len(ids), reference_pairs=1,
                metadata_gaps=issues, incomplete_leads=missing, canonical_examples=0,
                shared_lead_pairs=sum(counts[p] > 1 for p in ids), shared_reference=counts[ref] > 1,
                intersections=hits, reference_overlap=sorted(k for k, members in sets.items() if ref in members),
                disposition="deferred")


def summary(rows, scope):
    def totals(part):
        counts = Counter(p for r in part for p in scope[r["path"]])
        return dict(profiles=len(part), lead_pairs=sum(counts.values()), distinct_leads=len(counts),
                    reference_pairs=sum(r["reference_pairs"] for r in part),
                    empty=sum(r["canonical_examples"] == 0 for r in part),
                    complete=sum(not r["metadata_gaps"] for r in part),
                    gaps=dict(Counter(g for r in part for g in r["metadata_gaps"])),
                    shared_lead_profiles=sum(r["shared_lead_pairs"] > 0 for r in part),
                    shared_reference_profiles=sum(r["shared_reference"] for r in part),
                    intersection_profiles=sum(any(r["intersections"].values()) for r in part),
                    intersection_reasons=dict(Counter(k for r in part for k, n in r["intersections"].items() if n)),
                    deferred=sum(r["disposition"] == "deferred" for r in part))

    return dict(total=totals(rows), groups={k: totals([r for r in rows if r["group"] == k]) for k in GROUPS})


def receipt(plan_sha, pool, context, approved=None):
    iterator = iter(pool.items())
    first = unit(1, *next(iterator), context)
    rows = [first]
    control = dict(plan_sha256=plan_sha, rows=[first], evaluated=1, eligibility_decisions=0)
    if approved is None:
        return control
    require(encoded(control) == approved, "control no longer reproducible")
    rows.extend(unit(i, key, row, context) for i, (key, row) in enumerate(iterator, 2))
    report = summary(rows, {r["path"]: r["proteins"] for r in pool.values()})
    total = report["total"]
    require(total["profiles"] == total["reference_pairs"] == total["empty"] == total["deferred"] == len(pool)
            and total["lead_pairs"] == sum(len(r["proteins"]) for r in pool.values())
            and sum(r["profiles"] for r in report["groups"].values()) == len(pool), "accounting drift")
    return dict(plan_sha256=plan_sha, control_sha256=sha(approved), rows=rows, evaluated=len(rows),
                result=report, eligibility_decisions=0)


def run(args):
    plan, pool, context = prepare(args.archive)
    if args.stage == "plan":
        require(not args.plan_sha256 and not args.control_sha256 and not args.release_sha256, "unexpected pins")
        return plan
    require(pinned(LANE / "plan.json", args.plan_sha256) == encoded(plan), "plan drift")
    approved = None
    if args.stage == "full":
        approved = pinned(LANE / "control.json", args.control_sha256)
        require(approved == pinned(LANE / "repeat.json", args.control_sha256), "repeat drift")
        release = pinned(LANE.parent / "lead/inventory-control.md", args.release_sha256).decode()
        require(re.search(r"(?m)^\s*(?:#+\s+)?(?:\*\*)?PASS\b", release) and args.plan_sha256 in release
                and args.control_sha256 in release, "missing pinned independent release")
    else:
        require(args.stage == "control" and not args.control_sha256 and not args.release_sha256, "stage drift")
    result = receipt(args.plan_sha256, pool, context, approved)
    if approved is not None:
        result["release_sha256"] = args.release_sha256
    require(guard() == plan["code"], "checkout changed")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("stage", choices=("plan", "control", "full"))
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--control-sha256")
    parser.add_argument("--release-sha256")
    try:
        sys.stdout.buffer.write(encoded(run(parser.parse_args())))
    except (ValueError, KeyError, TypeError, IndexError, OSError, subprocess.SubprocessError, yaml.YAMLError):
        raise SystemExit("Stopped on inventory scope, input or receipt drift.") from None
