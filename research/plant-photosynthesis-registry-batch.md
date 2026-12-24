# Arabidopsis photosynthesis registry cohort

Before reproducing the historical selection or first installation, [fetch and verify the full registry replay history](registry-replay-history.md).

The [cohort](../data/methods/plant-photosynthesis-registry-cohort.tsv) selects 26 existing trait examples on 19 Arabidopsis proteins for sequence-identity reconciliation. The input snapshot is the [seven-example pilot revision](https://github.com/CultureBotAI/proteintraitsmech/commit/c46193af8f07f131c389f169f302a4fe7d724812).

## Selection

The [selector](../scripts/adhoc/select_plant_photosynthesis_registry_cohort.py) reads the Git tree and protein registry at the pinned revision. It considers every sequence-axis InterPro YAML record whose filename contains `photosystem`, `light-harvest`, `chlorophyll-a-b-binding`, `cytochrome-b6-f`, or `ribulose` followed later by `carboxylase`. This bounds the result to the named families. A filename using another synonym or a trait catalogued under another source or axis lies outside this cohort.

For each matched record, the selector looks for a pre-existing Arabidopsis (`NCBITaxon:3702`) example from `SWISSPROT_PROFILE` with effective status `LEGACY_UNVERIFIED` and an accession in the tracked registry. The selector and reconciler use the same strict sequence-coverage census for all existing examples. An inline protein sequence must have valid residues and agree with its length and digest when supplied. A qualified example must pass occurrence validation. A legacy registry snapshot must match release, residue digest and length, as well as version and sequence when supplied. When multiple carriers qualify, the selector takes the lexicographically first accession so each trait contributes one candidate.

| Disposition at the pilot revision | Traits |
|---|---:|
| Selected for source reconciliation | 26 |
| Already sequence-backed, including all seven controls | 11 |
| No existing canonical example | 5 |
| Arabidopsis profile example present, accession absent from registry | 4 |
| Total filename matches | 46 |

Three additional registry-matched carrier choices belong to traits already represented in the cohort. The selection includes conserved-site and active-site records. Their class names supply no residue coordinates. The batch must evaluate any stored coordinate assertions and sequence-version history against each carrier's evidence before linking.

To reproduce the manifest from a checkout containing the pilot commit, run the selector with the project Python. The expected SHA-256 is `cf796323623586e06a49699d0f27f3ca6c6ddb54a91532e65a064e8b5f8163de`.

```sh
uv run python scripts/adhoc/select_plant_photosynthesis_registry_cohort.py | shasum -a 256
```

## M5 results

The new batch linked **26 existing traits on 19 Arabidopsis proteins**. Each example gained the UniProt release, sequence version and SHA-256 of its full canonical amino-acid sequence. All 26 were accession-only before the run and retained their legacy qualification. The original profiles asserted class membership and supplied no trait coordinates. The batch added no coordinate or functional-site assertion.

The [reconciler](../scripts/adhoc/reconcile_plant_registry_batch.py) verified the original 80,066-row association matrix, the PTM registry and the complete compressed Swiss-Prot 2026_03 flat file once per invocation. It retained the rows needed for the selected proteins, including sibling references needed to assess coverage across each trait's examples. The SHA-256 of the 26-row preflight JSON was `7b4dc19321aee4f2232059e52c978b9449688ee4f6dbd47624da329c5ea4b6d7`.

| Stage on M5 | Observed result |
|---|---|
| Original RuBisCO control, then all seven pilot traits | All original association and sequence fields matched. The later-format receipt also checked the frozen release date on the two original RuBisCO controls. |
| New-cohort dry run | 26 eligible, zero held, zero already linked. Each target trait lacked a sequence-backed example across all its carriers. |
| First new write and replay | PsaL (InterPro:IPR003757) on Q9SUI4, sequence version 2, 219 residues. Three newly attached fields. Replay produced zero writes. |
| Batch application | 25 additional links. The first new link was already present. |
| Full replay | All 26 linked. Zero held and zero additional writes. Final JSON SHA-256 `53af91b0b9ff42ba3a76eebd4551b46821022b7b54740dfdda7640827841bf6f`. |

The search rule covers the 46 filenames above. Of those, the five records with no example need first-example discovery. The four with an Arabidopsis accession absent from the registry need a separate registry lookup against the frozen release. This cohort does not estimate success across all PTM registry matches.

To replay with the original source files, set `PTM_PROFILES` to the original profile JSONL and `PTM_DAT_GZ` to the 2026_03 compressed Swiss-Prot flat file. The default command reads the records at the current checkout. M5 ran at `d01bf737a35`. Pre-link revision `6d2b9f2e1108` contains the same input records and reconciliation code plus the TSV formatter below. The installed records reproduce the final state.

```sh
uv run python scripts/adhoc/reconcile_plant_registry_batch.py \
  --profiles "$PTM_PROFILES" --dat-gz "$PTM_DAT_GZ" --cohort > cohort.json
jq -r -f scripts/adhoc/plant_registry_batch_table.jq cohort.json > cohort.tsv
```

Use `--control InterPro:IPR024680` or `--controls` in place of `--cohort` for the retained pilot comparison. The [receipt comparator](../scripts/adhoc/compare_plant_registry_controls.jq) takes the original RuBisCO and five-protein cohort JSON files. To repeat the write sequence in an isolated pre-link checkout, use `--cohort --trait InterPro:IPR003757 --apply-eligible` before `--cohort --apply-eligible` and verify the first saved result before running the rest.
