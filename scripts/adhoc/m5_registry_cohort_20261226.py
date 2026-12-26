"""PTM M5 registry cohort following #1886, 2026-12-26. Offline, read-only QA.

Inputs: original checkpoint, accepted decision digest, frozen role and identity
helpers, pinned Git objects, prior reservation tables, profile JSONL, reviewed DAT
and canonical FASTA. Outputs: private plans, TSVs, source/role evidence, verification,
qa.md and SHA256SUMS under registry/.temp/cohort, with the control in one/.
Use the project Python with -B and --dry-run. Run plan, run, verify with --limit 1
before the same stages with --limit 25. For additional trafficking candidates,
inspect the displayed archived FUNCTION block and enter a reasoned decision.
Verification replays saved decisions bound to evidence. No application path.
"""

import argparse
from collections import Counter
import csv
import io
import json
import os
from pathlib import Path
import re
import sys

import yaml

import m5_registry_discovery_20261226 as d
from m5_registry_discovery_20261226 import BASE, BRANCH, TAXA, check, digest, git, q

PRIVATE = q.ROOT.parent / ".temp"
DECISION = "1035b9ff3b1debf5487d5ec091c66f3eb8bdc72125392d5b27dd3cf7dcdff93a"
ORIGINALS = {
    "control.json": "058dbf0d9c9b61c2dd3fb4419abf2a4c903531a3f28db9397979d1958f6c7e02",
    "plan.json": "9237390222464b8fdbe4382e782231bd1a58fbd3cc888164b5bfd4102ea6bb8d",
    "holds.tsv": "2b7dcfae667d8f6efd0de922cbd99dfb18cc88cd0a6af66c7501f3254ca3523a",
    "proposal.md": "30da0032fab8d09e566087e63c57ac2c219e8521a904c7b85411975c97f908f9",
}
HELPER = "ee910ad761b8a3784698eec15c45edc006c2b064eb2b1dfde9f4518904b909d1"
HOLD_KEYS = ("taxon_id", "trait_id", "protein_id", "reason", "record_path", "record_sha256")
SAMPLE = ("CDD:cd05793", "UniProtKB:P38912")
LIMIT = 25


def persist(folder, name, raw, compare=False):
    path = folder / name
    if not compare:
        q.persist(path, raw)
    check(path.is_file() and not path.is_symlink() and raw and path.read_bytes() == raw,
          f"artifact drift: {path}")


def table(fields, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter="\t", lineterminator="\n")
    writer.writerow(fields)
    writer.writerows(rows)
    return buffer.getvalue().encode()


def check_base():
    check(git("rev-parse", "HEAD", "refs/heads/main").decode().splitlines() == [BASE, BASE]
          and git("branch", "--show-current").decode().strip() == BRANCH, "revision drift")
    check(not git("diff", "--name-only", BASE, "--", "scripts", "src", "data"), "tracked changes")
    check(d.file_hash(PRIVATE.parent.parent / "accept-registry.md") == DECISION, "decision drift")
    check(d.file_hash(Path(d.__file__)) == HELPER and q._MAX_CLASSIFICATIONS == 12, "helper drift")
    for name, sha in ORIGINALS.items():
        check(d.file_hash(PRIVATE / name) == sha, f"original drift: {name}")


