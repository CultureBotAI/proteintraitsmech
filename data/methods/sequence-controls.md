# Direct sequence controls on human alpha-enolase

These controls use human alpha-enolase (UniProtKB P06733) to check three sequence
analyses end to end. SFLD release 4 checks an enolase family profile and its
correlated sites. Pfam release 38.2 checks the N-terminal and C-terminal
enolase domains at the models' curated gathering thresholds. NCBI PGAP 20.0
provides a separate TIGRFAMs enolase model for a full-length family check. The results are
computational observations. Adding a qualified example to a trait requires
separate occurrence evidence and review.

The M5 run used reviewed sequence version 2 (434 residues), UniProt release
`2026_03`, SHA-256 `d3863c07c0d7ffb1d5896e3c8b8065851acf5ff3f4d9bd7e2cd1601071a9e3f4`.
The table lists the four predefined model matches. Each interval is a
one-based, inclusive alignment on that sequence.

| Source | Model | Residues | Domain score (bits) |
| --- | --- | ---: | ---: |
| SFLD 4 | SFLDF00002, enolase family | 3–417 | 668.4 |
| Pfam 38.2 | PF03952.22, N-terminal domain | 3–134 | 198.9 |
| Pfam 38.2 | PF00113.29, C-terminal domain | 143–430 | 497.3 |
| PGAP 20.0 | TIGR01060.2, enolase family | 3–429 | 566.5 |

## Install the models and verify the tool

Install HMMER 3.4. On macOS, use `brew install hmmer`. From the repository root,
run `just fetch-sfld-models` if the SFLD inputs are missing, then
`just verify-sfld-release`. For Pfam, run `just fetch-pfam-models` once to
download the 399 MiB compressed archive. The Pfam control streams the models
from that archive. It needs neither an expanded file nor a pressed database.

## SFLD family and site check

Run the following commands in Bash. Start a fresh directory for each control.
The three controls use the same ENO1 projection. The pinned row checksum covers
the canonical JSONL bytes, including the UniProt release, sequence version and
sequence. The projection also records the parent registry checksum and row number.

```bash
set -euo pipefail
mkdir -p reports
run_dir=$(mktemp -d reports/enolase-control-XXXXXXXX)
just project-sequence-registry --protein-id UniProtKB:P06733 --output-dir "$run_dir/cohort" \
  --expected-row-sha256 28220d4af651973b091f7116224622d3468ad425c63b442b50f40acb2b30ef15

hmmsearch_path=$(realpath "$(command -v hmmsearch)")
"$hmmsearch_path" -h | sed -n '1,3p'
binary_sha256=$(shasum -a 256 "$hmmsearch_path" | cut -d ' ' -f 1)
options=(
  --executable "$hmmsearch_path" --approved-executable-sha256 "$binary_sha256"
  --registry "$run_dir/cohort/protein_registry.jsonl" --output-dir "$run_dir/sfld"
  --target-protein-id UniProtKB:P06733 --model-accession SFLDF00002
)
just run-sfld-hmmsearch "${options[@]}" > "$run_dir/plan.json"
just run-sfld-hmmsearch "${options[@]}" --execution-plan "$run_dir/plan.json" --apply
just verify-sfld-hmmsearch "$run_dir/sfld" | tee "$run_dir/sfld-verification.json" | \
  jq -e -f scripts/adhoc/require_eno1_site_match.jq
```

The saved plan binds the executable, archive files, target sequence and output
directory. The run searches all SFLD profiles against the one selected sequence.
The verifier checks the installed `selected-domain.receipt.json` against the raw
outputs. Keep the SFLD run directory at its original path for replay.
The positive control requires a verified correlated-site match for P06733 with SFLDF00002.

## Pfam domain check

```bash
just run-pfam-enolase-control \
  --executable "$hmmsearch_path" --archive data/raw/pfam/38.2/Pfam-A.hmm.gz \
  --registry "$run_dir/cohort/protein_registry.jsonl" \
  --output-dir "$run_dir/pfam" && \
  jq '{matches: [.matches[] | {trait_id, query_accession, alignment_from, alignment_to, domain_score_bits}],
       additional_domains: [.additional_domains[] | {query_accession, query_name, alignment_from, alignment_to, domain_score_bits}]}' \
    "$run_dir/pfam/summary.json"
```

