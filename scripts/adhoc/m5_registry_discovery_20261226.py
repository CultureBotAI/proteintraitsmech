"""PTM M5 registry lane after #1886, 2026-12-26. First checkpoint only.

Read the merged Git tree, frozen registry/InterPro/Pfam reservations, original
profiles and catalogued Swiss-Prot 2026_03 DAT/FASTA. Select the first supported
existing legacy example. Never install, fetch, scan sequences or extend the cohort.
Stages: plan, control, verify (deterministic replay). Outputs in the lane's
private .temp/: plan.json, control.json, holds.tsv and proposal.md. The receipt
contains hashes and source locations only, never protein sequences.
"""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import re

import yaml

import m5_registry_batch_qa as q
from m5_registry_batch_qa import check, digest, equal_json, git
from grounding_registry_layout import build_manifest_text
from validate_uniprot_grounding import validate_record

BASE = "3f829ae397431b4c7fdf92f5606a72ae82527e51"
BRANCH = "m5/registry-20261226"
TAXA = ("NCBITaxon:559292", "NCBITaxon:3702")
OLD = "sequence-workers-20261224/"
RESERVATIONS = {
    "registry-stack-20261223/caps1000.json": q.INPUT_HASHES["historical"],
    OLD + "interpro/.temp/correction/reassessment.tsv":
        "40337caa5964dccddbd4a6a32bbbf571fdb2a57a0df715e823de7e39584c5481",
    OLD + "interpro/.temp/correction/proposed-ten.tsv":
        "39b132bfc60e720a7b03a142496abad94dfb308c0c490d42b01c9e403a0bef4a",
    OLD + "pfam/.temp/candidates.tsv":
        "c8da97010434fc61abc93bc3d9558356fbc1d1f93417255b1e5e951ffbdf1a12",
    OLD + "pfam/.temp/holds.tsv":
        "a392e1084adb8a7c28767244a69834dc297156e92129668a8e92c420bfcd2985",
}
CATALOG = "62fa8c58e172cc286971647f23c53fdb03d9e03099c5097cae5e1147a6ca0d77"
EXCLUDE = re.compile(r"pathogen|virulen|toxin|resistan|\bhost[- ]|antibiotic|viral|virus|"
                     r"antimicrobial|drug efflux|infectivity|infectious|bacteriocin", re.I)
UNCERTAIN = re.compile(r"\b(?:no|not|never|without|may|might|could|putative|probable|possible|"
                       r"proposed|possibly|probably|indirectly|unclear|predicted|unknown)\b", re.I)
COMPONENTS = (
    ("ribosomal protein", r"\bribosomal (?:subunit )?protein\b"),
    ("translation factor", r"^(?:[Ee]ukaryotic |[Mm]itochondrial )?(?:translation (?:initiation |"
     r"elongation |termination |release )?factor|elongation factor|peptide chain release factor)\b"),
    ("proteasome component", r"^(?:26S |20S )?proteasome (?:subunit|regulatory|core|component)\b"),
)
ACTION = re.compile(r"^(?:acts as |functions as |is |a )?(?:component of|subunit of|mediates|"
                    r"required for|essential for|involved in|promotes|regulates|drives|facilitates|"
                    r"plays (?:an? |the )?(?:essential |important |key |central )?role in|"
                    r"participates in|forms part of|recruits|catalyzes|sorting receptor)\b", re.I)
