"""PTM M5 registry tail, 2026-12-28. Read-only preflight for frozen visits 104-178.

Run from the dedicated sparse checkout with the project Python -B, --dry-run,
--work-root (M5 archive root), and --profiles (original profiles.jsonl).
Needs local Git objects, the prior round, its QA and sealed inputs, and jq.
The single process keeps the pinned sources in memory. Inspect plan.json and
the canary on disk before supplying the requested digests. Enter provisional
carrier context as 'support <reason>' or 'hold <reason>'. No direct role
approvals. Outputs are exclusive-create private JSON and TSV under --out
(default ../receipts). Use --check SHA256_OF_SHA256SUMS for read-only replay.
No dependency on a moving main, no source downloads or record writes.
"""

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
from types import SimpleNamespace

import m5_registry_component_install as landed
from m5_registry_batch_qa import ROOT, check, digest, equal_json, pair, serialized

p = landed.preview
d, q, a, io = p.d, p.q, p.adapter, p.install
BASE = "cc1aeae667ecb61096c04082c27e85dffc1f8261"
TREE = "831861dc62026b1c4e62d7cdfa82d2e6fd9d24d3"
TRAITS = "e8e7099e1e58081be836e16b20ded4329f4eca2f"
CODE_REV = "20f98572231bee90dda2b6e1e7ed113cde8a1429"
SCRIPT = "scripts/adhoc/m5_registry_tail_20261228.py"
BRANCH = "m5/registry-tail-20261228"
ORIGINAL = "scripts/adhoc/m5_registry_round_20261228.py"
JOIN = "scripts/adhoc/check_registry_round_20261228.jq"
ROUND = "sequence-round-20261228"
MANIFEST = "61c2ffdbd3c18a3830a5fef68db51d4eb7dfd9913812e38c0ffa6886cb52d84c"
HELPER = "9ae8436608e2d7dcd1f887f84e3b7e95d65663dd64d6171f8670ddcc5f398236"
JOIN_SHA = "5fa3d474f95c5d5cac4e6a150871457f9cd1faec7a767e0edb0a77ded4137267"
PINS = {
    "lead/registry-qa.md": "dbffee2ec3270c86e7b3ffbc999083cf435afb818ea3e0852441edc66cf3729f",
    "lead/context-qa.md": "a393e8c10dfef465c6c4847290129f7a64118797f8ec0236924e517a5986273f",
    "round-status.md": "ba6e52a647596969018d08311e24bdf6e51c25f107ded53f803049cc6251d5a2",
    "context/plan.json": "d4842664eb738d0bc715e46263cd067ed741851e0c383f7d57be59084e098c73",
    "context/control.json": "02b349aae405358877de60022c3f94e543f00c74b019c385e1dfeab4cb212787",
    "context/batch.json": "65d9cbd0430b8ca5e5ba7d4af6f9c6cb7596203b1e0dd24ca978db437c0e2518",
    "context/repeat.json": "65d9cbd0430b8ca5e5ba7d4af6f9c6cb7596203b1e0dd24ca978db437c0e2518",
    "context/index-control.json": "7c831f54e8b750c1fad5906911d3b3a0f431536f3eb2fe53939c91d0d8cc64da",
    "context/index-full-pinned.json": "636b8d68c8ce31ecda50ea2a121be6031704c65530912ec0889d40772b042939",
    "context/joined-final.json": "da8c825e32865eb8edc6961cd816f32ba1e37f698207b8aecda55701e649d49b",
}
FIRST, LAST = 104, 178
SUBJECT = re.compile(
    r"agrobacter|virb\d|bacteriophag|\bhosts?\b|plant.microbe|symbio|disease|invasive|invasion|"
    r"transformation.by|pathovar|pseudomon|phytophthor|powdery.mildew|botrytis|oomycet|"
    r"avirulen|defensin|elicitor|salicylic.acid|jasmonat|biotic.stress|antimicrob|"
    r"antifung|anti[-_ /]?bacter|drug|toxigen|venom|poison|cytotox|necros|lethal.factor|"
    r"enterotox|immun|neurotox|neurodegener|amyloid|autophagic.cell.death|"
    r"viral|viroid|virion|retrovir|xanthomon|bacterial.blight|fungal.attack", re.I)
