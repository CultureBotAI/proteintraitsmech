"""Summarize the #1840 all-taxa follow-up on M5, 2026-12-20.

Use the panel scanner's verified in-memory reconstruction for #1866 and #1867.
Check the exported examples against the saved native lines and return aggregate
counts and elapsed search seconds. No accession lists.
"""

from collections import Counter
from datetime import datetime
import hashlib
from statistics import median

from adhoc.plant_panel_inputs import eligible
from pfam_isa_inputs import EXPANSION_MODELS, SUMMARY_COHORTS

PAIRED_TAXA = ("NCBITaxon:9606", "NCBITaxon:10090")
MEASURED_FIELDS = (
    "taxon_id", "sequence_sha256", "evidence_class", "protein_id", "uniprot_release",
    "sequence_version", "sequence_length", "alignment_from", "alignment_to", "hmm_from",
    "hmm_to", "domain_score_bits", "occurrence_id",
)


def check_example(row, occurrence, evidence, lines):
    line = evidence["line"]
    if not 1 <= line <= len(lines):
        raise ValueError("invalid native line number")
    fields = lines[line - 1].split()
    expected = [str(row[key]) for key in ("protein_id", "sequence_length", "model_name", "model_accession",
                                          "model_length", "domain_score_bits", "hmm_from", "hmm_to",
                                          "alignment_from", "alignment_to")]
    if [fields[i] for i in (0, 2, 3, 4, 5, 13, 15, 16, 17, 18)] != expected:
        raise ValueError("example differs from native alignment")
    if (any(str(row[k]) != str(occurrence[k]) for k in ("protein_id", "trait_id", "sequence_version",
                                                       "sequence_sha256", "uniprot_release", "occurrence_id"))
            or occurrence["intervals"] != [{"start": int(row["alignment_from"]), "end": int(row["alignment_to"])}]
            or row["occurrence_id"] != evidence["occurrence_id"] or row["protein_id"] not in
            EXPANSION_MODELS[row["model_accession"]]["lead_ids"]):
        raise ValueError("example differs from the measured lead")


def lead_taxon(pid, records):
    matches = [r for r in records.get(pid, ()) if r["protein_id"] == r["representative_id"] == pid]
    if len(matches) != 1 or matches[0]["fragment"] != "0" or not eligible(matches[0]):
        raise ValueError("expected a unique nonfragment Swiss-Prot representative")
    return matches[0]["taxon_id"]


def check_blank(row):
    # An unmeasured row has only profile metadata and (for pairs) the requested species.
    if any(row.get(k) != "" for k in MEASURED_FIELDS):
        raise ValueError("example without a measured lead")


def check_species(rows, recovered, records):
    """Each taxon with a measured lead must contribute exactly one example."""
    taxa = {pid: lead_taxon(pid, records) for pid in recovered}
    for row in rows:
        target = row["target_taxon_id"]
        if target in taxa.values():
            if (not row["occurrence_id"] or row["taxon_id"] != target
                    or taxa.get(row["protein_id"]) != target):
                raise ValueError("expected one measured lead from the requested species")
        else:
            check_blank(row)


def summarize(root, summary, verified, rows, *, records, per_model=False):
    models = summary["models"]
    cohort, separator, _ = summary["run_id"].partition("-panel:")
    if not separator or cohort not in SUMMARY_COHORTS:
        raise ValueError("unexpected run identity")
    paired = cohort == "human-mouse"
    _, _, catalogue = SUMMARY_COHORTS[cohort]
    targets = PAIRED_TAXA if paired else (None,)
    if (verified.keys() != models.keys()
            or not models or not models.keys() <= catalogue.keys()
            or [(r["model_accession"], r.get("target_taxon_id")) for r in rows]
            != [(acc, taxon) for acc in sorted(models) for taxon in targets]):
        raise ValueError("unexpected cohort or incomplete review table")
    counts = Counter()
    profile_counts = []
    durations = []
    reviewed, discovery, examples, taxa, leads = set(), set(), set(), set(), set()
    for i, acc in enumerate(sorted(models)):
        group = rows[i * len(targets):(i + 1) * len(targets)]
        by_id = {r["occurrence_id"]: r for r in group if r["occurrence_id"]}
        folder = root / acc
        search, tables = verified[acc]
        durations.append((datetime.fromisoformat(search["finished_at"])
                          - datetime.fromisoformat(search["started_at"])).total_seconds())
        raw = (folder / "hits.domtblout").read_bytes()
        if hashlib.sha256(raw).hexdigest() != search["domtblout_sha256"]:
            raise ValueError("native table mismatch")
        lines = raw.decode().splitlines()
        pairs = Counter()
        selected = 0
        for occ, ev in zip(tables["occurrences"], tables["evidence"], strict=True):
            if (occ["occurrence_id"] != ev["occurrence_id"] or ev["run_id"] != summary["run_id"]
                    or ev["raw_sha256"] != search["domtblout_sha256"] or occ["model_accession"] != acc):
                raise ValueError("unmatched evidence")
            pairs[occ["protein_id"]] += 1
            if occ["occurrence_id"] in by_id:
                row = by_id[occ["occurrence_id"]]
                check_example(row, occ, ev, lines)
                selected += 1
                examples.add(row["protein_id"])
                taxa.add(row["taxon_id"])
        other = Counter(item["representative"]["protein_id"] for item in tables["discovery"])
        lead_ids = set(catalogue[acc]["lead_ids"])
        recovered = len(lead_ids.intersection(pairs))
        if selected != sum(bool(r["occurrence_id"]) for r in group):
            raise ValueError("unmatched example")
        if paired:
            check_species(group, lead_ids.intersection(pairs), records)
            counts.update(paired_traits=int(selected == 2), single_species_traits=int(selected == 1),
                          traits_without_paired_leads=int(selected == 0))
        elif selected != int(recovered > 0):
            raise ValueError("expected one example per profile with a recovered lead")
        elif selected:
            if group[0]["taxon_id"] != lead_taxon(group[0]["protein_id"], records):
                raise ValueError("example taxon differs from the Swiss-Prot representative")
        else:
            check_blank(group[0])
        stats = dict(lead_pairs=len(lead_ids), recovered_pairs=recovered, isa_pairs=len(pairs),
                     isa_occurrences=sum(pairs.values()), discovery_alignments=sum(other.values()))
        if (any(models[acc][k] != v or (not paired and int(group[0][k]) != v) for k, v in stats.items())
                or sum(pairs.values()) + sum(other.values()) != search["hit_count"]):
            raise ValueError("partition totals disagree")
        stats.update(examples=selected, discovery_pairs=len(other), repeated_pairs=sum(n > 1 for n in pairs.values()))
        counts.update(stats)
        if per_model:
            profile_counts.append(dict(model_accession=acc, **stats))
        counts.update(discovery_traits=bool(other), isa_traits=bool(pairs),
                      full_lead_recovery=recovered == len(lead_ids))
        leads.update(lead_ids)
        reviewed.update(pairs)
        discovery.update(other)
    if reviewed & discovery or len(reviewed | discovery) != summary["distinct_hit_sequences"]:
        raise ValueError("inconsistent representative sets")
    if per_model:
        return profile_counts
    return dict(counts, models=len(models), unique_leads=len(leads), unique_examples=len(examples),
                example_taxa=len(taxa), unique_reviewed=len(reviewed), unique_discovery=len(discovery),
                traits_gained_over_swiss=len(summary["traits_gained_over_swiss"]),
                native_seconds=round(sum(durations), 2), median_seconds=round(median(durations), 2))
