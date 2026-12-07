#!/usr/bin/env python3
"""Read-only Track A/B coordinate coverage index (derived report, not a registry).

Only receipt-backed installed QUALIFIED occurrences count. Candidate rows remain
proposals. Unknown taxonomy is explicit; supply a lineage-derived domain map for
complete domain metrics. No network access or source-coordinate inference occurs.

Track A diversity_score is the sum of distinct exact coordinate geometries,
asserted source namespaces and axes. Inherited echoes share the source trait and
locus; n_distinct_source_assertions exposes that collapse alongside the raw count.
Track B tiers are 0: locally verified candidate with release/frame/checksum;
1: source-location candidate awaiting resolution; 2: blocked or unreviewed;
3: localizable category without a candidate. Every tier still requires review.
Taxon filters restrict both rankings and candidate alternatives, while the baseline
always describes the full input snapshot. Empty candidate queues never prove that
an upstream source lacks a match.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

import validate_uniprot_grounding as validator

ROOT = Path(__file__).resolve().parents[1]
DOMAINS = {"bacteria", "archaea", "eukaryota", "viruses", "unknown"}
PANEL_DOMAINS = {
    "NCBITaxon:83333": "bacteria", "NCBITaxon:224308": "bacteria",
    "NCBITaxon:243232": "archaea", "NCBITaxon:9606": "eukaryota",
    "NCBITaxon:10090": "eukaryota", "NCBITaxon:3702": "eukaryota",
    "NCBITaxon:559292": "eukaryota", "NCBITaxon:36329": "eukaryota",
    "NCBITaxon:6239": "eukaryota", "NCBITaxon:7227": "eukaryota",
}
# Conservative, explicit localizable-target policy. Broad classes, whole-protein
# properties, families and functions stay unknown unless coordinate evidence exists.
LOCALIZABLE_CATEGORIES = {
    "SEQ_MOTIF", "SEQ_SIGNAL_PEPTIDE", "SEQ_TRANSIT_PEPTIDE", "SEQ_PROPEPTIDE",
    "SEQ_INITIATOR_METHIONINE", "SEQ_MATURE_CHAIN", "SEQ_NONSTANDARD_RESIDUE",
    "SEQ_CLEAVAGE_SITE", "SEQ_TARGETING_SIGNAL", "SEQ_LEADER_PEPTIDE",
    "SEQ_LOW_COMPLEXITY", "SEQ_DISORDER", "SEQ_REPEAT", "SEQ_DOMAIN",
    "SEQ_ACTIVE_SITE", "SEQ_BINDING_SITE", "SEQ_EPITOPE", "SEQ_PTM_SITE",
    "SEQ_MODIFIED_RESIDUE", "SEQ_GLYCOSYLATION_SITE", "SEQ_LIPIDATION_SITE",
    "SEQ_CROSSLINK_SITE", "STRUCT_DOMAIN", "STRUCT_SECONDARY", "STRUCT_INTERFACE",
    "STRUCT_ACTIVE_SITE", "STRUCT_BINDING_SITE", "STRUCT_ALLOSTERIC_SITE",
    "STRUCT_DISULFIDE", "STRUCT_METAL_SITE", "STRUCT_CAVITY", "STRUCT_SURFACE",
    "MIXED_TRANSMEMBRANE", "MIXED_COILED_COIL", "MIXED_STRUCTURAL_REPEAT",
}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_rows(path):
    with path.open() as handle:
        return [json.loads(line) for line in handle if line.strip()]


def catalog(root):
    result = {}
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    for path in sorted((root / "data/traits").rglob("*.yaml")):
        # Only root metadata governs coverage; prose can contain key-like lines.
        try:
            document = yaml.load(path.read_text(), Loader=loader)
        except yaml.YAMLError as exc:
            raise ValueError(f"invalid YAML document: {path}: {exc}") from exc
        if not isinstance(document, dict):
            raise ValueError(f"expected YAML mapping: {path}")
        fields = {}
        for key in ("identifier", "trait_axis", "trait_category"):
            value = document.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"missing or non-string {key}: {path}")
            fields[key] = value
        tid = fields.pop("identifier")
        if tid in result:
            raise ValueError(f"duplicate trait identity: {tid}")
        result[tid] = {**fields, "record_path": path.relative_to(root).as_posix()}
    return result


def qualified_snapshot(
    root, traits=None, *, pdxk_source_root=None, pdxk_receipt_root=None,
    binding_resolution_ledger=None, binding_approval_ledger=None, binding_approval_sha256=None,
):
    """Use the native validators, including current YAML hashes and receipts."""
    if (pdxk_source_root is None) != (pdxk_receipt_root is None):
        raise ValueError("PDXK source and receipt roots must be supplied together")
    if (binding_approval_ledger is None) != (binding_approval_sha256 is None):
        raise ValueError("the approval ledger and its trusted digest must be supplied together")
    replay = dict(pdxk_source_root=pdxk_source_root, pdxk_receipt_root=pdxk_receipt_root,
                  binding_resolution_ledger=binding_resolution_ledger)
    grounding = root / "data/grounding"
    proteins, errors = validator.load_registry(grounding / "protein_registry.jsonl")
    evidence, more = validator.load_evidence_registry(
        grounding / "occurrence_evidence.jsonl.d", registry=proteins, **replay
    )
    errors.extend(more)
    bindings, more = validator.load_qualified_record_bindings(
        grounding / "qualified_record_bindings.jsonl.d", evidence,
        registry=proteins, repo_root=root, traits_root=root / "data/traits",
        binding_resolution_ledger=binding_resolution_ledger,
        binding_approval_ledger=binding_approval_ledger, binding_approval_sha256=binding_approval_sha256,
    )
    errors.extend(more)
    if errors:
        raise ValueError("invalid grounding snapshot: " + "; ".join(
            f"{e.code}: {e.message}" for e in errors[:10]))
    inherited_ids = {tid for ev in evidence.values() for tid in ev.get("inheritance_path", [])}
    hierarchy = {}
    if inherited_ids:
        traits = catalog(root) if traits is None else traits
        paths = [root / traits[tid]["record_path"] for tid in sorted(inherited_ids) if tid in traits]
        go_edges = grounding / "go_true_path_edges.jsonl"
        hierarchy, findings = validator.build_hierarchy_index(
            paths, go_edges=go_edges if go_edges.exists() else None,
        )
        if findings:
            raise ValueError("invalid authoritative hierarchy")
    records = {}
    occurrences = []
    for eid, ev in sorted(evidence.items()):
        binding = bindings[eid]
        path = root / binding["record_path"]
        if path not in records:
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != binding["record_sha256"]:
                raise ValueError(f"record changed during snapshot: {path}")
            records[path] = yaml.load(raw, Loader=yaml.CSafeLoader)
        record = records[path]
        matches = [(example, occurrence)
                   for example in record.get("canonical_examples", [])
                   for occurrence in example.get("trait_occurrences", [])
                   if occurrence.get("source_evidence_id") == eid]
        if len(matches) != 1:
            raise ValueError(f"ambiguous installed occurrence: {eid}")
        example, occurrence = matches[0]
        reference = proteins.get(ev["protein_id"])
        if (example.get("qualification_status") != "QUALIFIED" or reference is None
                or example.get("sequence_sha256") != reference["sequence_sha256"]
                or ev["sequence_sha256"] != reference["sequence_sha256"]):
            raise ValueError(f"unqualified or mismatched sequence: {eid}")
        findings = validator._validate_occurrence(
            occurrence, record=record, example=example, reference=reference,
            evidence_registry=evidence, hierarchy_index=hierarchy, **replay,
            file=str(path), example_index=0, occurrence_index=0,
        )
        findings.extend(validator._validate_qualified_example(
            example, record=record, reference=reference, file=str(path), example_index=0,
        ))
        if findings:
            raise ValueError(f"invalid occurrence {eid}: " + "; ".join(f.code for f in findings))
        occurrences.append({**occurrence, "trait_axis": record["trait_axis"],
                            "trait_category": record["trait_category"],
                            "record_path": binding["record_path"]})
    pins = {"protein_registry_sha256": digest(grounding / "protein_registry.jsonl")}
    for name in ("occurrence_evidence", "qualified_record_bindings"):
        pins[name + "_logical_sha256"] = json.loads(
            (grounding / (name + ".jsonl.d") / "manifest.json").read_text())["logical_sha256"]
    return proteins, occurrences, pins


def geometry(row):
    """Exact geometry: never conflate gaps, residue sets, frames, or isoforms."""
    return canonical([row.get("coordinate_frame"), row.get("intervals", []),
                      row.get("residue_positions", []), row.get("expected_residues")])


def hub_scores(rows):
    """Distinct localized traits per exact sequence; used only as a preference."""
    groups = defaultdict(set)
    for row in rows:
        sha = row.get("sequence_sha256", "")
        if (row.get("scope") == "LOCALIZED" and (row.get("intervals") or row.get("residue_positions"))
                and isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)):
            groups[(row["protein_id"], sha)].add(row["trait_id"])
    return {key: len(value) for key, value in groups.items()}


def readiness(row):
    if (row.get("reasons") or row.get("reviewed") is not True
            or not (row.get("intervals") or row.get("residue_positions"))):
        return 2
    if (row.get("candidate_status") == "LOCATION_VERIFIED"
            and re.fullmatch(r"[0-9a-f]{64}", str(row.get("sequence_sha256", "")))
            and row.get("source_release")
            and row.get("coordinate_frame") in {"UNIPROT_CANONICAL", "UNIPROT_ISOFORM"}):
        return 0
    return 1


def build_index(proteins, occurrences, traits, candidates=(), domains=None,
                prokaryotic_first=False, taxon_domain=None):
    domains = {**PANEL_DOMAINS, **(domains or {})}
    if any(domain not in DOMAINS for domain in domains.values()):
        raise ValueError("unrecognized taxon domain")
    by_protein = defaultdict(list)
    for row in occurrences:
        by_protein[row["protein_id"]].append(row)
    covered = {r["trait_id"] for r in occurrences if r["scope"] == "LOCALIZED"}
    candidate_groups = defaultdict(list)
    for row in candidates:
        if row.get("scope") == "LOCALIZED" and row.get("trait_id") in traits:
            candidate_groups[row["trait_id"]].append(row)
    ranked = []
    for pid, ref in sorted(proteins.items()):
        rows = [r for r in by_protein[pid] if r["scope"] == "LOCALIZED"]
        domain = domains.get(ref["taxon_id"], "unknown")
        loci = {geometry(r) for r in rows}
        # Inherited parent echoes collapse by asserted source trait at the same locus.
        assertions = {(r["source_trait_id"], geometry(r)) for r in rows}
        sources = {r["source_trait_id"].split(":")[0] for r in rows}
        axes = {r["trait_axis"] for r in rows}
        ranked.append({**{k: ref[k] for k in ("protein_id", "sequence_sha256", "taxon_id",
                                             "taxon_label", "reviewed")},
                       "taxon_domain": domain, "n_localized_traits": len({r["trait_id"] for r in rows}),
                       "n_whole_protein_traits": len({r["trait_id"] for r in by_protein[pid]
                                                       if r["scope"] == "WHOLE_PROTEIN"}),
                       "n_distinct_source_assertions": len(assertions),
                       "n_loci": len(loci), "source_namespaces": sorted(sources),
                       "trait_axes": sorted(axes),
                       "diversity_score": len(loci) + len(sources) + len(axes),
                       "has_residue_positions": any(r.get("residue_positions") for r in rows),
                       "has_multi_interval": any(len(r.get("intervals", [])) > 1 for r in rows),
                       "localized_occurrences": sorted(rows, key=lambda r: (r["trait_id"], r["source_evidence_id"]))})
    def metrics(population):
        ids = {p["protein_id"] for p in population}
        rows = [r for r in occurrences if r["protein_id"] in ids]
        local = [r for r in rows if r["scope"] == "LOCALIZED"]
        return {"proteins": len(ids), "localized_evidence_rows": len(local),
                "whole_protein_evidence_rows": sum(r["scope"] == "WHOLE_PROTEIN" for r in rows),
                "traits_with_localized_coordinates": len({r["trait_id"] for r in local}),
                "residue_positions_rows": sum(bool(r.get("residue_positions")) for r in local),
                "multi_interval_rows": sum(len(r.get("intervals", [])) > 1 for r in local),
                "localized_trait_histogram": dict(sorted(Counter(p["n_localized_traits"] for p in population).items()))}
    baseline = {"total_traits": len(traits), "overall": metrics(ranked),
                "prokaryotic": metrics([p for p in ranked if p["taxon_domain"] in {"bacteria", "archaea"}]),
                "unknown_domain_proteins": sum(p["taxon_domain"] == "unknown" for p in ranked)}
    scores = {(p["protein_id"], p["sequence_sha256"]): p["n_localized_traits"] for p in ranked}
    allowed = ({"bacteria", "archaea"} if taxon_domain == "prokaryotic" else {taxon_domain})
    track_b = []
    for tid, meta in sorted(traits.items()):
        if tid in covered:
            continue
        rows = candidate_groups.get(tid, [])
        if taxon_domain:
            rows = [r for r in rows if domains.get(r.get("taxon_id"), "unknown") in allowed]
        if not rows and (taxon_domain or meta.get("trait_category") not in LOCALIZABLE_CATEGORIES):
            continue
        ordered = sorted(rows, key=lambda r: (readiness(r), -scores.get(
            (r["protein_id"], r.get("sequence_sha256", "")), 0), canonical(r)))
        track_b.append({"trait_id": tid, **meta, "readiness_tier": readiness(ordered[0]) if ordered else 3,
                        "localizability_basis": "coordinate_candidate" if rows else "category_policy",
                        "hub_overlap": max((scores.get((r["protein_id"], r.get("sequence_sha256", "")), 0) for r in rows), default=0),
                        "candidates": ordered})
    track_b.sort(key=lambda r: (r["readiness_tier"], -r["hub_overlap"], r["trait_id"]))
    baseline["uncovered_traits_with_localized_candidates"] = len(set(candidate_groups) - covered)
    localizable = covered | set(candidate_groups) | {
        tid for tid, meta in traits.items() if meta.get("trait_category") in LOCALIZABLE_CATEGORIES}
    baseline["localizable_traits_by_explicit_policy"] = len(localizable)
    baseline["uncovered_localizable_traits_by_explicit_policy"] = len(localizable - covered)
    baseline["localizability_unknown_without_candidates"] = len(set(traits) - localizable)
    ranked.sort(key=lambda p: (
        int(prokaryotic_first and p["taxon_domain"] not in {"bacteria", "archaea"}),
        -p["diversity_score"], -p["n_distinct_source_assertions"], -p["n_localized_traits"], p["protein_id"]))
    if taxon_domain:
        ranked = [p for p in ranked if p["taxon_domain"] in allowed]
    candidate_hubs = []
    candidate_slice = [r for r in candidates if not taxon_domain or domains.get(r.get("taxon_id"), "unknown") in allowed]
    for (pid, sha), count in sorted(hub_scores(candidate_slice).items()):
        candidate_hubs.append({"protein_id": pid, "sequence_sha256": sha,
                               "n_candidate_localized_traits": count,
                               "n_current_localized_traits": scores.get((pid, sha), 0)})
    candidate_hubs.sort(key=lambda row: (-row["n_candidate_localized_traits"], row["protein_id"], row["sequence_sha256"]))
    return {"schema_version": 1, "baseline": baseline, "track_a": ranked, "track_b": track_b,
            "candidate_hubs": candidate_hubs,
            "taxonomy_domains": dict(sorted(domains.items())),
            "limitations": ["Candidate readiness is not qualification or promotion approval.",
                            "Track B uses explicit segment/site categories plus localized evidence/candidates; other traits remain unknown.",
                            "Prokaryotic means Bacteria or Archaea; microbial eukaryotes are not inferred."]}


def parser():
    ap = argparse.ArgumentParser(description=__doc__)
    validator.add_pdxk_replay_arguments(ap)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--candidates", type=Path, help="Optional immutable candidate JSONL; never counted as qualified")
    ap.add_argument("--taxon-domains", type=Path, help="JSON NCBITaxon-to-domain map derived from verified lineage; unmapped taxa stay unknown")
    ap.add_argument("--prokaryotic-first", action="store_true")
    ap.add_argument("--taxon-domain", choices=sorted(DOMAINS | {"prokaryotic"}))
    return ap


def generate(args):
    print("Reading trait catalog", file=sys.stderr)
    traits = catalog(args.root)
    print(f"Validating grounding snapshot against {len(traits)} traits", file=sys.stderr)
    proteins, occurrences, pins = qualified_snapshot(
        args.root, traits, pdxk_source_root=args.pdxk_source_root, pdxk_receipt_root=args.pdxk_receipt_root,
        binding_resolution_ledger=args.binding_resolution_ledger,
        binding_approval_ledger=args.binding_approval_ledger, binding_approval_sha256=args.binding_approval_sha256,
    )
    print(f"Indexing {len(occurrences)} receipt-backed occurrences", file=sys.stderr)
    candidates = read_rows(args.candidates) if args.candidates else []
    domains = json.loads(args.taxon_domains.read_text()) if args.taxon_domains else {}
    result = build_index(proteins, occurrences, traits, candidates, domains,
                         args.prokaryotic_first, args.taxon_domain)
    result["input_pins"] = {**pins, "trait_catalog_sha256": hashlib.sha256(canonical(traits).encode()).hexdigest()}
    if args.candidates:
        result["input_pins"]["candidates_sha256"] = digest(args.candidates)
    return result


def main():
    print(canonical(generate(parser().parse_args())))


if __name__ == "__main__":
    main()
