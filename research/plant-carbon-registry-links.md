# Arabidopsis InterPro sequence links

Before reproducing the historical selection or first installation, [fetch and verify the full registry replay history](registry-replay-history.md).

At the [26-example photosynthesis revision](https://github.com/CultureBotAI/proteintraitsmech/commit/9c9fd3b605c3fc7585cd99f561af71f75102a303), 47 reviewed Arabidopsis proteins had original Swiss-Prot profile associations to 78 InterPro sequence traits. The [selector](../scripts/adhoc/select_plant_carbon_registry_cohort.py) included carriers from the preceding pilot and batch, plus reviewed registry proteins named for photosynthesis and carbohydrate synthesis. Across those 78 traits, 44 already had a sequence-backed example and 12 lacked a matching existing example on the selected proteins. The other **22 traits on 15 proteins** form the [cohort](../data/methods/plant-carbon-registry-cohort.tsv).

Each of the 22 existing examples gained the UniProt release, sequence version and SHA-256 of the canonical protein sequence. Each retains its legacy qualification. The original profile asserts class membership and supplies no residue coordinates. Even for a binding-site trait, this reconciliation establishes the identity of the carrier sequence only.

## Reconciliation and replay

The run used the original association matrix, the PTM registry and the canonical DAT and FASTA from Swiss-Prot 2026_03. The first write linked the CP12 domain (IPR003823) to O22914. Its replay made zero writes. After verification of that record, the batch linked 21 more. The final replay found 22 already linked, zero held and zero writes. M1 ran this cohort while M5 was offline.

| Artifact | SHA-256 |
|---|---|
| Cohort TSV | `8cf8239c8e0de362776ba9c92fbb312b727335b5d12b483821c5aa2a05221e47` |
| Pre-link dry-run JSON | `ec32712b204d3d6bbf9dff76236b3ca52adc12b8aaab2d3e216f509c43987c93` |
| Final replay with the writer enabled | `b23db384b9b6e0889137ffa2b173ba6bf5488f73a8043b71940e2bb7f1e2b137` |

Set `PTM_PROFILES` to the original profiles JSONL, `PTM_DAT_GZ` to the compressed Swiss-Prot flat file and `PTM_FASTA_GZ` to the compressed canonical FASTA. At pre-link commit `20d08507021`, save the dry-run JSON. Commit `85d41ee2a3a` installed the records. Run the independent check from `0e008ea6480` or a descendant containing those records and its support for attributed Swiss-Prot taxonomy.

```sh
uv run python scripts/adhoc/reconcile_plant_registry_batch.py \
  --profiles "$PTM_PROFILES" --dat-gz "$PTM_DAT_GZ" \
  --cohort --cohort-name plant-carbon > pre-link.json

# In the checkout containing the installed records, use the saved pre-link receipt.
uv run python scripts/adhoc/verify_plant_carbon_evidence.py \
  --profiles "$PTM_PROFILES" --dat "$PTM_DAT_GZ" --fasta "$PTM_FASTA_GZ" \
  --receipt /path/to/pre-link.json
```
