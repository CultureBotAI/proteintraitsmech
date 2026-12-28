"""PTM M5 registry reconciliation after #1947, 2026-12-28. Offline preview only.

Read local Git objects and the pinned 2026_03 archives plus historical M5 ledgers
under --work-root and original --profiles. No seeding, installation or qualification.
Use the same Python -B and --dry-run for plan, control, verify-control, batch and
verify-batch. Inspect the saved control and pass its verified receipt digest with
--verified-control to both batch stages. Only the two selection stages ask for
provisional AI role notes. Replay uses saved notes bound to the DAT entry.
Private outputs go under ../.temp relative to the isolated worktree. Use a fresh
--out under that directory for an independent replay. No sequence is exported.
"""

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import m5_registry_component_install as landed
import preview_registry_cohort as cross
import select_plant_photosynthesis_registry_cohort as solar
from m5_registry_batch_qa import ROOT, check, digest, equal_json, pair, serialized

p = landed.preview
d, q, a, io = p.d, p.q, p.adapter, p.install
BASE = "cc1aeae667ecb61096c04082c27e85dffc1f8261"
TREE = "831861dc62026b1c4e62d7cdfa82d2e6fd9d24d3"
TRAITS = "e8e7099e1e58081be836e16b20ded4329f4eca2f"
BRANCH = "m5/registry-round-20261228"
SCRIPT = "scripts/adhoc/m5_registry_round_20261228.py"
PRIVATE = ROOT.parent / ".temp"
MAX_VISITS = 240
LIMIT = 50
FAMILY = re.compile(r"(?:CDD:cd[0-9]+|InterPro:IPR[0-9]{6})")
EXTRA = re.compile(
    r"defen[sc]|immun|pathogen|toxin|toxic|virulen|viral|viroid|virus|phage|"
    r"antimicrobial|antifungal|antibacter|resistan|host[- ]|infect|effector|"
    r"parasit|allergen|disease|antigen|inflamm|bacteriocin|wound|herbivor|"
    r"pesticid|antibiotic|hypersensitive response|biotic stress|cell death|"
    r"apoptos|tumou?r|cancer|oncogen|prion|retrotranspos|antiviral", re.I)
RULES = [
    ("cytoskeleton", r"\b(?:actin|actinin|arp[2-9]|arp2/3|cofilin|profilin|filamin|formin|"
     r"tropomyosin|myosin|kinesin|dynein|tubulin|microtubule|spindle|septin|kinetochore|"
     r"centriole|centrosom\w*|cytoskelet\w*|actomyosin|dynactin|fimbrin|gelsolin|"
     r"villin|alpha-actinin|capping protein|cytokinesis|phragmoplast|cell polarity)\b"),
    ("photosynthesis", r"\b(?:photosynthe\w*|photosystem|photochemical|thylakoid|chlorophyll|"
     r"light.harvesting|plastocyanin|plastoquinone|oxygen.evolving|rubisco|cytochrome b6|"
     r"ferredoxin.NADP|ribulose.bisphosphate carboxylase|carotene isomerase)\b"),
    ("proteasome", r"\b(?:proteasom\w*|prosome|proteolytic core|19S regulatory|"
     r"26S regulatory|20S core|proteasomal)\b"),
    ("ribosome", r"\b(?:ribosom\w*|mitoribosom\w*|ribosome biogenesis|"
     r"preribosom\w*|pre.ribosom\w*|small subunit processome)\b"),
    ("compartment organization", r"\b(?:nucleoporin\w*|nuclear pore|nuclear envelope|"
     r"peroxin|peroxisom\w* (?:biogenesis|assembly|membrane|import)|organelle (?:division|assembly)|"
     r"budding|bud site|bud neck|bud emergence|cell division control protein|"
     r"mitochondrial (?:import|distribution|fusion|fission|inner membrane organizing|"
     r"organization|outer membrane|sorting)|translocase of (?:the )?(?:outer|inner)|"
     r"mitochondrial dynamics|mitochondrial contact|MICOS|chloroplast division|"
     r"chloroplast import|plastid division|reticulon\w*|ER shaping|cohesin|condensin|"
     r"chromosome (?:segregation|condensation|organization|partition)|centromer\w*|"
     r"structural maintenance of chromosomes|histone H[1-4]|nucleosome assembly)\b"),
    ("membrane organization", r"\b(?:coatomer|COPI{1,2}|clathrin|caveolin|SNARE\w*|exocyst|"
     r"vesicle\w*|vesicular|endocyto\w*|exocyto\w*|vacuolar protein sorting|Golgi (?:transport|"
     r"apparatus|tethering)|syntaxin\w*|synaptobrevin\w*|dynamin\w*|retromer|"
     r"endosomal sorting|ESCRT\w*|multivesicular body|protein transport protein SEC|"
     r"conserved oligomeric Golgi|translocon|AP-[1-5] complex|tethering complex|"
     r"vacuolar fusion|ER.to.Golgi|membrane fusion|Golgi.to.ER|transport protein particle)\b"),
]
PATTERNS = [(name, re.compile(expr, re.I)) for name, expr in RULES]