def setup(args):
    check_base()
    work = args.work_root.resolve()
    traits, pairs = d.reservations(work)
    catalog = work / "registry-continuation-20261213/inputs/fasta-catalog.json"
    check(d.file_hash(catalog) == d.CATALOG, "catalog drift")
    obj = json.loads(catalog.read_bytes())
    paths = {"dat": work / "pfam-all-taxa-20261220/inputs/uniprot_sprot.dat.gz",
             "fasta": Path(obj["local_path"]), "profiles": args.profiles.resolve()}
    check(obj["object_sha256"] == q.HASHES["fasta"] and obj["size_bytes"] == paths["fasta"].stat().st_size,
          "canonical FASTA catalog mismatch")
    if args.stage == "plan":
        for key, path in paths.items():
            check(d.file_hash(path) == q.HASHES[key], f"archive drift: {key}")
    raw = git("cat-file", "blob", f"{BASE}:{q.REGISTRY}")
    check(digest(raw) == q.HASHES["registry"], "registry drift")
    # Reconstruct the accepted plan fields from the actual inputs, not its saved JSON.
    original = {"base": BASE, "branch": BRANCH, "dry_run": True, "limit": 1, "proposed_cap": LIMIT,
                "source_sha256": q.HASHES, "reservation_sha256": d.RESERVATIONS, "catalog_sha256": d.CATALOG,
                "inputs": {k: str(v) for k, v in paths.items()}, "registry": q.REGISTRY,
                "registry_blob": git("rev-parse", f"{BASE}:{q.REGISTRY}").decode().strip(),
                "reserved": {"distinct_traits": len(traits), "distinct_pairs": len(pairs),
                             "registry": 310, "registry_holds": 53, "interpro": 22, "pfam": 5}}
    check(digest(q.serialized(original)) == ORIGINALS["plan.json"], "frozen plan drift")
    env = {"launcher_sha256": d.file_hash(Path(__file__)), "role_helper_sha256": HELPER,
           "evidence_helper_sha256": d.file_hash(Path(q.__file__)), "decision_sha256": DECISION,
           "original_sha256": ORIGINALS, "python": sys.executable, "python_version": sys.version.split()[0],
           "work_root": str(work), "order": ["S288C", "Arabidopsis", "trait CURIE", "primary accession"]}
    plan = {**original, **env, "limit": args.limit, "one_carrier_per_trait": True}
    if args.limit == LIMIT:
        anchor = args.out / "one"
        one_plan = q.serialized({**plan, "limit": 1})
        persist(anchor, "plan.json", one_plan, True)
        verify_gate(anchor, one_plan)
        plan["verified_control_sha256"] = d.file_hash(anchor / "verified.json")
    return plan, original, paths, raw, traits, pairs


def verify_gate(folder, one_plan):
    verified = json.loads((folder / "verified.json").read_bytes())
    check(verified["plan_sha256"] == digest(one_plan) and verified["replay"] == "byte-identical"
          and verified["totals"]["pairs"] == verified["totals"]["traits"] == 1
          and verified["prefix"] == {"pairs": 420, "traits": 357, "skips": 33}, "control verification")
    for name in ("control.json", "holds.tsv", "candidates.tsv", "dry-run.json", "role-review.json"):
        actual = d.file_hash(folder / name)
        check(actual == verified["artifacts"][name], f"control receipt changed: {name}")
        if name in ORIGINALS:
            check(actual == ORIGINALS[name], "accepted control mismatch")
    check((folder / "SHA256SUMS").read_bytes() == manifest(folder, False), "control manifest mismatch")


class Reviews:
    """Bind decisions to reviewed protein and verbatim archived evidence."""
    def __init__(self, source=None):
        self.saved = json.loads(source.read_bytes()) if source else None
        self.used = {}

    def inspect(self, pid, proof, raw, name):
        if proof["field"] == "DE RecName" and not re.search(
                r"assembly|methyltransferase|kinase|inhibitor|binding protein|associated|chaperone",
                name, re.I):
            return True
        block = b"".join(raw.splitlines(keepends=True)[proof["start"]-1:proof["end"]])
        check(digest(block) == proof["lines_sha256"], f"role span drift: {pid}")
        evidence = {"name": name, "proof": proof, "dat_row_sha256": digest(raw)}
        if pid in self.used:
            decision = self.used[pid]
        elif self.saved is not None:
            decision = self.saved[pid]
        else:
            print(f"\n{pid} | {name}\n{block.decode().strip()}\nMatched: {proof['excerpt']}", flush=True)
            answer = input("Enter direct or hold followed by the evidence rationale: ").strip()
            status, _, why = answer.partition(" ")
            decision = {**evidence, "decision": status, "reason": why.strip()}
        check(all(decision[k] == v for k, v in evidence.items())
              and decision["decision"] in ("direct", "hold") and len(decision["reason"]) >= 10,
              f"invalid direct-role decision: {pid}")
        self.used[pid] = decision
        return decision["decision"] == "direct"

    def finish(self):
        check(self.saved is None or self.used == self.saved, "unused role decision")
        return q.serialized(self.used)


