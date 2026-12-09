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
Each interval below is a one-based, inclusive alignment on that sequence.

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
The projection preserves the selected registry row and records its location and
the checksum of the parent registry, which can contain multiple UniProt releases.

```bash
set -euo pipefail
mkdir -p reports
run_dir=$(mktemp -d reports/enolase-control-XXXXXXXX)
just project-sequence-registry --protein-id UniProtKB:P06733 --output-dir "$run_dir/cohort"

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
just verify-sfld-hmmsearch "$run_dir/sfld"
```

The saved plan binds the executable, archive files, target sequence and output
directory. The run searches all SFLD profiles against the one selected sequence.
The verifier checks the installed `selected-domain.receipt.json` against the raw
outputs. Keep the SFLD run directory at its original path for replay.

## Pfam domain check

```bash
just run-pfam-enolase-control \
  --executable "$hmmsearch_path" --archive data/raw/pfam/38.2/Pfam-A.hmm.gz \
  --output-dir "$run_dir/pfam" && \
  jq '.matches[] | {trait_id, query_accession, alignment_from, alignment_to, domain_score_bits}' \
    "$run_dir/pfam/summary.json"
```

The control requires one hit to PF03952.22 followed by one hit to PF00113.29.
It retains the complete domain table, both trait-record checksums, the model
archive checksum and the target FASTA. Coordinates are one-based and inclusive.

The Pfam archive and its publisher checksum are in the
[38.2 release directory](https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam38.2/).

## NCBIfam family check

Use the same verified FASTA to search TIGR01060.2 at its trusted cutoff. The
fetch recipe downloads just this model from PGAP 20.0 and verifies its SHA-256.

```bash
(
  set -euo pipefail
  just fetch-ncbifam-enolase-model
  mkdir "$run_dir/ncbifam"
  "$hmmsearch_path" --cut_tc --cpu 0 --seed 42 \
    --domtblout "$run_dir/ncbifam/hits.domtblout" \
    data/raw/ncbifam/20.0/TIGR01060.2.HMM "$run_dir/sfld/targets.fasta" \
    > "$run_dir/ncbifam/hmmsearch.stdout"
  test "$(tail -n 1 "$run_dir/ncbifam/hits.domtblout")" = '# [ok]'
  awk '$1=="UniProtKB:P06733" && $5=="TIGR01060.2" {print; hits++} END {exit hits != 1}' \
    "$run_dir/ncbifam/hits.domtblout"
)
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
repeat that search without expanding the archive onto disk, run the following
in the same Bash session.

```bash
(
  set -euo pipefail
  mkdir "$run_dir/ncbifam-full"
  tar -xOzf data/raw/ncbifam/20.0/hmm_PGAP.HMM.tgz | \
    "$hmmsearch_path" --cut_tc --cpu 0 --seed 42 --noali \
      --domtblout "$run_dir/ncbifam-full/hits.domtblout" - "$run_dir/sfld/targets.fasta" > /dev/null
  test "$(tail -n 1 "$run_dir/ncbifam-full/hits.domtblout")" = '# [ok]'
  awk '$1=="UniProtKB:P06733" && $5=="TIGR01060.2" {print; hits++} END {exit hits != 1}' \
    "$run_dir/ncbifam-full/hits.domtblout"
)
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
provide a check for unexpected hits. Sensitivity on other enolases and
specificity among close relatives still need independent controls.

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