The control requires one hit to PF03952.22 followed by one hit to PF00113.29.
The two predefined hits appear in `matches`. Other reported domains appear in
`additional_domains`. The run retains HMMER's full main report and domain table,
both trait-record checksums, the model archive checksum and the target FASTA.
Coordinates are one-based and inclusive.

Across all 30,134 Pfam 38.2 profiles, HMMER also reported PF13378.13
(`MR_MLE_C`) at residues 272–371 with a domain score of 34.7 bits. This
computational match overlaps the predefined C-terminal enolase alignment.

The Pfam archive and its publisher checksum are in the
[38.2 release directory](https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam38.2/).

## NCBIfam family check

Use the same verified FASTA to search TIGR01060.2 at its trusted cutoff. The
fetch recipe downloads just this model from PGAP 20.0 and verifies its SHA-256.

```bash
set -euo pipefail
just fetch-ncbifam-enolase-model
pgap_args=(--executable "$hmmsearch_path" --fasta "$run_dir/sfld/targets.fasta")
uv run python scripts/adhoc/run_pgap_enolase_control.py "${pgap_args[@]}" --mode single \
  --source data/raw/ncbifam/20.0/TIGR01060.2.HMM --output "$run_dir/ncbifam"
test "$(cat "$run_dir/ncbifam/query-accessions.txt")" = "TIGR01060.2"
```