COLS = ("position", "rank", "trait_id", "protein_id", "taxon_id", "shortlist_category",
        "reason", "classification_rank", "classification_count", "example_number", "dat_dr_line",
        "unchanged_siblings", "record_path", "blob", "record_sha256", "projected_sha256")


def guard():
    check(Path.cwd() == ROOT and Path(__file__).resolve() == ROOT / SCRIPT
          and q.git("branch", "--show-current").decode().strip() == BRANCH
          and io.revision("HEAD") == BASE and io.revision("HEAD^{tree}") == TREE
          and io.revision(f"{BASE}:data/traits") == TRAITS
          and io.revision(f"{BASE}:data/grounding") == io.revision(f"{d.BASE}:data/grounding")
          and q._MAX_CLASSIFICATIONS == 12 and q.RELEASE == "2026_03"
          and d.TAXA == ("NCBITaxon:559292", "NCBITaxon:3702"), "checkout or release drift")
    check(not q.git("diff", "--name-only", BASE) and not q.git("diff", "--cached", "--name-only", BASE)
          and q.git("ls-files", "--others").decode().splitlines() == [SCRIPT], "workspace drift")
    for mod in (landed, p, p.pre, p.pre.review, p.previous, q, d, a, io, io.writer, p.plant):
        path = Path(mod.__file__).resolve()
        check(io.read(path) == io.blob(BASE, path.relative_to(ROOT).as_posix()), "dependency drift")
    return digest(io.read(ROOT / SCRIPT))


def archives(work):
    folder = work / ROUND
    frozen = io.verify_manifest(folder / "registry", MANIFEST)
    code = frozen["work/" + ORIGINAL]
    check(len(frozen) == 11 and digest(code) == HELPER and code == io.blob(CODE_REV, ORIGINAL),
          "original launcher mismatch")
    old = SimpleNamespace(**runpy.run_path(str(folder / "registry/work" / ORIGINAL)))
    check(old.BASE == BASE and old.TREE == TREE and old.TRAITS == TRAITS and old.q is q,
          "incompatible selector")
    pins = {name: io.pinned(folder / name, sha) for name, sha in PINS.items()}
    script = io.blob(CODE_REV, JOIN)
    check(digest(script) == JOIN_SHA, "aggregate checker drift")
    prior = {k.removeprefix(".temp/"): v for k, v in frozen.items() if k.startswith(".temp/")}
    prior_plan = json.loads(prior["plan.json"])
    previous = json.loads(prior["batch.json"])
    for stage in ("control", "batch"):
        raw, table = prior[stage + ".json"], prior[stage + ".tsv"]
        check(old.ledger(json.loads(raw)) == table and old.verified(stage, raw, table,
              digest(prior["plan.json"])) == prior[stage + "-verified.json"], "prior receipt mismatch")
    check(previous["control_sha256"] == digest(prior["control.json"])
          and previous["rows"][:1] == json.loads(prior["control.json"])["rows"]
          and prior["batch.tsv"].startswith(prior["control.tsv"])
          and prior_plan["helper_sha256"] == HELPER and prior_plan["source_sha256"] == q.HASHES
          and prior_plan["catalog_sha256"] == d.CATALOG and prior_plan["stored_cap"] == 12
          and prior_plan["base"] == BASE and prior_plan["tree"] == TREE
          and prior_plan["trait_tree"] == TRAITS, "prior binding drift")
    # Reproduce the checked aggregate including #1957, without evaluating any old role again.
    inv = pins["context/index-full-pinned.json"]
    context = json.loads(pins["context/batch.json"])
    joined = subprocess.check_output(["jq", "-e", "-s", script.decode()],
                                     input=b"\n".join([inv, pins["context/batch.json"], prior["batch.json"]]))
    check(equal_json(json.loads(joined), json.loads(pins["context/joined-final.json"]))
          and context["source_sha256"] == q.HASHES and context["batch_sha256"] == landed.BATCH
          and context["rows"][:1] == json.loads(pins["context/control.json"])["rows"]
          and context["control_sha256"] == PINS["context/control.json"], "checked cohort drift")
    inventory = json.loads(inv)
    check(inventory["registry_sha256"] == q.HASHES["registry"]
          and inventory["control_sha256"] == PINS["context/index-control.json"], "inventory drift")
    proofs = {k: digest(v) for k, v in prior.items()}
    return SimpleNamespace(old=old, plan=prior_plan, batch=previous, context=context,
                           prior=prior, digests=proofs, roles=json.loads(joined)["role_review"],
                           index={r["trait_id"]: r for r in inventory["rows"]})


