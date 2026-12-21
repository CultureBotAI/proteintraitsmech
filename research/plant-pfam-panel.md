# Plant Pfam screen on the 2026_04 reference panel

The 12-profile pilot found Swiss-Prot matches for **five of seven additional
traits** with empty canonical example lists. The eight reference proteomes
added 58 distinct matching sequences across three traits. All three already
had a Swiss-Prot hit. Further searches for empty traits should prioritize
additional profiles and use the plant proteomes to expand protein coverage.

## Results from 19 December 2026

Each row counts distinct sequences in the combined search. Swiss-Prot counts
only the representative used by HMMER. Extra sequences were absent from the
Swiss-Prot FASTA of the same release. Comparing these sets measures the gain
at Pfam gathering cutoffs within a single search, without pooling E-values
from different databases.

| Pfam 38.2 | Model | Swiss-Prot representatives | Extra sequences | Reviewed ISA intervals |
| --- | --- | ---: | ---: | ---: |
| PF07444.17 | Ycf66_N | 4 | 0 | 4 |
| PF08078.19 | PsaX | 3 | 0 | 3 |
| PF10718.15 | Ycf34 | 3 | 0 | 3 |
| PF18240.9 | PSII_Pbs31 | 0 | 0 | 0 |
| PF26623.1 | Psb35 | 0 | 0 | 0 |
| PF30135.1 | YCF15-A | 1 | 0 | 1 |
| PF31141.1 | Ycf73 | 3 | 2 | 3 |
| PF01559.22 | Zein (control) | 27 | 52 | 39 |
| PF05969.17 | PSII_Ycf12 (control) | 65 | 0 | 65 |
| PF06514.18 | PsbU (control) | 28 | 0 | 28 |
| PF06596.17 | PsbX (control) | 34 | 4 | 34 |
| PF07465.19 | PsaM (control) | 38 | 0 | 38 |
| **Total** | | **206** | **58** | **218** |

