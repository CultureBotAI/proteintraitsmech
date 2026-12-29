"""PTM M5 #1966, 2026-12-28. Seal up to 50 unvisited InterPro legacy examples.

Offline Python -B from the dedicated sparse worktree. Inputs are the merged
Git objects, refreshed index, prior M5 receipts under --work-root, frozen
Swiss-Prot DAT and FASTA and the original profile stream.
--prior-plan points to the original frozen metadata proposal. --out is a fresh
private sibling of the checkout. Run plan, inspect its manifest, then control
with --plan-sha256 and repeat with both pins. The CLI can only project rank
one. The remaining visits require separate release. No record writer, role
assignment, coordinates, qualification, substitution or backfill.
"""

import argparse
from collections import Counter
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import m5_interpro_deferred_37 as deferred
import m5_registry_index_1966 as refresh
import m5_registry_round_20261228 as old
from m5_registry_batch_qa import ROOT, check, digest, equal_json, pair, serialized

tail, previous = deferred.tail, deferred.previous
a, d, io, q = tail.a, tail.d, tail.io, tail.q
BASE = refresh.BASE
SCRIPT = "scripts/adhoc/m5_interpro_next50_1966.py"
COUNT = 50
ORIGINAL_PLAN = "2db9b1801878039202391d966e0e810e963d809891ead2607a42e1850c2e7a66"
EARLY_NOTES = "ae17786b21b0b088b8ed26bf8bbc980df1a0f4add706a3c3a50705ffa291ad61"
INITIAL = "177bdfe93ad2e130ee11c0e90230cc678b11ba11"
INDEX = {
    "plan.json": "50a3ec1b5ef829e15678dbee7f4c4a8615ae76435e8153e5b870cbb1dddf2ee6",
    "control.json": "471357d1edbcadee3b8a1afa35e0f67e4374d405e13e0e2a623ac36fd7682df7",
    "full.json": "a5c7b634194efe9ff3f81eef6572c67d00361836ff684dd2a2225beba1f1e4d5",
}
# Literal reviewed names for narrow, ordinary cell-maintenance inventory.
# These patterns order metadata only. No functions are inferred from a sequence.
PATTERNS = (
    r"\b(?:DNA-directed )?RNA polymerase (?:I|II|III|I/II/III) subunit\b",
    r"\b(?:splicing factor|pre-mRNA.splicing|spliceosom\w*|U[12456] (?:small nuclear|snRNP)|"
    r"small nuclear ribonucleoprotein|splicing (?:protein|complex)|RNA splicing)\b",
    r"\b(?:translation (?:initiation|elongation|termination|release) factor|"
    r"elongation factor [12]|ribosomal (?:subunit )?protein|ribosome (?:assembly|biogenesis))\b",
    r"\b(?:ATP synthase (?:subunit|protein)|cytochrome c oxidase subunit|"
    r"ubiquinol.cytochrome c reductase|NADH dehydrogenase .*subunit|"
    r"mitochondrial processing peptidase|mitochondrial (?:ribosomal|import))\b",
    r"\b(?:chaperonin|T-complex protein 1|prefoldin subunit|proteasome (?:subunit|regulatory)|"
    r"protein disulfide.isomerase|signal recognition particle|nuclear pore complex|nucleoporin)\b",
    r"\b(?:histone [Hh][1234]|nucleosome assembly|chromatin assembly factor|"
    r"transcription initiation factor TFI|mediator of RNA polymerase II|"
    r"RNA exosome|exosome complex|rRNA.processing|RNA-processing protein|"
    r"polyadenylation factor|cleavage and polyadenylation)\b",
    r"\b(?:tRNA ligase|aminoacyl.tRNA synthetase|tRNA synthetase|tRNA.splicing|"
    r"phosphoglycerate kinase|citrate synthase|malate dehydrogenase|pyruvate dehydrogenase|"
    r"triosephosphate isomerase|fructose.bisphosphate aldolase|phosphoglycerate mutase)\b",
)
UNSUITABLE = re.compile(
    r"\b(?:stress|injury|damage|inhibitor|suppressor|uncharacterized|putative|hypothetical|"
    r"precursor of|transpos\w*|mobile element|bacterial|bacteri\w*|fungicid\w*|transformation|"
    r"pest|immune|biotic|microbial|secretion system|parasit\w*|symbion\w*|pathogen\w*)\b", re.I)
