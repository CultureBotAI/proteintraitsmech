# Forty more Pfam profiles on the frozen plant panel

**Every selected profile produced an ISA example for a previously empty PTM
trait.** The 19 December 2026 run added 31 domain and nine family profiles to
the 17 supported by the [first panel](plant-pfam-panel.md). All 40 records
lacked canonical examples at the selection and scan revisions. The
[review table](../data/methods/plant-pfam-examples.tsv) gives one measured
lead per trait, with protein and sequence version, alignment coordinates,
model span, domain bit score and occurrence ID.

Each profile had at least one reviewed plant lead before screening. The 40/40
yield describes this selected set. It cannot estimate the hit rate of models
without known leads. For wider coverage, prioritize more profiles linked to
sequence-identical reviewed proteins before enlarging the database.

| Measurement | Reviewed Swiss-Prot representatives | Extra proteome representatives |
| --- | ---: | ---: |
| Distinct proteins | 213 | 133 |
| Protein–trait pairs | 245 | 184 |
| Alignment intervals | 253 | 187 |
| Traits with a hit | 40 | 37 |

The same 1,006,274 distinct sequences were searched with HMMER 3.4 and
Pfam gathering thresholds. The 118 cross-release leads on 88 proteins all
matched. Another 127 measured Swiss-Prot pairs fell outside the filtered
lead list. PF08369 alone accounted for 84 of those 127. This comparison
does not establish whether these proteins already carry a provider annotation.

The 133 extra representatives comprised 76 from maize and 57 from sorghum.
They added zero traits beyond Swiss-Prot in this run. One carried a fragment
flag. All 187 unreviewed intervals remain in the discovery table. No occurrence
was transferred to an alias with the same sequence.

The 253 reviewed intervals have 253 distinct occurrence IDs. Eight pairs
each had two intervals across PF04702, PF30962, PF30985 and PF31239.
Review multiple alignments before interpreting full domains. The example
table shows one selected interval per trait and retains the full interval
count. ISA means Inferred by Sequence Annotation. It makes no experimental
or canonical qualification claim.

## Review priorities

The 40 example rows use 32 proteins. Start with these three cases before
treating a local match as coverage of the whole model.

| Model | Protein | Observation |
| --- | --- | --- |
| FHY1 (PF30962) | Q8S4Q6 | Residues 7–108 and 89–202 overlap. The selected second interval aligns to model positions 98–223 of 223. |
| Vicilin_N (PF04702) | B3STU4 | Two alignments at 46–205 and 205–371 share residue 205. The export picks the wider model span at 205–371. |
| SOFL (PF30936) | Q9LEZ1 | The only preselected lead aligns to positions 1–101 of the 140-position model. |

For a paired-domain check, the two rice NAL1 models matched B4XT64 at 89–168
and 181–448. Both span their entire respective profiles. These are separate
trait assignments on the same protein.

## How the profiles were chosen

The [selector](../scripts/adhoc/select_plant_pfam.py) searches reviewed
green-plant records in the frozen 2026_03 Swiss-Prot flat file. It looks for
plant development, photosynthesis, plastid and related terms in protein
descriptions. For each exact Pfam cross-reference the selector keeps only a
nonfragment representative present in Swiss-Prot 2026_04 with the same primary
accession, taxon, sequence version, length and SHA-256 of the residues.

The selector uses PTM commit `7cc0f5e2c50bea92e759ed72f595c241a2f3d076`
to exclude the 17 previously supported profiles and records with canonical
examples. It requires a family or domain record with an exact synonym.
This produced 55 candidates. The [catalogue](../data/methods/plant-pfam-expansion.tsv)
records the manual selection of 40 models. I prioritized plastid functions,
photosynthesis, light responses, seed storage and development. I left out
less relevant records and those needing definition review. For example,
PF28616 has an N-terminal label and a C-terminal description. The 55
candidates are specific to this filter and the two releases.