def restrictions(work, sealed, links):
    """Verify historical scopes, retaining the pinned broad screens without repeating discovery."""
    prior = sealed.plan["history"]
    raw = sealed.prior["exclusions.tsv"]
    groups = defaultdict(set)
    rows = io.table(raw)
    for r in rows:
        for reason in r["exclusions"].split(","):
            groups[reason].add(r["trait_id"])
    closed = {r["trait_id"] for r in rows}
    check(len(closed) == len(rows) == prior["union"] == 25234 and digest(raw) == prior["excluded_sha256"]
          and {k: len(v) for k, v in groups.items()} == prior["sets"], "sealed exclusion rows drift")
    facts, bound, manifests = d.qualification()
    before, reserved = p.exclusions(work, links)
    _, _, v2 = landed.inputs(work)
    audit, scope, _, installed, _, skips = p.pre.read_inputs(work)
    visits = a._visits(links, set(map(pair, reserved)), list(map(pair, installed)),
                       list(map(pair, skips)), tuple(scope["terminal"]))
    check(groups["historical_reservations"] == {r["trait_id"] for r in reserved}
          and groups["prefix"] == {t for t, _ in visits}
          and groups["prefix_skips"] == {r["trait_id"] for r in skips}
          and groups["audit_1904"] == {r["original"]["trait_id"] for r in audit["audit"]["rows"]}
          and groups["prior_methods_review_and_prefix"] == before and groups["grounding"] == facts
          and equal_json(manifests, prior["grounding_manifests"])
          and digest(serialized(sorted(before | facts))) == v2["excluded_sha256"]
          and groups["installed_1947"] == {r["trait_id"] for r in v2["rows"]}
          and groups["skipped_1945"] == {r["trait_id"] for r in v2["skipped"]}, "historical scope drift")
    check([(r["position"], r["trait_id"]) for r in v2["skipped"] if r["reason"] == "missing_function_context"]
          == [(r["position"], r["trait_id"]) for r in sealed.context["rows"]]
          and all(r["trait_id"] in closed for r in sealed.context["rows"]), "context overlap")
    for row in v2["rows"]:
        check(digest(io.blob(BASE, row["record_path"])) == row["projected_sha256"], "old record drift")
    follow = json.loads(io.pinned(work / "yeast-identity-preflight-20261226/v1/batch.json",
                                  p.previous.BATCH))["rows"]
    shared = reserved + [{**r, **r["pins"]} for r in installed]
    shared += [{**r, **r.get("identity", {})} for r in follow + v2["rows"] + sealed.context["rows"]]
    return closed, bound, shared


def prior_prefix(sealed, window):
    batch = sealed.batch
    prefix = sorted(batch["rows"] + batch["skipped"], key=lambda r: r["position"])
    check([r["rank"] for r in batch["rows"]] == list(range(1, 51))
          and Counter(r["reason"] for r in batch["skipped"]) == batch["reasons"]
          and len(prefix) == FIRST - 1, "old partition drift")
    for i, row in enumerate(prefix, 1):
        trait, choices = window[i - 1]
        path = io.record_path(row)
        check((row["position"], row["trait_id"]) == (i, trait)
              and io.revision(f"{BASE}:{path}") == row["blob"]
              and digest(io.blob(BASE, path)) == row["record_sha256"], "prefix order or blob drift")
        gap = sealed.index.get(trait)
        if gap:
            check((gap["path"], gap["blob"]) == (path, row["blob"]), "historical index mismatch")
        matches = {r["protein_id"] for r in gap["matches"]} if gap else set()
        if row.get("reason") != "excluded_record":
            check(next((pid for _, pid, _ in choices if pid in matches), None) == row.get("protein_id"),
                  "first stored choice mismatch")
    return prefix


