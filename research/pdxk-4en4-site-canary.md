# Human PDXK Thr148 and the 4EN4 metal site

For issue #1393, the normal grounding resolver processed one candidate for
`proteintraitsmech:METAL_BINDING_SITE` (`STRUCT_METAL_SITE`). Its disposition was
**REJECTED**, with the single reason
`invalid:sifts_grounding_evidence:metalpdb_provider_receipt_required`.
Both qualified staging registries had zero rows.

## What intersects at Thr148

DisMech classifies **PDXK c.443C>T p.Thr148Met** as PATHOGENIC for
`MONDO:0032792` at `/genetic/0/variants/4`, citing PMID:41888341 and
PMID:41483399. Its `hgnc:8819` matches the official `HGNC:8819` cross-reference
at `/uniProtKBCrossReferences/72` in reviewed human `UniProtKB:O00764`.
Sequence version 1 has 312 residues, Thr at 148, and SHA-256
`6fad4e956cc75febf127e2928d5feeb27cb236713cbd2355d98510fc96af235b`.
The tracked `data/grounding/protein_registry.jsonl` anchor is from `2026_03`.
The official JSON, the release-matched fetch and the SIFTS chain agree on that sequence.

UniProt `2026_04` annotates `/features/9` as a Binding site, EXACT 148–148,
for Na(+) (`ChEBI:CHEBI:29101`). Its evidence includes PDB:4EN4 and
PMIDs 17766369, 19351586 and 22879864. This provides a separate canonical
annotation with some shared experimental evidence.