The catalogue pins the complete, unmodified Pfam 38.2 members and the PTM
trait blobs. Each HMM name must match an exact synonym. The scanner uses
the same trait and recipe commit as the [first panel](plant-pfam-panel.md),
`4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c`, and verifies the corresponding
trait digests. The two revisions have identical selected trait bytes.
The 40-row catalogue is an immutable manifest of this batch. Its digest
is part of the run identity. Add future cohorts in separate manifests,
each with its own plan field. General scans verify the identity and exact
model synonym at their requested revision and record the new trait digest.
Only this historical panel requires the original reviewed trait bytes.
UniProt Consortium data are used under CC BY 4.0 and Pfam profiles under CC0.

## Reproduce the screening

Use a checkout with both Git revisions available, HMMER 3.4 and an empty
private output directory. In Bash, set `DAT` to the frozen 2026_03 Swiss-Prot
DAT gzip, `PANEL` to the [2026_04 panel](https://github.com/CultureBotAI/proteintraitsmech/pull/1838)
directory, `PFAM` to the original Pfam 38.2 archive and `OUT` to that output
directory. Keep source files, raw evidence and execution receipts private.

First check the candidate selection on a known Zein control.

```bash
select_leads=(uv run python scripts/adhoc/select_plant_pfam.py --dat "$DAT" --panel "$PANEL")
"${select_leads[@]}" --only PF01559 --plan
"${select_leads[@]}" --only PF01559 > "$OUT/zein.json"
jq -e '.candidates.PF01559.proteins | index("UniProtKB:P02859") != null' "$OUT/zein.json"
```

After that check, reproduce the catalogue and run one live model.

```bash
"${select_leads[@]}" --plan
"${select_leads[@]}" > "$OUT/leads.json"
catalogue=data/methods/plant-pfam-expansion.tsv
ids=()
models=()
while IFS= read -r model; do
  ids+=("${model%.*}")
  models+=(--model "$model")
done < <(tail -n +2 "$catalogue" | cut -f1)
build=(uv run python scripts/adhoc/build_plant_pfam_catalogue.py "$OUT/leads.json" "$PFAM")
"${build[@]}" PF28667 > "$OUT/first.tsv"
grep -F 'PF28667.1' "$OUT/first.tsv"
"${build[@]}" "${ids[@]}" > "$OUT/catalogue.tsv"
cmp "$catalogue" "$OUT/catalogue.tsv"
extract=(uv run python scripts/pfam_isa_inputs.py --archive "$PFAM")
scan=(uv run python scripts/adhoc/scan_plant_panel.py --panel "$PANEL" --executable "$(command -v hmmsearch)")
"${extract[@]}" --model PF28667 --output-dir "$OUT/first"
one=(--model "$OUT/first/PF28667.1.hmm" --output "$OUT/canary")
"${scan[@]}" "${one[@]}"
"${scan[@]}" "${one[@]}" --apply
"${scan[@]}" "${one[@]}" --verify --examples > "$OUT/ptac12.tsv"
```

Verify three measured leads in the PTAC12 summary. For F4IHY7, the domain
score is 902.0 bits at target residues 1–525. Compare the native table,
reviewed occurrences and the exported row before proceeding.

```bash
"${extract[@]}" "${models[@]}" --output-dir "$OUT/profiles"
batch=(--output "$OUT/screen")
for file in "$OUT"/profiles/*.hmm; do batch+=(--model "$file"); done
"${scan[@]}" "${batch[@]}"
"${scan[@]}" "${batch[@]}" --apply
"${scan[@]}" "${batch[@]}" --verify --examples > "$OUT/examples.tsv"
cmp data/methods/plant-pfam-examples.tsv "$OUT/examples.tsv"
```

The export is derived from a full replay. For each model it picks the
nonfragment lead with the widest aligned profile span, then highest domain
score, then accession and target interval. A missing measured lead leaves the
example fields empty. All positions are 1-based and inclusive. Target
alignment columns and profile columns describe different sequences.

The SHA-256 of the replayed review table is
`9de2f080a8a555a0cf0aa00d82c47cbf374a5108644a6a0b7f2cf37e9917e385`.
The original run's `screen/summary.json` has SHA-256
`7b0ee773ca172d397bf8f311f5a16aa98b5328aa4b028aeca6cd501bdf8f502d`.
The offline test checks the table bytes and counts. Verifying the underlying
measurements requires the panel and native run files.