def blocked(text):
    return bool(d.EXCLUDE.search(text) or EXTRA.search(text))


def checkpoint():
    check(ROOT == Path.cwd() and Path(__file__).resolve() == ROOT / SCRIPT
          and q.git("branch", "--show-current").decode().strip() == BRANCH
          and io.revision("HEAD") == io.revision("refs/heads/main") == BASE
          and io.revision("HEAD^{tree}") == TREE and io.revision(f"{BASE}:data/traits") == TRAITS
          and io.revision(f"{BASE}:data/grounding") == io.revision(f"{d.BASE}:data/grounding")
          and q._MAX_CLASSIFICATIONS == 12, "base, branch, schema inputs or cap drift")
    check(not q.git("diff", "--name-only", BASE) and not q.git("diff", "--cached", "--name-only", BASE)
          and q.git("ls-files", "--others", "--", "data", "scripts", "src").decode().splitlines()
          == [SCRIPT], "unexpected files including ignored data")
    for module in (landed, p, p.previous, p.pre, p.pre.review, q, d, a, io, io.writer, cross, solar, p.plant):
        path = Path(module.__file__).resolve()
        check(io.read(path) == io.blob(BASE, path.relative_to(ROOT).as_posix()), "dependency drift")
    return d.file_hash(ROOT / SCRIPT)


def earlier_screens(refs, profiles, historical):
    """Reconstruct broader historical ID sets without reconsidering old records."""
    old = json.loads(io.pinned(historical, q.INPUT_HASHES["historical"]))
    check(old["requested"] > old["selected"] == len(old["rows"]), "earlier cutoff drift")
    links, _ = cross.associations({key: (ref, 0, "") for key, ref in refs.items()}, profiles)
    prior = set(cross.candidates(old["commit"], links))
    check({r["trait_id"] for r in old["rows"]} <= prior, "historical selector drift")
    paths = q.git("ls-tree", "-r", "--name-only", solar.BASE, "data/traits/sequence").decode().splitlines()
    light = {"InterPro:" + Path(path).stem.split("-")[-1].upper() for path in paths
             if Path(path).parent.name == "interpro" and path.endswith(".yaml")
             and solar.NAMES.search(Path(path).stem)}
    plant = p.plant
    anchors = {r["protein_id"] for r in io.table(io.blob(plant.BASE, plant.OLD_COHORT))}
    selected = plant.carrier_set(refs, anchors | plant.PILOT_CARRIERS)
    groups, _ = plant.associations(profiles, selected, None)
    check(len(light) == 46 and len(groups) == 78, "plant screen drift")
    return {"cross_species_screen": prior, "plant_filenames": light, "plant_carriers": set(groups)}


