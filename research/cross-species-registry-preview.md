# Cross-species review of accession-only examples

A read-only M5 check found **257 candidate sequence links on 126 proteins**
among 310 traits with existing examples. No canonical example or qualification
changed. These links do not supply residue coordinates or ISA evidence.

## What was checked

The input is the [reviewed registry stack](https://github.com/CultureBotAI/proteintraitsmech/commit/fd88dc9e068278369de8791d0d82eddb7bec8ea5).
The [selector](../scripts/adhoc/preview_registry_cohort.py) matches a bounded
set of reviewed model-eukaryote proteins, including ribosomal, cytoskeletal and
other cellular components. It uses the original profile associations to find
InterPro and Pfam sequence traits. It skips a trait if any of its examples
already has sequence backing. For a trait with more than one matching
historical profile example it takes the first unique accession in sorted order.
It never substitutes an alternative when that pair fails verification.

The check reads the pinned profiles, 2026_03 registry, Swiss-Prot DAT and
canonical FASTA. It compares the primary accession, reviewed status, taxon,
sequence version, length and residues. It also checks the date of the
historical example against the sequence version, its labels against the
original profile and registry, and the exact family ID in the historical
classification, profile and DAT. Existing coordinate assertions require
separate review. A verified identity remains a legacy observation.

| Source | Selected traits | Verified identities | Held |
| --- | ---: | ---: | ---: |
| InterPro | 235 | 200 | 35 |
| Pfam | 75 | 57 | 18 |
| Total | 310 | 257 | 53 |

All 53 holds lacked the exact ID in the historical `family_classifications`
list. In every case the original profile and archived release carried the
association, and the historical note explicitly named it. The
[importer](../scripts/suggest_canonical_examples.py) selected the first
12 classifications after sorting. Replaying that rule exactly reproduced
all 53 lists, with the target ID beyond the cutoff.

The check reports the first failure. The capped list explains the missing
ID but does not establish that every other check would pass. Keep all 53
on hold for separate review. The note is never accepted as a substitute
for a structured ID.

The 257 verified identities comprise 165 human, 42 budding yeast, 27 Arabidopsis,
13 mouse, seven fruit fly and three nematode examples. This was a targeted
selection. Its success rate cannot be extrapolated to all accession-only traits.

## Replay

Use the [registry history instructions](registry-replay-history.md) to obtain
the input revision. Set `PTM_PROFILES`, `PTM_DAT_GZ` and `PTM_FASTA_GZ` to
the original profile JSONL and compressed Swiss-Prot 2026_03 files. Use a new
private directory for `OUT`. The script verifies input digests and never writes
to a trait file. Its standard output is a private JSON ledger.

```bash
set -euo pipefail
umask 077
set -C
preview=(uv run python scripts/adhoc/preview_registry_cohort.py
         --revision fd88dc9e068278369de8791d0d82eddb7bec8ea5 --profiles "$PTM_PROFILES")
sources=(--dat-gz "$PTM_DAT_GZ" --fasta-gz "$PTM_FASTA_GZ")
"${preview[@]}" --plan --limit 1000 > "$OUT/plan.json"
"${preview[@]}" "${sources[@]}" --limit 1 > "$OUT/one.json"
jq -e '.selected == 1 and .counts.verified_identity == 1' "$OUT/one.json"
"${preview[@]}" "${sources[@]}" --trait Pfam:PF02736 > "$OUT/held.json"
jq -e '.rows[0] | .status=="held" and .matches_capped_list and .note_names_trait' "$OUT/held.json"
"${preview[@]}" "${sources[@]}" --limit 100 > "$OUT/hundred.json"
jq -e --slurpfile one "$OUT/one.json" '.rows[:1] == $one[0].rows and .counts == {"held":11, "verified_identity":89}' "$OUT/hundred.json"
"${preview[@]}" "${sources[@]}" --limit 1000 > "$OUT/all.json"
jq -e --slurpfile first "$OUT/hundred.json" '.rows[:100] == $first[0].rows and .selected == 310 and .verified_proteins == 126 and .counts == {"held":53,"verified_identity":257}' "$OUT/all.json"
jq -e '[.rows[] | select(.status=="held" and .matches_capped_list and .note_names_trait)] | length == 53' "$OUT/all.json"
printf '%s  %s\n' 'ecdaf87820d9f5afeeb77142f87a9bad24fedd57f105d1be1215f7a0068280db' "$OUT/all.json" | shasum -a 256 -c -
```

The ceiling of 1,000 returned all 310 eligible selections, including the
first 100. The positive control was a yeast example. Its ledger row
was identical in both larger runs. Repeating the full check produced the
same file with the SHA-256 shown above.
UniProt data are from the UniProt Consortium under CC BY 4.0.