Safo, Musayev and Gandhi's 4EN4 deposition (wwPDB revision 1.3) gives the
following chain A contacts in `_struct_conn`. Thr148 backbone O contacts sodium
A402 at 2.433 Å (`metalc3`), and Thr186 OG1 contacts the same ion at 2.711 Å
(`metalc4`). Asp118 OD2 contacts magnesium A401 at 2.293 Å (`metalc2`). The
archive also links Asp113 OD1 to sodium A402 at 3.118 Å (`metalc1`). MetalPDB
excludes Asp113 from its assignment for `4en4_2`. The canary uses that
provider-defined membership and keeps the full shells in private staging.
The archive distances can be checked in `4EN4.cif`, SHA-256
`e7fb86c49656ba60065dc6351397d6acc1e4ea1835bfd25ed3b61659ee7003b1`,
library ID `source:wwpdb:4EN4-mmcif`. [4EN4 archive file](https://files.rcsb.org/download/4EN4.cif) · [wwPDB CC0 usage policy](https://www.wwpdb.org/about/usage-policies)

SIFTS maps the three provider-assigned protein donors to identical PDBe and
O00764 positions on author chain A. Each has an empty insertion code. MetalPDB
omits the insertion-code field, so replay requires a unique author residue at
each number. The observed contacts concern the reference protein. An effect of
Thr148Met on coordination or disease mechanism would require variant-specific evidence.

## Source pins

The six files below were captured on 2026-12-06 UTC and are in the private M5 directory
`/Users/marcin/agent-work/ProteinTraitsMech/p1-pdxk-20261205/evidence`.
The mapping and crosswalk store the GET URLs and byte digests. On an authorized
machine, request each historical artifact with
`literature get --id ID --kind artifact --sha256 DIGEST` and place the verified
bytes under the filename in the table. The coordinator tracks library availability separately.

| Capture | Library family ID | SHA-256 | Native provenance |
| --- | --- | --- | --- |
| `4en4_2.json` | `source:metalpdb:4en4_2-json` | `fb5c5b0b5f531ebcd58e58ce2a3a7d9d451767ec813434a51aa415b4e7129018` | [MetalPDB site request](https://metalpdb.cerm.unifi.it/api?query=site:4en4_2) |
| `metalpdb-summary.html` | `source:metalpdb:summary-20260916-html` | `348344d3a106402c519f5f3e7fb42ca1bdbf2bc3b6d92e0dcdd040067d78d6a2` | Provider-wide last update 2026-09-16. The site API supplies no per-record version. [Provider summary](https://metalpdb.cerm.unifi.it/getSummary) |
| `4en4.xml.gz` | `source:sifts:4en4-xml-gz` | `b2aa96ac07335ba0858f2ba344ec0881e4b5be0fdc4b61edd635e4a9c47238a9` | SIFTS entry 2026-11-30, PDB 48.26, UniProt 2026.04. [PDBe SIFTS](https://ftp.ebi.ac.uk/pub/databases/msd/sifts/xml/4en4.xml.gz) |
| `O00764.json` | `source:uniprot:O00764-json` | `a388cc493d9a59e60689496ff29a52bef3afd313f25d93f90aeb426e7aeac6a1` | [Official UniProt entry](https://rest.uniprot.org/uniprotkb/O00764.json) |
| `uniprot.headers` | `source:uniprot:O00764-release-headers` | `1c648924631215d1bd2f6abce7c568dffc89a3f478ce390a99e5d97d95c01cbe` | HTTP 200 and `X-UniProt-Release: 2026_04` for the entry |
| `dismech.yaml` | `source:dismech:MONDO-0032792-yaml` | `cbf51693624ae23ec9ff62d2d7e98f36c705120594e112e3ff3dc17f9ac3a647` | Commit `b59041c85843a7bdde1591dbf31dd37608d4e714`, blob `615f397336c785b43345caf2a4a650e797492b86`. [Pinned DisMech record](https://github.com/monarch-initiative/dismech/blob/b59041c85843a7bdde1591dbf31dd37608d4e714/kb/disorders/Neuropathy_Hereditary_Motor_And_Sensory_Type_VIc_With_Optic_Atrophy.yaml) |

## Replay and disposition

```sh
evidence_dir=/Users/marcin/agent-work/ProteinTraitsMech/p1-pdxk-20261205/evidence
just stage-pdxk-site-canary --evidence-dir "$evidence_dir"          # read-only crosswalk
just stage-pdxk-site-canary --evidence-dir "$evidence_dir" --apply  # cold or repeated offline replay
```

The private worktree output directory is `reports/uniprot-grounding/pdxk-site-canary/`.
An empty stage replays the retained `UNIPROT_REST` generation offline. A fresh
one-accession request bound the corrected candidate to UniProt release `2026_04`.
The active snapshot's manifest SHA-256 is
`e4c95e357f07b050ead47d61ea4d5bb685aa71ba75f8a66da1744859d3d52031`.
The selector runs locally and the native verifier binds its results, the request
plan and three outputs to the genuine receipt. The original generation at
`aa26132954c` is preserved separately. The sequence and membership projections
derive from UniProt Consortium data under CC BY 4.0. [Retained generations](../data/grounding_snapshots/pdxk-4en4/README.md) · [UniProt license](https://rest.uniprot.org/help/license)

An applied retry acquires the stage lock, invalidates `disposition.json` and
verifies any installed fetch generation before writing its bound files. At
completion the stager reconstructs the crosswalk from pinned inputs and checks
the staged bytes, IDs and digest. Read-only inspection preserves the previous stage.

`crosswalk.json` binds the disease row and canonical feature to the observed contact.
`mapping.jsonl` contains both complete shells and the three residue mappings.
`resolved.jsonl`, `review.tsv` and `disposition.json` record the resolver decision.
The live request selected one canonical accession and discarded both unrequested isoforms.
A second run reproduced every staging file byte for byte.
### Standalone semantic check

Run from the repository root after a successful private stage. The proposed
evidence lives in the selected candidate. The fetcher's `fragment` field is a
staging input, so the standalone ProteinReference projection drops it.

```sh
stage=reports/uniprot-grounding/pdxk-site-canary
check=.temp/pdxk-semantic-check
mkdir -p "$check"
jq -ce '.grounding_evidence' "$stage/selected.jsonl" > "$check/proposed-evidence.jsonl"
jq -ce 'del(.fragment)' "$stage/fetched-protein.jsonl" > "$check/protein.jsonl"
uv run python scripts/validate_uniprot_grounding.py \
  data/traits/structure/metal_site/metal-binding-site.yaml \
  --registry "$check/protein.jsonl" \
  --evidence-registry "$check/proposed-evidence.jsonl" \
  --out "$check/findings.tsv"
```

The expected validator exit status is **1**. The TSV contains exactly one
`metalpdb_provider_receipt_required` finding for O00764 and the target trait.

| Identifier | Value |
| --- | --- |
| Disease–gene–sequence–substitution join | `pdxk-variant:853471cd3c4f09e2fcb6a077bff389ccb5e9b295faf7d685a2a679dfdd3840b3` |
| Candidate | `ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f` |
| MetalPDB site capture | `metalpdb-site-capture:sha256:fb5c5b0b5f531ebcd58e58ce2a3a7d9d451767ec813434a51aa415b4e7129018` |
| UniProt fetch receipt | `uniprot-registry-fetch-receipt:fc4059580321efbc26edfcd01ec839b3540fc1faf375d092e3865b620fe47c0d` |
| Site mapping | `metalpdb-sifts-mapping:479ad2cfd48524962c636fa8f499e933e938bb4c7f3ebbfa7fc4b5d77c789a66` |
| Proposed evidence | `ug-evidence:35f5f43fcba95c697115b4058e4c8b57bb7b6a3803189f81b11553c5c6c621ad` |

Qualification requires the semantic validator to recognize and verify a MetalPDB
source-site receipt and its complete SIFTS donor mapping. The promoter also
requires a durable SIFTS mapping registry with standalone replay. The pinned
captures and private staging rows are available for that work. Promotion requires
specific owner approval and curator review.