def history(work, links, refs, profiles):
    _, _, batch = landed.inputs(work)
    facts, bound, manifests = d.qualification()
    closed, reserved = p.exclusions(work, links)
    frozen = closed | facts
    check(digest(serialized(sorted(frozen))) == batch["excluded_sha256"]
          and equal_json(manifests, batch["manifests"]), "historical exclusions drift")
    audit, scope, _, prior, _, skips = p.pre.read_inputs(work)
    visits = a._visits(links, set(map(pair, reserved)), list(map(pair, prior)),
                       list(map(pair, skips)), tuple(scope["terminal"]))
    audited = {pair(item["original"]) for item in audit["audit"]["rows"]}
    check(len(audited) == 32 and audited <= visits.keys(), "audit scope drift")
    previous = {r["trait_id"] for r in batch["rows"]}
    skipped = {r["trait_id"] for r in batch["skipped"]}
    check(len(skipped | previous) == batch["traits_checked"] == 116 and not previous & skipped,
          "incomplete #1945 ledger")
    for row in batch["rows"]:
        check(digest(io.blob(BASE, io.record_path(row))) == row["projected_sha256"],
              "landed #1947 digest drift")
    groups = {"historical_reservations": {r["trait_id"] for r in reserved},
              "prefix": {t for t, _ in visits}, "prefix_skips": {r["trait_id"] for r in skips},
              "audit_1904": {t for t, _ in audited}, "prior_methods_review_and_prefix": closed,
              "grounding": facts, "installed_1947": previous, "skipped_1945": skipped}
    groups.update(earlier_screens(refs, profiles, work / "registry-stack-20261223/caps1000.json"))
    why = defaultdict(list)
    for name, ids in groups.items():
        for trait in ids:
            why[trait].append(name)
    text = "trait_id\texclusions\n" + "".join(
        f"{k}\t{','.join(sorted(v))}\n" for k, v in sorted(why.items()))
    stats = {"sets": {k: len(v) for k, v in groups.items()}, "union": len(why),
             "visits": len(visits), "prefix_skip_pairs": len(skips), "audit_pairs": len(audited),
             "historical_reasons": batch["reasons"], "prior_union_sha256": batch["excluded_sha256"],
             "excluded_sha256": digest(text.encode()), "reservations": d.RESERVATIONS,
             "previous_review": landed.BATCH, "earlier_audit": p.pre.AUDIT,
             "prefix_hold_sha256": p.pre.SKIPS, "grounding_manifests": manifests}
    # Include every prior pinned carrier for consistency checks without re-assessing its disposition.
    shared = reserved + [dict(r, **r["pins"]) for r in prior]
    shared += [dict(r, **r["identity"]) for r in batch["rows"]]
    earlier = json.loads(io.pinned(work / "yeast-identity-preflight-20261226/v1/batch.json",
                                   p.previous.BATCH))["rows"]
    for r in earlier:
        shared.append({**r, **r.get("identity", {}), **r["added_fields"]})
    return set(why), bound, shared, stats, text.encode()


def shortlist(links, refs, closed):
    """Interleave taxa to avoid exhausting the bound within a single species."""
    choices = defaultdict(list)
    for (tier, trait), ids in sorted(links.items()):
        if trait in closed or not FAMILY.fullmatch(trait):
            continue
        for pid in sorted(ids):
            label = refs[pid]["protein_label"]
            if blocked(label) or d.UNCERTAIN.search(label) or "fragment" in label.lower():
                continue
            for priority, (role, pattern) in enumerate(PATTERNS):
                if role == "photosynthesis" and tier != 1:
                    continue
                if pattern.search(label):
                    choices[trait].append((tier, pid, priority))
                    break
    pools = [[], []]
    for trait, ids in choices.items():
        tier = ids[0][0]
        pools[tier].append((min(x[2] for x in ids if x[0] == tier), trait))
    ordered = []
    for index in range(max(map(len, pools))):
        for pool in pools:
            if index < len(pool):
                _, trait = sorted(pool)[index]
                ordered.append((trait, choices[trait]))
    return ordered[:MAX_VISITS], len(ordered)


