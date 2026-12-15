"""Compare frozen reviewed PetM provider locations with native HMMER, 2026-12-15.

Inputs are the InterPro 110.0 ranges from PR 1779, Swiss-Prot 2026_03 FASTA,
the Pfam 38.2 PetM model and hmmsearch 3.4. Writes a private target FASTA,
native HMMER output and a JSON comparison. See research/petm-reviewed-provider-cohort.md.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess

from verify_plant_carbon_evidence import HASHES, check, digest

MODEL = {"accession": "PF08041.17", "threshold": "GA"}
MODEL_SHA256 = "451efc6cb010543b2ea6bcef5a14dedbe1dfb2491a1ad810e0532f9af62218d1"


def source_targets(source, fasta, mode):
    import pyarrow.compute as pc
    from replay_interpro110_algal_pfam import archived_group, reviewed_sequences

    group, first, end = archived_group(source, "petm")
    rows = group.filter(pc.equal(group["match_accession"], "PF08041")).to_pylist()
    by_accession = defaultdict(list)
    for row in rows:
        if row["protein_status"] == "reviewed":
            check((row["match_database"], row["match_database_version"], row["interpro_accession"])
                  == ("PFAM", "38.2", "IPR012595"), "unexpected PetM source classification")
            by_accession[row["protein_accession"]].append(row)
    check(len(by_accession) == 42 and "Q42496" in by_accession, "unexpected frozen reviewed cohort")
    accessions = {"Q42496"} if mode == "canary" else set(by_accession)
    records = reviewed_sequences(fasta, accessions)
    targets = {}
    fasta_text = []
    for accession in sorted(records):
        taxon, version, parts = records[accession]
        sequence = "".join(parts)
        fasta_text.append(f">{accession}\n{sequence}\n")
        locations = []
        for row in by_accession[accession]:
            check(row["taxonomy_id"] == taxon and row["protein_length"] == len(sequence),
                  f"{accession}: reviewed Swiss-Prot taxon or length differs")
            start, stop = row["location_start"], row["location_end"]
            check(1 <= start <= stop <= len(sequence)
                  and row["location_fragments"] == f"{start}-{stop}-S",
                  f"{accession}: unexpected frozen PetM interval")
            locations.append({"start": start, "end": stop, "fragments": row["location_fragments"],
                              "slice_sha256": digest(sequence[start - 1:stop].encode("ascii"))})
        targets[accession] = {
            "sequence_version": version, "taxonomy_id": taxon, "sequence_length": len(sequence),
            "sequence_sha256": digest(sequence.encode("ascii")),
            "provider_locations": sorted(locations, key=lambda loc: (loc["start"], loc["end"])),
        }
    return targets, "".join(fasta_text).encode("ascii"), [first, end - 1]


def compare(targets, hits):
    by_accession = defaultdict(list)
    for hit in hits:
        by_accession[hit.target_name].append({
            "start": hit.alignment_from, "end": hit.alignment_to,
            "envelope": [hit.envelope_from, hit.envelope_to],
            "model_alignment": [hit.hmm_from, hit.hmm_to],
            "domain_bits": hit.domain_score, "sequence_bits": hit.full_score,
        })
    for accession, target in targets.items():
        native = sorted(by_accession[accession], key=lambda loc: (loc["start"], loc["end"]))
        target["native_domains"] = native
        source_intervals = Counter((loc["start"], loc["end"]) for loc in target["provider_locations"])
        native_intervals = Counter((loc["start"], loc["end"]) for loc in native)
        target["missing_intervals"] = sorted((source_intervals - native_intervals).elements())
        target["extra_intervals"] = sorted((native_intervals - source_intervals).elements())
        target["comparison"] = ("no_domain" if not native else
                                "exact" if source_intervals == native_intervals else "different_intervals")
    status = Counter(target["comparison"] for target in targets.values())
    return {
        "traits": 1, "reviewed_protein_trait_pairs": len(targets),
        "distinct_taxa": len({target["taxonomy_id"] for target in targets.values()}),
        "provider_locations": sum(len(target["provider_locations"]) for target in targets.values()),
        "native_domains": len(hits), "pairs_with_exact_intervals": status["exact"],
        "pairs_with_different_intervals": status["different_intervals"], "pairs_with_no_domain": status["no_domain"],
        "missing_intervals": sum(len(target["missing_intervals"]) for target in targets.values()),
        "extra_intervals": sum(len(target["extra_intervals"]) for target in targets.values()),
    }


def run(args):
    from replay_interpro110_algal_pfam import FOOTER_SHA256, MANIFEST_SHA256, PILOTS, SHARD, pinned_bytes
    from run_enolase_specificity_panel import profile_header, search_args, validate_search_output

    profile = pinned_bytes(args.hmm, MODEL_SHA256)
    targets, fasta_bytes, span = source_targets(args.source, args.fasta, args.mode)
    executable = args.hmmsearch.resolve(strict=True)
    binary_sha256 = digest(executable.read_bytes())
    output = args.output.resolve()
    output.mkdir()
    raw = output / "raw"
    raw.mkdir()
    (output / "targets.fasta").write_bytes(fasta_bytes)
    (raw / "model.hmm").write_bytes(profile)
    with (raw / "main.out").open("wb") as stdout, (raw / "stderr.log").open("wb") as stderr:
        subprocess.run([str(executable), *search_args(MODEL)], cwd=raw,
                       stdout=stdout, stderr=stderr, check=True)
    check(digest(executable.read_bytes()) == binary_sha256, "hmmsearch changed while running")
    sequence_cutoff, domain_cutoff = profile_header(profile, "GA").rstrip(";").split()
    hits = validate_search_output(
        (raw / "main.out").read_text("ascii"), (raw / "hits.domtblout").read_text("ascii"),
        model=MODEL, model_name=profile_header(profile, "NAME"),
        model_length=int(profile_header(profile, "LENG")), sequence_cutoff=sequence_cutoff,
        domain_cutoff=domain_cutoff, targets=targets, executable=executable, cwd=raw,
        version_label="3.4 (Aug 2023)",
    )
    result = {
        "mode": args.mode, "interpro_release": "110.0", "pfam_release": "38.2",
        "model": MODEL["accession"], "model_sha256": MODEL_SHA256,
        "gathering_threshold_bits": {"sequence": sequence_cutoff, "domain": domain_cutoff},
        "swiss_prot_release": "2026_03", "canonical_fasta_sha256": HASHES["fasta"],
        "target_fasta_sha256": digest(fasta_bytes), "hmmsearch_version": "3.4",
        "hmmsearch_sha256": binary_sha256, "shard": SHARD,
        "row_group": PILOTS["petm"][2], "row_group_sha256": PILOTS["petm"][3],
        "manifest_sha256": MANIFEST_SHA256, "footer_sha256": FOOTER_SHA256,
        "inclusive_byte_range": span, "summary": compare(targets, hits), "targets": targets,
    }
    result_file = output / "comparison.json"
    result_file.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="ascii")
    print(json.dumps(result["summary"], sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("canary", "reviewed"), required=True)
    for name in ("source", "fasta", "hmm", "hmmsearch", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    run(parser.parse_args())
