# Sequence examples in named photosynthesis and seed-storage Pfam records

At [the reviewed manifest revision](https://github.com/CultureBotAI/proteintraitsmech/commit/f7d6be5055bda4ef3b376f09b6187e6b2fa85fc8), **50 of 31,025** sequence-axis Pfam record paths had a primary label matching the plant inventory. Twenty of those 50 had a sequence-backed canonical example. Of the **30 remaining gaps**, five have a historical example with a reviewed Arabidopsis registry match and a source route for verification.

| State at the pinned revision | Traits |
| --- | ---: |
| Sequence-backed canonical example | 20 |
| Gap with a Swiss-Prot profile candidate | 3 |
| Gap with a July UniProt API candidate | 2 |
| Gap without an existing reviewed Arabidopsis registry match | 25 |

The 50 records contain 14 empty canonical lists. Across the remaining 36, 25 traits have one or more exact reviewed Arabidopsis registry accessions among their canonical examples. Those matches comprise 27 distinct trait–protein pairs on 27 proteins. Candidate counts use distinct pairs from unbacked traits only. ISA predictions, names mentioned in definitions and protein identifiers nested within occurrences do not enter these counts.

| Pfam trait | Existing Arabidopsis example | Source to verify before a new link |
| --- | --- | --- |
| [PF00234 · Protease inhibitor/seed storage/LTP](../data/traits/sequence/domain/pfam/tryp-alpha-amyl-pf00234.yaml) | Q42589 | Swiss-Prot profile |
| [PF01277 · Oleosin](../data/traits/sequence/family/pfam/oleosin-pf01277.yaml) | P29525 | Swiss-Prot profile. The separate [oleosin PR #1758](https://github.com/CultureBotAI/proteintraitsmech/pull/1758) already handles this link. |
| [PF06405 · Red chlorophyll catabolite reductase](../data/traits/sequence/domain/pfam/rcc-reductase-pf06405.yaml) | Q8LDU4 | Swiss-Prot profile |
| [PF07224 · Chlorophyllase](../data/traits/sequence/family/pfam/chlorophyllase-pf07224.yaml) | O22527 | Separately dated UniProt API observation |
| [PF11947 · Photosynthesis affected mutant 68](../data/traits/sequence/family/pfam/duf3464-pf11947.yaml) | Q9LTD9 | Separately dated UniProt API observation |

The 20 sequence-backed traits already include the two installations on [PR #1755](https://github.com/CultureBotAI/proteintraitsmech/pull/1755), PF00504 and PF14870. The census revision excludes the sibling oleosin branch. It leaves four additional distinct candidates after accounting for that PR.

## Reproduction

The [read-only selector](../scripts/adhoc/inventory_plant_pfam_labels.py) resolves the revision once, reads the registry at that commit once, and parses primary YAML labels under `data/traits/sequence/**/pfam/*.yaml`. It searches those labels case-insensitively with `photosynth[a-z]*|photosystem|chlorophyll|light[\s-]+harvesting|oleosin|seed[\s-]+storage`. Path counts include Pfam families and clans. The scope includes labels such as bacteriochlorophyll. Other biologically relevant synonyms and subunit names can fall outside it.

The strict coverage check takes all canonical examples into account. For the remaining traits, the inventory joins existing primary accessions to reviewed taxon 3702 records in the frozen registry and examines source, taxonomy, length, membership and existing evidence. For the profile route it also checks the original matrix row and its explicit trait. A subsequent native check must authenticate the Swiss-Prot DAT and FASTA, including sequence version and full residues. For the API route the historical search note and accession supply a lead for a separately dated observation. The inventory makes no assertion about domain coordinates, protein function or a July HTTP response.

Set `PTM_PROFILES` to the original ten-organism `data/profiles/profiles.jsonl` with SHA-256 `9a713d7c6619d976a564bd3325e97e8b298261fbaa13a9be84a96b5093930bbf`. The frozen Swiss-Prot 2026_03 registry SHA-256 is `beca7bd5768ef4727a42bb0e33eeb288dfc835feb00a44041bb2196a96f3d4db`. Run the one-trait command before the full inventory.

```sh
revision=f7d6be5055bda4ef3b376f09b6187e6b2fa85fc8
uv run python scripts/adhoc/inventory_plant_pfam_labels.py --revision "$revision" \
  --profiles "$PTM_PROFILES" --trait Pfam:PF01277 > canary.json
jq -e '.summary.gap_candidate_pairs == 1 and .traits[0].matches[0].protein_id == "UniProtKB:P29525"' canary.json
uv run python scripts/adhoc/inventory_plant_pfam_labels.py --revision "$revision" \
  --profiles "$PTM_PROFILES" > inventory.json
```

On M5 the canary returned one profile candidate among eight existing examples. Its trait row matched the full inventory. The canary output SHA-256 was `0e689f62856f33b38863bef926e77fa9aafb19b069c9e851b9feda663b7ecbb6`. The published [complete per-record inventory](plant-pfam-label-inventory.json) is the native M5 JSON, SHA-256 `20b8d25b392c2de1f216eb43d9712908ddffee540bce691c98b27da240feb075`. It contains the original paths, per-record Git blob IDs and SHA-256 hashes, candidate pairs and reasons for holds.

For a clean clone missing the historical revision, fetch the retained PR ref with `git fetch origin refs/pull/1755/head` and check `git rev-parse "$revision:data/traits/sequence"`. The expected sequence tree is `c68784d7808a1dcbcbe1b59f9de52d381d37398f`. Each selected record can also be checked individually with `git cat-file blob <record_git_blob> | shasum -a 256`, or retrieved by that blob ID through the repository's GitHub Git data API. To inspect the archived dispositions offline, use `jq '.summary' research/plant-pfam-label-inventory.json`. To find changes after a merge, rerun with its SHA in `--revision` and compare the per-trait rows to the saved JSON.