The five control proteins reproduced their native intervals and domain scores.
Two models had no reported domain at the gathering cutoffs. The accessions
B6ZHE7 and P74239 mentioned in the corresponding trait definitions are outside
the panel. These searches cannot establish biological absence. PetM was held
because the pinned revision still describes subunit IV. The subunit 7
correction is tracked in [PR 1780](https://github.com/CultureBotAI/proteintraitsmech/pull/1780).

The 206 reviewed protein–trait pairs yielded 218 distinct alignments, including
separate Zein spans. The remaining 82 alignments came from 33 maize and
25 sorghum unreviewed representatives. These are discovery results. Each
occurrence retains its exact sequence version, model mapping and 1-based
inclusive target alignment. The scan leaves canonical examples unchanged.
The 280 accession–trait associations obtained by counting identical aliases
include 16 aliases without independent measurements.

## Five examples for curator review

These Swiss-Prot 2026_04 representatives have no fragment flag. Within
each new model I selected the widest aligned span of profile positions,
breaking ties by domain score. The target and profile columns use separate
coordinate systems. The alignments establish sequence similarity only.

| Model | UniProtKB | Sequence version | Target residues / length | Profile positions / length | Domain bits |
| --- | --- | ---: | --- | --- | ---: |
| Ycf66_N | [P49837](https://www.uniprot.org/uniprotkb/P49837/entry) | 1 | 10–85 / 99 | 1–76 / 76 | 89.5 |
| PsaX | [P58566](https://www.uniprot.org/uniprotkb/P58566/entry) | 2 | 9–43 / 44 | 1–35 / 35 | 78.2 |
| Ycf34 | [P51229](https://www.uniprot.org/uniprotkb/P51229/entry) | 1 | 1–72 / 76 | 1–74 / 78 | 92.2 |
| YCF15-A | [Q1KXP9](https://www.uniprot.org/uniprotkb/Q1KXP9/entry) | 1 | 1–27 / 53 | 1–27 / 27 | 70.2 |
| Ycf73 | [P0C310](https://www.uniprot.org/uniprotkb/P0C310/entry) | 1 | 2–246 / 249 | 1–245 / 245 | 556.7 |

Check YCF15-A first. Its only reviewed match spans the model but covers
just 27 of 53 target residues. Keep these examples in ISA until the
separate canonical grounding and review process is complete.

## Reproduction

Use the frozen panel from [PR 1838](https://github.com/CultureBotAI/proteintraitsmech/pull/1838)
and the unmodified Pfam 38.2 archive. The UniProt Consortium supplies the
sequences under CC BY 4.0 and Pfam supplies the profiles under CC0.
Keep raw inputs, model files, execution paths and evidence in private storage.
The [panel scanner](../scripts/adhoc/scan_plant_panel.py) pins the manifest
and resolves trait and recipe blobs from Git at
`4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c`. Make this commit available locally.
The reviewed-only registry scanner keeps its original input restrictions.

In Bash, set `PANEL`, `PFAM`, and `OUT` to the release directory, archive
and an existing private working directory. Run a dry run and a single live
control first. The output directory must be new for each application.

```bash
models=(PF01559 PF05969 PF06514 PF06596 PF07444 PF07465 PF08078 PF10718 PF18240 PF26623 PF30135 PF31141)
select=()
for model in "${models[@]}"; do select+=(--model "$model"); done
uv run python scripts/pfam_isa_inputs.py --archive "$PFAM" "${select[@]}" --output-dir "$OUT/profiles"
scan=(uv run python scripts/adhoc/scan_plant_panel.py --panel "$PANEL" --executable "$(command -v hmmsearch)")
one=(--model "$OUT/profiles/PF06596.17.hmm" --output "$OUT/canary")
"${scan[@]}" "${one[@]}"
"${scan[@]}" "${one[@]}" --apply
"${scan[@]}" "${one[@]}" --verify
```

Verify P51197 at residues 1–39 and 65.9 domain bits in the native report,
then check the corresponding row in the compressed occurrences. After this
passes, run the full panel with the same launcher.

```bash
batch=(--output "$OUT/screen")
for model in "$OUT"/profiles/*.hmm; do batch+=(--model "$model"); done
"${scan[@]}" "${batch[@]}"
"${scan[@]}" "${batch[@]}" --apply
"${scan[@]}" "${batch[@]}" --verify
```

The M5 summary SHA-256 was
`6464ddb2702007d65360dbde47a9aef524ce816f6a76d89144a8ba2a71573ede`.
The plan digest covers the inputs and executable. Each run ID also binds
the native receipts and changes on reexecution. The two independent runs
had the same occurrence digest, `070112a9cec8912367ae43e3cf399a6296fbf7ca683f9d6d6e68c618f47fe4a0`,
over decompressed occurrence JSONL concatenated in ascending model order.

## Independent PsbX interval comparison

The retained InterPro 110.0 group 58 provided 39 reviewed continuous
locations. After checking the taxon, sequence length, version and full
sequence digest across Swiss-Prot 2026_03 and 2026_04, 34 matched a measured
accession directly and five matched its sequence-identical representative.
ISA identities stay with the 34 measured representatives.

Use the trusted archived reader from commit
`f7612c12ccc9654c15719f4371a215d330267e77` in a separate checkout
(`READER`), its frozen shard ranges (`RANGES`) and the original compressed
2026_03 FASTA (`OLD`). The comparison pins the uncompressed PsbX rows from
this pilot and expects the built-in sorted JSON emitted by the lead selector.

```bash
PYTHONPATH="$READER/scripts/adhoc" uv run --with pyarrow==26.0.1 python scripts/adhoc/list_panel_leads.py "$RANGES" --group psbx > "$OUT/leads.json"
jq -c '.leads.PF06596' "$OUT/leads.json" > "$OUT/psbx-reviewed.json"
uv run python scripts/adhoc/compare_panel_psbx.py "$OUT/psbx-reviewed.json" "$OLD" "$PANEL" "$OUT/screen"
```