def setup(args):
    code = checkpoint()
    root = args.work_root.resolve()
    catalog = json.loads(io.pinned(root / a.CATALOG, d.CATALOG))
    config = {"inputs": {"dat": str(root / a.DAT), "fasta": catalog["local_path"],
                         "profiles": str(args.profiles.resolve())}}
    paths, links, indexes = a._sources(root, config, BASE)
    refs = indexes[0]
    closed, bound, shared, history_stats, exclusions = history(root, links, refs, paths["profiles"])
    groups, total = shortlist(links, refs, closed)
    ids = {pid for _, choices in groups for _, pid, _ in choices}
    check(ids and len(groups) == len({t for t, _ in groups} - closed), "empty or overlapping shortlist")
    if args.stage == "plan":
        for name in ("dat", "fasta"):
            check(d.file_hash(paths[name]) == q.HASHES[name], f"{name} hash drift")
    plan = {"base": BASE, "tree": TREE, "trait_tree": TRAITS, "branch": BRANCH, "dry_run": True,
            "helper_sha256": code, "python": sys.version.split()[0], "source_sha256": q.HASHES,
            "catalog_sha256": d.CATALOG, "history": history_stats, "stage_limit": LIMIT,
            "max_visits": MAX_VISITS, "shortlisted": total, "window": len(groups),
            "window_proteins": len(ids), "window_pairs": sum(len(v) for _, v in groups),
            "window_sha256": digest(serialized(groups)), "stored_cap": q._MAX_CLASSIFICATIONS,
            "priority": [k for k, _ in RULES], "order": "alternate yeast and plant queues, then role priority and trait ID within queue, yeast first within trait then primary accession"}
    return plan, exclusions, groups, indexes, paths, bound, shared, ids, closed


def context(raw):
    """Bind the role note to all DE and FUNCTION lines, without exporting excerpts."""
    if reason := p.source_reason(raw):
        return None, reason
    lines = raw.splitlines(keepends=True)
    de = [i for i, line in enumerate(lines) if line.startswith(b"DE   ")]
    spans = [p.pre.review._span(lines, de[0], de[-1] + 1, "DE")]
    for i, line in enumerate(lines):
        if line.startswith(b"CC   -!- FUNCTION:"):
            end = i + 1
            while end < len(lines) and lines[end].startswith(b"CC       "):
                end += 1
            spans.append(p.pre.review._span(lines, i, end, "CC FUNCTION"))
    texts = []
    for span in spans:
        parts = [line[5:].strip() for line in span.pop("text").splitlines()]
        joined = re.sub(r"(?<=\S)-\n", "-", "\n".join(parts)).replace("\n", " ")
        if blocked(joined) or blocked(" ".join(parts)):
            return None, "excluded_source"
        clean = " ".join(re.sub(r"\{[^{}]*\}", "", joined).split())
        if span["field"] == "CC FUNCTION" and not clean.partition("FUNCTION:")[2].strip(" ."):
            return None, "missing_function_context"
        texts.append(clean)
    check(len(texts) >= 2, "missing FUNCTION")
    return (spans, texts), ""


def note(pid, role, raw, saved, used, interactive):
    if pid in used:
        return used[pid], ""
    parsed, reason = context(raw)
    if reason:
        return None, reason
    spans, texts = parsed
    proof = {"entry_sha256": digest(raw), "spans": spans, "role": role, "review": "provisional_AI"}
    if pid in saved:
        result = saved[pid]
        decision, rationale = result["decision"], result["rationale"]
        check(equal_json(result, dict(proof, decision=decision, rationale=rationale)), "note drift")
    else:
        check(interactive, "unreviewed carrier in replay")
        print(pid, role, *texts, sep="\n", flush=True)
        decision, _, rationale = input("direct or hold, then evidence note > ").strip().partition(" ")
    check(decision in ("direct", "hold") and isinstance(rationale, str) and 15 <= len(rationale) <= 400
          and rationale.isprintable(), "invalid role note")
    used[pid] = dict(proof, decision=decision, rationale=rationale)
    return used[pid], ""


