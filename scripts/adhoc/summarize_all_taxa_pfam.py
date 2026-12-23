"""Summarize the #1840 all-taxa follow-up on M5, 2026-12-20.

Use the panel scanner's verified in-memory reconstruction for #1866 and #1867.
Check the exported examples against the saved native lines and return aggregate
counts and elapsed search seconds. No accession lists.
"""

from collections import Counter
from datetime import datetime
import hashlib
from statistics import median

from pfam_isa_inputs import ALL_TAXA_MODELS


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
            ALL_TAXA_MODELS[row["model_accession"]]["lead_ids"]):
        raise ValueError("example differs from the measured lead")


def summarize(root, summary, verified, rows):
    models = summary["models"]
    if (not summary["run_id"].startswith("all-taxa-panel:") or verified.keys() != models.keys()
            or not models or not models.keys() <= ALL_TAXA_MODELS.keys()
            or [row["model_accession"] for row in rows] != sorted(models)):
        raise ValueError("unexpected cohort or incomplete review table")
    counts = Counter()
    durations = []
    reviewed, discovery, examples, taxa, leads = set(), set(), set(), set(), set()
    for row in rows:
        acc = row["model_accession"]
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
            if occ["occurrence_id"] == row["occurrence_id"]:
                check_example(row, occ, ev, lines)
                selected += 1
                examples.add(row["protein_id"])
                taxa.add(row["taxon_id"])
        other = Counter(item["representative"]["protein_id"] for item in tables["discovery"])
        lead_ids = set(ALL_TAXA_MODELS[acc]["lead_ids"])
        recovered = len(lead_ids.intersection(pairs))
        if selected != int(recovered > 0) or bool(row["occurrence_id"]) != bool(selected):
            raise ValueError("expected one example per profile with a recovered lead")
        stats = dict(lead_pairs=len(lead_ids), recovered_pairs=recovered, isa_pairs=len(pairs),
                     isa_occurrences=sum(pairs.values()), discovery_alignments=sum(other.values()))
        if (any(models[acc][k] != v or int(row[k]) != v for k, v in stats.items())
                or sum(pairs.values()) + sum(other.values()) != search["hit_count"]):
            raise ValueError("partition totals disagree")
        counts.update(stats)
        counts.update(examples=selected, discovery_pairs=len(other), discovery_traits=bool(other),
                      isa_traits=bool(pairs), repeated_pairs=sum(n > 1 for n in pairs.values()),
                      full_lead_recovery=recovered == len(lead_ids))
        leads.update(lead_ids)
        reviewed.update(pairs)
        discovery.update(other)
    if reviewed & discovery or len(reviewed | discovery) != summary["distinct_hit_sequences"]:
        raise ValueError("inconsistent representative sets")
    return dict(counts, models=len(models), unique_leads=len(leads), unique_examples=len(examples),
                example_taxa=len(taxa), unique_reviewed=len(reviewed), unique_discovery=len(discovery),
                traits_gained_over_swiss=len(summary["traits_gained_over_swiss"]),
                native_seconds=round(sum(durations), 2), median_seconds=round(median(durations), 2))
