# Pfam examples from human, mouse and other model organisms

**Both screens yielded 312 verified ISA examples for 206 previously empty
traits.** The examples cover 271 Swiss-Prot proteins from 19 taxa. All 106
paired profiles had a measured example in both human and mouse. The other
100 profiles each have one selected example. At the two-cohort checkpoint
`1c4783c9acfbd2a0e6348fc1b84c0dc6c75c256d` the scanner supported 391
Pfam profiles, up from 185. The [subsequent two screens](pfam-multiple-lead-backlog.md)
bring the combined total to 419.

| Measurement | Human and mouse selection | Other model organism selection | Total |
| --- | ---: | ---: | ---: |
| Profiles with a measured lead | 106 | 100 | 206 |
| Selected examples | 212 | 100 | 312 |
| Recovered lead pairs | 350 of 350 | 296 of 296 | 646 of 646 |
| Reviewed protein–trait pairs | 367 | 388 | 755 |
| Reviewed alignment intervals | 390 | 404 | 794 |
| Reviewed pairs with multiple intervals | 17 | 12 | 29 |
| Discovery pairs | 1,255 | 365 | 1,620 |
| Discovery alignment intervals | 1,394 | 404 | 1,798 |
| Additional traits from the eight proteomes | 0 | 0 | 0 |

To check the totals, sum the [human and mouse counts](../data/methods/human-mouse-pfam-counts.tsv)
and [other model organism counts](../data/methods/model-organism-pfam-counts.tsv)
by column. Each profile has one count row, even when both species have an
example. A pair links one representative protein to one trait. The
`repeated_pairs` column counts reviewed pairs with two or more intervals,
so a pair with three intervals contributes one. All profiles already had
a reviewed hit (`isa_pairs` above zero).

HMMER found 109 reviewed pairs beyond the original cross-references.
Those pairs may already be known to UniProt. The review tables contain
a selection of the measured alignments. Discovery results stay separate
from Swiss-Prot ISA evidence. The follow-up audit started with the 33
unselected profiles with multiple leads in the reference taxa.

## Controls and cost

The CCDC186_N control matched human residues 233–446 at 118.4 domain
bits and mouse residues 279–465 at 115.4 bits. Both cleared 75.2 bits.
The SDH8 control recovered three leads. Its selected example matched
residues 3–53 at 54.2 bits against 27. Each control's export matched the
corresponding batch rows byte for byte. Replaying the full panel checked
the saved alignments, representative identity and complete review table.

| M5 cost | Human and mouse | Other model organisms |
| --- | ---: | ---: |
| Native search time in seconds | 352.16 | 284.19 |
| Median seconds per native call | 1.97 | 2.11 |
| Application including internal verification in seconds | 583 | 515 |
| Saved run including a FASTA copy in MiB | 413 | 410 |

Application times exclude selection, extraction, controls and subsequent
replays for example export, summary and per-profile counts.

## Selection

The [first all-taxa screen](all-taxa-pfam-expansion.md) left 3,829 eligible
families and domains. Of these, 1,954 had two or more verified Swiss-Prot
leads. A lead here means a nonfragment 2026_03 cross-reference reconciled to
the same primary accession, taxon, sequence version, length and residue digest
on a 2026_04 Swiss-Prot representative. The [selector](../scripts/adhoc/select_pfam_species_pairs.py)
excludes the first 100 models by unversioned accession and checks each
remaining lead against the pinned 2026_04 accession ledger.

**Human and mouse.** Every profile with at least one eligible human and one
eligible mouse lead qualified. The [paired catalogue](../data/methods/human-mouse-pfam-expansion.tsv)
contains all 106 profiles, comprising 82 domains and 24 families.
Each model has two rows in the [review table](../data/methods/human-mouse-pfam-examples.tsv).
The target taxon identifies the requested species. The observed taxon,
protein and interval fields require a measured lead from that species.
If a species has no recovered lead those fields stay blank. Each profile
contributes once to the panel totals.

**Other model organism leads.** From the remaining 1,848 profiles the
selector counted leads in these 13 reference taxa. Columns distinguish
multiple proteins in the same organism from leads spanning species.

| Reference taxa by NCBI identifier | At least one lead | At least two proteins | At least two taxa |
| --- | ---: | ---: | ---: |
| Animals (9606, 10090, 10116, 7227, 6239, 7955) | 55 | 35 | 7 |
| Yeasts (559292, 284812) | 72 | 35 | 5 |
| Plants (3702, 4577, 4558, 39947, 39946) | 72 | 63 | 13 |
| Distinct profiles across groups | 199 | 133 | 25 |

I chose 100 of the 133 for a second screen, including profiles associated
with respiration, development and intracellular transport. This
[manual selection](../data/methods/model-organism-pfam-expansion.tsv) freezes 69 domains
and 31 families. The 13 taxa constrain profile selection. The catalogue
retains **all** eligible leads for each selected profile, so the
[single best measured example](../data/methods/model-organism-pfam-examples.tsv) can come
from another taxon. Seven of the 100 examples came from outside the 13.
Both screens rank examples by aligned model span,
then domain score, accession and residue coordinates. All alignments come
from native HMMER 3.4 searches of the same 1,006,274 distinct sequences at
Pfam 38.2 sequence and domain gathering thresholds.

