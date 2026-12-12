# Curator decision on the complete native human PDXK site in 4EN4

- Review: 20261208T005226Z-pdxk-native-site-curation
- Repository: CultureBotAI/proteintraitsmech
- Started UTC: 2026-12-08T00:49:24Z
- Finished UTC: 2026-12-08T00:52:26Z
- Reviewer: Codex (AI curator) (independent)
- Completion: completed
- Verdict: pass_with_limitations
- Scientific review: true

## Summary

Approve the complete reference-protein occurrence for the original MetalPDB candidate. The deposited structure accounts for every assigned ligand atom at both metal centres. The canonical residue mapping places the reported p.Thr148Met variant at the observed backbone sodium contact in wild-type PDXK. The effect of the substitution on that contact remains unknown.

## Scope And Provenance

Both metal centres and all assigned protein and nonprotein donors in the original native site on human PDXK.

Selection: The 2026_04 native candidate for proteintraitsmech:METAL_BINDING_SITE identified in the preflight identity table.
Coverage: full; 1 reviewed / 1 in the declared population.
Source: git_commit at Git base 371e3b46871059e9d200f1457c6ca0fea1c5ac4c.
Working-tree hashes do not imply those bytes were committed.

| Target | Path / selector | Kind | Label |
| --- | --- | --- | --- |
| ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f | research/pdxk-promotion-preflight.md # PDXK identity table, Native MetalPDB column, Original 2026_04 candidate row | snapshot_row | Native human PDXK metal-binding site in deposited 4EN4, author chain A |

## Validation

| Check | Status | Required | Targets | Result |
| --- | --- | --- | --- | --- |
| Pin the review target and supporting repository files | passed | True | ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f | The source inspector identified the original candidate and recorded the digests of nine tracked inputs at the advisory revision. |
| Compare the complete assignments with the pinned provider data | passed | True | ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f | The test passed on the pinned preflight checkout. It compared the donor identities, assigned coordination numbers, geometries and atom-level data for the full site. All mapped protein residues matched the canonical reference. |
| Rebuild the original receipt from the eight source files | passed | True | ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f | The read-only replay returned the original candidate, qualified evidence ID and receipt SHA-256. The independently read resolved ledger had the same candidate and native resolution digest as the disposition. |

## Scientific And Domain Assessments

### Entire provider-assigned site

completeness: supported. Targets: ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f.

Both deposited ions, every assigned protein donor and every assigned nonprotein donor were reconciled to deposited atom identities. Each pair had one deposited structural connection. Provider distances agreed with distances calculated from the coordinates to within 0.00001 Å, and those distances rounded to the deposited three-decimal values. An additional deposited contact falls outside the provider-defined site membership.

### Identity of the native candidate and canonical reference

grounding: supported. Targets: ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f.

The original candidate and its release-specific resolution digest identify the approved selection. All protein donor positions mapped through SIFTS to the human canonical sequence. Omission of insertion codes by the provider introduced no ambiguity in this structure.

### Contact at the DisMech variant position

evidence: supported. Targets: ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f.

The Thr148 backbone oxygen contacts sodium in deposited human 4EN4. Substitution at that position retains the peptide carbonyl. The direction or size of any effect on sodium binding or enzyme activity cannot be determined from this structure.

## Findings

No findings recorded within this review's declared scope.

## Recommended Actions And Acceptance Checks

## Category Boundaries


## Evidence