def file_stamp(path):
    s = path.stat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def prepare(work, profiles):
    code = guard()
    sealed = archives(work)
    catalog = json.loads(io.pinned(work / a.CATALOG, d.CATALOG))
    config = {"inputs": {"dat": str(work / a.DAT), "fasta": catalog["local_path"],
                         "profiles": str(profiles)}}
    stamps = {Path(v): file_stamp(Path(v)) for v in config["inputs"].values()}
    paths, links, indexes = a._sources(work, config, BASE)
    refs = indexes[0]
    closed, bound, shared = restrictions(work, sealed, links)
    window, total = sealed.old.shortlist(links, refs, closed)
    ids = {pid for _, choices in window for _, pid, _ in choices}
    check(len(window) == len({t for t, _ in window} - closed) == total == LAST
          and digest(serialized(window)) == sealed.plan["window_sha256"]
          and sum(len(v) for _, v in window) == sealed.plan["window_pairs"] == 195
          and len(ids) == sealed.plan["window_proteins"] == 94, "ordered window drift")
    prefix = prior_prefix(sealed, window)
    closed.update(r["trait_id"] for r in prefix)
    tail = window[FIRST - 1:]
    check(len(tail) == len({t for t, _ in tail} - closed) == 75, "tail overlap")
    sources = (*indexes, q.dat_index(paths["dat"], ids), q.fasta_index(paths["fasta"], ids))
    historical_shared = a._shared_pins(shared, sources)
    checked = a._shared_pins(sealed.batch["rows"], sources)
    check(checked == 37, "old batch pins drift")
    for row in sealed.batch["rows"]:
        info = q.identity(row["protein_id"], sources)[0]
        check(all(equal_json(row[k], v) for k, v in info.items()), "old source or identity drift")
    notes = sealed.batch["role_notes"]
    controls = sealed.roles
    by_visit = {r["position"]: r["protein_id"] for r in prefix if r.get("protein_id")}
    holds = {pid for pid, entry in notes.items() if entry["decision"] == "hold"}
    subjects = {by_visit[n] for n in controls["retain_subject_hold"]}
    limits = {by_visit[r["visit"]]: r["context"] for r in controls["provisional_labels_held"]}
    check(subjects <= holds and len(holds) == 8 and controls["direct_role_approvals"] == 0,
          "lost prior hold")
    plan = {"status": "historical_preflight_only", "base": BASE, "tree": TREE, "trait_tree": TRAITS,
            "helper_sha256": code, "python": sys.version.split()[0], "source_sha256": q.HASHES,
            "catalog_sha256": d.CATALOG, "prior_manifest_sha256": MANIFEST, "original_helper_sha256": HELPER,
            "prior_receipts": sealed.digests, "qa_and_inventory": PINS, "checker_sha256": JOIN_SHA,
            "prior_role_review": controls, "prior_positions": [1, FIRST - 1], "prior_previews": 50,
            "prior_holds": len(sealed.batch["skipped"]), "prior_reasons": sealed.batch["reasons"],
            "context": sealed.context["dispositions"], "exclusions": len(closed) - len(prefix),
            "prior_union_with_prefix": len(closed), "historical_window_carriers": historical_shared,
            "verified_old_carriers": checked, "prefix_sha256": digest(serialized(prefix)),
            "prior_held_sha256": digest(serialized(sealed.batch["skipped"])),
            "window_sha256": digest(serialized(window)), "window_traits": total,
            "original_order": sealed.plan["order"], "tail_sha256": digest(serialized(tail)),
            "positions": [FIRST, LAST], "tail_traits": len(tail), "tail_pairs": sum(len(v) for _, v in tail),
            "tail_proteins": len({pid for _, v in tail for _, pid, _ in v}), "stored_cap": 12,
            "projection_only": True, "revalidate_after_installations": True, "writes": 0, "promotions": 0}
    return SimpleNamespace(plan=plan, sealed=sealed, window=window, prefix=prefix, tail=tail,
                           sources=sources, closed=closed, bound=bound, stamps=stamps, holds=holds,
                           subjects=subjects, limits=limits, historical={r["protein_id"] for r in shared})


def restricted(old, texts):
    for text in texts:
        words = " ".join(str(text).split())
        # Preserve word boundaries. "histone cross-talk" must not produce "necros".
        joined = re.sub(r"(?<=\w)[-_/]+(?=\w)", "", words)
        for value in (words, re.sub(r"[-_/]+", " ", words), joined):
            if old.blocked(value) or SUBJECT.search(value):
                return True
    return False