def original_receipt(original, row, detail, skips, seen):
    """Render the archived control format with its actual, unchanged evidence helper."""
    prefix = {"pairs": len(seen), "traits": len({t for t, _ in seen}), "skips": len(skips)}
    check(prefix == {"pairs": 420, "traits": 357, "skips": 33} and q.pair(row) == SAMPLE,
          "control prefix mismatch")
    payload = q.serialized({**original, "helper_sha256": HELPER, "rows": [row], "selection": detail,
                            "counts": {"traits": 1, "proteins": 1, "pairs": 1, "projected_gain": 1,
                                       "installed_gain": 0, "new_qualifications": 0, "coordinate_claims": 0}})
    check(digest(payload) == ORIGINALS["control.json"] and
          digest(table(HOLD_KEYS, skips)) == ORIGINALS["holds.tsv"], "control or skips drift")
    return payload, prefix


def selection(plan, original, paths, registry_blob, excluded, reserved, reviews):
    registry, lines = {}, {}
    for n, line in enumerate(io.BytesIO(registry_blob), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in registry and not q.validate_protein_reference(ref, path=Path(q.REGISTRY), line=n),
              "invalid unique registry reference")
        registry[pid], lines[pid] = ref, (n, digest(line))
    profiles, links = d.read_profiles(paths["profiles"], registry)
    facts, bound, manifests = d.qualification()
    lookup = d.locations()
    reserved_hits = {t for _, t in links if t in excluded}
    overlap = {(t, p) for (_, t), ids in links.items() for p in ids if (t, p) in reserved}
    reserved_proteins = {p for _, p in reserved}
    seen, selected, roles = set(), set(), {}
    rows, skips, counts, tiers = [], [], Counter(), Counter()
    control = prefix = None

    def detail():
        return {"ordering": ["S288C", "Arabidopsis", "trait_id", "primary_accession"],
                "tier": taxon, "ordered_unreserved_pairs_visited": len(seen), "prior_skips": len(skips),
                "prefix_counts": dict(counts), "reserved_traits_in_join": len(reserved_hits),
                "reserved_pairs_in_join": len(overlap), "selected_overlap": 0, "manifests": manifests}

    for tier, taxon in enumerate(TAXA):
        wanted = {p for (i, t), ids in links.items() if i == tier and t not in excluded
                  and t not in selected for p in ids}
        if not wanted:
            continue
        dat, fasta = q.dat_index(paths["dat"], wanted), q.fasta_index(paths["fasta"], wanted)
        source = registry, lines, profiles, dat, fasta
        for i, trait in sorted(links):
            if i != tier or trait in excluded or trait in selected:
                continue
            doc = None
            for pid in sorted(links[i, trait]):
                check((trait, pid) not in reserved and (trait, pid) not in seen, "overlap or duplicate")
                seen.add((trait, pid))
                tiers[taxon] += 1
                if pid not in roles:
                    roles[pid] = d.role(dat[pid])
                proof, reason = roles[pid]
                if not proof:
                    counts[reason] += 1
                    continue
                if doc is None:
                    db, local = trait.lower().split(":")
                    options = lookup[db, local]
                    check(len(options) == 1, f"ambiguous or missing path: {trait}")
                    path, = options
                    raw = git("cat-file", "blob", f"{BASE}:{path}")
                    doc = yaml.safe_load(raw)
                    check(doc["identifier"] == trait and doc["trait_axis"] == "SEQUENCE", "record drift")
                    counts["ordered_traits_opened"] += 1
                if d.EXCLUDE.search(doc["label"]) or d.EXCLUDE.search(path):
                    counts["excluded_record_subject"] += 1
                    continue
                examples = doc.get("canonical_examples") or []
                matches = [j for j, e in enumerate(examples) if e["protein_id"] == pid]
                if len(matches) != 1:
                    reason = "no_unique_existing_example"
                else:
                    j, = matches
                    ex = examples[j]
                    prior = d.coverage(doc, path, registry)
                    reasons = []
                    if prior["strict"]:
                        reasons.append("already_strict")
                    if prior["qualified"] or trait in facts or path in bound:
                        reasons.append("qualified_or_bound")
                    if (ex.get("source") != "SWISSPROT_PROFILE" or ex.get("taxon_id") != taxon
                            or ex.get("qualification_status", q.LEGACY) != q.LEGACY
                            or set((*q.PIN_FIELDS, "sequence", "features", "trait_occurrences")) & ex.keys()):
                        reasons.append("not_accession_only_profile")
                    reason = ",".join(reasons)
                    role_name = proof["excerpt"] if proof["field"] == "DE RecName" else ex["protein_label"]
                    if not reason and not reviews.inspect(pid, proof, dat[pid], role_name):
                        reason = "ambiguous_or_indirect_role"
                    if not reason:
                        result, reason = d.evidence(trait, pid, source, raw, doc, path, j, prior, proof)
                        if result:
                            check(trait not in selected | excluded and (trait, pid) not in reserved,
                                  "duplicate accepted trait or reserved pair")
                            result.update(reserved_trait=False, reserved_pair=False,
                                          protein_used_on_other_reserved_trait=pid in reserved_proteins)
                            rows.append(result)
                            selected.add(trait)
                            if len(rows) == 1:
                                control, prefix = original_receipt(original, result, detail(), skips, seen)
                            break
                check(reason, f"missing hold reason: {trait}")
                counts[reason] += 1
                skips.append([taxon, trait, pid, reason, path, digest(raw)])
            if len(rows) == plan["limit"]:
                break
        if len(rows) == plan["limit"]:
            break
    check(control is not None and prefix is not None, "control not reproduced")
    stats = {**detail(), "visits_by_taxon": dict(tiers), "distinct_traits_visited": len({t for t, _ in seen})}
    check(len(seen) == len(rows) + len(skips) + sum(counts[k] for k in
          ("fragment", "excluded_subject", "no_affirmative_housekeeping_role", "excluded_record_subject")),
          "unaccounted visit")
    return rows, skips, stats, control, prefix