TRAFFIC = re.compile(r"vesicl(?:e|es|ular)|endocytosis|exocytosis|coat protein complex (?:i|ii)\b|"
                     r"clathrin|endosome-to-golgi|(?:vacuol\w*|endosom\w*) (?:sorting|fusion)|"
                     r"traffic between .*golgi|cargo .*multivesicular body|sorting and delivery of .*vacuolar|"
                     r"er.to.golgi|golgi.to.er|protein transport .*golgi|snare complex|exocyst complex", re.I)


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def reservations(root):
    tables = []
    for path, sha in RESERVATIONS.items():
        raw = (root / path).read_bytes()
        check(digest(raw) == sha, f"reservation drift: {path}")
        if path.endswith(".json"):
            ledger = json.loads(raw)
            check(all(ledger[k] == v for k, v in q.SOURCE_HASHES.items()), "release pin mismatch")
            tables.append(ledger["rows"])
        else:
            tables.append(list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t")))
    original, interpro, active, candidates, holds = tables
    check(Counter(r["status"] for r in original) == {"verified_identity": 257, "held": 53},
          "registry reservations")
    check(Counter(r["proposal"] for r in interpro) == {"first_ten": 10, "reserve": 8, "hold": 4}
          and [r for r in interpro if r["proposal"] == "first_ten"] == active, "InterPro roster")
    check(len(candidates) == 2 and len(holds) == 3, "Pfam roster")
    rows = original + interpro + candidates + holds
    pairs = {q.pair(r) for r in rows}
    traits = {t for t, _ in pairs}
    check(len(pairs) == len(traits) == len(rows) == 337, "reservation overlap")
    return traits, pairs


def qualification():
    facts, bound, manifests = set(), set(), {}
    for name in ("occurrence_evidence", "qualified_record_bindings"):
        folder = f"data/grounding/{name}.jsonl.d"
        paths = git("ls-tree", "-r", "--name-only", BASE, folder).decode().splitlines()
        stream = io.BytesIO(git("cat-file", "--batch", data="".join(
            f"{BASE}:{p}\n" for p in paths).encode()))
        parts = {}
        for path in paths:
            _, typ, size = stream.readline().split()
            parts[Path(path).name] = stream.read(int(size))
            check(typ == b"blob" and stream.read(1) == b"\n", "truncated grounding blob")
        manifest = parts.pop("manifest.json")
        check(build_manifest_text(parts).encode() == manifest and not stream.read(), name)
        manifests[name] = {"sha256": digest(manifest), "rows": json.loads(manifest)["row_count"]}
        for raw in parts.values():
            for line in raw.splitlines():
                row = json.loads(line)
                facts.add(row["trait_id"])
                if name == "qualified_record_bindings":
                    bound.add(row["record_path"])
    return facts, bound, manifests


def read_profiles(path, registry):
    profiles, links, seen = {}, defaultdict(set), set()
    with q.verified_stream(path, q.HASHES["profiles"]) as f:
        for n, line in enumerate(f, 1):
            row = json.loads(line)
            pid = row["accession"]
            check(pid not in seen, "duplicate original profile")
            seen.add(pid)
            if (pid not in registry or row["taxon"] not in TAXA or row["reviewed"] is not True
                    or "-" in pid or EXCLUDE.search(row["name"])):
                continue
            ref = registry[pid]
            if (ref["reviewed"] is not True or ref["taxon_id"] != row["taxon"]
                    or ref["uniprot_release"] != q.RELEASE or EXCLUDE.search(ref["protein_label"])):
                continue
            for trait in row["traits"]:
                if (row["axes"].get(trait) == "SEQUENCE"
                        and trait.partition(":")[0] in q._CLASSIFICATION_PREFIXES):
                    links[(TAXA.index(row["taxon"]), trait)].add(pid)
                    profiles[pid] = row, n, digest(line)
    return profiles, links


def role(raw):
    """Require a reviewed component name or an affirmative FUNCTION statement."""
    lines = raw.decode().splitlines(keepends=True)
    label = next(line for line in lines if line.startswith("DE   RecName: Full="))
    name = label.split("Full=", 1)[1].split(";")[0].split(" {")[0].strip()
    if re.search(r"^DE   Flags:.*\bFragments?\b", raw.decode(), re.M | re.I) or "fragment" in name.lower():
        return None, "fragment"
    blocks = []
    for i, line in enumerate(lines):
        if not line.startswith("CC   -!- FUNCTION:"):
            continue
        j = i + 1
        while j < len(lines) and lines[j].startswith("CC       "):
            j += 1
        text = " ".join(" ".join(x[5:].strip() for x in lines[i:j]).split()).split("FUNCTION: ", 1)[-1]
        blocks.append((i, j, text))
    if EXCLUDE.search(name) or any(EXCLUDE.search(text) for _, _, text in blocks):
        return None, "excluded_subject"
    for kind, pattern in COMPONENTS:
        if re.search(pattern, name, re.I) and not UNCERTAIN.search(name):
            n = lines.index(label) + 1
            return dict(role=kind, field="DE RecName", start=n, end=n, excerpt=name,
                        lines_sha256=digest(label.encode())), ""
    for i, j, text in blocks:
        for sentence in re.split(r"(?<=[.!?])\s+", re.sub(r"\{[^{}]*\}", "", text).strip()):
            if ACTION.search(sentence) and TRAFFIC.search(sentence) and not UNCERTAIN.search(sentence):
                return dict(role="intracellular trafficking", field="CC FUNCTION", start=i + 1, end=j,
                            excerpt=sentence, lines_sha256=digest("".join(lines[i:j]).encode())), ""
    return None, "no_affirmative_housekeeping_role"


def locations():
    paths = defaultdict(list)
    for p in git("ls-tree", "-r", "--name-only", BASE, "data/traits/sequence").decode().splitlines():
        file = Path(p)
        if file.suffix == ".yaml":
            paths[file.parent.name, file.stem.rsplit("-", 1)[-1]].append(p)
    return paths


def coverage(doc, path, refs):
    examples = doc["canonical_examples"]
    strict = [e["protein_id"] for e in examples
              if q.sequence_backed({**doc, "canonical_examples": [e]}, path, refs)]
    check(bool(strict) == q.sequence_backed(doc, path, refs), "inconsistent coverage")
    return {"examples": len(examples), "siblings_checked": len(examples) - 1,
            "strict": len(strict), "qualified": sum(e.get("qualification_status") == "QUALIFIED"
                                                    for e in examples),
            "linked": sum(any(k in e for k in (*q.PIN_FIELDS, "sequence")) for e in examples)}


def check_record(doc, path, refs):
    check(q.schema_ok(doc), "closed schema failure")
    check(not validate_record(doc, refs, file=path), "UniProt semantic failure")


def evidence(trait, pid, source, raw, doc, path, index, before, proof):
    refs, _, profiles, dat, _ = source
    ex = doc["canonical_examples"][index]
    profile = profiles[pid][0]
    info, changed, _, families = q.identity(pid, source)
    db, acc = trait.split(":")
    db = {"CATH": "Gene3D", "SUPERFAMILY": "SUPFAM"}.get(db, db)
    dr = [(n, line) for n, line in enumerate(dat[pid].decode().splitlines(), 1)
          if line.startswith(f"DR   {db}; {acc};")]
    reasons = []
    if len(dr) != 1:
        reasons.append("missing_or_ambiguous_DAT_membership")
    if trait not in profile["traits"] or profile["axes"].get(trait) != "SEQUENCE":
        reasons.append("profile_membership")
    stored = ex.get("family_classifications", [])
    if stored != families[:q._MAX_CLASSIFICATIONS] or trait not in stored:
        reasons.append("stored_classification")
    if not changed <= date.fromisoformat(ex["fetched_at"]) <= q.RELEASE_DATE:
        reasons.append("historical_date")
    for key, other in (("sequence_length", "length"), ("reviewed", "reviewed"), ("taxon_id", "taxon"),
                       ("protein_label", "name"), ("taxon_label", "taxon_label")):
        if not equal_json(ex.get(key), refs[pid][key]) or not equal_json(ex.get(key), profile.get(other)):
            reasons.append("snapshot_" + key)
    if reasons:
        return None, ",".join(reasons)
    check_record(doc, path, refs)
    pins = {k: info[k] for k in q.PIN_FIELDS}
    projected = q.project(raw, doc, index, path, pins, refs)
    new = yaml.safe_load(q.render_link(raw, trait, pid, pins))
    check_record(new, path, refs)
    after = coverage(new, path, refs)
    check(after["strict"] == 1 and after["qualified"] == 0, "unexpected coverage gain")
    return {**info, "trait_id": trait, "trait_label": doc["label"], "protein_id": pid,
            "protein_label": ex["protein_label"], "record_path": path,
            "record_sha256": digest(raw), "blob": git("rev-parse", f"{BASE}:{path}").decode().strip(),
            "example_number": index + 1, "source": ex["source"], "nonfragment": True,
            "function_evidence": proof, "dat_dr_line": dr[0][0], "dat_dr": dr[0][1],
            "profile_membership_index": profile["traits"].index(trait), "classification_cap": 12,
            "stored_classifications": stored, "classification_rank": families.index(trait) + 1,
            "classification_count": len(families), "historical_snapshot_exact": True,
            "fetched_at": ex["fetched_at"], "release_date": str(q.RELEASE_DATE),
            "prior": before, "projected": after, "projected_sha256": projected,
            "added_fields": pins, "reversed_sha256": digest(raw), "full_byte_reversal": True,
            "unchanged_siblings": len(doc["canonical_examples"]) - 1, "binding_hits": 0,
            "assertion_hits": 0, "qualification": "LEGACY_UNVERIFIED", "coordinate_claims": 0,
            "schema_and_semantics_before_after": "pass"}, ""

def choose(paths, excluded, reserved):
    registry, lines = {}, {}
    raw = git("cat-file", "blob", f"{BASE}:{q.REGISTRY}")
    check(digest(raw) == q.HASHES["registry"], "registry drift")
    for n, line in enumerate(io.BytesIO(raw), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in registry and not q.validate_protein_reference(ref, path=Path(q.REGISTRY), line=n),
              "invalid registry reference")
        registry[pid], lines[pid] = ref, (n, digest(line))
    profiles, links = read_profiles(paths["profiles"], registry)
    facts, bound, manifests = qualification()
    lookup = locations()
    holds, counts = [], Counter()
    reserved_hits = {t for _, t in links if t in excluded}
    overlap = {(t, p) for (_, t), ids in links.items() for p in ids if (t, p) in reserved}
    seen, role_cache = set(), {}
    for tier, taxon in enumerate(TAXA):
        wanted = {p for (i, t), ids in links.items() if i == tier and t not in excluded for p in ids}
        if not wanted:
            continue
        # Archive indexing only. No searches against sequences or alignments.
        dat = q.dat_index(paths["dat"], wanted)
        fasta = q.fasta_index(paths["fasta"], wanted)
        sources = registry, lines, profiles, dat, fasta
        for i, trait in sorted(links):
            if i != tier or trait in excluded:
                continue
            doc = None
            for pid in sorted(links[i, trait]):
                check((trait, pid) not in reserved and (trait, pid) not in seen, "overlap or duplicate")
                seen.add((trait, pid))
                if pid not in role_cache:
                    role_cache[pid] = role(dat[pid])
                proof, reason = role_cache[pid]
                if not proof:
                    counts[reason] += 1
                    continue
                if doc is None:
                    db, local = trait.lower().split(":")
                    options = lookup[db, local]
                    check(len(options) == 1, f"unresolved ordered path for {trait}")
                    path, = options
                    raw = git("cat-file", "blob", f"{BASE}:{path}")
                    doc = yaml.safe_load(raw)
                    check(doc["identifier"] == trait and doc["trait_axis"] == "SEQUENCE", "record drift")
                    counts["ordered_traits_opened"] += 1
                if EXCLUDE.search(doc["label"]) or EXCLUDE.search(path):
                    counts["excluded_record_subject"] += 1
                    continue
                exs = doc.get("canonical_examples") or []
                matches = [j for j, ex in enumerate(exs) if ex["protein_id"] == pid]
                if len(matches) != 1:
                    reason = "no_unique_existing_example"
                else:
                    j, = matches
                    ex = exs[j]
                    prior = coverage(doc, path, registry)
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
                    if not reason:
                        result, reason = evidence(trait, pid, sources, raw, doc, path, j, prior, proof)
                        if result:
                            check(trait not in excluded and (trait, pid) not in reserved, "selected overlap")
                            result.update(reserved_trait=False, reserved_pair=False,
                                          protein_used_on_other_reserved_trait=pid in {p for _, p in reserved})
                            detail = {"ordering": ["S288C", "Arabidopsis", "trait_id", "primary_accession"],
                                      "tier": taxon, "ordered_unreserved_pairs_visited": len(seen),
                                      "prior_skips": len(holds), "prefix_counts": dict(counts),
                                      "reserved_traits_in_join": len(reserved_hits),
                                      "reserved_pairs_in_join": len(overlap), "selected_overlap": 0,
                                      "manifests": manifests}
                            return result, holds, detail
                counts[reason] += 1
                holds.append([taxon, trait, pid, reason, path, digest(raw)])
    raise ValueError("no eligible pair in the bounded input")


def output(path, payload, verify):
    if not verify:
        q.persist(path, payload)
    check(path.read_bytes() == payload and payload, f"replay drift: {path.name}")


def proposal(receipt, hashes, cmd):
    row, stats = receipt["rows"][0], receipt["selection"]
    proof = row["function_evidence"]
    return f"""# Registry checkpoint, 2026-12-26

Branch m5/registry-20261226 at {BASE}. One dry run, one distinct trait, one protein, one pair.
The first passing association is {row['trait_id']} × {row['protein_id']} ({row['taxon_id']}).
The reviewed {proof['role']} is supported by {proof['field']} at entry lines {proof['start']}–{proof['end']}.
The exact DAT cross-reference is at entry line {row['dat_dr_line']}. Original profile line {row['profile_line']}
and merged registry line {row['registry_line']} agree on identity. The historical classification is at
rank {row['classification_rank']} of {row['classification_count']} with a cap of 12.
The version date {row['version_date']} precedes or equals the profile date {row['fetched_at']}
and release date {row['release_date']}. All release and row hashes are in control.json.

## Exclusions and stopping rule

Reserved 310 prior registry traits including 53 quarantines, 22 InterPro traits including all reserves
and unresolved holds, and five Pfam observations including three holds. All 337 trait IDs and exact
pairs are distinct. The reviewed two-taxon profile and registry join contained
{stats['reserved_traits_in_join']} reserved traits and {stats['reserved_pairs_in_join']} reserved pairs.
The control has zero reserved trait or pair overlap. A protein alone is not the exclusion key.

Order existing profile associations by S288C before Arabidopsis, then CURIE and primary accession
lexicographically. Require a reviewed nonfragment component name or affirmative intracellular
trafficking FUNCTION evidence. Exclude restricted subjects. Stop at the first success.
Visited {stats['ordered_unreserved_pairs_visited']} unreserved profile associations through the control.
The attempt log has {stats['prior_skips']} earlier in-scope skips. Prefix counts are
{json.dumps(stats['prefix_counts'], sort_keys=True)}. Counts apply to this ordered prefix only.
Prior role exclusions are aggregate filters. The control is the only projected pair.

## Projection and recommendation

{row['prior']['examples']} examples checked with {row['unchanged_siblings']} unchanged siblings.
Zero prior strict examples, qualifications, durable assertions or bindings. The projected target
gains strict coverage with uniprot_release, sequence_version and sequence_sha256 alone.
Removing those fields restores the complete original record byte for byte.
Closed schema and UniProt semantic checks passed before and after projection.
Qualification stays LEGACY_UNVERIFIED. Zero coordinate claims. One projected gain, zero installed.

Propose a cap of 25 distinct traits including this control, one passing primary accession per trait,
retaining the same ordering, exclusions and evidence checks. Keep failed pairs held. No additional
selection or installation is authorized here. Await lead acceptance.

## Verification

Control SHA-256 {hashes['control.json']}
Holds SHA-256 {hashes['holds.tsv']}
Helper SHA-256 {receipt['helper_sha256']}

Replay from work/ against these saved receipts with the existing local project environment.

    {cmd}
""".encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "verify"))
    parser.add_argument("--dry-run", required=True, action="store_true")
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--profiles", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=q.ROOT.parent / ".temp")
    args = parser.parse_args()
    root, out = args.work_root.resolve(), args.out.resolve()
    check(out == q.ROOT.parent / ".temp" and out.is_dir(), "wrong receipt directory")
    check(git("rev-parse", "HEAD").decode().strip() == BASE and
          git("branch", "--show-current").decode().strip() == BRANCH, "wrong worker")
    check(git("rev-parse", "refs/heads/main").decode().strip() == BASE, "local main drift")
    check(q._MAX_CLASSIFICATIONS == 12, "importer changed")
    excluded, reserved = reservations(root)
    catalog = root / "registry-continuation-20261213/inputs/fasta-catalog.json"
    check(file_hash(catalog) == CATALOG, "catalog drift")
    obj = json.loads(catalog.read_bytes())
    paths = {"profiles": args.profiles.resolve(),
             "dat": root / "pfam-all-taxa-20261220/inputs/uniprot_sprot.dat.gz",
             "fasta": Path(obj["local_path"])}
    check(obj["object_sha256"] == q.HASHES["fasta"] and paths["fasta"].stat().st_size == obj["size_bytes"],
          "wrong FASTA object")
    plan = {"base": BASE, "branch": BRANCH, "dry_run": True, "limit": 1, "proposed_cap": 25,
            "source_sha256": q.HASHES, "reservation_sha256": RESERVATIONS, "catalog_sha256": CATALOG,
            "inputs": {k: str(v) for k, v in paths.items()}, "registry": q.REGISTRY,
            "registry_blob": git("rev-parse", f"{BASE}:{q.REGISTRY}").decode().strip(),
            "reserved": {"distinct_traits": len(excluded), "distinct_pairs": len(reserved),
                         "registry": 310, "registry_holds": 53, "interpro": 22, "pfam": 5}}
    if args.stage == "plan":
        for key, path in paths.items():
            check(file_hash(path) == q.HASHES[key], "source drift: " + key)
        check(digest(git("cat-file", "blob", f"{BASE}:{q.REGISTRY}")) == q.HASHES["registry"],
              "wrong merged registry")
    output(out / "plan.json", q.serialized(plan), args.stage != "plan")
    if args.stage == "plan":
        return
    row, holds, stats = choose(paths, excluded, reserved)
    receipt = {**plan, "helper_sha256": file_hash(Path(__file__)), "rows": [row], "selection": stats,
               "counts": {"traits": 1, "proteins": 1, "pairs": 1, "projected_gain": 1,
                          "installed_gain": 0, "new_qualifications": 0, "coordinate_claims": 0}}
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
    writer.writerow(["taxon_id", "trait_id", "protein_id", "reason", "record_path", "record_sha256"])
    writer.writerows(holds)
    data = {"control.json": q.serialized(receipt), "holds.tsv": buf.getvalue().encode()}
    cmd = (f"{args.profiles.resolve().parents[2]}/.venv/bin/python -B scripts/adhoc/{Path(__file__).name} "
           f"verify --dry-run --work-root {root} --profiles {paths['profiles']}")
    data["proposal.md"] = proposal(receipt, {k: digest(v) for k, v in data.items()}, cmd)
    for name, payload in data.items():
        output(out / name, payload, args.stage == "verify")
    check(equal_json(json.loads((out / "control.json").read_bytes()), receipt)
          and len(q.read_table(out / "holds.tsv")) == len(holds), "persisted result mismatch")
    print(args.stage, row["trait_id"], row["protein_id"], stats, flush=True)


if __name__ == "__main__":
    main()