ORDER = ("Choose one eligible inventory match per trait by taxon (559292 before 3702), "
         "name rule number, accession, example number. Sort each taxon by rule number, "
         "trait CURIE, accession and example number. Alternate taxa starting with yeast. "
         "Seal the first 50 at most. No replacements, including on failure.")
FIELDS = ("rank", "trait_id", "protein_id", "taxon_id", "example_number", "name_rule",
          "record_path", "blob", "registry_line", "registry_row_sha256")


def guard():
    index_code = refresh.checkpoint()
    check(sys.dont_write_bytecode and ROOT / SCRIPT == Path(__file__).resolve()
          and q._MAX_CLASSIFICATIONS == 12 and q.RELEASE == "2026_03"
          and d.TAXA == ("NCBITaxon:559292", "NCBITaxon:3702")
          and io.revision(f"{BASE}:data/grounding") == io.revision(f"{d.BASE}:data/grounding")
          and io.revision(f"{BASE}:data/methods") == io.revision(f"{tail.BASE}:data/methods"),
          "base, grounding or cap drift")
    for module in (old, previous, tail, deferred, a, d, q, tail.p, tail.p.pre, tail.p.pre.review, io.writer):
        path = Path(module.__file__).resolve()
        check(io.read(path) == io.blob(BASE, path.relative_to(ROOT).as_posix()), "dependency mismatch")
    return dict(launcher=digest(io.read(ROOT / SCRIPT)), index_launcher=index_code)


def read_index(folder, code):
    docs = {k: json.loads(io.pinned(folder / k, sha)) for k, sha in INDEX.items()}
    plan, one, full = (docs[k] for k in INDEX)
    check(all(obj["base"] == BASE and obj["traits"] == refresh.TRAITS
              and obj["registry_sha256"] == q.HASHES["registry"] and obj["inventory_only"] is True
              and obj["helper_sha256"] == code["index_launcher"] for obj in docs.values())
          and (plan["stage"], one["stage"], full["stage"]) == ("plan", "control", "full")
          and one["plan_sha256"] == full["plan_sha256"] == INDEX["plan.json"]
          and full["control_sha256"] == INDEX["control.json"]
          and [r for r in full["rows"] if r["path"] == plan["control_path"]] == one["rows"]
          and len({r["trait_id"] for r in full["rows"]}) == len({r["path"] for r in full["rows"]})
          == len(full["rows"]) == full["counts"]["match"], "unverified refreshed inventory")
    return full


def immediate_carriers(earlier, later):
    extra = {r["protein_id"] for r in earlier["rows"] if r["rank"] in previous.HELD}
    return previous.held_carriers(earlier, later) | extra, extra


def verify_partition(kept, earlier, later, context):
    installed = kept + later["rows"]
    additional = [r for r in earlier["rows"] if r["rank"] in previous.HELD]
    caps = [r for r in context["rows"] if r["disposition"] == "outside_stored_cap"]
    held = earlier["skipped"] + caps + additional + later["skipped"]
    blocked, extra = immediate_carriers(earlier, later)
    all_rows = installed + held
    check(len(installed) == 107 and len(held) == 96 and len(extra) == 2 and len(blocked) == 12
          and len({r["trait_id"] for r in all_rows}) == len({io.record_path(r) for r in all_rows}) == 203
          and blocked.isdisjoint(r["protein_id"] for r in installed), "installation or hold overlap")
    for base, end, rows in ((INITIAL, deferred.BASE, kept), (deferred.BASE, BASE, later["rows"])):
        changes = q.git("diff", "--no-renames", "--name-only", base, end, "--", "data/traits")
        check(sorted(changes.decode().splitlines()) == sorted(io.record_path(r) for r in rows),
              "landed trait set drift")
    for row in all_rows:
        path = io.record_path(row)
        check(io.revision(f"{tail.BASE}:{path}") == row["blob"]
              and digest(io.blob(tail.BASE, path)) == row["record_sha256"], "prior preimage mismatch")
    for row in installed:
        check(digest(io.blob(BASE, io.record_path(row))) == row["projected_sha256"], "landing drift")
    for row in held:
        check(io.revision(f"{BASE}:{io.record_path(row)}") == row["blob"], "changed hold")
    return installed, held, blocked, extra


