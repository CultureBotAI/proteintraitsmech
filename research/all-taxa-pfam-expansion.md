# Screening empty Pfam families and domains across organisms

**All 100 selected traits yielded an ISA example.** The
[review table](../data/methods/all-taxa-pfam-examples.tsv) gives one
measured lead per trait on 99 distinct proteins from 75 taxa. Each row
identifies the sequence version and digest, aligned residues, model span,
domain score and occurrence ID. The best model span ranks first, then
domain score, accession and alignment coordinates.

| Measurement | Reviewed Swiss-Prot representatives | Other representatives |
| --- | ---: | ---: |
| Distinct protein sequences | 1,811 | 640 |
| Protein–trait pairs | 2,066 | 660 |
| Alignment intervals | 2,125 | 713 |
| Traits with a hit | 100 | 38 |

The run recovered all 1,960 cross-release lead pairs on 1,708 proteins.
It detected another 106 reviewed pairs outside the lead set. A pair
outside the set might already be known to UniProt. For 46 reviewed pairs
HMMER reported multiple intervals. The scanner retains these separately.
The other representatives remain discovery results. The eight extra
proteomes added no trait beyond the reviewed set in this screen.

HMMER 3.4 searched the same 1,006,274 unique sequences for each profile.
On M5 the 100 native calls took 381.48 seconds in total, with a median of
2.16 seconds. The full application including its internal verification
took 607 seconds. A second replay and export brought the total to about
11½ minutes, excluding selection and profile extraction. The saved run
used 412 MiB including its FASTA copy. The independent summary checked
all 100 exported examples against the native lines and linked evidence.
The MDM34_C control row was identical in both runs.

## Which traits have usable leads?