| Evidence | Reference / locator | Support | Observation |
| --- | --- | --- | --- |
| native-row | research/pdxk-promotion-preflight.md; Original native candidate in the PDXK identity table and original resolved.jsonl held in private staging. | supports | The full original ledger matched the recorded file digest. Reuse of the sequence-identical 2026_03 reference during an installation rehearsal yields a separate effective candidate. The curator decision belongs to the original 2026_04 selection and native resolution digest. |
| native-receipt | Content-addressed PDXK native source receipt; Original private receipt and the eight pinned source files documented in research/pdxk-4en4-site-canary.md. | supports | Fresh replay reproduced the receipt digest and qualified evidence ug-evidence:72fba8beed277bd3df48073abb42ede3b6c92f568f937cce29622961967af456. The receipt commits to the verified source assignments, deposition, canonical reference and variant context. |
| metalpdb | https://metalpdb.cerm.unifi.it/api?query=site:4en4_2; CERM MetalPDB, site 4en4_2, native site capture verified locally. | supports | Inspected the full site, including each metal, its assigned ligand atoms, elements, distances and coordination counts. Both shells were complete and had no duplicate atom serials within a shell. The provider-wide update date and the site capture have separate provenance. |
| wwpdb-cif | https://files.rcsb.org/download/4EN4.cif; Safo, Musayev and Gandhi, wwPDB 4EN4 revision 1.3, model 1, atom_site and struct_conn. | supports | The deposited coordinates supported each assigned metal–donor contact. In chain A, the Thr148 peptide carbonyl oxygen lies 2.433 Å from sodium A402 (metalc3). |
| wwpdb-pdb | https://files.rcsb.org/download/4EN4.pdb; Safo, Musayev and Gandhi, wwPDB 4EN4 legacy atom serials and coordinates. | supports | The replay resolved each provider serial in the legacy deposition, matched the author address to a unique mmCIF atom and compared coordinates, model, alternate location and element. |
| sifts | https://ftp.ebi.ac.uk/pub/databases/msd/sifts/xml/4en4.xml.gz; PDBe and UniProt SIFTS, entry dated 2026-11-30, retrieved 2026-12-06 UTC. | supports | Each assigned protein residue had one observed author-chain match with the same residue identity at the PDBe and O00764 canonical position. The chain A cross-references reconstructed the complete reviewed sequence. |
| uniprot | https://rest.uniprot.org/uniprotkb/O00764.json; UniProt Consortium, human pyridoxal kinase O00764, release 2026_04, sequence version 1 and feature 9. | supports | The sequence and sodium-binding feature agree with the wild-type Thr148 observation. The release-specific source receipt and headers were verified in replay. UniProt cites 4EN4 for this feature. |
| neon | reviews/structured/20261207T213340Z-pdxk-thr148-reference-site-advisory/review.yaml; Gemini 4 Neon XHigh advisory on the public Thr148 contact and family evidence. | context_only | The advisory accepted the wild-type positional overlap using the public structural and mapping extracts. The AI curator subsequently inspected the complete private native assignment in this review. |

## Limits And Additional Notes

- The original structure contains wild-type PDXK bound to ginkgotoxin and MgATP. Its metal contacts describe this deposited complex.
- Provider site membership depends on the assignment method. A nearby deposited contact outside that assignment was excluded from the native occurrence.
- The project owner cleared public release of the project result. The scientific decision covers the original native candidate. Source-specific reuse terms govern distribution of the provider data. The native assignment, receipt and full decision ledger are retained privately.

## Complete Structured Record

The sibling review.yaml is authoritative.