def history(work, full, links):
    archive = SimpleNamespace(round=work / tail.ROUND, reconciliation=work / "registry-round-install-20261228")
    io.pinned(archive.reconciliation / "lead/install-qa.md", deferred.QA)
    kept = previous.screened(archive)
    earlier, later = previous.scope_ledgers(archive)
    deferred.partition(kept, earlier, later)
    # Load only data from previous workspaces. All executed code belongs to this checkout.
    original = io.verify_manifest(archive.round / "registry", tail.MANIFEST)
    check(digest(original["work/" + tail.ORIGINAL]) == tail.HELPER, "prior helper drift")
    frozen = {k: io.pinned(archive.round / k, sha) for k, sha in tail.PINS.items()}
    context = json.loads(frozen["context/batch.json"])
    summary = json.loads(frozen["context/joined-final.json"])["role_review"]
    sealed = SimpleNamespace(plan=json.loads(original[".temp/plan.json"]),
                             prior={"exclusions.tsv": original[".temp/exclusions.tsv"]}, context=context)
    closed, bound, shared = tail.restrictions(work, sealed, links)
    before = len(closed)
    installed, held, blocked, extra = verify_partition(kept, earlier, later, context)
    paths = {io.record_path(r) for r in installed}
    historical = json.loads(frozen["context/index-full-pinned.json"])
    check([r for r in historical["rows"] if r["path"] not in paths] == full["rows"]
          and len(historical["rows"]) - len(full["rows"]) == len(paths), "inventory delta drift")
    visits = earlier["rows"] + earlier["skipped"] + later["rows"] + later["skipped"]
    check(sorted(r["position"] for r in visits) == list(range(1, 179))
          and len({r["trait_id"] for r in visits} - closed) == 178
          and all(r["trait_id"] in closed for r in context["rows"]), "historical visit drift")
    closed.update(r["trait_id"] for r in visits)
    check(len(closed) == 25412 and all(r["trait_id"] in closed for r in installed + held),
          "missing historical closure")
    audit, _, _, _, _, skips = tail.p.pre.read_inputs(work)
    notes = json.loads(io.pinned(work / "sequence-round-20261226/registry/.temp/cohort/role-review.json",
                                 EARLY_NOTES))
    # Avoid every named prior reservation, skip, role-limited case and recent carrier, even on another trait.
    older = {r["protein_id"] for r in shared + skips} | set(notes)
    dispositions = audit["audit"]["rows"]
    older.update(r["original"]["protein_id"] for r in dispositions)
    withheld = [r["original"]["protein_id"] for r in dispositions if r.get("status") == "withheld"]
    check(len(withheld) == 2 and len(set(withheld) - blocked) == 1
          and set(withheld) <= older, "earlier subject exclusion drift")
    prior_window = io.pinned(archive.reconciliation / "continuation/receipts/window.json",
                             sealed.plan["window_sha256"])
    avoid = blocked | older | {pid for _, choices in json.loads(prior_window) for _, pid, _ in choices}
    avoid.update(r["protein_id"] for r in installed + held if r.get("protein_id"))
    check(summary["direct_role_approvals"] == 0 and blocked <= avoid, "missing role limitations")
    closed_paths = bound | {io.record_path(r) for r in installed + held}
    totals = dict(previous_union=before, closed_traits=len(closed), previous_visits=len(visits),
                  installed=len(installed), held=len(held), held_carriers=len(blocked),
                  subject_union=len(set(withheld) | blocked), withheld_dispositions=len(withheld),
                  audit_sha256=tail.p.pre.AUDIT, additional_source_carriers=len(extra), older_carriers=len(older),
                  all_avoided_carriers=len(avoid), context=context["dispositions"], roles=summary,
                  old_sets=sealed.plan["history"]["sets"], old_inputs=sealed.plan["history"]["reservations"],
                  previous_manifest=tail.MANIFEST, reconciliation=previous.SCOPE, prior_notes=EARLY_NOTES,
                  index_delta=len(paths))
    return SimpleNamespace(closed=closed, paths=closed_paths, avoid=avoid, blocked=blocked, totals=totals)