At the [#1840 integration commit](https://github.com/CultureBotAI/proteintraitsmech/commit/094404156db784bf126e1293f8427439d083d27f),
11,856 Pfam families and domains had no canonical example. The
[selector](../scripts/adhoc/select_all_taxa_pfam.py) classified each once
in the order below. This census covers two categories supported by the
scanner. It excludes repeats, motifs, disordered regions and homologous
superfamilies.

| Disposition | Empty traits |
| --- | ---: |
| Already supported by the scanner | 83 |
| No eligible Swiss-Prot lead after reconciliation | 7,727 |
| Archive name differs from every exact PTM synonym | 114 |
| Pending source review | 3 |
| Eligible for a new screen | 3,929 |

The eligible set contains 21,350 distinct protein–trait leads. For 2,054
traits, at least two proteins qualify. A lead requires a direct Pfam
cross-reference in a reviewed, nonfragment Swiss-Prot 2026_03 record.
The primary accession must represent its own sequence in the frozen
2026_04 panel. Taxon, sequence version, length and residue SHA-256 must
agree, and the panel must also identify a nonfragment. The selector does
not restrict species or protein descriptions. All matches had an archive
member in Pfam 38.2. Three region descriptions await review in
[#1850](https://github.com/CultureBotAI/proteintraitsmech/issues/1850),
[#1851](https://github.com/CultureBotAI/proteintraitsmech/issues/1851) and
[#1852](https://github.com/CultureBotAI/proteintraitsmech/issues/1852).

I ranked candidates by decreasing lead count with Pfam accession as the
tie-breaker. From that list I chose 75 domains and 25 families with at least
four leads each, emphasizing metabolism, translation and cell organization.
The [catalogue](../data/methods/all-taxa-pfam-expansion.tsv) freezes this
manual selection. The recovery rate applies to this subset. It cannot
predict yield for profiles with no cross-reference. The 3,829 remaining
eligible traits include 1,954 with multiple leads.

The 100 models increase the scanner's supported set from 85 to 185.
The 83 in the table count only previously supported **empty** traits.
Cross-references guide selection. Only a native HMMER alignment on the
2026_04 panel at both Pfam gathering thresholds supplies ISA coordinates.
These computational inferences leave canonical examples unchanged.
UniProt Consortium data are used under CC BY 4.0 and Pfam profiles under CC0.

## Reproduce the screen

Use HMMER 3.4 and the frozen `DAT`, `PFAM` and `PANEL` inputs from the
[plant screen](plant-pfam-expansion.md#reproduce-the-screening).
Set `OUT` to an empty private directory. Keep the source data, complete
candidate JSON, sequences, receipts and native outputs there. Fetch the
original stack history for selection at `094404156db784bf126e1293f8427439d083d27f`
and the scanner's pinned mapping at `4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c`.

```bash
set -euo pipefail
umask 077
git fetch --no-tags origin refs/pull/1838/head
select_leads=(uv run python scripts/adhoc/select_all_taxa_pfam.py --dat "$DAT" --panel "$PANEL" --archive "$PFAM")
"${select_leads[@]}" --only PF22773 --plan
"${select_leads[@]}" --only PF22773 > "$OUT/one.json"
jq -e '.counts.eligible == 1 and (.candidates.PF22773.proteins | index("UniProtKB:Q9Y7Z8") != null)' "$OUT/one.json"
"${select_leads[@]}" --plan
"${select_leads[@]}" > "$OUT/leads.json"
jq .counts "$OUT/leads.json"
catalogue=data/methods/all-taxa-pfam-expansion.tsv
build=(uv run python scripts/adhoc/build_plant_pfam_catalogue.py --cohort all-taxa "$OUT/leads.json" "$PFAM")
"${build[@]}" PF28355 > "$OUT/one-catalogue.tsv"
grep '^PF28355\.' "$catalogue" | cmp - <(tail -1 "$OUT/one-catalogue.tsv")
ids=()
while IFS= read -r id; do ids+=("$id"); done < <(tail -n +2 "$catalogue" | cut -d. -f1)
"${build[@]}" "${ids[@]}" > "$OUT/catalogue.tsv"
cmp "$catalogue" "$OUT/catalogue.tsv"
extract=(uv run python scripts/pfam_isa_inputs.py --archive "$PFAM")
scan=(uv run python scripts/adhoc/scan_plant_panel.py --panel "$PANEL" --executable "$(command -v hmmsearch)")
summarize=(uv run python scripts/adhoc/summarize_all_taxa_pfam.py)
"${extract[@]}" --model PF28355.1 --output-dir "$OUT/first"
one=(--model "$OUT/first/PF28355.1.hmm" --output "$OUT/canary")
"${scan[@]}" "${one[@]}"
"${scan[@]}" "${one[@]}" --apply
"${scan[@]}" "${one[@]}" --verify --examples > "$OUT/one.tsv"
"${summarize[@]}" "$OUT/canary" "$OUT/one.tsv"
```

Verify all 26 MDM34_C leads and one export with residues 234–279, HMM
positions 1–46 and 91.7 domain bits against a cutoff of 27. Confirm the
saved evidence and original domain table agree before continuing.

```bash
models=()
while IFS= read -r acc; do models+=(--model "$acc"); done < <(tail -n +2 "$catalogue" | cut -f1)
"${extract[@]}" "${models[@]}" --output-dir "$OUT/profiles"
batch=(--output "$OUT/screen")
for profile in "$OUT"/profiles/*.hmm; do batch+=(--model "$profile"); done
"${scan[@]}" "${batch[@]}"
"${scan[@]}" "${batch[@]}" --apply
"${scan[@]}" "${batch[@]}" --verify --examples > "$OUT/examples.tsv"
grep '^Pfam:PF28355' "$OUT/examples.tsv" | cmp - <(tail -1 "$OUT/one.tsv")
cmp data/methods/all-taxa-pfam-examples.tsv "$OUT/examples.tsv"
"${summarize[@]}" "$OUT/screen" "$OUT/examples.tsv"
```