def evaluate(position, trait, choices, records, sources, bound, saved, used, interactive):
    refs, _, profiles, dat, _ = sources
    path, oid, raw, doc = records(trait)
    item = {"position": position, "trait_id": trait, "blob": oid, "record_sha256": digest(raw),
            "record_path": path}
    if path in bound or any(blocked(str(x)) for x in (path, doc["label"], doc.get("definition", ""))):
        return item, "excluded_record"
    stored = {ex["protein_id"] for ex in doc.get("canonical_examples") or []}
    choice = next((x for x in choices if x[1] in stored), None)
    if choice is None:
        return item, "no_stored_match"
    tier, pid, priority = choice
    role = RULES[priority][0]
    item.update(protein_id=pid, taxon_id=d.TAXA[tier], role=role)
    before = d.coverage(doc, path, refs)
    if any(before[k] for k in ("linked", "qualified", "strict")):
        return item, "already_linked_or_qualified"
    if reason := p.source_reason(dat[pid]):
        return item, reason
    identity, changed, _, classes = q.identity(pid, sources)
    check(identity["taxon_id"] == d.TAXA[tier], "carrier tier drift")
    snap = p.pre.review._snapshot(SimpleNamespace(trait_id=trait, protein_id=pid),
                                  doc, refs, profiles[pid][0], changed, classes)
    item.update(classification_rank=snap["classification_rank"], classification_count=len(classes))
    if snap["issues"]:
        return item, ",".join(snap["issues"])
    db, acc = trait.split(":")
    if dat[pid].count(f"\nDR   {db}; {acc};".encode()) != 1:
        return item, "missing_or_ambiguous_DAT_membership"
    proof, reason = note(pid, role, dat[pid], saved, used, interactive)
    if reason or proof["decision"] != "direct":
        return item, reason or "insufficient_positive_role"
    result, reason = d.evidence(trait, pid, sources, raw, doc, path, snap["example_number"] - 1,
                                before, proof)
    if reason:
        return item, reason
    check(result["blob"] == oid and (trait, pid) == pair(result)
          and result["qualification"] == q.LEGACY and result["coordinate_claims"] == 0
          and result["added_fields"] == {k: identity[k] for k in q.PIN_FIELDS}
          and result["record_sha256"] == result["reversed_sha256"] == item["record_sha256"]
          and result["projected_sha256"] != result["record_sha256"]
          and result["projected"]["strict"] == result["projected"]["linked"] == 1
          and result["projected"]["qualified"] == result["prior"]["qualified"] == 0
          and result["classification_rank"] <= result["classification_cap"] == 12
          and result["full_byte_reversal"] and result["unchanged_siblings"] == before["siblings_checked"],
          "projection drift")
    return {**item, **result}, ""


def receipt(stage, plan_sha, rows, holds, used, shared_count, control=None):
    return serialized({"stage": stage, "plan_sha256": plan_sha, "control_sha256": control,
                       "rows": rows, "skipped": holds, "role_notes": used,
                       "review": "provisional_AI", "status": "identity_preview_only",
                       "traits_checked": len(rows) + len(holds), "projected_gains": len(rows),
                       "proteins": len({r["protein_id"] for r in rows}),
                       "window_shared_pins": shared_count,
                       "unchanged_siblings": sum(r["unchanged_siblings"] for r in rows),
                       "by_role": dict(Counter(r["role"] for r in rows)),
                       "by_taxon": dict(Counter(r["taxon_id"] for r in rows)),
                       "by_namespace": dict(Counter(r["trait_id"].split(":")[0] for r in rows)),
                       "reasons": dict(Counter(r["reason"] for r in holds)),
                       "writes": 0, "promotions": 0, "approvals": 0})


def ledger(data):
    fields = ("position", "rank", "trait_id", "protein_id", "taxon_id", "role", "reason",
              "classification_rank", "classification_count", "example_number", "dat_dr_line",
              "unchanged_siblings", "blob", "record_sha256", "projected_sha256", "record_path")
    ordered = sorted(data["rows"] + data["skipped"], key=lambda r: r["position"])
    body = [[str(row.get(key, "")) for key in fields] for row in ordered]
    check(all(all(v == "" or v.isprintable() for v in line) for line in body), "invalid ledger value")
    return "".join("\t".join(line) + "\n" for line in [fields, *body]).encode()