def priority(label):
    if d.UNCERTAIN.search(label) or "fragment" in label.lower() or UNSUITABLE.search(label):
        return None
    return next((n for n, pattern in enumerate(PATTERNS, 1) if re.search(pattern, label, re.I)), None)


def propose(rows, refs, locations, exclusions, limit=COUNT):
    """Metadata only. One deterministic choice per trait before the first live visit."""
    pools = [[], []]
    seen = set()
    for row in rows:
        trait, path = row["trait_id"], row["path"]
        if (row["source"] != "InterPro" or not re.fullmatch(r"InterPro:IPR[0-9]{6}", trait)
                or not re.fullmatch(r"data/traits/sequence/(?:domain|homologous_superfamily|repeat|family)"
                                    r"/interpro/[^/]+\.yaml", path)
                or not path.endswith("-" + trait.split(":")[1].lower() + ".yaml")
                or trait in exclusions.closed or path in exclusions.paths
                or tail.restricted(old, [path]) or UNSUITABLE.search(path)):
            continue
        check(trait not in seen, "duplicate inventory trait")
        seen.add(trait)
        choices = []
        for match in row["matches"]:
            pid = match["protein_id"]
            if (match["profile"] is not True or match["stored"] is not True or pid in exclusions.avoid
                    or not re.fullmatch(r"UniProtKB:[A-Z0-9]+", pid)):
                continue
            ref = refs[pid]
            label, taxon = ref["protein_label"], ref["taxon_id"]
            if (ref["reviewed"] is not True or taxon not in d.TAXA or ref["uniprot_release"] != q.RELEASE
                    or tail.restricted(old, [label])):
                continue
            rule = priority(label)
            if rule:
                choices.append((d.TAXA.index(taxon), rule, pid, match["number"]))
        if choices:
            tier, rule, pid, number = min(choices)
            pools[tier].append((rule, trait, pid, number, path, row["blob"]))
    ordered = []
    for pair_of_choices in zip_longest(*map(sorted, pools)):
        for choice in pair_of_choices:
            if choice is None:
                continue
            rule, trait, pid, number, path, blob = choice
            line, sha = locations[pid]
            ordered.append(dict(rank=len(ordered) + 1, trait_id=trait, protein_id=pid,
                                taxon_id=refs[pid]["taxon_id"], name_rule=rule, example_number=number,
                                record_path=path, blob=blob, registry_line=line, registry_row_sha256=sha))
    return ordered[:limit], [len(pool) for pool in pools]


def lines(values):
    return "".join(value + "\n" for value in sorted(values)).encode()


def plan_files(items, totals, full, exclusions, code):
    check(0 < len(items) <= COUNT and len({r["trait_id"] for r in items}) == len(items)
          and len({r["record_path"] for r in items}) == len(items)
          and [r["rank"] for r in items] == list(range(1, len(items) + 1))
          and all(r["trait_id"] not in exclusions.closed and r["record_path"] not in exclusions.paths
                  and r["protein_id"] not in exclusions.avoid for r in items), "proposal overlap or order drift")
    files = {"excluded-traits.txt": lines(exclusions.closed), "held-carriers.txt": lines(exclusions.blocked),
             "avoided-carriers.txt": lines(exclusions.avoid), "proposal.json": serialized(items),
             "proposal.tsv": ("\t".join(FIELDS) + "\n" + "".join(
                 "\t".join(str(r[k]) for k in FIELDS) + "\n" for r in items)).encode()}
    check(len(io.table(files["proposal.tsv"])) == len(items), "ledger encoding drift")
    plan = dict(original_selection=ORIGINAL_PLAN, base=BASE, tree=refresh.TREE, trait_tree=refresh.TRAITS, code=code,
                sources=q.HASHES, catalog_sha256=d.CATALOG, index_sha256=INDEX, census=refresh.CENSUS,
                history=exclusions.totals, python=sys.version.split()[0], order=ORDER, eligible_metadata=totals,
                index_records=full["records"], registry_gaps=full["counts"]["match"],
                interpro_gaps=full["by_source"]["InterPro"], interpro_stored=full["stored_by_source"]["InterPro"],
                files={k: digest(v) for k, v in files.items()}, visits=len(items),
                proteins=len({r["protein_id"] for r in items}), by_taxon=dict(Counter(r["taxon_id"] for r in items)),
                limit=COUNT, stored_cap=q._MAX_CLASSIFICATIONS, control_rank=1, substitutions=False, backfill=False,
                candidate_checks=0, writes=0, approvals=0, qualification_changes=0)
    files["plan.json"] = serialized(plan)
    return files


