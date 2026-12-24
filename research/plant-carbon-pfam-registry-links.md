# Arabidopsis Pfam sequence links

Before reproducing the historical selection or first installation, [fetch and verify the full registry replay history](registry-replay-history.md).

The 47 reviewed Arabidopsis carriers from the preceding [InterPro cohort](plant-carbon-registry-links.md) had original Swiss-Prot profile associations to 53 distinct Pfam families or domains in PTM. Seven traits already had a sequence-backed example. Another 11 had canonical examples but lacked a matching historical example on these carriers. The remaining **35 traits on 33 proteins** make up the [reconciliation cohort](../data/methods/plant-carbon-pfam-registry-cohort.tsv).

The [selector](../scripts/adhoc/select_plant_carbon_registry_cohort.py) uses exact Pfam family accessions on the profile and sequence-axis trait records. It uses the same fixed source tree and carrier list as the InterPro cohort. The Pfam record and registry bytes agree between that snapshot and the [22-link InterPro revision](https://github.com/CultureBotAI/proteintraitsmech/commit/85d41ee2a3a58bd91a2d4a7f18cf3cf21cf3c86b). When multiple selected proteins already occur on a trait, the first matching accession in lexical order represents it.

The preflight qualified **34 existing examples on 32 proteins** for release, sequence-version and sequence-digest links. It held PF08472 on Q93WU4. The original profile and the native DAT both list PF08472 and PF05116. The historical example's note names PF08472, but its structured Pfam classification lists only PF05116. That discrepancy is open for [separate curation](https://github.com/CultureBotAI/proteintraitsmech/issues/1620). This check establishes the identity of a carrier's canonical protein sequence. The original profile asserts family membership and gives no residue interval. The examples retain their legacy qualification.

## Reproduce the selection and preflight

Set `PTM_PROFILES` to the original 80,066-row profile JSONL and `PTM_DAT_GZ` to the compressed Swiss-Prot 2026_03 DAT. At pre-link revision `c1433034848d8050a188d8d8e2ee2579b53b5ec5`, run the following commands.

```sh
uv run python scripts/adhoc/select_plant_carbon_registry_cohort.py \
  --profiles "$PTM_PROFILES" --pfam-inventory > inventory.tsv
uv run python scripts/adhoc/select_plant_carbon_registry_cohort.py \
  --profiles "$PTM_PROFILES" --pfam-cohort > cohort.tsv
cmp cohort.tsv data/methods/plant-carbon-pfam-registry-cohort.tsv
uv run python scripts/adhoc/reconcile_plant_registry_batch.py \
  --profiles "$PTM_PROFILES" --dat-gz "$PTM_DAT_GZ" \
  --cohort --cohort-name plant-carbon-pfam > pre-link.json
jq -r -f scripts/adhoc/plant_registry_batch_table.jq pre-link.json > per-trait.tsv
```

| Artifact | SHA-256 |
|---|---|
| Cohort TSV | `988630a07b17237dfd90de0edaa954d8ecb855c723848aebb2a151fbbc66fc35` |
| Pre-link JSON | `1c36dcb91112e6c48b40e198129f81dcb94869402f8fbaf38c2ec121a166be0b` |
| Final writer-enabled replay JSON | `60f79bfebc8951a4a4b3d15cd7de47b4f2a5e9d1b858aae51dcda41ce7a71392` |

## Installed links and independent checks

The first write linked PF00124 to photosystem II protein D2 (P56761, 353 residues, sequence version 3). The canary replay made zero writes. An independent comparison of the canonical FASTA, native DAT, original profile and PTM registry verified that example before the remaining 33 writes. At record commit `5a42c1f0526f20f26d35636d2a6dadd909a7a40b`, the full replay found 34 previously installed links, one hold and zero writes. Across all 89 historical examples in the 35 selected records, only the 102 identity fields on the 34 supported examples were inserted.

From a checkout containing the installed records, set `PTM_FASTA_GZ` to the matching canonical FASTA and point `--receipt` to the saved pre-link report. Check a single trait with `--trait Pfam:PF00124`, then check all selected traits by omitting that argument.

```sh
uv run python scripts/adhoc/verify_plant_carbon_evidence.py --pfam \
  --profiles "$PTM_PROFILES" --dat "$PTM_DAT_GZ" --fasta "$PTM_FASTA_GZ" \
  --receipt /path/to/pre-link.json
```
