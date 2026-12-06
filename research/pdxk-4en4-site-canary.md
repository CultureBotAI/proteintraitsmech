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

MetalPDB site `4en4_2` contains two ions. SIFTS maps every observed protein
donor on author chain A to the same PDBe and canonical O00764 position.
Each author insertion code is empty. The native API omits the insertion-code
field, so replay requires a unique author residue at each number.

| Ion (residue, atom serial) | Chain A author residue → canonical | Donor atom (serial) | Distance (Å) |
| --- | --- | --- | ---: |
| Na (402, 4894) | Thr148 → Thr148 | backbone O (1169) | 2.43306 |
| Na (402, 4894) | Thr186 → Thr186 | OG1 (1468) | 2.7114058 |
| Mg (401, 4893) | Asp118 → Asp118 | OD2 (933) | 2.2925398 |

ATP and water complete the five-coordinate sodium shell. ATP, MPD and waters
complete the six-coordinate magnesium shell. The structural observation concerns
the reference threonine. An effect of Thr148Met on coordination or disease
mechanism would require variant-specific evidence.

## Source pins

The six files below were captured on 2026-12-06 UTC and are in the private M5 directory
`/Users/marcin/agent-work/ProteinTraitsMech/p1-pdxk-20261205/evidence`.
The mapping and crosswalk store the GET URLs and byte digests.

| Capture | SHA-256 | Native provenance |
| --- | --- | --- |
| `4en4_2.json` | `fb5c5b0b5f531ebcd58e58ce2a3a7d9d451767ec813434a51aa415b4e7129018` | [MetalPDB site request](https://metalpdb.cerm.unifi.it/api?query=site:4en4_2) |
| `metalpdb-summary.html` | `348344d3a106402c519f5f3e7fb42ca1bdbf2bc3b6d92e0dcdd040067d78d6a2` | Database update 2026-09-16. This date describes the database snapshot. The site API supplies no per-record version. [Provider summary](https://metalpdb.cerm.unifi.it/getSummary) |
| `4en4.xml.gz` | `b2aa96ac07335ba0858f2ba344ec0881e4b5be0fdc4b61edd635e4a9c47238a9` | SIFTS entry 2026-11-30, PDB 48.26, UniProt 2026.04. [PDBe SIFTS](https://ftp.ebi.ac.uk/pub/databases/msd/sifts/xml/4en4.xml.gz) |
| `O00764.json` | `a388cc493d9a59e60689496ff29a52bef3afd313f25d93f90aeb426e7aeac6a1` | [Official UniProt entry](https://rest.uniprot.org/uniprotkb/O00764.json) |
| `uniprot.headers` | `1c648924631215d1bd2f6abce7c568dffc89a3f478ce390a99e5d97d95c01cbe` | HTTP 200 and `X-UniProt-Release: 2026_04` for the entry |
| `dismech.yaml` | `cbf51693624ae23ec9ff62d2d7e98f36c705120594e112e3ff3dc17f9ac3a647` | Commit `b59041c85843a7bdde1591dbf31dd37608d4e714`, blob `615f397336c785b43345caf2a4a650e797492b86`. [Pinned DisMech record](https://github.com/monarch-initiative/dismech/blob/b59041c85843a7bdde1591dbf31dd37608d4e714/kb/disorders/Neuropathy_Hereditary_Motor_And_Sensory_Type_VIc_With_Optic_Atrophy.yaml) |

## Replay and disposition

```sh
evidence_dir=/Users/marcin/agent-work/ProteinTraitsMech/p1-pdxk-20261205/evidence
just stage-pdxk-site-canary --evidence-dir "$evidence_dir"                 # read-only crosswalk
just stage-pdxk-site-canary --evidence-dir "$evidence_dir" --apply --fetch # first fetch on 2026_04
just stage-pdxk-site-canary --evidence-dir "$evidence_dir" --apply         # offline receipt replay
```

The private worktree output directory is `reports/uniprot-grounding/pdxk-site-canary/`.
Keep its verified fetch generation for replay after UniProt advances.
`crosswalk.json` binds the disease row and canonical feature to the observed contact.
`mapping.jsonl` contains both complete shells and the three residue mappings.
`resolved.jsonl`, `review.tsv` and `disposition.json` record the resolver decision.
The live request selected one canonical accession and discarded both unrequested isoforms.
A second run reproduced every staging file byte for byte.
Running `validate_uniprot_grounding.py` on the proposed evidence and the fetched
`2026_04` ProteinReference independently returned exit 1 with a single
`metalpdb_provider_receipt_required` finding. The M5 transcript is in
`.temp/pdxk-semantic-check/findings.tsv`.

| Identifier | Value |
| --- | --- |
| Disease–gene–sequence–substitution join | `pdxk-variant:853471cd3c4f09e2fcb6a077bff389ccb5e9b295faf7d685a2a679dfdd3840b3` |
| Candidate | `ug-39b234a0811de918d75ab90065f32c4b634281dd38b3d07956d185ff299bcaab` |
| Site mapping | `metalpdb-sifts-mapping:5c6875f213c2e1425a7c6d4562d8e495de4520d764dd68715aa6cb6253249ae5` |
| Proposed evidence | `ug-evidence:ee8522b1e3d655ddc7df2a51143165221072558be1247a07004da59d6b918ebf` |

Qualification requires the semantic validator to recognize and verify a MetalPDB
source-site receipt and its complete SIFTS donor mapping. The promoter also
requires a durable SIFTS mapping registry with standalone replay. The pinned
captures and private staging rows are available for that work. Promotion requires
specific owner approval and curator review.