def prepare(args, code):
    work = args.work_root.resolve()
    full = read_index(args.index.resolve(), code)
    catalog = json.loads(io.pinned(work / a.CATALOG, d.CATALOG))
    config = dict(inputs=dict(dat=str(work / a.DAT), fasta=catalog["local_path"],
                              profiles=str(args.profiles.resolve())))
    paths, links, indexes = a._sources(work, config, BASE)
    exclusions = history(work, full, links)
    items, totals = propose(full["rows"], indexes[0], indexes[1], exclusions)
    files = plan_files(items, totals, full, exclusions, code)
    check_original_plan(args.prior_plan.resolve(), files)
    if args.stage == "plan":
        for key in ("dat", "fasta"):
            check(d.file_hash(paths[key]) == q.HASHES[key], "archive drift")
    return SimpleNamespace(files=files, items=items, paths=paths, indexes=indexes, exclusions=exclusions,
                           inventory={r["trait_id"]: r for r in full["rows"]})


def metadata_context(raw):
    """Check presence, field boundaries and exclusions only. Return no text or role evidence."""
    lines = raw.splitlines(keepends=True)
    de = [i for i, line in enumerate(lines) if line.startswith(b"DE   ")]
    check(de and de == list(range(de[0], de[-1] + 1))
          and sum(line.startswith(b"DE   RecName: Full=") for line in lines) == 1,
          "invalid description")
    ranges = [("DE", de[0], de[-1] + 1)]
    for start, line in enumerate(lines):
        if line.startswith(b"CC   -!- FUNCTION:"):
            end = start + 1
            while end < len(lines) and lines[end].startswith(b"CC       "):
                end += 1
            ranges.append(("CC FUNCTION", start, end))
    spans = []
    empty = len(ranges) == 1
    for field, start, end in ranges:
        block = b"".join(lines[start:end])
        parts = [line[5:].decode().strip() for line in lines[start:end]]
        joined = re.sub(r"(?<=\S)-\n", "-", "\n".join(parts)).replace("\n", " ")
        if (tail.p.pre.review._excluded_span(block.decode()) or old.blocked(joined)
                or old.blocked(" ".join(parts)) or tail.restricted(old, [joined, " ".join(parts)])):
            return [], "excluded_source"
        if field == "DE" and "fragment" in joined.casefold():
            return [], "excluded_source"
        if field == "CC FUNCTION":
            body = re.sub(r"\{[^{}]*\}", "", joined.partition("FUNCTION:")[2])
            empty |= not any(c.isalpha() for c in body)
        spans.append(dict(field=field, start=start + 1, end=end, lines_sha256=digest(block)))
    if empty:
        return [], "missing_function_context"
    return spans, ""


def check_original_plan(root, files):
    """Pin the first selection without depending on its superseded control implementation."""
    prior = io.verify_manifest(root, ORIGINAL_PLAN)
    for key in ("proposal.json", "proposal.tsv", "excluded-traits.txt", "held-carriers.txt",
                "avoided-carriers.txt"):
        check(prior[key] == files[key], f"frozen order or exclusion drift in {key}")


