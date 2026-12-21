# Cell architecture Pfam examples on the 2026_04 panel

**All 28 selected traits produced a Swiss-Prot ISA example.** Each had a
reviewed lead before screening. This recovery rate describes that selection
and cannot predict yield for traits without cross-references. The expansion
raises the supported model count from 57 to 85. Canonical examples are unchanged.

| Measurement | Reviewed representatives | Other panel representatives |
| --- | ---: | ---: |
| Distinct sequences | 113 | 312 |
| Protein–trait pairs | 137 | 397 |
| Alignment intervals | 140 | 430 |
| Traits with a hit | 28 | 21 |

HMMER recovered all 60 selected lead pairs and measured 77 other reviewed
pairs. The extra proteomes added zero traits. Their 312 matching representatives
included 35 Swiss-Prot isoforms and 277 TrEMBL entries. Sixteen had a fragment
flag. These 430 intervals stay in the discovery set.

Three reviewed pairs have two intervals each. Review the overlapping
PF30378 alignments on Q4R6W3 (40–83 and 81–537) and the separated PF30522
alignments on Q63560 (1–180 and 432–614) and Q7TSJ2 (1–182 and 400–568)
before treating them as complete domain copies. By comparison, Q9Y592
shows two distinct CEP83 profiles at 28–416 and 459–696.

The [example table](../data/methods/structure-pfam-examples.tsv) gives up to
one measured lead per trait. Protein and model positions are 1-based and
inclusive. A lead must have its own passing alignment. Identical sequences
under another accession do not inherit the evidence. Taxon and sequence
digest refer to the representative protein. The export uses the [plant
panel ranking](plant-pfam-expansion.md) and lists missing lead IDs separately.

Run these profiles separately from plant profiles and controls when
using the historical panel script. Each cohort has its own catalogue
digest, run identifier and example columns. Both use the same database.

## Selection and interpretation

I chose human (9606), mouse (10090), budding yeast (559292) and fission
yeast (284812) as lead sources. The [selector](../scripts/adhoc/select_plant_pfam.py)
filters reviewed descriptions for cellular structures and associated tissues,
including myosins, microtubules, the kinetochore, nuclear pores and cilia.
The search itself uses all 1,006,274 distinct sequences in the [unchanged
panel](https://github.com/CultureBotAI/proteintraitsmech/pull/1838).
A match outside the lead set might already be known to UniProt.

The selector took exact Pfam cross-references from Swiss-Prot 2026_03.
Each lead had the same primary accession, taxon, sequence version, length and
residue SHA-256 in the 2026_04 Swiss-Prot representatives. It excluded
fragments, aliases, traits with canonical examples and 57 supported models
at PTM revision `e138ec7fc5cec913c7f012cdf38825f585286dc7`.
This yielded 29 candidates. The [catalogue](../data/methods/structure-pfam-expansion.tsv)
records 24 domains and four families with 60 lead pairs on 48 proteins.
The manually selected set excludes [CEP164_N](https://github.com/CultureBotAI/proteintraitsmech/issues/1852)
until its conflicting region descriptions are reconciled. The
[LRC39_N spelling issue](https://github.com/CultureBotAI/proteintraitsmech/issues/1853)
does not change the model ID or exact synonym.

All 28 selected trait digests also match the scanner's fixed recipe and
mapping revision `4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c`. Each profile name
matches an exact synonym. The two releases serve different purposes.
Only native HMMER alignments against the 2026_04 panel at Pfam 38.2
gathering cutoffs generate ISA evidence. These are sequence inferences.
Canonical examples require separate review. UniProt Consortium data are
used under CC BY 4.0 and Pfam profiles under CC0.

## Reproduce the run

Use HMMER 3.4 and the frozen `DAT`, `PANEL` and `PFAM` inputs from the
[first expansion](plant-pfam-expansion.md#reproduce-the-screening).
Set `OUT` to a new, empty private directory. Selection requires
`e138ec7fc5cec913c7f012cdf38825f585286dc7` and the scanner requires
`4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c`. In a shallow checkout,
fetch both commits from the PTM remote before running the plan.

```bash
git fetch --no-tags origin e138ec7fc5cec913c7f012cdf38825f585286dc7 4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c
```

```bash
set -euo pipefail
select_leads=(uv run python scripts/adhoc/select_plant_pfam.py --cohort structure --dat "$DAT" --panel "$PANEL")
"${select_leads[@]}" --only PF22773 --plan
"${select_leads[@]}" --only PF22773 > "$OUT/one.json"
jq -e '.candidates.PF22773.proteins == ["UniProtKB:Q9Y7Z8"]' "$OUT/one.json"
"${select_leads[@]}" --plan
"${select_leads[@]}" > "$OUT/leads.json"
ids=(PF18595 PF20882 PF21486 PF22773 PF28685 PF28881 PF28892
     PF29115 PF29365 PF29378 PF29997 PF30129 PF30280 PF30378
     PF30381 PF30522 PF30551 PF30666 PF30810 PF30812 PF30828
     PF30835 PF30844 PF30852 PF30853 PF30878 PF31202 PF31247)
build=(uv run python scripts/adhoc/build_plant_pfam_catalogue.py --cohort structure "$OUT/leads.json" "$PFAM")
"${build[@]}" PF22773 > "$OUT/first.tsv"
grep -F 'PF22773.2' "$OUT/first.tsv"
"${build[@]}" "${ids[@]}" > "$OUT/catalogue.tsv"
cmp data/methods/structure-pfam-expansion.tsv "$OUT/catalogue.tsv"
extract=(uv run python scripts/pfam_isa_inputs.py --archive "$PFAM")
scan=(uv run python scripts/adhoc/scan_plant_panel.py --panel "$PANEL" --executable "$(command -v hmmsearch)")
"${extract[@]}" --model PF22773.2 --output-dir "$OUT/first"
one=(--model "$OUT/first/PF22773.2.hmm" --output "$OUT/canary")
"${scan[@]}" "${one[@]}"
"${scan[@]}" "${one[@]}" --apply
"${scan[@]}" "${one[@]}" --verify --examples > "$OUT/one.tsv"
```

Before proceeding, verify Q9Y7Z8 at residues 1190–1217 and 53.3 domain bits
against a cutoff of 27.5. Confirm the occurrence ID agrees with the evidence
row and that the saved native table matches the export.

```bash
models=()
while IFS= read -r acc; do models+=(--model "$acc"); done < <(tail -n +2 "$OUT/catalogue.tsv" | cut -f1)
"${extract[@]}" "${models[@]}" --output-dir "$OUT/profiles"
batch=(--output "$OUT/screen")
for profile in "$OUT"/profiles/*.hmm; do batch+=(--model "$profile"); done
"${scan[@]}" "${batch[@]}"
"${scan[@]}" "${batch[@]}" --apply
"${scan[@]}" "${batch[@]}" --verify --examples > "$OUT/examples.tsv"
cmp data/methods/structure-pfam-examples.tsv "$OUT/examples.tsv"
```

The verified example table has SHA-256
`f5e830106427d307e467332478f5ad8eb30794260f0f34f2cf4ee2b51913ff52`.
The offline tests verify the table and the catalogue. Replaying the
measurements requires the private native outputs and matching frozen inputs.