def record_blocked(old, path, doc):
    synonyms = doc.get("synonyms") or []
    if not isinstance(synonyms, list):
        synonyms = [synonyms]
    return restricted(old, [path, doc["label"], doc.get("definition", ""),
                            doc.get("description", ""), *synonyms])


def source_blocked(old, entry, label, profile):
    fields = [label, profile]
    previous = None
    for line in entry.decode().splitlines():
        tag, text = line[:5], line[5:].strip()
        if line.startswith(("DE   ", "CC   ", "GN   ", "KW   ", "DR   GO;")):
            # Only join wrapped lines within the same annotation. Keep GO rows separate.
            if tag == previous and tag != "DR   " and not text.startswith("-!-"):
                fields[-1] += ("" if fields[-1].endswith("-") else " ") + text
            else:
                fields.append(text)
        previous = tag
    return restricted(old, fields)


def dat_member(trait, entry):
    # This historical window is locked to the two namespaces admitted by FAMILY.
    db, accession = trait.split(":")
    check(db in {"InterPro", "CDD"}, "namespace outside frozen shortlist")
    return entry.count(f"\nDR   {db}; {accession};".encode()) == 1


def assess(state, pid, category, stored, used, ask):
    if pid in used:
        return used[pid]
    raw = state.sources[3][pid]
    parsed, reason = state.sealed.old.context(raw)
    check(not reason, "unfiltered entry")
    spans, texts = parsed
    binding = {"entry_sha256": digest(raw), "spans": spans, "shortlist_category": category,
               "provenance": "provisional_AI", "direct_role_approved": False,
               "prior_label_limit": state.limits.get(pid)}
    if pid in stored:
        note = stored[pid]
        answer, rationale = note["context"], note["rationale"]
        check(equal_json(note, dict(binding, context=answer, rationale=rationale)), "review binding drift")
    else:
        check(ask, "unseen note during replay")
        print(pid, "Shortlist only", category, *texts, sep="\n", flush=True)
        if pid in state.limits:
            print("Prior broad label held. Preserve narrow scope", state.limits[pid])
        answer, _, rationale = input("support or hold, then narrow FUNCTION scope > ").strip().partition(" ")
    check(answer in {"support", "hold"} and isinstance(rationale, str)
          and rationale.isprintable() and 15 <= len(rationale) <= 400, "invalid evidence note")
    used[pid] = dict(binding, context=answer, rationale=rationale)
    return used[pid]


