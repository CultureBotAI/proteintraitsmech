"""PTM #1973, 2026-12-29. Verify and count privately authored vocabulary decisions.

Offline Python -B. Check the pinned diagnostic and manual singleton with gate.
Full and repeat require that saved gate, both diagnostic runs, and two private
pipe-delimited files. names.psv uses one-based indices into sorted unique
protein IDs, exact label, decision, family or dash, basis and seven comparisons.
sets.psv uses rank, ordered indices, rationale and recommendation. Rank one is
copied verbatim from the approved control. Only private JSON receipts are saved.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path

import interpro_vocabulary_1973 as task

read, encode, digest, require = task.read, task.encode, task.digest, task.require


def singleton(folder, args):
    dry = json.loads(read(folder / "plan.json", args.plan_pin))
    require((dry["base"], dry["tree"], dry["branch"], dry["helper"]) ==
            (args.base, args.tree, args.branch, task.guard(args)), "wrong queue or helper")
    raw = read(folder / "control.json", args.diagnostic_pin)
    require(raw == read(folder / "repeat.json", args.diagnostic_pin), "diagnostic replay drift")
    first = json.loads(raw)
    manual = read(folder / "manual.json", args.manual_pin)
    require(manual == read(folder / "manual-repeat.json", args.manual_pin), "manual replay drift")
    saved = json.loads(manual)
    notes = json.loads(read(folder / "notes.json", saved["notes_sha256"]))
    require(saved["review"] == notes and notes["human_decision"] is False
            and notes["reviewer_kind"] == "AI manual review"
            and notes["diagnostic_sha256"] == args.diagnostic_pin
            and first["plan_sha256"] == saved["plan_sha256"] == args.plan_pin
            and len(first["rows"]) == 1 and first["rows"][0]["rank"] == 1
            and first["rows"][0]["slot"] == dry["slots"][0], "wrong singleton")
    counts = task.manual_counts(first["rows"], notes["rows"])
    require(counts == saved["counts"], "control counts differ")
    gate = encode(dict(helper=digest(read(Path(__file__).resolve())), plan=args.plan_pin,
                       diagnostic=args.diagnostic_pin, manual=args.manual_pin, counts=counts))
    return gate, dry, first["rows"][0], notes["rows"][0]


def decisions(rows, first, names, sets):
    """Only accept written decisions, with one ordered, explicit mapping per later set."""
    ids = sorted({c["protein_id"] for r in rows for c in r["choices"]})
    number = {pid: str(i) for i, pid in enumerate(ids, 1)}
    written, used = {}, set()
    for line in names.decode().splitlines():
        indices, label, reason, family, basis, *checks = line.split("|")
        for index in indices.split(","):
            require(index not in written, "duplicate decision")
            written[index] = dict(label=label, reason=reason, family=None if family == "-" else int(family),
                                  basis=basis, comparisons=checks)
    notes = [first]
    for row, line in zip(rows[1:], sets.decode().splitlines(), strict=True):
        rank, indices, why, recommendation = line.split("|")
        expected = [number[c["protein_id"]] for c in row["choices"]]
        require(rank == str(row["rank"]) and indices.split(",") == expected, "changed set or order")
        items = []
        for i, c in zip(expected, row["choices"], strict=True):
            require(i in written and written[i]["label"] == c["label"], "missing or changed label")
            items.append(dict(written[i], protein_id=c["protein_id"], taxon=c["taxon"]))
            used.add(i)
        notes.append(dict(rank=row["rank"], category=row["category"], trait_id=row["slot"]["trait_id"],
                          judgments=items, rationale=why, recommendation=recommendation))
    require(set(written) == used, "extra judgments")
    return notes


def summarize(rows, notes):
    counts = task.manual_counts(rows, notes)
    unique, groups, sets = {}, set(), Counter()
    for row in notes:
        reasons = set()
        for item in row["judgments"]:
            pid = item["protein_id"]
            value = item["taxon"], item["label"], item["reason"], item["family"]
            require(unique.setdefault(pid, value) == value, "inconsistent repeat")
            groups.add((row["category"], item["taxon"], item["reason"], pid))
            reasons.add(item["reason"])
        sets[row["category"], next(iter(reasons)) if len(reasons) == 1 else "mixed"] += 1
    strata = Counter((cat, taxon, reason) for cat, taxon, reason, _ in groups)
    overall = Counter((taxon, reason) for taxon, _, reason, _ in unique.values())
    return dict(counts, unique_by_taxon_reason=[
        dict(taxon=t, reason=r, count=n) for (t, r), n in sorted(overall.items())],
        unique_within_category=[dict(category=c, taxon=t, reason=r, count=n)
                                for (c, t, r), n in sorted(strata.items())],
        sets=[dict(category=c, reason=r, count=n) for (c, r), n in sorted(sets.items())])


def assemble(args, gate, dry, first, note):
    require(read(args.out / "gate.json", args.gate_pin) == gate, "singleton gate drift")
    raw = read(args.controls / "full.json", args.full_pin)
    require(read(args.replay / "full.json", args.full_pin) == raw
            and args.controls.resolve() != args.replay.resolve(), "full diagnostic replay drift")
    full = json.loads(raw)
    rows = full["rows"]
    require(full["stage"] == "full" and full["plan_sha256"] == args.plan_pin
            and full["control_sha256"] == args.diagnostic_pin and full["manual_sha256"] == args.manual_pin
            and rows[0] == first and [r["slot"] for r in rows] == dry["slots"]
            and [r["rank"] for r in rows] == list(range(1, task.LIMIT + 1)), "scope drift")
    notes = decisions(rows, note, read(args.out / "names.psv", args.names_pin),
                      read(args.out / "sets.psv", args.sets_pin))
    return encode(dict(gate=args.gate_pin, full=args.full_pin, names=args.names_pin, sets=args.sets_pin,
                       reviewer_kind="AI manual review", human_decision=False, metadata_only=True,
                       writes=0, counts=summarize(rows, notes), rows=notes))


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("stage", choices=("gate", "full", "repeat"))
    for key in ("controls", "replay", "out"):
        p.add_argument("--" + key, type=Path, required=True)
    for key in ("base", "tree", "branch", "plan-pin", "diagnostic-pin", "manual-pin"):
        p.add_argument("--" + key, required=True)
    for key in ("gate-pin", "full-pin", "names-pin", "sets-pin", "result-pin"):
        p.add_argument("--" + key)
    args = p.parse_args()
    require(args.out.resolve() == args.out and args.out.parent == task.ROOT.parent
            and args.out not in (task.ROOT, args.controls, args.replay)
            and bool(args.result_pin) == (args.stage == "repeat"), "wrong output or phase")
    state = singleton(args.controls, args)
    if args.stage == "gate":
        raw = state[0]
    else:
        require(all((args.gate_pin, args.full_pin, args.names_pin, args.sets_pin)), "missing pins")
        raw = assemble(args, *state)
    if args.stage == "repeat":
        require(read(args.out / "full.json", args.result_pin) == raw, "manual replay drift")
    require(singleton(args.controls, args) == state, "singleton changed")
    target = args.out / (args.stage + ".json")
    with target.open("xb") as handle:
        handle.write(raw)
    require(read(target) == raw, "readback drift")
    print(target.name, digest(raw))


if __name__ == "__main__":
    main()
