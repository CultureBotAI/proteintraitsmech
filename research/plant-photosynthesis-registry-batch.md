# Arabidopsis photosynthesis registry cohort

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