def visit(state, records, position, trait, choices, saved, used, ask):
    check(FIRST <= position <= LAST and (trait, choices) == state.window[position - 1]
          and trait not in state.closed, "visit outside tail")
    old = state.sealed.old
    refs, _, profiles, dat, _ = state.sources
    path, oid, raw, doc = records(trait)
    item = {"position": position, "trait_id": trait, "record_path": path,
            "blob": oid, "record_sha256": digest(raw)}
    if path in state.bound or record_blocked(old, path, doc):
        return item, "excluded_record"
    examples = doc.get("canonical_examples") or []
    existing = {ex["protein_id"] for ex in examples}
    choice = next((x for x in choices if x[1] in existing), None)
    if not choice:
        return item, "no_stored_match"
    tier, pid, priority = choice
    category = old.RULES[priority][0]
    item.update(protein_id=pid, taxon_id=d.TAXA[tier], shortlist_category=category)
    before = d.coverage(doc, path, refs)
    if any(before[k] for k in ("strict", "linked", "qualified")):
        return item, "already_linked_or_qualified"
    if pid in state.subjects:
        return item, "retained_subject_hold"
    if pid in state.holds:
        return item, "retained_role_hold"
    entry = dat[pid]
    # Screen annotation fields before exposing any text for a provisional role note.
    if source_blocked(old, entry, refs[pid]["protein_label"], profiles[pid][0]["name"]):
        return item, "excluded_source"
    _, reason = old.context(entry)
    if reason:
        return item, reason
    info, changed, _, families = q.identity(pid, state.sources)
    check(info["taxon_id"] == d.TAXA[tier] and info["reviewed"] is True
          and info["residues_equal"] is True and info["uniprot_release"] == q.RELEASE,
          "source mismatch")
    snapshot = p.pre.review._snapshot(SimpleNamespace(trait_id=trait, protein_id=pid), doc, refs,
                                      profiles[pid][0], changed, families)
    item.update(classification_rank=snapshot["classification_rank"], classification_count=len(families),
                example_number=snapshot.get("example_number"))
    if snapshot["issues"]:
        return item, ",".join(snapshot["issues"])
    number = snapshot["example_number"]
    gap = state.sealed.index[trait]
    check(gap["path"] == path and gap["blob"] == oid
          and [m for m in gap["matches"] if m["protein_id"] == pid] ==
          [dict(protein_id=pid, number=number, stored=True, profile=True)], "inventory drift")
    if not dat_member(trait, entry):
        return item, "missing_or_ambiguous_DAT_membership"
    note = assess(state, pid, category, saved, used, ask)
    if note["context"] != "support":
        return item, "insufficient_positive_context"
    result, reason = d.evidence(trait, pid, state.sources, raw, doc, path, number - 1, before, note)
    if reason:
        return item, reason
    check(result["blob"] == oid and pair(result) == pair(item) and result["qualification"] == q.LEGACY
          and result["coordinate_claims"] == result["binding_hits"] == result["assertion_hits"] == 0
          and result["added_fields"] == {k: info[k] for k in q.PIN_FIELDS}
          and result["record_sha256"] == result["reversed_sha256"] == item["record_sha256"]
          and result["record_sha256"] != result["projected_sha256"] and result["full_byte_reversal"]
          and result["classification_rank"] <= result["classification_cap"] == 12
          and result["prior"]["strict"] == result["prior"]["qualified"] == result["projected"]["qualified"] == 0
          and result["projected"]["strict"] == result["projected"]["linked"] == 1
          and result["unchanged_siblings"] == len(examples) - 1, "invalid projection")
    # The role note is only about the carrier. Keep it apart from the identity evidence.
    check(result.pop("function_evidence") == note, "context drift")
    return dict(item, **result, context_note_sha256=digest(serialized(note))), ""


def encode(state, stage, rows, skips, used, control=None):
    carriers = {r["protein_id"] for r in rows}
    old_ids = {r["protein_id"] for r in state.sealed.batch["rows"]}
    return serialized({
        "stage": stage, "base": BASE, "plan_sha256": digest(serialized(state.plan)),
        "control_sha256": control, "status": "historical_identity_preview_only",
        "rows": rows, "skipped": skips, "carrier_context_only": used,
        "traits_checked": len(rows) + len(skips), "projected_gains": len(rows), "proteins": len(carriers),
        "by_namespace": dict(Counter(r["trait_id"].split(":")[0] for r in rows)),
        "by_taxon": dict(Counter(r["taxon_id"] for r in rows)),
        "by_shortlist_category": dict(Counter(r["shortlist_category"] for r in rows)),
        "reasons": dict(Counter(r["reason"] for r in skips)),
        "prior_batch_proteins_reused": len(carriers & old_ids),
        "shared_historical_carriers": len(carriers & state.historical),
        "unchanged_siblings": sum(r["unchanged_siblings"] for r in rows),
        "approvals": 0, "writes": 0, "promotions": 0, "revalidate_after_installations": True})


def run(state, stage, saved, interactive, control):
    """No branch to a second selector. Stop at the first gain in control mode."""
    rows, skips, used = [], [], {}
    records = a._records(BASE)
    for position, (trait, choices) in enumerate(state.tail, FIRST):
        ask = interactive and (stage == "control" or bool(rows))
        item, reason = visit(state, records, position, trait, choices, saved, used, ask)
        if reason:
            skips.append(dict(item, reason=reason))
            continue
        rows.append(dict(item, rank=len(rows) + 1))
        if len(rows) == 1:
            prefix = encode(state, "control", rows, skips, used)
            if stage == "control":
                return prefix
            check(prefix == control, "live control mismatch before expansion")
            print("Exact control prefix", digest(prefix), flush=True)
    check(stage == "batch" and rows and len(rows) + len(skips) == len(state.tail)
          and sorted(r["position"] for r in rows + skips) == list(range(FIRST, LAST + 1))
          and len({r["record_path"] for r in rows + skips}) == len(state.tail)
          and {r["trait_id"] for r in rows + skips} == {t for t, _ in state.tail}
          and not {r["trait_id"] for r in rows + skips} & state.closed, "incomplete tail")
    io.check_unique(rows, [])
    return encode(state, stage, rows, skips, used, digest(control))