def inspect_one(item, exclusions, gap, sources, records):
    """The same read-only path applies to any sealed rank. A hold consumes the slot."""
    trait, pid = pair(item)
    check(trait not in exclusions.closed and item["record_path"] not in exclusions.paths
          and pid not in exclusions.avoid and pid not in exclusions.blocked, "closed subject or trait")
    refs, locations, profiles, dat, _ = sources
    path, oid, raw, doc = records(trait)
    check((path, oid) == (item["record_path"], item["blob"])
          and doc["identifier"] == trait and doc["trait_axis"] == "SEQUENCE"
          and (item["registry_line"], item["registry_row_sha256"]) == locations[pid],
          "record, class or registry drift")
    status, actual = refresh.index.entry(doc, path, oid, refs)
    check(status == "match" and equal_json(actual, gap), "index mismatch")
    common = dict(item, record_sha256=digest(raw))

    def hold(reason):
        return dict(common, disposition="held", reason=reason)

    if tail.record_blocked(old, path, doc):
        return hold("record_scope")
    before = d.coverage(doc, path, refs)
    if any(before[k] for k in ("linked", "strict", "qualified")):
        return hold("prior_link_or_qualification")
    ref = refs[pid]
    if pid not in profiles:
        return hold("missing_eligible_profile")
    profile = profiles[pid][0]
    if (ref["taxon_id"] != item["taxon_id"] or item["taxon_id"] not in d.TAXA
            or priority(ref["protein_label"]) != item["name_rule"]
            or tail.source_blocked(old, dat[pid], ref["protein_label"], profile["name"])):
        return hold("source_scope")
    spans, reason = metadata_context(dat[pid])
    if reason:
        return hold(reason)
    # Only field boundaries and digests are retained. Never infer a role or a residue site.
    check(spans[0]["field"] == "DE" and len(spans) >= 2
          and all(s["field"] == "CC FUNCTION" for s in spans[1:]), "incomplete context")
    if not tail.dat_member(trait, dat[pid]):
        return hold("missing_or_ambiguous_DAT_membership")
    if profile["traits"].count(trait) != 1 or profile["axes"].get(trait) != "SEQUENCE":
        return hold("profile_membership")
    info, changed, _, classes = q.identity(pid, sources)
    snap = tail.p.pre.review._snapshot(SimpleNamespace(trait_id=trait, protein_id=pid), doc, refs,
                                       profile, changed, classes)
    if snap["issues"]:
        return hold(",".join(snap["issues"]))
    check(snap["example_number"] == item["example_number"] and info["taxon_id"] == item["taxon_id"],
          "stored example drift")
    example = doc["canonical_examples"][item["example_number"] - 1]
    if (example.get("source") != "SWISSPROT_PROFILE" or example.get("qualification_status", q.LEGACY) != q.LEGACY
            or any(k in example for k in (*q.PIN_FIELDS, "sequence", "features", "trait_occurrences"))):
        return hold("not_legacy_accession_only")
    evidence, reason = d.evidence(trait, pid, sources, raw, doc, path, item["example_number"] - 1, before, None)
    if reason:
        return hold(reason)
    check(evidence["blob"] == oid and evidence["record_path"] == path and pair(evidence) == pair(item)
          and evidence["record_sha256"] == evidence["reversed_sha256"] == digest(raw)
          and evidence["projected_sha256"] != digest(raw) and evidence["full_byte_reversal"] is True
          and evidence["unchanged_siblings"] == len(doc["canonical_examples"]) - 1
          and evidence["classification_rank"] <= evidence["classification_cap"] == 12
          and evidence["stored_classifications"] == classes[:12] and evidence["qualification"] == q.LEGACY
          and evidence["added_fields"] == {k: info[k] for k in q.PIN_FIELDS}
          and evidence["projected"]["linked"] == evidence["projected"]["strict"] == 1
          and evidence["projected"]["qualified"] == evidence["coordinate_claims"] == 0
          and evidence["schema_and_semantics_before_after"] == "pass", "non-identity change")
    for key in ("trait_label", "protein_label", "dat_dr"):
        evidence.pop(key)
    return {**common, **evidence, "disposition": "identity_preview", "source_spans": spans,
            "review_scope": "identity_only", "role_assigned": False}


