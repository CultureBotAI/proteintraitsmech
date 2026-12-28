"""Private read-only registry preview after PTM #1939 (#1946), 2026-12-27.

Inputs are the merged Git tree, archived M5 decisions and frozen Swiss-Prot
sources. Run plan, then control. Inspect the private receipt before supplying
its absolute path and independent SHA-256 to batch. Keep stdout and stderr
private. Re-run batch and compare the bytes. No writer or role assessment.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import m5_yeast_identity_followup as previous
from m5_registry_batch_qa import ROOT, check, digest, pair, serialized
import select_plant_carbon_registry_cohort as plant

pre = previous.pre
q, d, adapter, install = pre.q, pre.d, pre.adapter, previous.install
BASE = "290cec8ea1199eee7fe2235476f6b6faaba963a8"
TREE = "2f7839e5e6e02313eef2188ca4a210afd0abd35c"
HELPER = "scripts/adhoc/m5_registry_component_preview.py"
OPEN_REVIEW = {"InterPro:IPR064074"}  # #1889
FIELDS = (
    "trait_id", "protein_id", "record_path", "record_sha256", "blob", "example_number",
    "projected_sha256", "added_fields", "prior", "projected", "unchanged_siblings",
    "classification_rank", "classification_count", "classification_cap", "dat_dr_line",
    "full_byte_reversal", "reversed_sha256", "qualification", "coordinate_claims",
)


def checkpoint():
    check(Path.cwd() == ROOT and Path(__file__).resolve() == ROOT / HELPER
          and install.revision("HEAD") == BASE and install.revision("HEAD^{tree}") == TREE,
          "export this helper into an isolated checkout of the merged base")
    check(not q.git("diff", "--name-only", BASE, "--", "scripts", "data", "src", "conf")
          and q.git("ls-files", "--others", "--", "scripts", "data", "src", "conf").decode().splitlines()
          == [HELPER], "unexpected inputs")
    check(install.revision(f"{BASE}:data/grounding") == install.revision(f"{d.BASE}:data/grounding")
          and q._MAX_CLASSIFICATIONS == 12, "grounding or cap drift")
    for module in (previous, pre, q, d, adapter, install, pre.review, plant):
        path = Path(module.__file__).resolve()
        check(install.read(path) == install.blob(BASE, path.relative_to(ROOT).as_posix()), "code drift")
    return d.file_hash(ROOT / HELPER)


def exclusions(work, links):
    """Keep the entire previous visit prefix closed, including other carriers and taxa."""
    _, scope, _, prior, reserved, skips = pre.read_inputs(work)
    merged = json.loads(install.pinned(
        work / "yeast-identity-preflight-20261226/v1/batch.json", previous.BATCH))["rows"]
    install.check_unique(reserved + prior + merged, skips)
    visits = adapter._visits(links, set(map(pair, reserved)), list(map(pair, prior)),
                             list(map(pair, skips)), tuple(scope["terminal"]))
    for group, field in ((prior, "expected_sha256"), (merged, "projected_sha256")):
        for row in group:
            check(pair(row) in visits and digest(install.blob(BASE, install.record_path(row))) == row[field],
                  "previous installation drift")
    closed = {t for t, _ in visits} | {r["trait_id"] for r in reserved} | OPEN_REVIEW
    tables = q.git("ls-tree", "-r", "--name-only", BASE, "data/methods").decode().splitlines()
    for path in tables:
        if path.endswith("-registry-cohort.tsv"):
            closed.update(r["trait_id"] for r in install.table(install.blob(BASE, path)))
    return closed, reserved


def named(label, tier):
    if d.UNCERTAIN.search(label) or d.EXCLUDE.search(label) or "fragment" in label.lower():
        return False
    return (any(re.search(pattern, label, re.I) for _, pattern in d.COMPONENTS)
            or (tier == 1 and bool(plant.CARRIER_LABEL.search(label))))


def shortlist(links, refs, closed):
    groups = defaultdict(list)
    for (tier, trait), ids in sorted(links.items()):
        if trait in closed or not re.fullmatch(r"(?:CDD:cd[0-9]+|InterPro:IPR[0-9]+)", trait):
            continue
        for pid in sorted(ids):
            check(refs[pid]["taxon_id"] == d.TAXA[tier], "tier drift")
            if named(refs[pid]["protein_label"], tier):
                groups[trait].append(pid)
    return dict(groups)


def source_reason(raw):
    """Apply subject exclusions to the whole description and every FUNCTION block."""
    lines = raw.decode().splitlines(keepends=True)
    de = [i for i, line in enumerate(lines) if line.startswith("DE   ")]
    check(de and de == list(range(de[0], de[-1] + 1))
          and sum(line.startswith("DE   RecName: Full=") for line in lines) == 1,
          "invalid description")
    spans = ["".join(lines[de[0]:de[-1] + 1])]
    for i, line in enumerate(lines):
        if line.startswith("CC   -!- FUNCTION:"):
            j = i + 1
            while j < len(lines) and lines[j].startswith("CC       "):
                j += 1
            spans.append("".join(lines[i:j]))
    _, reason = d.role(raw)
    if reason in {"fragment", "excluded_subject"} or any(pre.review._excluded_span(s) for s in spans):
        return "excluded_source"
    if not any("".join(line[5:] for line in block.splitlines()).partition("FUNCTION:")[2].strip()
               for block in spans[1:]):
        return "missing_function_context"
    return ""


def project(trait, ids, records, sources, bound):
    """Choose the first stored match in tier/accession order. Never replace a held match."""
    refs, _, profiles, dat, _ = sources
    path, oid, raw, doc = records(trait)
    if path in bound or d.EXCLUDE.search(path) or d.EXCLUDE.search(doc["label"]):
        return None, "excluded_record"
    examples = doc.get("canonical_examples") or []
    stored = {ex["protein_id"] for ex in examples}
    pid = next((p for p in ids if p in stored), None)
    if pid is None:
        return None, "no_stored_match"
    before = d.coverage(doc, path, refs)
    if any(before[k] for k in ("linked", "qualified", "strict")):
        return None, "already_linked_or_qualified"
    if reason := source_reason(dat[pid]):
        return None, reason
    identity, changed, _, classes = q.identity(pid, sources)
    snap = pre.review._snapshot(SimpleNamespace(trait_id=trait, protein_id=pid),
                                doc, refs, profiles[pid][0], changed, classes)
    if snap["issues"]:
        return None, snap["issues"][0]
    evidence, reason = d.evidence(trait, pid, sources, raw, doc, path, snap["example_number"] - 1,
                                  before, None)
    if reason:
        return None, reason
    check(evidence["blob"] == oid and (trait, pid) == pair(evidence)
          and evidence["qualification"] == q.LEGACY and evidence["coordinate_claims"] == 0
          and evidence["added_fields"] == {k: identity[k] for k in q.PIN_FIELDS},
          "projection drift")
    return {**{key: evidence[key] for key in FIELDS}, "identity": identity}, ""


def receipt(meta, stage, rows, skipped, control=None):
    counts = Counter(item["reason"] for item in skipped)
    return serialized({**meta, "stage": stage, "control_sha256": control, "rows": rows,
                       "skipped": skipped, "reasons": dict(counts), "traits_checked": len(rows) + len(skipped),
                       "projected_gains": len(rows), "proteins": len({r["protein_id"] for r in rows}),
                       "unchanged_siblings": sum(r["unchanged_siblings"] for r in rows),
                       "writes": 0, "promotions": 0, "status": "preview_only"})


def preview(stage, meta, groups, evaluate, expected=None):
    rows, skipped, control = [], [], None
    for position, (trait, ids) in enumerate(groups.items(), 1):
        row, reason = evaluate(trait, ids)
        if reason:
            check(row is None, "ambiguous disposition")
            skipped.append({"position": position, "trait_id": trait, "reason": reason})
            continue
        check(row["trait_id"] == trait and row["protein_id"] in ids, "wrong carrier")
        rows.append(row)
        if len(rows) == 1:
            raw = receipt(meta, "control", rows, skipped)
            if stage == "control":
                return raw
            check(stage == "batch" and raw == expected, "control replay differs")
            control = digest(raw)
    check(control and len(rows) + len(skipped) == len(groups)
          and {r["trait_id"] for r in rows + skipped} == groups.keys(), "no control or incomplete batch")
    install.check_unique(rows, [])
    return receipt(meta, stage, rows, skipped, control)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "batch"))
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--control", type=Path)
    parser.add_argument("--control-sha256")
    args = parser.parse_args(argv)
    expected = None
    if args.stage == "batch":
        check(args.control and args.control_sha256, "supply the verified control and digest")
        expected = install.pinned(args.control, args.control_sha256)
    else:
        check(args.control is None and args.control_sha256 is None, "unexpected control")
    code = checkpoint()
    work = args.work_root.resolve()
    catalog = json.loads(install.pinned(work / adapter.CATALOG, d.CATALOG))
    config = {"inputs": {"dat": str(work / adapter.DAT), "fasta": catalog["local_path"],
                         "profiles": str(args.main.resolve() / "data/profiles/profiles.jsonl")}}
    paths, links, indexes = adapter._sources(work, config, BASE)
    closed, reserved = exclusions(work, links)
    facts, bound, manifests = d.qualification()
    groups = shortlist(links, indexes[0], closed | facts)
    ids = {pid for group in groups.values() for pid in group}
    check(ids, "empty shortlist")
    meta = {"base": BASE, "tree": TREE, "helper_sha256": code, "source_sha256": q.HASHES,
            "manifests": manifests, "previous_batch_sha256": previous.BATCH,
            "excluded_sha256": digest(serialized(sorted(closed | facts))),
            "order_sha256": digest(serialized(list(groups.items()))), "traits": len(groups),
            "profile_pairs": sum(map(len, groups.values())), "profile_proteins": len(ids)}
    if args.stage == "plan":
        output = receipt(meta, "plan", [], [])
    else:
        sources = (*indexes, q.dat_index(paths["dat"], ids), q.fasta_index(paths["fasta"], ids))
        adapter._shared_pins(reserved, sources)
        records = adapter._records(BASE)
        output = preview(args.stage, meta, groups,
                         lambda t, ps: project(t, ps, records, sources, bound), expected)
    check(checkpoint() == code, "checkout changed")
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