At this checkpoint, 1,748 multi-lead profiles remained unscreened. Of these,
33 had multiple leads in the 13 reference taxa, 66 had one lead in that
set and 1,649 had none in that set. An additional 1,875 profiles had only
one eligible lead across the entire panel. These numbers track profiles
screened. ISA results leave canonical examples unchanged. The yield in these
two selected cohorts cannot predict yield for profiles without known leads.
UniProt Consortium data are used under CC BY 4.0 and Pfam profiles under CC0.

## Reproduce the two screens

Start with the frozen `PANEL`, `PFAM` and `leads.json` from the
[all-taxa census](all-taxa-pfam-expansion.md#reproduce-the-screen).
Set `LEADS` to that private JSON file and `OUT` to a fresh private
directory. The first stack supplies the scanner's mapping revision
`4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c` and the second supplies
the prior catalogue at `1f171a93ac1fe1370407ae91f8db40f768670ee9`.
Keep all sequences, full candidate lists, native files and receipts private.

```bash
set -euo pipefail
umask 077
git fetch --no-tags origin refs/pull/1838/head refs/pull/1865/head
choose=(uv run python scripts/adhoc/select_pfam_species_pairs.py --leads "$LEADS" --panel "$PANEL")
"${choose[@]}" --only PF30674 --plan
"${choose[@]}" --only PF30674 > "$OUT/one.json"
jq -e '.paired == 1 and .models[0].name == "CCDC186_N" and .reference == []' "$OUT/one.json"
"${choose[@]}" --only PF28897 --plan
"${choose[@]}" --only PF28897 > "$OUT/second.json"
jq -e '.paired == 0 and .reference[0].name == "SDH8"' "$OUT/second.json"
"${choose[@]}" --plan
"${choose[@]}" > "$OUT/selection.json"
jq -e '.paired == 106 and (.reference | length) == 133' "$OUT/selection.json"
```

Run the following blocks first with `group=human-mouse`, `control=PF30674.1`
and then with `group=model-organism`, `control=PF28897.1`. Finish each
control and check both the summary and the exported measurements before
screening its cohort.

```bash
dest="$OUT/$group"
mkdir "$dest"
catalogue="data/methods/$group-pfam-expansion.tsv"
cut -f1 "$catalogue" | tail -n +2 | cut -d. -f1 > "$dest/ids"
if [[ $group == human-mouse ]]; then
  jq -r '.models[].key' "$OUT/selection.json" | LC_ALL=C sort | cmp - "$dest/ids"
else
  jq -r '.reference[].key' "$OUT/selection.json" | LC_ALL=C sort | grep -Fxf "$dest/ids" | cmp - "$dest/ids"
fi
build=(uv run python scripts/adhoc/build_plant_pfam_catalogue.py --cohort all-taxa "$LEADS" "$PFAM")
"${build[@]}" "${control%.*}" > "$dest/control-catalogue.tsv"
awk -F '\t' -v id="$control" '$1 == id' "$catalogue" | cmp - <(tail -1 "$dest/control-catalogue.tsv")
ids=()
while IFS= read -r id; do ids+=("$id"); done < "$dest/ids"
"${build[@]}" "${ids[@]}" > "$dest/catalogue.tsv"
cmp "$catalogue" "$dest/catalogue.tsv"
extract=(uv run python scripts/pfam_isa_inputs.py --archive "$PFAM")
scan=(uv run python scripts/adhoc/scan_plant_panel.py --panel "$PANEL" --executable "$(command -v hmmsearch)")
"${extract[@]}" --model "$control" --output-dir "$dest/first"
one=(--model "$dest/first/$control.hmm" --output "$dest/control")
"${scan[@]}" "${one[@]}"
"${scan[@]}" "${one[@]}" --apply
"${scan[@]}" "${one[@]}" --verify --examples > "$dest/control.tsv"
"${scan[@]}" "${one[@]}" --verify --summarize "$dest/control.tsv"
awk -F '\t' -v id="$control" '$2 == id' "data/methods/$group-pfam-examples.tsv" | cmp - <(tail -n +2 "$dest/control.tsv")
"${scan[@]}" "${one[@]}" --verify --counts "$dest/control.tsv" > "$dest/control-counts.tsv"
test "$(wc -l < "$dest/control-counts.tsv")" -eq 2
awk -F '\t' -v id="$control" '$1 == id' "data/methods/$group-pfam-counts.tsv" | cmp - <(tail -1 "$dest/control-counts.tsv")
```

```bash
profiles=()
while IFS= read -r id; do profiles+=(--model "$id"); done < <(tail -n +2 "$catalogue" | cut -f1)
"${extract[@]}" "${profiles[@]}" --output-dir "$dest/profiles"
batch=(--output "$dest/screen")
for profile in "$dest"/profiles/*.hmm; do batch+=(--model "$profile"); done
"${scan[@]}" "${batch[@]}"
"${scan[@]}" "${batch[@]}" --apply
"${scan[@]}" "${batch[@]}" --verify --examples > "$dest/examples.tsv"
cmp "data/methods/$group-pfam-examples.tsv" "$dest/examples.tsv"
"${scan[@]}" "${batch[@]}" --verify --summarize "$dest/examples.tsv"
"${scan[@]}" "${batch[@]}" --verify --counts "$dest/examples.tsv" > "$dest/counts.tsv"
cmp "data/methods/$group-pfam-counts.tsv" "$dest/counts.tsv"
```