def visit_prefix(items, evaluate, count, expected_first=None):
    """Only a separately released run may pass a verified first row to continue."""
    check(1 <= count <= len(items) <= COUNT and (count == 1 or expected_first), "control required")
    rows = []
    for i, item in enumerate(items[:count], 1):
        check(item["rank"] == i, "changed order")
        row = evaluate(item)
        check(all(row[k] == v for k, v in item.items()) and row["disposition"] in {"identity_preview", "held"},
              "substitution or missing decision")
        if i == 1 and expected_first is not None:
            check(equal_json(row, expected_first) and row["disposition"] == "identity_preview",
                  "control replay differs")
        rows.append(row)
    return rows


def manifest(files):
    return "".join(f"{digest(raw)}  {key}\n" for key, raw in sorted(files.items())).encode()


def verify_plan(out, sha, files):
    observed = io.verify_manifest(out, sha, set(files))
    check(observed == files and io.read(out / "SHA256SUMS") == manifest(files), "sealed plan drift")


def control(state, plan_pin):
    first = state.items[0]
    ids = {first["protein_id"]}
    sources = (*state.indexes, q.dat_index(state.paths["dat"], ids), q.fasta_index(state.paths["fasta"], ids))
    records = a._records(BASE)
    rows = visit_prefix(state.items, lambda item: inspect_one(
        item, state.exclusions, state.inventory[item["trait_id"]], sources, records), 1)
    result = dict(stage="control", base=BASE, plan_sha256=plan_pin, sources=q.HASHES, rows=rows,
                  examined=len(rows), pending=len(state.items) - len(rows), writes=0, promotions=0, approvals=0,
                  projected=sum(r["disposition"] == "identity_preview" for r in rows), backfill=False)
    return serialized(result)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "repeat"))
    parser.add_argument("--dry-run", required=True, action="store_true")
    for key in ("work-root", "profiles", "out", "index", "prior-plan"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--control-sha256")
    args = parser.parse_args()
    out = args.out
    check(out == out.resolve() and out.parent == ROOT.parent and out != ROOT
          and (args.stage != "plan") == bool(args.plan_sha256)
          and (args.stage == "repeat") == bool(args.control_sha256), "invalid output or pin")
    code = guard()
    state = prepare(args, code)
    plan_dir = out / "plan"
    if args.stage == "plan":
        check(code == guard(), "workspace drift")
        out.mkdir(mode=0o700)
        plan_dir.mkdir(mode=0o700)
        for key, raw in state.files.items():
            io.save(plan_dir, key, raw, True)
        body = manifest(state.files)
        io.save(plan_dir, "SHA256SUMS", body, True)
        verify_plan(plan_dir, digest(body), state.files)
        return
    verify_plan(plan_dir, args.plan_sha256, state.files)
    earlier = io.pinned(out / "control.json", args.control_sha256) if args.control_sha256 else None
    raw = control(state, args.plan_sha256)
    verify_plan(plan_dir, args.plan_sha256, state.files)
    check_original_plan(args.prior_plan.resolve(), state.files)
    check(code == guard(), "workspace drift")
    io.save(out, args.stage + ".json", raw, True)
    if earlier is not None:
        check(raw == earlier == io.read(out / "control.json"), "control changed")
        one = json.loads(raw)
        aggregate = dict(base=BASE, plan_sha256=args.plan_sha256, control_sha256=digest(raw),
                         control_replay="byte-identical", visits_sealed=len(state.items),
                         checked=one["examined"], remaining=one["pending"], projected=one["projected"],
                         held=one["examined"] - one["projected"], writes=0, approvals=0, promotions=0,
                         coverage_change=0, qualification_change=0, role_claims=0, site_claims=0,
                         registry_gaps=json.loads(state.files["plan.json"])["registry_gaps"],
                         stored_interpro=json.loads(state.files["plan.json"])["interpro_stored"],
                         historical_exclusions=len(state.exclusions.closed),
                         subject_carrier_exclusions=len(state.exclusions.blocked),
                         prior_installed=state.exclusions.totals["installed"], prior_held=state.exclusions.totals["held"])
        io.save(out, "aggregate.json", serialized(aggregate), True)


if __name__ == "__main__":
    main()