def flatten(row, rank, reviews):
    result = {"rank": rank, "trait_id": row["trait_id"], "protein_id": row["protein_id"],
              "taxon_id": row["taxon_id"], "record_path": row["record_path"]}
    for key, value in row.items():
        if key in result or key == "added_fields":
            continue
        if isinstance(value, dict):
            result.update({key + "_" + k: v for k, v in value.items()})
        elif isinstance(value, list):
            result[key] = ",".join(value)
        else:
            result[key] = value
    result["role_review"] = reviews.used.get(row["protein_id"], {}).get("reason", "reviewed component name")
    return result


def summarize(rows, skips):
    return {
        "traits": len({r["trait_id"] for r in rows}), "pairs": len({q.pair(r) for r in rows}),
        "proteins": len({r["protein_id"] for r in rows}), "additional_passes": len(rows) - 1,
        "taxa": dict(Counter(r["taxon_id"] for r in rows)),
        "namespaces": dict(Counter(r["trait_id"].split(":")[0] for r in rows)),
        "roles": dict(Counter(r["function_evidence"]["role"] for r in rows)),
        "projected_gain": sum(r["projected"]["strict"] - r["prior"]["strict"] for r in rows),
        "examples": sum(r["prior"]["examples"] for r in rows),
        "siblings": sum(r["unchanged_siblings"] for r in rows),
        "shared_proteins": len({r["protein_id"] for r in rows if r["protein_used_on_other_reserved_trait"]}),
        "installed_gain": 0, "coordinate_claims": 0, "qualifications": 0,
        "skips": len(skips), "skip_traits": len({s[1] for s in skips}),
        "skip_proteins": len({s[2] for s in skips}), "skip_reasons": dict(Counter(s[3] for s in skips)),
    }