```yaml
schema_version: 1.0.0
review_id: 20261208T005226Z-pdxk-native-site-curation
kind: record
repository: CultureBotAI/proteintraitsmech
title: Curator decision on the complete native human PDXK site in 4EN4
started_at: '2026-12-08T00:49:24Z'
finished_at: '2026-12-08T00:52:26Z'
reviewer:
  identity: Codex (AI curator)
  kind: agent
  independence: independent
  independence_basis: The curator examined the original site capture, the deposited
    atomic contacts and the SIFTS cross-references in a separate read-only review.
    It replayed the eight pinned inputs on M5 and used the earlier Neon advisory for
    the public Thr148 interpretation.
skill: ground-protein-example
completion: completed
verdict: pass_with_limitations
native_verdict: APPROVED
scientific_review: true
summary: Approve the complete reference-protein occurrence for the original MetalPDB
  candidate. The deposited structure accounts for every assigned ligand atom at both
  metal centres. The canonical residue mapping places the reported p.Thr148Met variant
  at the observed backbone sodium contact in wild-type PDXK. The effect of the substitution
  on that contact remains unknown.
scope:
  description: Both metal centres and all assigned protein and nonprotein donors in
    the original native site on human PDXK.
  selection: The 2026_04 native candidate for proteintraitsmech:METAL_BINDING_SITE
    identified in the preflight identity table.
  coverage: full
  population_size: 1
  reviewed_target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  exclusions:
  - target: Mutant protein function and clinical reclassification
    reason: The site is observed in reference PDXK. The cited clinical papers describe
      the variant in one family and provide no mutant coordination measurement.
checks:
- check_id: native-inspect
  name: Pin the review target and supporting repository files
  command: python scripts/record_review.py inspect --targets .temp/full-native-site-review/targets.json
    --input research/pdxk-4en4-site-canary.md --input scripts/pdxk_metalpdb.py --input
    scripts/pdxk_sifts.py --input scripts/pdxk_verified_receipt.py --input scripts/stage_pdxk_site_canary.py
    --input scripts/ground_uniprot_examples.py --input data/grounding_snapshots/pdxk-4en4/public-thr148/manifest.json
    --input reviews/structured/20261207T213340Z-pdxk-thr148-reference-site-advisory/review.yaml
  required: true
  status: passed
  exit_code: 0
  summary: The source inspector identified the original candidate and recorded the
    digests of nine tracked inputs at the advisory revision.
  target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  evidence_ids:
  - native-row
  - neon
- check_id: complete-shells
  name: Compare the complete assignments with the pinned provider data
  command: PDXK_EVIDENCE_DIR="$source_root" python -B -m pytest --tb=no -p no:cacheprovider
    -q tests/test_stage_pdxk_site_canary.py::test_current_source_replay_and_complete_metal_shells
  required: true
  status: passed
  exit_code: 0
  summary: The test passed on the pinned preflight checkout. It compared the donor
    identities, assigned coordination numbers, geometries and atom-level data for
    the full site. All mapped protein residues matched the canonical reference.
  target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  evidence_ids:
  - metalpdb
  - sifts
  - wwpdb-cif
  - wwpdb-pdb
- check_id: native-replay
  name: Rebuild the original receipt from the eight source files
  command: python -B scripts/stage_pdxk_site_canary.py --evidence-dir "$source_root"
    --pdxk-receipt-root "$receipt_root"
  required: true
  status: passed
  exit_code: 0
  summary: The read-only replay returned the original candidate, qualified evidence
    ID and receipt SHA-256. The independently read resolved ledger had the same candidate
    and native resolution digest as the disposition.
  target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  evidence_ids:
  - native-row
  - native-receipt
  - metalpdb
  - wwpdb-cif
  - wwpdb-pdb
  - sifts
  - uniprot
evidence:
- evidence_id: native-row
  kind: record_content
  reference: research/pdxk-promotion-preflight.md
  locator: Original native candidate in the PDXK identity table and original resolved.jsonl
    held in private staging.
  accessed_at: '2026-12-08T00:52:26Z'
  support: supports
  summary: The full original ledger matched the recorded file digest. Reuse of the
    sequence-identical 2026_03 reference during an installation rehearsal yields a
    separate effective candidate. The curator decision belongs to the original 2026_04
    selection and native resolution digest.
  snapshot_sha256: 12c850a59411a05c91a20487f7badfd577f07a3de259dca14bc0d56d45d98732
- evidence_id: native-receipt
  kind: validation
  reference: Content-addressed PDXK native source receipt
  locator: Original private receipt and the eight pinned source files documented in
    research/pdxk-4en4-site-canary.md.
  accessed_at: '2026-12-08T00:52:26Z'
  support: supports
  summary: Fresh replay reproduced the receipt digest and qualified evidence ug-evidence:72fba8beed277bd3df48073abb42ede3b6c92f568f937cce29622961967af456.
    The receipt commits to the verified source assignments, deposition, canonical
    reference and variant context.
  snapshot_sha256: c98e733953751985b2fbd89f0a083f6a0bf6faea30c85ee500dc8f1603335404
- evidence_id: metalpdb
  kind: database
  reference: https://metalpdb.cerm.unifi.it/api?query=site:4en4_2
  locator: CERM MetalPDB, site 4en4_2, native site capture verified locally.
  accessed_at: '2026-12-08T00:52:26Z'
  support: supports
  summary: Inspected the full site, including each metal, its assigned ligand atoms,
    elements, distances and coordination counts. Both shells were complete and had
    no duplicate atom serials within a shell. The provider-wide update date and the
    site capture have separate provenance.
  snapshot_sha256: fb5c5b0b5f531ebcd58e58ce2a3a7d9d451767ec813434a51aa415b4e7129018
- evidence_id: wwpdb-cif
  kind: primary_source
  reference: https://files.rcsb.org/download/4EN4.cif
  locator: Safo, Musayev and Gandhi, wwPDB 4EN4 revision 1.3, model 1, atom_site and
    struct_conn.
  accessed_at: '2026-12-08T00:52:26Z'
  support: supports
  summary: The deposited coordinates supported each assigned metal–donor contact.
    In chain A, the Thr148 peptide carbonyl oxygen lies 2.433 Å from sodium A402 (metalc3).
  snapshot_sha256: e7fb86c49656ba60065dc6351397d6acc1e4ea1835bfd25ed3b61659ee7003b1
- evidence_id: wwpdb-pdb
  kind: primary_source
  reference: https://files.rcsb.org/download/4EN4.pdb
  locator: Safo, Musayev and Gandhi, wwPDB 4EN4 legacy atom serials and coordinates.
  accessed_at: '2026-12-08T00:52:26Z'
  support: supports
  summary: The replay resolved each provider serial in the legacy deposition, matched
    the author address to a unique mmCIF atom and compared coordinates, model, alternate
    location and element.
  snapshot_sha256: f34d4b4c4cb9849298fccad2f946079d4c34cacc6d39b05db0c1c8eb5c7bf23e
- evidence_id: sifts
  kind: database
  reference: https://ftp.ebi.ac.uk/pub/databases/msd/sifts/xml/4en4.xml.gz
  locator: PDBe and UniProt SIFTS, entry dated 2026-11-30, retrieved 2026-12-06 UTC.
  accessed_at: '2026-12-08T00:52:26Z'
  support: supports
  summary: Each assigned protein residue had one observed author-chain match with
    the same residue identity at the PDBe and O00764 canonical position. The chain
    A cross-references reconstructed the complete reviewed sequence.
  snapshot_sha256: b2aa96ac07335ba0858f2ba344ec0881e4b5be0fdc4b61edd635e4a9c47238a9
- evidence_id: uniprot
  kind: database
  reference: https://rest.uniprot.org/uniprotkb/O00764.json
  locator: UniProt Consortium, human pyridoxal kinase O00764, release 2026_04, sequence
    version 1 and feature 9.
  accessed_at: '2026-12-08T00:52:26Z'
  support: supports
  summary: The sequence and sodium-binding feature agree with the wild-type Thr148
    observation. The release-specific source receipt and headers were verified in
    replay. UniProt cites 4EN4 for this feature.
  snapshot_sha256: a388cc493d9a59e60689496ff29a52bef3afd313f25d93f90aeb426e7aeac6a1
- evidence_id: neon
  kind: prior_review
  reference: reviews/structured/20261207T213340Z-pdxk-thr148-reference-site-advisory/review.yaml
  locator: Gemini 4 Neon XHigh advisory on the public Thr148 contact and family evidence.
  accessed_at: '2026-12-08T00:52:26Z'
  support: context_only
  summary: The advisory accepted the wild-type positional overlap using the public
    structural and mapping extracts. The AI curator subsequently inspected the complete
    private native assignment in this review.
assessments:
- assessment_id: complete-native-site
  area: completeness
  topic: Entire provider-assigned site
  outcome: supported
  summary: Both deposited ions, every assigned protein donor and every assigned nonprotein
    donor were reconciled to deposited atom identities. Each pair had one deposited
    structural connection. Provider distances agreed with distances calculated from
    the coordinates to within 0.00001 Å, and those distances rounded to the deposited
    three-decimal values. An additional deposited contact falls outside the provider-defined
    site membership.
  target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  evidence_ids:
  - metalpdb
  - wwpdb-cif
  - wwpdb-pdb
  - native-receipt
- assessment_id: reference-identity
  area: grounding
  topic: Identity of the native candidate and canonical reference
  outcome: supported
  summary: The original candidate and its release-specific resolution digest identify
    the approved selection. All protein donor positions mapped through SIFTS to the
    human canonical sequence. Omission of insertion codes by the provider introduced
    no ambiguity in this structure.
  target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  evidence_ids:
  - native-row
  - native-receipt
  - sifts
  - uniprot
  dimensions:
  - name: accession
    value: UniProtKB:O00764
    definition: Reviewed protein identifier
    evidence_ids:
    - uniprot
  - name: taxon
    value: NCBITaxon:9606
    definition: Human reference organism
    evidence_ids:
    - uniprot
  - name: release
    value: '2026_04'
    definition: Release of the original candidate reference
    evidence_ids:
    - native-row
  - name: frame
    value: UNIPROT_CANONICAL
    definition: Reference coordinate system
    evidence_ids:
    - sifts
  - name: tier
    value: B
    definition: Structural evidence tier of this occurrence
    evidence_ids:
    - native-row
- assessment_id: variant-overlap
  area: evidence
  topic: Contact at the DisMech variant position
  outcome: supported
  summary: The Thr148 backbone oxygen contacts sodium in deposited human 4EN4. Substitution
    at that position retains the peptide carbonyl. The direction or size of any effect
    on sodium binding or enzyme activity cannot be determined from this structure.
  target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  evidence_ids:
  - wwpdb-cif
  - sifts
  - uniprot
  - neon
findings: []
actions: []
limitations:
- The original structure contains wild-type PDXK bound to ginkgotoxin and MgATP. Its
  metal contacts describe this deposited complex.
- Provider site membership depends on the assignment method. A nearby deposited contact
  outside that assignment was excluded from the native occurrence.
notes:
- The project owner cleared public release of the project result. The scientific decision
  covers the original native candidate. Source-specific reuse terms govern distribution
  of the provider data. The native assignment, receipt and full decision ledger are
  retained privately.
source:
  git_revision: 371e3b46871059e9d200f1457c6ca0fea1c5ac4c
  state: git_commit
  inputs:
  - path: data/grounding_snapshots/pdxk-4en4/public-thr148/manifest.json
    sha256: af92bd7ee7b7c35cbe41881a1d7f1677891fc7a04c374919b62bcdaacbe0e850
    role: context
  - path: research/pdxk-4en4-site-canary.md
    sha256: 1c5833c2affbd037cf3acd07d3f24dcce599205556677840b7f1df924859d60a
    role: context
  - path: research/pdxk-promotion-preflight.md
    sha256: 53d9d6a0d22e383fafbbf62cd78d2bbb57a4e0ced38e582496a52a3fdf505292
    role: target
  - path: reviews/structured/20261207T213340Z-pdxk-thr148-reference-site-advisory/review.yaml
    sha256: 5e11ab700901d5a013f38ff8f895a50d174bdd01979ea1af2c75334a6cf2890b
    role: context
  - path: scripts/ground_uniprot_examples.py
    sha256: fbd83c81739d34e14e91870d33537584dc3c88a0420de280dcf660c45b0016a2
    role: context
  - path: scripts/pdxk_metalpdb.py
    sha256: 55b2362fa3067e03664764f10fe6925c2e8a7dbf4145a282391afe3b2c6c9a82
    role: context
  - path: scripts/pdxk_sifts.py
    sha256: 00a99ba9462749362c7cb81f8c445bc8d5ba78f4295b432e70fbd11b2ca855bc
    role: context
  - path: scripts/pdxk_verified_receipt.py
    sha256: 0aa1113135c512e305218b2d724cb441b205d21afd0f0f33861f08e31d3d6d7f
    role: context
  - path: scripts/stage_pdxk_site_canary.py
    sha256: aeea9631fe17057743d0f969f0146c2f312f37652b7c20584589bfc544365027
    role: context
targets:
- target_id: ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  path: research/pdxk-promotion-preflight.md
  selector: PDXK identity table, Native MetalPDB column, Original 2026_04 candidate
    row
  label: Native human PDXK metal-binding site in deposited 4EN4, author chain A
  kind: snapshot_row
  semantic_digest:
    algorithm: ground_uniprot_examples._resolution_digest
    sha256: 40a82fc12efc2d4a321eeee80e064f6ec254e894bc5b383022933e283c1576ac
    description: SHA-256 of the original native resolver row's canonical JSON after
      excluding resolution_digest and record_preimage.
  owner_paths:
  - repository: CultureBotAI/proteintraitsmech
    path: scripts/ground_uniprot_examples.py
    role: Resolver and registered promoter of the qualified occurrence
```
