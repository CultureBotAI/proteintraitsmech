# Human PDXK Thr148 and the 4EN4 metal site

For issues #1393 and #1401 the normal resolver produced **one QUALIFIED
reference-site staging row** for human O00764 and
`proteintraitsmech:METAL_BINDING_SITE` (`STRUCT_METAL_SITE`). A private
content-addressed receipt lets the standalone validator reproduce that row
from native source bytes. The candidate and the original proposed evidence
retain their identifiers. The qualified evidence has its own identifier.
The review template is awaiting adjudication and durable promotion is held.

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

The six files below were captured on 2026-12-06 UTC and are held in the private M5
evidence directory.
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

The verified receipt also requires the two CC0 wwPDB deposition files. Use
the existing `4EN4.cif` capture identified above. For `4EN4.pdb` the raw
SHA-256 is `f34d4b4c4cb9849298fccad2f946079d4c34cacc6d39b05db0c1c8eb5c7bf23e`.
MetalPDB reports legacy PDB atom serials. The mmCIF uses a different atom ID
for the sodium ion. The verifier resolves each assigned serial in the legacy
file, matches the atom and coordinates in the mmCIF and checks the deposited
connection. [wwPDB legacy coordinate file](https://files.rcsb.org/download/4EN4.pdb) · [wwPDB mmCIF coordinate file](https://files.rcsb.org/download/4EN4.cif)

## Replay and disposition

From the repository root, set `evidence_dir` to a private directory holding
all eight named files. On M5 the two wwPDB files are in the same evidence
directory as the six other captures. Use direct paths with regular files.
The staging command builds a digest-named receipt in the specified existing
directory. Keep the receipt and the stage private because they contain provider
assignments.

```sh
evidence_dir="${PDXK_EVIDENCE_DIR:?Set the path to the private eight-file directory}"
receipts="$PWD/.temp/pdxk-receipts"
mkdir -p -m 700 "$receipts"
just stage-pdxk-site-canary --evidence-dir "$evidence_dir" --pdxk-receipt-root "$receipts" --apply
just stage-pdxk-site-canary --evidence-dir "$evidence_dir" --pdxk-receipt-root "$receipts"
```

The second command verifies the existing receipt read-only. Omitting the receipt
root retains the original workflow. Its applied disposition is **REJECTED** with
`invalid:sifts_grounding_evidence:metalpdb_provider_receipt_required` and zero
qualified rows.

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
the staged bytes, IDs and digest. It also renders the native review TSV from
the persisted resolution and requires an exact byte match,
including the header, displayed scientific fields and blank decision fields,
before writing the disposition. Read-only inspection preserves the previous stage.

`crosswalk.json` binds the disease row and canonical feature to the observed contact.
`mapping.jsonl` contains both complete shells and the three residue mappings.
`resolved.jsonl`, `review.tsv` and `disposition.json` record the resolver decision.
The live request selected one canonical accession and discarded both unrequested isoforms.
Cold and warm offline replays reproduced every staging file and the receipt byte for byte.

### Reproducing the QA rehearsal

The tracked rehearsal creates a checkout-shaped directory under fresh private
scratch, runs the normal stage cold and warm, then moves its stage and roots
aside for standalone validation. Its diagnostic tests operate on disposable
copies. It records the command exits, source and stage hashes, and receipt
identifier in `proof.json`. The optional historical comparison runs the
validator from the reviewed Git object on another set of copies.

```sh
replay=.temp/pdxk-qa-replay  # must be new
uv run --extra molecular python scripts/adhoc/rehearse_pdxk_site.py \
  --evidence-dir "$evidence_dir" --scratch "$replay" \
  --compare-stage reports/uniprot-grounding/pdxk-site-canary \
  --reproduce-historical-aliases
uv run --extra molecular python scripts/adhoc/inspect_pdxk_staging.py \
  --stage "$replay/checkout/reports/uniprot-grounding/pdxk-site-canary" \
  --pdxk-source-root "$evidence_dir" --pdxk-receipt-root "$replay/receipts" \
  --scratch .temp/pdxk-qa-observation
```

Omit `--compare-stage` on a checkout without a prior completed stage. The
inspection writes a private, unadjudicated mechanical observation and checks
the promoter's blank-review dry-run gate. The committed pytest cases exercise
changes to the review fields and headers, recovery, and diagnostic destination
aliases independently of that observation.

```sh
uv run --extra molecular pytest -q \
  tests/test_stage_pdxk_site_canary.py::test_changed_review_template_blocks_completion_and_recovers \
  tests/test_validate_uniprot_grounding.py::test_validator_refuses_private_report_alias
```

### Standalone verification

Copy `qualified-proteins.jsonl`, `qualified-evidence.jsonl`, the digest-named
receipt and all eight sources to independently located private directories.
Only these inputs and the checkout are needed for the following staging check.
The qualified protein row already has the standalone registry projection.

```sh
check="$PWD/.temp/independent"
uv run --extra molecular python scripts/validate_uniprot_grounding.py \
  data/traits/structure/metal_site/metal-binding-site.yaml \
  --registry "$check/qualified-proteins.jsonl" \
  --evidence-registry "$check/qualified-evidence.jsonl" \
  --pdxk-source-root "$check/sources" --pdxk-receipt-root "$check/receipts" \
  --out "$check/private.tsv"
```

The expected exit is 0 with zero findings. This checks staging evidence. The
validator prints `qualified record bindings: NOT CHECKED` for the flat staging
registry. Choose an independent findings path. The validator rejects a diagnostic
path that aliases a protected source or receipt file, including through a
symlink or hard link. Removing a required source, changing its bytes or
omitting both roots produces a receipt finding and exit 1.

### Reproducing the original proposal hold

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
| Original candidate mapping (2026_03 protein anchor) | `metalpdb-sifts-mapping:479ad2cfd48524962c636fa8f499e933e938bb4c7f3ebbfa7fc4b5d77c789a66` |
| Proposed evidence | `ug-evidence:35f5f43fcba95c697115b4058e4c8b57bb7b6a3803189f81b11553c5c6c621ad` |
| Portable mapping (2026_04 reference) | `metalpdb-sifts-mapping:697ab575139a2711f93330055068eb900fb3590d0e4496df739e52937e8ba51f` |
| Private receipt SHA-256 | `c98e733953751985b2fbd89f0a083f6a0bf6faea30c85ee500dc8f1603335404` |
| Qualified evidence | `ug-evidence:72fba8beed277bd3df48073abb42ede3b6c92f568f937cce29622961967af456` |
| Qualified resolution digest in the canary stage | `40a82fc12efc2d4a321eeee80e064f6ec254e894bc5b383022933e283c1576ac` |

The evidence uses `provider_kind=SIFTS`, `evidence_source=MetalPDB` and
`provider_source=urn:proteintraitsmech:metalpdb-sifts-receipt:sha256:<receipt SHA-256>`.
The verifier checks the complete receipt bytes, rebuilds both provider shells
and all donor mappings, and reconstructs the exact canonical evidence projection.
The source release identifies the site capture. The provider release records the
SIFTS entry date and its normalized UniProt release. The wwPDB deposition,
SIFTS version fields and UniProt HTTP release retain their native provenance.

## Installed-state and promotion boundary

The installed-state regression uses copies of the real target and both InterPro
records, native sharded evidence and explicit qualified-record bindings. It
preserves the separate PDB:2CBA carbonic-anhydrase exemplar on the copied target.
Passing the rehearsal verifies the copied record, source evidence, occurrence
and binding checks implemented by the standalone validator. For a binding's
`candidate_id`, that validator checks only that the string is nonempty. The
promoter separately re-derives the identity during durable replay. The rehearsal
therefore leaves that identity check open. [Issue #858](https://github.com/CultureBotAI/proteintraitsmech/issues/858)

| Copied O00764 state | Standalone result |
| --- | --- |
| Two installed InterPro occurrences, 2026_03 | Passes with both bindings |
| PDXK occurrence alone, 2026_04, private roots | Passes with its binding |
| PDXK occurrence alone, 2026_04, no private roots | Fails receipt and binding checks |
| All three occurrences, 2026_04 | Both prior examples fail `uniprot_release_mismatch` |
| All three occurrences, 2026_03 | The PDXK reference and native receipt fail |
| Both ProteinReference rows in one registry | `duplicate_registry_key` |

The protein registry currently permits one row per accession. A shared
sequence checksum does not reconcile the two release assertions. The
grounding helpers reject rebasing this receipt onto 2026_03. The broader
same-sequence release conflict for provider-bound references is tracked in
[issue #821](https://github.com/CultureBotAI/proteintraitsmech/issues/821).

Replay the copy-only control using the optional native-source environment variable.

```sh
PDXK_NATIVE_SOURCE_ROOT="$evidence_dir" uv run --extra molecular pytest -q tests/test_pdxk_installed_state.py
```

The native `record_review.py inspect` and `validate` accepted a private
mechanical observation with `scientific_review: false`. The promoter dry-run
using the untouched `review.tsv` exited 2 with
`approval TSV contains no decision=APPROVED rows`. An actual approval requires
an explicit curator decision, reviewer, date, matching candidate and resolution
digest, and specific owner authorization.

Durable installation also requires a release-compatible reference and binding
contract for all three rows, plus rights-compatible standalone replay in the
public `validate-strict` CI workflow, which invokes the semantic validator without
private roots. The promoter retains its SIFTS guard. The canary supplies
evidence for reference-protein coordination only.