def verified(stage, raw, table, plan_sha):
    data = json.loads(raw)
    return serialized({"stage": stage, "plan_sha256": plan_sha, "json_sha256": digest(raw),
                       "tsv_sha256": digest(table), "replay": "identical", "writes": 0,
                       "projected_gains": len(data["rows"]), "holds": len(data["skipped"]),
                       "control_sha256": data["control_sha256"]})


def execute(args, plan, groups, indexes, paths, bound, shared, ids, closed):
    stage = args.stage.removeprefix("verify-")
    verify = args.stage != stage
    out = args.out
    plan_sha = digest(serialized(plan))
    control = None
    saved = {}
    if stage == "batch":
        control = io.read(out / "control.json")
        control_table = io.read(out / "control.tsv")
        first = json.loads(control)
        check(len(first["rows"]) == 1 and control_table == ledger(first)
              and io.pinned(out / "control-verified.json", args.verified_control)
              == verified("control", control, control_table, plan_sha), "wrong control evidence")
        saved = first["role_notes"]
    if verify:
        saved = json.loads(io.read(out / f"{stage}.json"))["role_notes"]
    sources = (*indexes, q.dat_index(paths["dat"], ids), q.fasta_index(paths["fasta"], ids))
    shared_count = a._shared_pins(shared, sources)
    records = a._records(BASE)
    rows, holds, used = [], [], {}
    for position, (trait, choices) in enumerate(groups, 1):
        result, reason = evaluate(position, trait, choices, records, sources, bound, saved, used,
                                  not verify and (stage == "control" or bool(rows)))
        if reason:
            holds.append(dict(result, reason=reason))
            continue
        rows.append(dict(result, rank=len(rows) + 1))
        if len(rows) == 1:
            replay = receipt("control", plan_sha, rows, holds, used, shared_count)
            if stage == "control":
                break
            check(replay == control, "saved control prefix differs")
            print("Replayed control", digest(replay), flush=True)
        if len(rows) == LIMIT:
            break
    seen = {r["trait_id"] for r in rows + holds}
    check(1 <= len(rows) <= LIMIT and not seen & closed and len(rows + holds) == len(seen)
          and seen == {t for t, _ in groups[:len(seen)]}
          and (stage == "control" or len(rows) == LIMIT or len(seen) == len(groups)),
          "incomplete or overlapping partition")
    io.check_unique(rows, [])
    raw = receipt(stage, plan_sha, rows, holds, used, shared_count, digest(control) if control else None)
    table = ledger(json.loads(raw))
    check(checkpoint() == plan["helper_sha256"], "workspace drift")
    io.save(out, f"{stage}.json", raw, not verify)
    io.save(out, f"{stage}.tsv", table, not verify)
    obj = json.loads(io.read(out / f"{stage}.json"))
    disk = io.table(io.read(out / f"{stage}.tsv"))
    check(equal_json(obj["rows"], rows) and equal_json(obj["skipped"], holds)
          and obj["role_notes"] == used and len(disk) == len(seen)
          and {r["trait_id"] for r in disk} == seen and table == ledger(obj), "readback drift")
    if verify:
        io.save(out, f"{stage}-verified.json", verified(stage, raw, table, plan_sha), True)
    print("Gains, holds, distinct carriers", len(rows), len(holds), obj["proteins"], flush=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "verify-control", "batch", "verify-batch"))
    parser.add_argument("--dry-run", action="store_true", required=True)
    parser.add_argument("--profiles", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=PRIVATE)
    parser.add_argument("--verified-control")
    args = parser.parse_args()
    check(args.out.resolve() == args.out and args.out.is_relative_to(PRIVATE)
          and (args.verified_control is not None) == args.stage.endswith("batch"), "gate or path mismatch")
    plan, excluded, *inputs = setup(args)
    planning = args.stage == "plan"
    if planning:
        args.out.mkdir(parents=True, exist_ok=False)
    io.save(args.out, "plan.json", serialized(plan), planning)
    io.save(args.out, "exclusions.tsv", excluded, planning)
    check(checkpoint() == plan["helper_sha256"], "checkout drift")
    if not planning:
        execute(args, plan, *inputs)


if __name__ == "__main__":
    main()
