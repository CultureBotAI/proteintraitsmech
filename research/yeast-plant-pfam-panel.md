# Five Pfam profiles on the full 2026_04 panel

On 29 December 2026, PTM searched 1,006,274 distinct sequences with
the [five profiles admitted in #1968](yeast-plant-pfam-pilot.md). The
search recovered all eight preselected Swiss-Prot pairs. The additional
proteomes contributed four candidate pairs across two traits already
represented in Swiss-Prot. **No additional trait gained coverage from
the larger protein collection in this sample.**

| Pfam 38.2 model | Known pairs recovered | Other Swiss-Prot pairs | ISA intervals | Discovery pairs | Discovery intervals |
| --- | ---: | ---: | ---: | ---: | ---: |
| PF30011.1 EXP1 | 1 | 0 | 1 | 0 | 0 |
| PF28697.1 DGAT3_N | 3 | 0 | 3 | 1 | 1 |
| PF28735.1 UQCR11 | 2 | 0 | 2 | 3 | 3 |
| PF30240.1 CIM1 | 1 | 0 | 1 | 0 | 0 |
| PF30744.1 Pex17 | 1 | 0 | 1 | 0 | 0 |
| **Total** | **8** | **0** | **8** | **4** | **4** |

## How to interpret the counts

The eight reviewed pairs cover five traits in this private ISA run.
They match the eight pairs from the [targeted replay](yeast-plant-pfam-pilot.md)
on protein identity, taxon, version, length, sequence digest, both sets
of alignment coordinates and both bit scores. Count them once. The four
discovery pairs correspond to unreviewed, nonfragment representatives
absent from the same-release Swiss-Prot FASTA. They require separate
review. The [public seven-table ISA audit](pfam-isa-coverage.md) remains
at 402 traits and 508 selected pairs. This run adds no public occurrence
rows, canonical examples, function assignments or qualifications.

The [scanner](../scripts/adhoc/scan_plant_panel.py) partitions hits by
the representative searched. Each protein–trait pair counts once, even
if it has multiple intervals. Identical accession aliases do not add
measurements. The 12 accepted intervals came from 12 distinct sequences.
One more Pex17 sequence passed the sequence cutoff but had no domain
above the domain cutoff. It contributes zero intervals and zero pairs.
Both groups came from the same combined panel and used
the same sequence and domain gathering cutoffs. The baseline for the
comparison is the Swiss-Prot subset of this search. The earlier 2026_03
shortlist supplied known positives.

These profiles were selected for known leads, so this sample cannot
estimate yield for profiles without reviewed leads. For the next search
for empty traits, prioritize new eligible profiles on the current panel.
A broader panel can still help find additional examples of covered traits.

## Verify the two runs

The [catalogue](../data/methods/yeast-plant-pfam-expansion.tsv) and ISA
schema came from `327b3eeec6df0c39994b53126f4c7b1ac69829a9`. The scanner pins the
trait snapshot at `4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c`. The
five trait files had the same contents at both revisions. HMMER 3.4
used the 27-bit sequence and domain cutoffs for each model. Pfam 38.2
models are CC0-1.0. UniProtKB data are from the UniProt Consortium
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Use the existing private 2026_04 panel directory (`PANEL`), the original
#1954 directory (`SAVED`), the original HMMER executable (`HMMSEARCH`)
and a fresh private directory (`OUT`). Use absolute paths and the
project environment. The following are the plan digests for this
executable and panel. Inspect the model list and plan before each run.
Keep all generated files private.

| Input | SHA-256 |
| --- | --- |
| Panel manifest | `17a564a73707b406ddd8f2abf37fc8a1285e8d3b6b477879a2adc29b29549457` |
| Unique FASTA | `712b9fe995cef877436385ed6edfb018a89e9fa661d8d285c8ab1d41875b16c9` |
| HMMER executable | `7feb5e85de675ba5db6d9abf6e0edeb13b173f8d944de484b157e825b37cce98` |
| EXP1 plan | `b2d928969ab5b1ecdaf482c2359b99cd5b4c5c6798035ed7131f9d32472d479a` |
| Four-profile plan | `0b14c23c4fadd71fc767cffbc261d901334059801683afd39592bed33e7b8244` |

Run the control first. The scanner verifies the saved native output and
the normalized tables on readback. The example table remains private.

```bash
set -euo pipefail
set -C
umask 077
mkdir "$OUT"
scan=(python -B scripts/adhoc/scan_plant_panel.py --panel "$PANEL" --executable "$HMMSEARCH")
one=(--model "$SAVED/runs/PF30011.1/PF30011.1/model.hmm" --output "$OUT/exp1-panel")
"${scan[@]}" "${one[@]}" > "$OUT/exp1-dry.json"
jq -e '.totals.unique_sequences == 1006274 and .plan_sha256 == "b2d928969ab5b1ecdaf482c2359b99cd5b4c5c6798035ed7131f9d32472d479a"' "$OUT/exp1-dry.json"
"${scan[@]}" "${one[@]}" --apply > "$OUT/exp1-apply.json"
"${scan[@]}" "${one[@]}" --verify > "$OUT/exp1-verify.json"
cmp "$OUT/exp1-apply.json" "$OUT/exp1-verify.json"
"${scan[@]}" "${one[@]}" --verify --examples > "$OUT/exp1-checked-lead.tsv"
"${scan[@]}" "${one[@]}" --verify --summarize "$OUT/exp1-checked-lead.tsv" > "$OUT/aggregate.json"
jq -e '.models == 1 and .recovered_pairs == 1 and .isa_pairs == 1 and .isa_occurrences == 1 and .discovery_pairs == 0' "$OUT/aggregate.json"
```

Inspect the control against the prior EXP1 lead. On success use the
remaining four profiles. The two runs use disjoint model lists, so their
pair and interval counts add directly.

```bash
four=(--output "$OUT/four-panel")
for model in PF28697.1 PF28735.1 PF30240.1 PF30744.1
do
    four+=(--model "$SAVED/runs/$model/$model/model.hmm")
done
"${scan[@]}" "${four[@]}" > "$OUT/four-dry.json"
jq -e '.totals.unique_sequences == 1006274 and .plan_sha256 == "0b14c23c4fadd71fc767cffbc261d901334059801683afd39592bed33e7b8244"' "$OUT/four-dry.json"
"${scan[@]}" "${four[@]}" --apply > "$OUT/four-apply.json"
"${scan[@]}" "${four[@]}" --verify > "$OUT/four-verify.json"
cmp "$OUT/four-apply.json" "$OUT/four-verify.json"
"${scan[@]}" "${four[@]}" --verify --examples > "$OUT/four-checked-leads.tsv"
"${scan[@]}" "${four[@]}" --verify --summarize "$OUT/four-checked-leads.tsv" > "$OUT/four-aggregate.json"
jq -e '.models == 4 and .recovered_pairs == 7 and .isa_pairs == 7 and .isa_occurrences == 7 and .discovery_pairs == 4 and .discovery_alignments == 4' "$OUT/four-aggregate.json"
"${scan[@]}" "${four[@]}" --verify --counts "$OUT/four-checked-leads.tsv"
```
