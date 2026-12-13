# A separately dated UniProt observation for CP12-1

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