The corresponding PTM record is [NCBIfam:TIGR01060](../traits/function/protein_family/ncbifam/phosphopyruvate-hydratase-tigr01060.yaml).
TIGRFAMs originated at the J. Craig Venter Institute and is maintained by NCBI
under [CC BY-SA 4.0](https://www.ncbi.nlm.nih.gov/refseq/annotation_prok/tigrfams/).

For other NCBIfam profiles, `just fetch-ncbifam-models` installs NCBI's
423 MiB compressed archive of 18,950 individual HMMs. Its SHA-256 was measured from
the numbered PGAP 20.0 distribution. The archived `hmm_PGAP/TIGR01060.2.HMM`
matches the separately fetched control byte for byte. PGAP lists some Pfam
signatures in its metadata and directs users to EBI for their model files.
[NCBI release](https://ftp.ncbi.nlm.nih.gov/hmm/20.0/) · [Distribution notes](https://ftp.ncbi.nlm.nih.gov/hmm/README.txt)

The full library also returned one hit to TIGR01060.2 at residues 3–429. To
repeat it in the same Bash session, use the verified single-model canary above
first. The launcher checks the installed archive checksum, streams its HMMs
and saves each completed native query accession in `query-accessions.txt`.
It requires 18,950 distinct queries and the expected ENO1 domain before writing
the full-run summary.

```bash
just fetch-ncbifam-models
uv run python scripts/adhoc/run_pgap_enolase_control.py "${pgap_args[@]}" --mode full \
  --source data/raw/ncbifam/20.0/hmm_PGAP.HMM.tgz --output "$run_dir/ncbifam-full"
```

## Three-protein enolase control panel

Human alpha-enolase (ENO1) matched all four profiles on M5. Human
phosphoglycerate kinase 1 (PGK1) and lactate dehydrogenase A (LDHA) had zero
reported domains at the curated thresholds. All three sequences came from
reviewed UniProt release `2026_03`. The control list records the independent
HAMAP and PROSITE annotations used to set expectations before the run.
[Control definitions](enolase-specificity-controls.tsv) ·
[All 12 measured outcomes and their PTM identifiers](enolase-specificity-results.tsv)

| Reviewed human protein | Length | SFLD enolase | Pfam N-terminal | Pfam C-terminal | TIGRFAMs enolase |
| --- | ---: | --- | --- | --- | --- |
| ENO1, P06733 | 434 | 3–417 | 3–134 | 143–430 | 3–429 |
| PGK1, P00558 | 417 | No hit | No hit | No hit | No hit |
| LDHA, P00338 | 332 | No hit | No hit | No hit | No hit |

Intervals are one-based and inclusive. A no-hit cell means HMMER completed
that model's search across all three targets and reported no domain on that
protein at the selected cutoff. The panel measures profile matches. The separate
ENO1 correlated-site check is described above. Two different enzyme families
provide a check for unexpected hits. The five-protein panel below adds a
second glycolytic enolase and a related enzyme with a different function.

After installing the three pinned model sources described above, run this in
Bash from the repository root. The first run processes just ENO1 through the
same launcher. Each run needs a fresh output directory.

```bash
set -euo pipefail
mkdir -p reports
run_dir=$(mktemp -d reports/enolase-control-XXXXXXXX)
args=(--controls data/methods/enolase-specificity-controls.tsv
      --registry data/grounding/protein_registry.jsonl --source-root .
      --hmmsearch "$(command -v hmmsearch)")
just run-enolase-specificity-panel "${args[@]}" --protein-id UniProtKB:P06733 --output "$run_dir/canary"
test -s "$run_dir/canary/results.tsv"
jq -e '.expected_matches_observed and (.models | length == 4) and (.targets | length == 1)' "$run_dir/canary/receipt.json"
just run-enolase-specificity-panel "${args[@]}" --output "$run_dir/panel"
cut -f1-5 "$run_dir/panel/results.tsv" | diff - data/methods/enolase-specificity-results.tsv
expected_sha=aa040479e78b2dcfa683c68574c757861f00bfeb1a2075b5a5a946d5beeaf554
printf '%s  %s\n' "$expected_sha" "$run_dir/panel/results.tsv" | shasum -a 256 -c -
```

The full `results.tsv` includes each domain's score, independent E-value,
alignment and envelope, and the corresponding line in HMMER's domain table.
The receipt identifies each registry row, model release, executable and PTM
record by checksum. The final comparison checks all of the measurements
against the three-protein M5 reference.

## Five-protein panel with a related negative control

Human gamma-enolase (ENO2) matched both enolase family profiles and both Pfam
domain profiles. Human L-fuconate dehydratase (ENOSF1) had zero reported
domains at the same cutoffs. Together with the original three proteins, all
eight expected hits and all twelve expected no-hits were observed. The N- and
C-terminal Pfam alignments on ENO2 span residues 3–134 and 143–430. The SFLD
family alignment spans 3–417 and the TIGRFAMs alignment spans 3–428.
[Five-protein results, including scores and coordinates](enolase-family-results.tsv)

The two new expectations were committed at `2559a6ced34` before measurement.
Human ENO2 has direct experimental evidence of enolase activity. The canonical
443-residue ENOSF1 isoform (rTSγ) belongs to the same structural superfamily
and has experimentally measured L-fuconate dehydratase activity. Its annotated
Pfam domains are PF02746 and PF13378. These controls cover two human enolases
and one related enzyme with a different substrate. Broader specificity and
sensitivity across species remain unmeasured. All matches in this panel are
computational evidence. [Control definitions](enolase-family-additional-controls.tsv) ·
[ENO2 enzyme study](https://doi.org/10.1016/j.jinorgbio.2012.02.011) ·
[ENOSF1 enzyme study](https://doi.org/10.1021/bi500349e) ·
[ENOSF1 structure and domain assignments](https://www.rcsb.org/annotations/4A35)

Both added sequences come from UniProtKB/Swiss-Prot release `2026_03`.
The registry already contained ENOSF1. ENO2 was recovered byte for byte from
row 382 of PTM's verified `existing-example-network-002` fetch and is supplied
as a single control reference. Its provenance records the request, response,
receipt and registry checksums. The sequence data are from the UniProt
Consortium under CC BY 4.0. [ENO2 reference](enolase-eno2-reference/protein_registry.jsonl) ·
[Projection provenance](enolase-eno2-reference/provenance.json) ·
[ENO2 archived entry 260](https://rest.uniprot.org/unisave/P09104?format=txt&versions=260) ·
[ENOSF1 archived entry 158](https://rest.uniprot.org/unisave/Q7L5Y1?format=txt&versions=158) ·
[UniProt license](https://www.uniprot.org/help/license)

For a single-machine run, use the installed HMMER 3.4 executable and model
files. To reproduce the two-machine check from a compatible Apple silicon Mac,
first run the following in Bash from the repository root. It selects the exact
M5 executable for the local reference and its remote replay. Set `M5_HOST` to
the SSH destination (default `m5`) and `M5_HOST_KEY_ALIAS` if its key is
registered under another SSH name.

```bash
set -euo pipefail
m5_host=${M5_HOST:-m5}
m5_hmmsearch=/opt/homebrew/Cellar/hmmer/3.4/bin/hmmsearch
ssh_opts=(-o BatchMode=yes)
replay_opts=(--host "$m5_host")
if [[ -n ${M5_HOST_KEY_ALIAS:-} ]]; then
  ssh_opts+=(-o "HostKeyAlias=$M5_HOST_KEY_ALIAS")
  replay_opts+=(--host-key-alias "$M5_HOST_KEY_ALIAS")
fi
mkdir -p reports
tool_dir=$(mktemp -d reports/enolase-control-XXXXXXXX)
hmmsearch_path="$tool_dir/hmmsearch"
ssh -n "${ssh_opts[@]}" "$m5_host" "cat $m5_hmmsearch" > "$hmmsearch_path"
binary_sha=7feb5e85de675ba5db6d9abf6e0edeb13b173f8d944de484b157e825b37cce98
printf '%s  %s\n' "$binary_sha" "$hmmsearch_path" | shasum -a 256 -c -
chmod u+x "$hmmsearch_path"
```

Create the combined inputs in a fresh directory and run ENO2 first. For an
alternate model installation, set `model_root` to the directory containing
`data/raw` and `data/traits`. The reference checksum covers every domain score,
interval and E-value in the complete five-protein output.

```bash
set -euo pipefail
mkdir -p reports
run_dir=$(mktemp -d reports/enolase-control-XXXXXXXX)
awk 'FNR == 1 && NR != 1 { next } { print }' \
  data/methods/enolase-specificity-controls.tsv data/methods/enolase-family-additional-controls.tsv \
  > "$run_dir/controls.tsv"
python3 scripts/adhoc/merge_enolase_control_registry.py > "$run_dir/registry.jsonl"
args=(--controls "$run_dir/controls.tsv" --registry "$run_dir/registry.jsonl"
      --source-root "${model_root:-.}" --hmmsearch "${hmmsearch_path:-$(command -v hmmsearch)}")
just run-enolase-specificity-panel "${args[@]}" --protein-id UniProtKB:P09104 --output "$run_dir/canary"
test -s "$run_dir/canary/results.tsv"
jq -e '.expected_matches_observed and (.models | length == 4) and (.targets | length == 1)' "$run_dir/canary/receipt.json"
just run-enolase-specificity-panel "${args[@]}" --output "$run_dir/panel"
expected_sha=38f1ef3b6020dd88c7728ffd3ff307fcbc72a90edf5e3b12c2aee88b273f57ea
printf '%s  %s\n' "$expected_sha" "$run_dir/panel/results.tsv" | shasum -a 256 -c -
awk 'BEGIN { FS=OFS="\t" } { print $1,$2,$3,$4,$8,$9,$14,$15,$5 }' \
  "$run_dir/panel/results.tsv" | diff - data/methods/enolase-family-results.tsv
```

M5 ran the same canary and panel from streamed FASTA because its filesystem was
full. The local reference run checked the model archives. M5 checked its
installed HMMER binary, the four extracted models and the FASTA against that
run, then returned both native outputs for each profile. For each cohort,
the sequence scores, domain measurements and search statistics agreed across
machines. Both raw output bundles were retained on the machine starting the replay.
New stream receipts keep each model's native main report, domain table and
standard-error log in separate files. The verifier also accepts the original
version 1 captures.

To provision a fresh host, run the block below in the same Bash session. It
checks the four model files against the local canary receipt, copies them into
a newly created private directory on the remote host, and checks the remote
copies. Each accession has its own `model.hmm`. To reuse an existing
installation, set `M5_PROFILES` to its absolute remote path before running the
block. That path is read only. The original M5 installation was under
`~/agent-work/ProteinTraitsMech/enolase-panel-m5-20261209/reports/enolase-control-reviewed-panel`.

```bash
profile_files=(SFLDF00002/model.hmm PF03952.22/model.hmm PF00113.29/model.hmm TIGR01060.2/model.hmm)
jq -er '.models[] | "\(.model_sha256)  \(.accession)/model.hmm"' \
  "$run_dir/canary/receipt.json" > "$run_dir/model-sha256.txt"
(cd "$run_dir/canary" && shasum -a 256 -c -) < "$run_dir/model-sha256.txt"
if [[ -n ${M5_PROFILES:-} ]]; then
  m5_profiles=$M5_PROFILES
  [[ $m5_profiles == /* ]]
else
  m5_profiles=$(ssh -n "${ssh_opts[@]}" "$m5_host" \
    'mkdir -p "$HOME/agent-work/ProteinTraitsMech" && mktemp -d "$HOME/agent-work/ProteinTraitsMech/enolase-profiles-XXXXXXXX"')
  COPYFILE_DISABLE=1 tar -C "$run_dir/canary" -cf - "${profile_files[@]}" | \
    ssh "${ssh_opts[@]}" "$m5_host" "cd $(printf '%q' "$m5_profiles") && tar -xf -"
fi
ssh "${ssh_opts[@]}" "$m5_host" "cd $(printf '%q' "$m5_profiles") && shasum -a 256 -c -" \
  < "$run_dir/model-sha256.txt"
printf '%s\n' "$m5_profiles" > "$run_dir/m5-profiles.txt"
```

Replay ENO2 first, then the registered five-protein cohort. A successful
verification checks the selected cohort against the registered controls.

```bash
for cohort in canary panel; do
  uv run python scripts/adhoc/stream_enolase_hmmsearch.py \
    "${replay_opts[@]}" --executable "$m5_hmmsearch" --profiles "$m5_profiles" \
    --local-run "$run_dir/$cohort" --output "$run_dir/$cohort-m5"
  verify_args=(--local-run "$run_dir/$cohort" --remote-run "$run_dir/$cohort-m5")
  if [[ $cohort == canary ]]; then
    verify_args+=(--protein-id UniProtKB:P09104)
  fi
  uv run python scripts/adhoc/verify_enolase_stream.py "${verify_args[@]}"
done
```

## Persist Pfam ISA occurrences

`just scan-pfam-isa` runs HMMER 3.4 with each model's sequence and domain gathering cutoffs. The allowlist consists of the [plant expansion catalogue](plant-pfam-expansion.tsv), the [cell architecture catalogue](structure-pfam-expansion.tsv), the [all-taxa catalogue](all-taxa-pfam-expansion.tsv), the [human and mouse catalogue](human-mouse-pfam-expansion.tsv), the [model organism catalogue](model-organism-pfam-expansion.tsv), the [yeast and maize catalogue](yeast-maize-pfam-expansion.tsv), the [cellular catalogue](cellular-pfam-expansion.tsv), the [yeast and plant catalogue](yeast-plant-pfam-expansion.tsv) and the original Pfam 38.2 archive members PF00113.29, PF01559.22, PF03952.22, PF05295.17, PF05969.17, PF06514.18, PF06596.17, PF07444.17, PF07465.19, PF08041.17, PF08078.19, PF10285.15, PF10718.15, PF18240.9, PF26623.1, PF30135.1 and PF31141.1. A hit is an **Inferred by Sequence Annotation** occurrence (`proteintraitsmech:ISA`). Results go in their own output directory. Provider annotations and qualified canonical examples have separate evidence and review paths.

The [five yeast and plant profiles](../../research/yeast-plant-pfam-pilot.md)
have eight known Swiss-Prot leads. The catalogue enables a separate
`yeast-plant` run. The leads alone do not count as published ISA examples.

For a separate mixed-proteome discovery run, see the [plant panel results and replay instructions](../../research/plant-pfam-panel.md). Only measured Swiss-Prot representatives enter the ISA tables. The panel keeps other alignments in a separate discovery table.

The [plant profile expansion](../../research/plant-pfam-expansion.md) adds a cross-release selection step and a [review table](plant-pfam-examples.tsv) with one measured lead per model.

The [cell architecture screen](../../research/structure-pfam-expansion.md) applies that check to human, mouse and two yeast proteomes. Its [example table](structure-pfam-examples.tsv) separates the lead counts from the observed alignments.

The [all-taxa screen](../../research/all-taxa-pfam-expansion.md) selects 100 more families and domains from reconciled Swiss-Prot leads. Its [review table](all-taxa-pfam-examples.tsv) reports one measured example per trait. Run this cohort separately to preserve the catalogue and execution identity.

The [two follow-up screens](../../research/human-mouse-pfam-expansion.md) use independent catalogues. The [human and mouse table](human-mouse-pfam-examples.tsv) has one row per requested species per model. The [model organism table](model-organism-pfam-examples.tsv) has one row per model. Both exports require full replay. The scanner checks the entire table again before summarizing the run.

The [remaining multi-lead profiles](../../research/pfam-multiple-lead-backlog.md) are grouped by the number of proteins from the 13 reference taxa. The [yeast and maize examples](yeast-maize-pfam-examples.tsv) and [wider cellular examples](cellular-pfam-examples.tsv) each have one row per selected profile. The [queue audit](pfam-multiple-lead-backlog.json) counts cross-references separately from measured hits.

To replay the first control, use the pinned ENO1 registry projection from the SFLD instructions above and a verified Pfam 38.2 archive. In Bash:

```bash
uv run python scripts/pfam_isa_inputs.py --archive data/raw/pfam/38.2/Pfam-A.hmm.gz \
  --model PF00113 --output-dir "$run_dir/isa-models"
isa_args=(
  --revision 9417f9784445fd6683823daeadc3565e34161644 --release 2026_03
  --registry "$run_dir/cohort/protein_registry.jsonl"
  --registry-sha256 28220d4af651973b091f7116224622d3468ad425c63b442b50f40acb2b30ef15
  --model "$run_dir/isa-models/PF00113.29.hmm"
  --hmmsearch "$hmmsearch_path" --executable-sha256 "$binary_sha256"
  --output "$run_dir/isa-eno1"
)
just scan-pfam-isa "${isa_args[@]}"             # read-only plan
just scan-pfam-isa "${isa_args[@]}" --apply
just scan-pfam-isa "${isa_args[@]}" --verify
uv run python scripts/adhoc/verify_pfam_isa_control.py canary "$run_dir/isa-eno1"
```

Repeat `--model` to search additional pilot models. The complete selected cohort, in accession order, is searched once per model. Omit `--protein-id` for an entire single-release registry, or repeat it for a named subset. A caller can supply `--fasta` to check the exact searched bytes. For a complete selector cohort, also pass `--collection-manifest FILE --collection-manifest-sha256 HEX` with its sibling `protein_registry.jsonl`, `targets.fasta` and `fragments.tsv`. The scanner checks file digests, binds each fragment flag to its accession, and reconciles the selected entries, length range, residues, taxa and fragments. The source archive and selection provenance come from the pinned selector manifest. A plain registry can leave a fragment flag unknown.

The result directory is published in one rename after replay of every requested model. Repeated `--apply` verifies an existing generation. To measure a fresh execution with a separate run and evidence identity, choose a new directory. Record the manifest's SHA-256 externally alongside the input pins and pass it to `--verify --manifest-sha256 HEX` to check the original published bytes. The verifier reconstructs the tables from the native output and verified inputs, including after relocation. Supplying the original `--executable-sha256` permits verification on a machine without HMMER.

| Result | Contents |
| --- | --- |
| `plan.json`, `targets.fasta` | Exact model, trait, catalogue, registry and sequence identities, and the ordered search input |
| `manifest.json` | Run ID, UTC times, completion counts by model and SHA-256 for every result file |
| `MODEL/occurrences.jsonl.gz` | One LinkML-validated ISA row per domain copy, with inclusive **target alignment** coordinates and a stable occurrence ID |
| `MODEL/evidence.jsonl.gz`, `MODEL/search.json` | Execution-specific evidence, native domain line, bit scores, thresholds, reported E-values and search space, HMM coordinates and target envelope |
| `MODEL/coverage.jsonl.gz` | One result per model–target pair, including completed searches with zero domains |
| `MODEL/model.hmm`, `MODEL/hits.domtblout`, `MODEL/main.out`, `MODEL/stderr.log` | Exact model and native HMMER evidence |
| `index.jsonl.gz` | Lookup by trait and accession with a model partition and one-based occurrence line number |

The manifest sums `targets` and `residues` across model searches. Two models searching the five-protein fixture evaluate **ten model–target pairs** and search **4,120 residues** in aggregate. Each model sees the same five distinct proteins and 2,060 residues. Raw E-values belong to that actual search space. The coverage count distinguishes a pair with three copies from three proteins with one copy each.

For a five-protein result, run `verify_pfam_isa_control.py panel RESULT`. For the single O77206 result, use `luciferase` in place of `panel`. The O77206 control expects PF05295.17 at 1–83 and three PF10285.15 copies at 191–486, 568–863 and 944–1239. To run standalone schema validation on a single exported JSON row, use `uv run linkml-validate -s src/proteintraitsmech/schema/isa_occurrence.yaml -C PfamISAOccurrence ROW.json`. [Pfam 38.2 archive](https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam38.2/) · [Swiss-Prot release 2026_03](https://ftp.uniprot.org/pub/databases/uniprot/previous_releases/release-2026_03/) · [PTM ISA implementation plan](https://github.com/CultureBotAI/proteintraitsmech/blob/56e5fbbe83ead69200a2958a7622d474d44e79a8/research/swiss-prot-isa-screen.md)

### Swiss-Prot selector interface

The scanner consumes the cohort contract from selector revision `0f11a47184772a7c5081d6e605a68a594034933c`. That interface pins the tuple of release, source scope, original member digest, source entries and residues. For release `2026_03`, the full Swiss-Prot FASTA member has SHA-256 `a9c3496aa727e61d25d9e1291c9ba28d2c2ad19c0e26569dc083d53ec4169536`, 575,748 entries and 209,017,843 residues. The selector registers separate source pins for the small controls. [Selector contract and control recipes](https://github.com/CultureBotAI/proteintraitsmech/blob/0f11a47184772a7c5081d6e605a68a594034933c/data/methods/swiss-prot-pilot.md)

`source_scope` identifies the input as `release` or `control`. `complete_input` says whether every accession in **that input** was retained. A complete control therefore still has control scope. Complete projections use `all-accessions-sorted-v1` with a null seed. Smaller samples use `taxon-round-robin-sha256-v1` and retain the seed. Earlier manifests missing these fields require regeneration with the pinned selector before they can be supplied to the scanner.

To inspect the actual scope, selection algorithm, unique target count and residue count, invoke `just scan-pfam-isa` with the pinned registry, FASTA, model files and both collection-manifest arguments in plan mode (omit `--apply` and `--verify`). The plan reads the cohort products and writes the summary to stdout.

For an independent native replay, run `uv run python scripts/adhoc/replay_isa_pfam_controls.py --help` for the input and output arguments. This oracle reads the pinned Pfam archive, canonical Swiss-Prot FASTA member, O77206 registry row and tracked enolase controls. It runs HMMER directly on the control proteins and writes native reports and `reference.json` to a new private directory. Use `verify_pfam_isa_control.py` to check an existing scanner generation against the same expected calls.

### Maize zein family control

The PF01559.22 profile maps to the Zein family through its exact Pfam accession and synonym. The reviewed maize A30 sequence is UniProtKB:P02859, sequence version 1, with 234 residues in Swiss-Prot 2026_03. The native Pfam 38.2 search at both 24.6-bit gathering cutoffs gives alignments at 23–146 and 147–234 on this protein, corresponding to positions 1–133 and 159–246 in the HMM. Count two localized alignments and one protein–family pair. Each alignment has its own native locator and evidence. The annotated mature chain begins at residue 22. [Maize A30](https://www.uniprot.org/uniprotkb/P02859/entry) · [Source sequencing study](https://doi.org/10.1093/nar/9.19.5163) · [Pfam model](https://www.ebi.ac.uk/interpro/entry/pfam/PF01559/)

After normal manifest verification, run `uv run python scripts/adhoc/verify_pfam_isa_control.py zein RESULT` on the completed single-target generation. The checker verifies the reviewed sequence and maize taxon, replays the complete family mapping at the generation's recorded PTM revision, and checks the Pfam model digest, target intervals, model spans and domain scores against the independent control.

### Red-algal PsbX family control

The Pfam 38.2 family model PF06596.17 matches the exact PsbX synonym of the PTM trait. Its 39-position profile has sequence and domain gathering cutoffs of 25 bits. The unmodified archive member has SHA-256 `c130b2990623ba1e817324b6b2aa3f658918e552437e8f99b68b7ed8d5cb258d`. Extract it with `scripts/pfam_isa_inputs.py --model PF06596.17` using the release archive and a new output directory. The scanner checks the original HMM member bytes.

Use `--protein-id UniProtKB:P51197` with the frozen Swiss-Prot 2026_03 registry for the single-target control. Native HMMER 3.4 places the alignment at residues 1–39 on the 39-residue *Porphyra purpurea* protein (sequence version 1), spanning model positions 1–39. The domain scores 65.9 bits. After the standard `--apply` and `--verify` steps, run `uv run python scripts/adhoc/verify_pfam_isa_control.py psbx RESULT` to compare the production result with these expectations. Retain the selected sequence identity, model mapping, and local coordinates in the ISA output. [Reviewed protein](https://www.uniprot.org/uniprotkb/P51197/entry) · [Pfam family](https://www.ebi.ac.uk/interpro/entry/pfam/PF06596/)

### Three photosystem family controls

Use one Pfam 38.2 archive and the reviewed Swiss-Prot 2026_03 collection for the three controls below. The tracked [native control table](photosystem-isa-controls.tsv) pins the sequence version, checksum, taxonomy, gathering cutoffs, both bit scores, and the target, HMM and envelope spans. The PsbU alignment covers residues 74–151 of its 152-residue target.

| Model | Reviewed positive | Target interval | Domain bits |
| --- | --- | --- | ---: |
| PF07465.19 PsaM | P31590, *Marchantia polymorpha* | 4–32 | 42.3 |
| PF05969.17 PSII_Ycf12 | P31560, *Marchantia polymorpha* | 1–33 | 61.1 |
| PF06514.18 PsbU | C0HJG3, *Pyropia yezoensis* | 74–151 | 87.5 |

First run the single PsaM profile with `--protein-id UniProtKB:P31590` and complete the normal scanner `--apply` and `--verify` steps. Compare the published generation with `uv run python scripts/adhoc/verify_photosystem_isa_panel.py canary RESULT`.

For the full panel, omit `--protein-id` and supply all three `--model` arguments in one scan of the complete reviewed cohort. Include `--collection-manifest FILE --collection-manifest-sha256 HEX` when planning, applying and verifying the scan. Use the frozen Swiss-Prot 2026_03 selector manifest and its expected SHA-256. The full comparison requires this binding even when the target count matches. After scanner replay, run `uv run python scripts/adhoc/verify_photosystem_isa_panel.py full RESULT`. Each optional `--prior FILE` supplies a previous occurrence JSONL for cumulative coverage counts.

### PetM family

The [PetM control](petm-isa-control.tsv) pins the reviewed *Chlamydomonas reinhardtii* protein Q42496 and its native PF08041.17 alignment. On the 99-residue precursor, positions 64–91 align to model positions 2–28 at 30.3 domain bits. The envelope spans 61–92. Only the aligned residues enter the ISA interval.

Use the [corrected subunit 7 trait revision](https://github.com/CultureBotAI/proteintraitsmech/commit/1bbeec64caaaaec00079c28fa4f6a15ff1e7321e) for `--revision` and the exact Pfam 38.2 archive member obtained by `scripts/pfam_isa_inputs.py --model PF08041.17`. Its SHA-256 starts with `dedad630`. The independent [provider comparison](https://github.com/CultureBotAI/proteintraitsmech/pull/1782) used an HMMER serialization with different bytes. Run the scanner on `--protein-id UniProtKB:Q42496` first, then on the complete Swiss-Prot 2026_03 cohort with its collection manifest. Run `--verify` for each generation before comparing it.

The scanner checks the corrected PetM record's SHA-256 before planning, applying or verifying. The earlier record had the same accession and synonym but a conflicting subunit definition. A future edit to that record requires review of the pin.

For the frozen M5 comparison, supply the original 42-protein `comparison.json` from the provider replay. Its digest includes the HMMER executable. The comparison checks that specific artifact, uses the upstream locations and reports all additional or missing intervals. Scanner verification itself works independently of this artifact.

```sh
uv run python scripts/adhoc/verify_photosystem_isa_panel.py canary CANARY --petm-reference comparison.json
uv run python scripts/adhoc/verify_photosystem_isa_panel.py full FULL --petm-reference comparison.json
```
