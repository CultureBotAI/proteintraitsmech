"""PTM #1973, 2026-12-29. Private InterPro name diagnostics on frozen metadata.

Use Python -B with --dry-run, the pinned priority JSON, prior receipt directory
and queue pins. Run plan, control with the plan hash, then repeat with both
hashes. Author private notes.json, run manual and manual-repeat. A separately
released full run verifies both controls. Private JSON only, no record updates.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace

import triage_registry_leads_1971 as audit

ROOT = audit.inventory.ROOT
selector = audit.selector
require = audit.require
encode = audit.inventory.encoded
LIMIT = 60


def digest(raw):
    return sha256(raw).hexdigest()


def read(path, pin=None):
    require(path == path.resolve() and path.is_file() and path.stat().st_nlink == 1,
            "missing or aliased file")
    raw = path.read_bytes()
    require(raw and (pin is None or digest(raw) == pin), "file pin drift")
    return raw


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", "--no-replace-objects", *args],
                                   cwd=ROOT).decode().strip()


def guard(args):
    require(Path.cwd() == ROOT and sys.dont_write_bytecode and
            all(os.environ.get(k) == v for k, v in
                [("GIT_NO_LAZY_FETCH", "1"), ("GIT_NO_REPLACE_OBJECTS", "1"),
                 ("GIT_OPTIONAL_LOCKS", "0")]), "offline checkout and -B required")
    require(git("branch", "--show-current") == args.branch and git("rev-parse", "HEAD") == args.base
            and git("rev-parse", "HEAD^{tree}") == args.tree, "queue drift")
    for flags in ([], ["--cached"]):
        require(not git("diff", "--no-ext-diff", "--no-textconv", *flags, "--name-only", args.base),
                "tracked drift")
    return digest(read(Path(__file__).resolve()))


def scope(order, count=LIMIT):
    slots = order[:count]
    both = [r for r in order if r["source"] == "InterPro" and r["taxa"] == 2]
    require(slots == both and len(slots) == len({r["trait_id"] for r in slots}) == count
            and all(r["route"] == "vocabulary" and type(r["support"]) is int
                    and r["support"] >= 2 for r in slots)
            and slots == sorted(slots, key=lambda r: (-r["support"], r["trait_id"])),
            "frozen prefix drift")
    return slots


def prepare(args):
    code = guard(args)
    report = json.loads(read(args.frozen, args.sha256))
    require(report["metadata_only"] is True and report["base"] == audit.BASE
            and report["helper"] == digest(read(Path(audit.__file__).resolve()))
            and report["plan"] == audit.inventory.PLAN, "priority provenance drift")
    directory = args.prior / "preflight/plan"
    plan = json.loads(read(directory / "plan.json", report["plan"]))
    files = {name: read(directory / name, pin) for name, pin in plan["files"].items()}
    prior = json.loads(files["proposal.json"])
    index_pin = plan["index_sha256"]["full.json"]
    index = json.loads(read(args.prior / "inventory/full.json", index_pin))
    require(index["base"] == plan["base"] and index["stage"] == "full" and index["inventory_only"]
            and len(index["rows"]) == plan["registry_gaps"] and
            len(prior) == plan["visits"] == report["replayed"], "prior scope drift")
    # The pinned upstream audit certified unbound paths against these same two trees.
    # The exact audited ID, path and blob are retained from its pinned inventory.
    for rev, folder in ((audit.BASE, "traits"), (audit.BASE, "grounding"), (plan["base"], "grounding")):
        require(git("rev-parse", f"{rev}:data/{folder}") ==
                git("rev-parse", f"{args.base}:data/{folder}"), "frozen tree drift")
    registry = ROOT / selector.q.REGISTRY
    require(registry.resolve() == registry and registry.is_file()
            and git("hash-object", "--no-filters", str(registry)) ==
            git("rev-parse", f"{args.base}:{selector.q.REGISTRY}"), "registry object drift")
    with registry.open("rb") as stream:
        require(sha256_file(stream) == index["registry_sha256"] == plan["sources"]["registry"],
                "registry pin drift")
    closed = set(files["excluded-traits.txt"].decode().splitlines())
    avoid = set(files["avoided-carriers.txt"].decode().splitlines())
    require(len(closed) == plan["history"]["closed_traits"]
            and len(avoid) == plan["history"]["all_avoided_carriers"]
            and all(set(files[k].decode().splitlines()) <= avoid for k in
                    ("reserved-pfam.txt", "historical-carriers.txt", "held-carriers.txt")),
            "incomplete closure")
    closed.update(r["trait_id"] for r in prior)
    avoid.update(r["protein_id"] for r in prior)
    limits = SimpleNamespace(closed=closed, avoid=avoid, paths={r["record_path"] for r in prior})
    slots = scope(report["vocabulary_order"])
    ids = {r["trait_id"] for r in slots}
    rows = [r for r in index["rows"] if r["trait_id"] in ids]
    require(len(rows) == len(ids) == len({r["trait_id"] for r in rows})
            and not ids & closed and not any(r["path"] in limits.paths for r in rows),
            "missing, repeated or reserved slot")
    dry = dict(stage="plan", metadata_only=True, base=args.base, tree=args.tree, branch=args.branch,
               helper=code, frozen=args.sha256, audit=report["helper"], preflight=report["plan"],
               inventory=index_pin, registry=index["registry_sha256"], reserved_traits=len(closed),
               reserved_carriers=len(avoid), slots=slots, examined=0, substitutions=False, writes=0)
    return dry, {r["trait_id"]: r for r in rows}, limits, registry


def sha256_file(stream):
    h = sha256()
    for block in iter(lambda: stream.read(1 << 20), b""):
        h.update(block)
    return h.hexdigest()


def metadata(path, wanted):
    """Project only the allowlisted name metadata for this slot, without exposing raw rows."""
    query = ('select($ids[0][.protein_id]) | '
             '{protein_id,protein_label,reviewed,taxon_id,uniprot_release,line:input_line_number}')
    raw = subprocess.check_output(["jq", "-c", "--slurpfile", "ids", "/dev/stdin", query, str(path)],
                                  input=json.dumps(dict.fromkeys(wanted, True)).encode(), cwd=ROOT)
    rows = [json.loads(s) for s in raw.splitlines()]
    refs = {r["protein_id"]: r for r in rows}
    require(len(rows) == len(refs) and set(refs) == wanted, "missing or duplicate reference")
    return refs


def explain(slot, row, limits, refs):
    leads = list(audit.remaining([row], refs, limits, []))
    require(len(leads) == 1 and audit.evaluate(row, leads[0][1], refs) == slot, "routing drift")
    choices = []
    for pid, number in sorted(leads[0][1].items()):
        if not re.fullmatch(r"UniProtKB:[A-Z0-9]+", pid) or audit.name_group(refs[pid]) != "unmatched":
            continue
        ref = refs[pid]
        label, taxon = ref["protein_label"], ref["taxon_id"]
        earlier = [name for name, pattern in selector.old.PATTERNS
                   if (name != "photosynthesis" or taxon == selector.d.TAXA[1])
                   and not pattern.search(label)]
        misses = [n for n, pattern in enumerate(selector.PATTERNS, 1)
                  if not re.search(pattern, label, re.I)]
        require(len(misses) == len(selector.PATTERNS), "name priority drift")
        choices.append(dict(protein_id=pid, example=number, taxon=taxon, registry_line=ref["line"],
                            label=label, current_misses=misses, applicable_earlier_misses=earlier))
    require(len(choices) == slot["support"] and {c["taxon"] for c in choices} == audit.inventory.TAXA,
            "support or taxon drift")
    return dict(slot=slot, choices=choices, inventory_blob=row["blob"],
                category=audit.IP_PATH.fullmatch(row["path"])[1], category_basis="inventory path",
                reason="No applicable current or earlier expression matched the screened names.",
                suggestion="Compare the recorded wording manually. Retain the existing exclusion.")


def manual_counts(rows, notes):
    """Check authored comparisons. Count supplied judgments without deriving any."""
    require(len(rows) == len(notes) > 0, "incomplete review")
    counts, uses, mixed = Counter(), Counter(), []
    for row, note in zip(rows, notes, strict=True):
        category, rank = row["category"], row["rank"]
        require((note["rank"], note["trait_id"], note["category"]) ==
                (rank, row["slot"]["trait_id"], category) and note["rationale"].strip()
                and note["recommendation"].strip(), "manual target or rationale drift")
        reasons = set()
        for choice, item in zip(row["choices"], note["judgments"], strict=True):
            require(all(item[k] == choice[k] for k in ("protein_id", "taxon", "label")),
                    "manual choice changed")
            reason, family = item["reason"], item["family"]
            require(reason in ("wording_variant", "different_category", "ambiguous_defer")
                    and (type(family) is int and 1 <= family <= len(selector.PATTERNS)
                         if reason == "wording_variant" else family is None), "invalid reason")
            checks = item["comparisons"]
            require(isinstance(checks, list) and len(checks) == len(selector.PATTERNS)
                    and all(isinstance(s, str) and s.strip() for s in checks)
                    and item["basis"].strip(), "missing family comparison")
            counts[category, choice["taxon"], reason] += 1
            uses[choice["protein_id"]] += 1
            reasons.add(reason)
        if len(reasons) > 1:
            mixed.append(rank)
    return dict(traits=len(rows), choices=sum(uses.values()), distinct_proteins=len(uses),
                repeated={k: n for k, n in uses.items() if n > 1}, mixed_ranks=mixed,
                by_category_taxon_reason=[dict(category=k[0], taxon=k[1], reason=k[2], count=n)
                                          for k, n in sorted(counts.items())])


def review(slots, visit, plan_pin, stage, saved=None, notes=None, manual=None):
    def one(rank):
        return dict(rank=rank, **visit(slots[rank - 1]))

    rows = [one(1)]
    control = dict(stage="control", plan_sha256=plan_pin, metadata_only=True, writes=0,
                   examined=1, pending=len(slots) - 1, rows=rows[:])
    raw = encode(control)
    if stage == "control":
        return raw
    require(raw == saved, "first control differs")
    if stage == "repeat":
        return raw
    require(notes and stage in ("manual", "manual-repeat", "full"), "manual control required")
    doc = json.loads(notes)
    require(doc["diagnostic_sha256"] == digest(raw) and doc["reviewer_kind"] == "AI manual review"
            and doc["human_decision"] is False, "wrong review provenance")
    checked = encode(dict(stage="manual", notes_sha256=digest(notes), review=doc,
                          counts=manual_counts(rows, doc["rows"]), plan_sha256=plan_pin,
                          metadata_only=True, writes=0, pending=len(slots) - 1))
    if stage == "manual":
        return checked
    require(manual == checked, "manual readback drift")
    if stage == "manual-repeat":
        return checked
    rows.extend(one(n) for n in range(2, len(slots) + 1))
    return encode(dict(control, stage="full", rows=rows, examined=len(rows), pending=0,
                       control_sha256=digest(raw), manual_sha256=digest(checked)))


def run(args):
    stage, out = args.stage, args.out
    writing_notes = stage in ("manual", "manual-repeat", "full")
    require(out == out.resolve() and out.parent == ROOT.parent and out != ROOT
            and bool(args.plan_sha256) == (stage != "plan")
            and bool(args.control_sha256) == (stage not in ("plan", "control"))
            and bool(args.notes_sha256) == writing_notes
            and bool(args.manual_sha256) == (stage in ("manual-repeat", "full")), "wrong path or pins")
    dry, rows, limits, registry = prepare(args)
    raw = encode(dry)
    if stage == "plan":
        out.mkdir(mode=0o700)
    else:
        require(read(out / "plan.json", args.plan_sha256) == raw, "plan drift")
        saved = read(out / "control.json", args.control_sha256) if args.control_sha256 else None
        if writing_notes:
            require(read(out / "repeat.json", args.control_sha256) == saved, "repeat drift")
        notes = read(out / "notes.json", args.notes_sha256) if writing_notes else None
        manual = read(out / "manual.json", args.manual_sha256) if args.manual_sha256 else None
        if stage == "full":
            require(read(out / "manual-repeat.json", args.manual_sha256) == manual, "manual drift")

        def visit(slot):
            row = rows[slot["trait_id"]]
            wanted = {m["protein_id"] for m in row["matches"]
                      if m["profile"] is True and m["stored"] is True} - limits.avoid
            return explain(slot, row, limits, metadata(registry, wanted))

        raw = review(dry["slots"], visit, args.plan_sha256, stage, saved, notes, manual)
    require(guard(args) == dry["helper"], "code drift")
    target = out / (stage + ".json")
    with target.open("xb") as handle:
        handle.write(raw)
    require(read(target) == raw, "readback drift")
    print(target.name, digest(raw))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("stage", choices=("plan", "control", "repeat", "manual", "manual-repeat", "full"))
    parser.add_argument("--dry-run", required=True, action="store_true")
    for key in ("prior", "frozen", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    for key in ("base", "branch", "tree", "sha256"):
        parser.add_argument("--" + key, required=True)
    for key in ("plan", "control", "notes", "manual"):
        parser.add_argument("--" + key + "-sha256")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
