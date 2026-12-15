# Native verification of 42 reviewed PetM matches

HMMER 3.4 recovered the archived PetM alignment on every one of 42 reviewed proteins from 42 taxon IDs. Each protein contributed one domain and one protein–trait pair, for a total of one Pfam trait (PF08041). This extends native verification to 40 proteins beyond the two algal benchmarks. All 42 were selected because the provider already reported a match. The experiment measures coordinate agreement for known positives. Sensitivity to unreported proteins and false-positive rates require separate controls. [Frozen provider selections and checksums](interpro110-algal-pfam.md)

| Measurement | Result |
|---|---:|
| Reviewed proteins / residues searched | 42 / 1,492 |
| Provider locations / native domains | 42 / 42 |
| Protein–trait pairs with exact interval agreement | 42 |
| Pairs with differing intervals / no native domain | 0 / 0 |
| Missing / extra native intervals | 0 / 0 |
| Native domain bits (min–max) | 26.7–59.3 |

For the single-protein canary, HMMER gave Q42496 an aligned interval of 64–91 with a domain score of 30.3 bits. Its envelope extends from 61 to 92. The subsequent 42-protein run and its independent repeat produced byte-identical target FASTA and comparison JSON. The comparison records sequence version, taxon, full sequence and provider-slice SHA-256, native alignment, envelope, model alignment, scores and every extra or missing interval per accession.

These are candidates for ISA curation. The study installed zero examples. The Parquet source has no per-protein sequence checksum. The replayer validates the reviewed accession, taxon and protein length against the frozen Swiss-Prot FASTA, then runs the model on that exact sequence. Reproduction with the same model family provides computational support. The PetM source record’s subunit designation has a separate curation issue. [Issue #1778](https://github.com/CultureBotAI/proteintraitsmech/issues/1778)

## Reproduce the searches

Use the manifest, shard footer and group 171 from the [InterPro 110.0 acquisition](interpro110-algal-pfam.md) and the complete Swiss-Prot 2026_03 reviewed canonical FASTA gzip. Prepare the Pfam 38.2 query with the [native control input extractor](interpro110-algal-pfam.md#reproduce-the-three-native-controls), then set `PETM_HMM` to its HMMER-serialized output `native-controls/PF08041.17.hmm`. The original archive record has SHA-256 `dedad630ad796f8dd811b9aae83dc94277084828f0215f7ff94a61c80222ac7f`. The table below identifies the exact query bytes used for this cohort. The helper verifies the query, sequence and provider input hashes and the unique shard and row group. The sequence and domain gathering thresholds are 25.10 bits each. M5 used Python 3.14 with PyArrow 26.0.1, PyYAML 6.0.3 and HMMER 3.4.

```sh
python scripts/adhoc/verify_reviewed_petm_cohort.py --mode canary --source "$RANGES" --fasta "$FASTA" --hmm "$PETM_HMM" --hmmsearch "$HMMSEARCH" --output canary
# Inspect canary/comparison.json for Q42496, aligned 64–91, 30.3 domain bits.
python scripts/adhoc/verify_reviewed_petm_cohort.py --mode reviewed --source "$RANGES" --fasta "$FASTA" --hmm "$PETM_HMM" --hmmsearch "$HMMSEARCH" --output reviewed
```

Run with new output directories. M5 receipts use SHA-256. The comparison digest includes the native executable digest and can vary across builds.

| Artifact | SHA-256 |
|---|---|
| PF08041.17 hmmfetch query | `451efc6cb010543b2ea6bcef5a14dedbe1dfb2491a1ad810e0532f9af62218d1` |
| M5 hmmsearch | `7feb5e85de675ba5db6d9abf6e0edeb13b173f8d944de484b157e825b37cce98` |
| Canary comparison | `de31073bb63f546c7a7ac141ef279e2231aa4fc7301292380dfe015dea8f0d89` |
| Reviewed target FASTA | `80ce7c44246dbf09a9f6a20c28c51e1a35930a37734d10aa52faef06209206b1` |
| Reviewed comparison | `1e38e35b88640a720f815ae2fa571a380e71e23993fb8173bf5126781406b6cd` |