def ledger(raw):
    obj = json.loads(raw)
    visits = sorted(obj["rows"] + obj["skipped"], key=lambda row: row["position"])
    values = [[str(row.get(k, "")) for k in COLS] for row in visits]
    check(all(all(not s or s.isprintable() for s in line) for line in values), "unsafe ledger value")
    return "".join("\t".join(line) + "\n" for line in [COLS, *values]).encode()


def stable(state, work):
    check(guard() == state.plan["helper_sha256"]
          and all(file_stamp(path) == stamp for path, stamp in state.stamps.items()), "live input drift")
    io.verify_manifest(work / ROUND / "registry", MANIFEST)
    for name, sha in PINS.items():
        io.pinned(work / ROUND / name, sha)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", required=True)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--profiles", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT.parent / "receipts")
    parser.add_argument("--check", metavar="MANIFEST_SHA256")
    args = parser.parse_args()
    out, work = args.out, args.work_root.resolve()
    check(out == out.resolve() and out.parent == ROOT.parent and out != ROOT and sys.dont_write_bytecode,
          "use Python -B and a new private sibling directory")
    if args.check:
        io.verify_manifest(out, args.check)
    else:
        check(not out.exists(), "preserve earlier outputs")
    state = prepare(work, args.profiles.resolve())
    if not args.check:
        out.mkdir(mode=0o700)
    files = {}

    def save(name, raw):
        io.save(out, name, raw, not args.check)
        files[name] = digest(raw)
        return raw

    def gate(name):
        stable(state, work)
        for key, sha in files.items():
            io.pinned(out / key, sha)
        if not args.check:
            check(input(f"Inspected {name} SHA-256 > ").strip() == files[name], "unconfirmed receipt")
        for key, sha in files.items():
            io.pinned(out / key, sha)

    save("window.json", serialized(state.window))
    save("prefix.json", serialized(state.prefix))
    save("tail.json", serialized(state.tail))
    save("plan.json", serialized(state.plan))
    gate("plan.json")
    control = None
    for stage in ("control", "batch"):
        if args.check:
            notes = json.loads(io.read(out / f"{stage}.json"))["carrier_context_only"]
        else:
            notes = json.loads(control)["carrier_context_only"] if control else {}
        raw = run(state, stage, notes, not args.check, control)
        save(stage + ".json", raw)
        save(stage + ".tsv", ledger(raw))
        if stage == "control":
            gate("control.json")
        live = io.pinned(out / f"{stage}.json", digest(raw))
        observed = json.loads(live)
        repeat = run(state, stage, observed["carrier_context_only"], False, control)
        check(repeat == live and ledger(repeat) == io.read(out / f"{stage}.tsv"), "disk replay mismatch")
        save(stage + "-repeat.json", repeat)
        save(stage + "-repeat.tsv", ledger(repeat))
        report = {"stage": stage, "plan_sha256": files["plan.json"], "json_sha256": digest(live),
                  "tsv_sha256": digest(ledger(live)), "control_sha256": observed["control_sha256"],
                  "first": FIRST, "last": FIRST - 1 + observed["traits_checked"],
                  "projected": len(observed["rows"]), "skipped": len(observed["skipped"]),
                  "readback": True, "replay": "byte-identical", "writes": 0, "approvals": 0}
        save(stage + "-verified.json", serialized(report))
        if stage == "control":
            check(len(observed["rows"]) == 1, "not a single control")
            gate("control-verified.json")
            control = io.pinned(out / "control.json", files["control.json"])
    stable(state, work)
    manifest = "".join(f"{sha}  {key}\n" for key, sha in sorted(files.items())).encode()
    io.save(out, "SHA256SUMS", manifest, not args.check)
    io.verify_manifest(out, digest(manifest), set(files))
    print("Verified receipt set", digest(manifest), flush=True)


if __name__ == "__main__":
    main()
