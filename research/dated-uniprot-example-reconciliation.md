# A separately dated UniProt observation for CP12-1

Before reproducing the historical selection or first installation, [fetch and verify the full registry replay history](registry-replay-history.md).

The [Pfam CP12 record](../data/traits/sequence/family/pfam/cp12-pf02672.yaml) has three examples retrieved by the July 3, 2026 UniProt search. The historical importer retained normalized rows. Its HTTP response for O22914 was unavailable in the checked caches. On December 13 M5 retrieved the reviewed Arabidopsis CP12-1 entry and recorded an independent observation of PF02672 membership.

| Evidence | Observed identity |
| --- | --- |
| July selection | UniProtKB O22914, existing API example, July 3, 2026 |
| December capture | UniProtKB 2026_04, entry 130, sequence version 1, PF02672 cross-reference |
| PTM registry | UniProtKB 2026_03, O22914, taxon 3702, sequence version 1 |
| Sequence comparison | All 124 canonical residues matched byte for byte, SHA-256 `cb2395b2914b1f523645f4c0d3c7c24e3d9d52a98c8fcc26860f62503cf53533` |

The existing CP12-1 example gained the three 2026_03 registry pins and a citation to the [December receipt](../data/provenance/sequence_observations/2e3d2256cfb791e2e03bff311fb192551f8461c1950deaf628c9a28ab94e10f4.json). Its original date and source remain associated with the July selection. The December cross-reference establishes protein-family membership and supplies no residue interval. The example retains its legacy qualification.

## Reproduce the one-record check

Use a checkout containing the original CP12 Git blob. Set `CP12_BODY` and `CP12_HEADERS` to the exact saved HTTP body and headers from the same M5 capture. The [public receipt](https://api.github.com/repos/CultureBotAI/proteintraitsmech/git/blobs/d0ed16060202cad04b960c5cbaccbf07a9671bc8) lists both input hashes, the source URL and acquisition time, and the frozen registry and row hashes. The body is registered under `source:uniprot:O22914-json`. Response bytes and original HTTP headers are held separately from the public receipt.

```sh
uv run python scripts/adhoc/reconcile_cp12_api_example.py \
  --body "$CP12_BODY" --headers "$CP12_HEADERS"
```

The default run verifies the evidence and reports the current link state. Supply `--emit-receipt` to reproduce the committed JSON. To repeat the installation in an isolated checkout, start at pre-link commit `57c8d9ee5c3` and append `--apply` to the command above. The observed first run returned `linked` with one write. A second invocation with the same inputs returned `already_linked` with zero writes. M5's patch added four fields to the CP12-1 example and preserved all prior bytes in the three-example record.

## Two family observations from one starch synthase entry

M5 retrieved reviewed Arabidopsis starch synthase 3 (F4IAG2) on December 13, 2026. UniProt release 2026_04, entry 87, sequence version 1 contained both PF13692 and PF16760. All 1,042 residues matched the 2026_03 registry. Each original July record contained three API examples. F4IAG2 was the first example on PF13692 and the second on PF16760.

| Trait | Source cross-reference | Dated receipt |
| --- | --- | --- |
| PF13692 | Glyco_trans_1_4, MatchStatus `1` | [PF13692 observation](../data/provenance/sequence_observations/510fcd0cffabd43887645857df6627dec2621d4901967e222ea4b036f92698a8.json) |
| PF16760 | CBM53, MatchStatus `3` | [PF16760 observation](../data/provenance/sequence_observations/9caafb7bf215b2f70930c59449c31703cbe137d0eb1c2b550d9fc5fef01b0d83.json) |

The two receipts identify the same source bytes and protein sequence. Each binds one family to one original record. The provider supplies no residue intervals in either cross-reference. Its MatchStatus values are preserved verbatim.

Set `STARCH_BODY` and `STARCH_HEADERS` to the original M5 response and headers. The body is registered as `source:uniprot:F4IAG2-json`. Run one target at a time, substituting `Pfam:PF16760` for the second check.

```sh
uv run python scripts/adhoc/reconcile_cp12_api_example.py \
  --body "$STARCH_BODY" --headers "$STARCH_HEADERS" --trait Pfam:PF13692
```

## Add a dated Pfam observation

The [reviewed manifest](../data/provenance/dated_uniprot_pfam_manifest.json) names each captured primary accession once. Its capture row records the actual acquisition time, HTTP Date, entry and sequence versions, length and SHA-256 digests of the residues, response body and original headers. Each target row names its capture and pins the historical trait file by repository path, commit, Git blob and SHA-256. One capture can support several targets when the provider reports each family.

Add the capture and target to the manifest after verifying the original files. Run the command above with the corresponding trait and source files. Use `--emit-receipt` to produce the receipt and commit it at `data/provenance/sequence_observations/<receipt-sha256>.json`. Dry-run the installed command, apply the single link, check the citation and confirm a second application reports zero writes before processing another target.

For a new receipt or first installation, use a checkout containing the original historical commit. The command verifies its path and both original file digests. A shallow checkout can check a committed installation offline. Rebuilding its receipt from native inputs also needs the frozen registry blob if the live registry has changed.

Record the independently checked receipt SHA-256, original record's Git blob and response HTTP Date in [the offline test fixtures](../tests/fixtures/dated_pfam_receipts.json). CI checks these values along with the installed citation and frozen registry row for every manifest target.

## Two Arabidopsis photosynthesis examples

The first run with the manifest reproduced the CP12 and both starch synthase receipts from the saved HTTP responses. M5 then processed the chlorophyll a-b binding protein as a single-record canary, verified the installed citation and replay, and repeated the procedure for HCF136.

| Existing Pfam example | December 13 UniProt 2026_04 capture | Sequence matched to PTM 2026_03 | Dated family observation |
| --- | --- | --- | --- |
| PF00504, P0CJ48, chlorophyll a-b binding protein 2 | Entry 92, sequence version 1 | 267 of 267 residues | [Chloroa_b-bind](../data/provenance/sequence_observations/b07e9e5cd0a6d6070d4c79649086aef0cff1d30cb9e2a8db7919277daf6afe30.json) |
| PF14870, O82660, HCF136 | Entry 163, sequence version 1 | 403 of 403 residues | [PSII_BNR](../data/provenance/sequence_observations/c8d43aef1c17f350b4fb418a23dbaf4dcb3dde876a96adbf3afd918d9f10d442.json) |

Each receipt records the provider's family cross-reference. Both original July 3 API examples retain their legacy qualification. The captures supply no residue interval for these Pfam assignments. Each installation added three registry fields and its receipt citation to one example. The other two examples in each record kept their original contents.