def report(plan, stats, totals, decisions, hashes, args):
    n = totals["pairs"]
    counts = stats["prefix_counts"]
    reason_lines = [f"| {reason} | {count} |" for reason, count in sorted(totals["skip_reasons"].items())]
    review_lines = [f"- {pid} ({v['decision']}) — {v['reason']}" for pid, v in sorted(decisions.items())]
    if not review_lines:
        review_lines = ["No additional role adjudication was needed for an otherwise eligible pair."]
    def values(group):
        return ", ".join(f"{k} ({v})" for k, v in sorted(group.items()))
    stop = "Reached the cap" if n == LIMIT else "Exhausted the eligible ordered join"
    location = args.out
    command = (f"{sys.executable} -B scripts/adhoc/{Path(__file__).name} verify --limit 25 --dry-run "
               f"--work-root {args.work_root.resolve()} --profiles {args.profiles.resolve()} --out {location}")
    return f"""# M5 registry cohort QA, 2026-12-26

{stop}. {n} accepted pairs on {totals['traits']} distinct traits and {totals['proteins']} proteins,
including the control and {n-1} additional passes. Shortfall against 25 is {LIMIT-n}.
Projected strict gains are {totals['projected_gain']}. Installed gains, qualification changes and
coordinate claims are all zero. This is an offline dry run. No installation was authorized.

Branch {BRANCH} at {BASE}. The decision SHA-256 is {DECISION}.
The source pins, reservation digests, Python environment and helper digests are in plan.json.
The complete per-row evidence is in candidates.tsv and dry-run.json.

## Control and ordering

The one-record run and independent process replay matched the frozen control and all 33 skips
byte for byte. CDD:cd05793 × UniProtKB:P38912 passed after 420 unreserved associations across
357 traits. Its existing InterPro:IPR006196 link remains unchanged. The gate receipt is
one/verified.json with SHA-256 {plan['verified_control_sha256']}.
The reproduced control SHA-256 is {ORIGINALS['control.json']}.
The launcher SHA-256 is {plan['launcher_sha256']}.

The launcher visits S288C before Arabidopsis, then lexical trait CURIE and primary accession,
stopping at the first passing carrier per trait. It visited {stats['ordered_unreserved_pairs_visited']}
associations across {stats['distinct_traits_visited']} unreserved traits. The launcher opened
{counts['ordered_traits_opened']} trait records in taxon order after checking protein roles.
The order is specific to the frozen two-taxon profile and registry join and its declared language filters.

- Accepted taxa — {values(totals['taxa'])}
- Accepted namespaces — {values(totals['namespaces'])}
- Accepted roles — {values(totals['roles'])}
- Reserved traits and exact pairs — 337 each, including the 53 prior registry quarantines, all
  22 corrected InterPro rows and the five Pfam observations. The input join intersected
  {stats['reserved_traits_in_join']} reserved traits and {stats['reserved_pairs_in_join']} reserved pairs.
  No accepted trait or pair overlaps. {totals['shared_proteins']} accepted proteins also occur on
  other reserved traits.
- Aggregate exclusions before logging attempts — {counts.get('no_affirmative_housekeeping_role', 0)}
  without affirmative role evidence, {counts.get('excluded_subject', 0)} excluded subjects,
  {counts.get('fragment', 0)} fragments and {counts.get('excluded_record_subject', 0)} excluded
  trait subjects.

## Skips and role review

holds.tsv records {totals['skips']} distinct failed pairs on {totals['skip_traits']} traits and
{totals['skip_proteins']} proteins, including the original 33. Reasons in each row are cumulative.
A skip on one pair never clears a reservation or authorizes a different carrier.

| Reason combination | Pairs |
|---|---:|
{chr(10).join(reason_lines)}

Manual role decisions are keyed to exact DAT entry and source-line hashes in role-review.json.

{chr(10).join(review_lines)}

## Verification and replay

The {totals['examples']} existing examples include {totals['siblings']} unchanged siblings.
Every accepted record starts without strict coverage, qualification, durable assertion or binding.
Exact namespace-specific DAT fields, original profiles, historical capped classifications,
dated snapshots and reviewed nonfragment canonical identities agreed. Release 2026_03 DAT,
catalogued FASTA and registry residues matched. Each projection added only uniprot_release,
sequence_version and sequence_sha256 and reversed to the original Git bytes. Schema and
semantic validation passed before and after. The examples remain LEGACY_UNVERIFIED.

Separate deterministic replay reproduced all saved results, including evidence and skip ordering.
The SHA-256 of candidates.tsv is {hashes['candidates.tsv']}.
The SHA-256 of holds.tsv is {hashes['holds.tsv']}. Verify file integrity from cohort/ with
shasum -a 256 -c SHA256SUMS. Replay from work/ with the following command.

    {command}

The plan, run and verify stages use the same flags, first with --limit 1 and then --limit 25.
Use a fresh subdirectory of cohort/ for another run. The run stage accepts --review-from
pointing at the preserved role-review.json for evidence-bound replay.
""".encode()


def manifest(folder, include_one):
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.name != "SHA256SUMS")
    if include_one:
        files += sorted(p for p in (folder / "one").iterdir() if p.is_file())
    return "".join(f"{d.file_hash(p)}  {p.relative_to(folder)}\n" for p in files).encode()


def execute(args, folder, setup_data):
    plan, original, paths, registry_blob, excluded, reserved = setup_data
    verify = args.stage == "verify"
    role_file = folder / "role-review.json" if verify else args.review_from
    reviews = Reviews(role_file)
    rows, skips, stats, control, prefix = selection(
        plan, original, paths, registry_blob, excluded, reserved, reviews)
    totals = summarize(rows, skips)
    check(totals["traits"] == totals["pairs"] == totals["projected_gain"] == len(rows) <= args.limit,
          "duplicate trait, pair or incomplete strict gain")
    check(len({(s[1], s[2]) for s in skips}) == len(skips)
          and not ({q.pair(r) for r in rows} & {(s[1], s[2]) for s in skips}), "overlapping skip")
    for r in rows:
        check(r["reversed_sha256"] == r["record_sha256"] and r["schema_and_semantics_before_after"] == "pass"
              and r["qualification"] == q.LEGACY and not r["binding_hits"] and not r["assertion_hits"]
              and not r["prior"]["strict"] and not r["prior"]["qualified"] and r["projected"]["strict"] == 1
              and r["unchanged_siblings"] + 1 == r["prior"]["examples"] and r["residues_equal"]
              and r["historical_snapshot_exact"] and r["full_byte_reversal"] and not r["coordinate_claims"]
              and r["reviewed"] and r["nonfragment"] and not r["reserved_pair"] and not r["reserved_trait"],
              f"invalid pass: {q.pair(r)}")
    flat = [flatten(r, i, reviews) for i, r in enumerate(rows, 1)]
    check(all(list(r) == list(flat[0]) for r in flat), "inconsistent candidate fields")
    result = {"totals": totals, "selection": stats, "prefix": prefix, "rows": rows,
              "plan_sha256": digest(q.serialized(plan)), "dry_run": True}
    artifacts = {"dry-run.json": q.serialized(result), "role-review.json": reviews.finish(),
                 "holds.tsv": table(HOLD_KEYS, skips),
                 "candidates.tsv": table(list(flat[0]), [r.values() for r in flat])}
    if args.limit == 1:
        artifacts["control.json"] = control
    else:
        check(control == (args.out / "one/control.json").read_bytes()
              and artifacts["holds.tsv"].startswith((args.out / "one/holds.tsv").read_bytes())
              and artifacts["candidates.tsv"].startswith((args.out / "one/candidates.tsv").read_bytes()),
              "control prefix drift in cohort")
    check_base()
    for name, raw in artifacts.items():
        persist(folder, name, raw, verify)
    check(q.read_table(folder / "candidates.tsv") == [{k: str(v) for k, v in r.items()} for r in flat]
          and q.read_table(folder / "holds.tsv") == [dict(zip(HOLD_KEYS, s, strict=True)) for s in skips]
          and q.equal_json(result, json.loads((folder / "dry-run.json").read_bytes())), "readback failure")
    print(json.dumps({"totals": totals, "prefix": prefix, "selection": stats}, sort_keys=True))
    if verify:
        hashes = {k: digest(v) for k, v in artifacts.items()}
        receipt = {"plan_sha256": result["plan_sha256"], "totals": totals, "prefix": prefix,
                   "artifacts": hashes, "replay": "byte-identical", "persisted_readback": True,
                   "launcher_sha256": plan["launcher_sha256"], "original_control_sha256": digest(control)}
        if args.limit == LIMIT:
            text = report(plan, stats, totals, reviews.used, hashes, args)
            persist(folder, "qa.md", text, (folder / "qa.md").exists())
        persist(folder, "verified.json", q.serialized(receipt), (folder / "verified.json").exists())
        persist(folder, "SHA256SUMS", manifest(folder, args.limit == LIMIT), (folder / "SHA256SUMS").exists())
        if args.limit == 1:
            verify_gate(folder, q.serialized(plan))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "run", "verify"))
    parser.add_argument("--limit", type=int, choices=(1, LIMIT), required=True)
    parser.add_argument("--dry-run", action="store_true", required=True)
    parser.add_argument("--profiles", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=PRIVATE / "cohort")
    parser.add_argument("--review-from", type=Path)
    args = parser.parse_args()
    args.out = args.out.resolve()
    check(args.out.is_relative_to(PRIVATE / "cohort"), "invalid output path")
    folder = args.out / "one" if args.limit == 1 else args.out
    data = setup(args)
    if args.stage == "plan":
        folder.mkdir(parents=True, exist_ok=True)
    persist(folder, "plan.json", q.serialized(data[0]), args.stage != "plan")
    if args.stage != "plan":
        execute(args, folder, data)


if __name__ == "__main__":
    main()

