# PDXK Thr148Met and the reference sodium contact in 4EN4

- Review: 20261207T213340Z-pdxk-thr148-reference-site-advisory
- Repository: CultureBotAI/proteintraitsmech
- Started UTC: 2026-12-07T21:25:39Z
- Finished UTC: 2026-12-07T21:33:40Z
- Reviewer: Antigravity Gemini 4 Neon (gemini-4-neon-xhigh), with source verification by Codex (independent)
- Completion: completed
- Verdict: pass_with_limitations
- Scientific review: true

## Summary

Human PDXK p.Thr148Met maps to a residue whose backbone carbonyl contacts sodium in the reference structure 4EN4. The family report supports the disease association. Neither it nor the second paper measured the allele's effect on sodium coordination. Neon accepted the reference-site overlap. The complete native site still awaits curator adjudication.

## Scope And Provenance

Scientific evidence for a single human PDXK reference-site overlap at the pinned preflight revision.

Selection: The original native candidate in the preflight identity table for proteintraitsmech:METAL_BINDING_SITE.
Coverage: full; 1 reviewed / 1 in the declared population.
Source: git_commit at Git base ca9047cbbd53b5a42bd135f2ca4aa494459ab5dc.
Working-tree hashes do not imply those bytes were committed.

| Target | Path / selector | Kind | Label |
| --- | --- | --- | --- |
| ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f | research/pdxk-promotion-preflight.md # PDXK identity table, Native MetalPDB column, Original 2026_04 candidate row | snapshot_row | Human PDXK reference metal-binding site at the position of p.Thr148Met |

## Validation

| Check | Status | Required | Targets | Result |
| --- | --- | --- | --- | --- |
| Inspect the candidate identity and checksum-pinned inputs | passed | True | ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f | The shared inspector bound the review target and nine context files to the preflight commit. |

## Scientific And Domain Assessments

### Canonical position of the crystallographic sodium contact

grounding: supported. Targets: ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f.

The disease-associated substitution maps to the residue whose backbone carbonyl contacts sodium in reference PDXK. UniProt cites the same structure, so the database annotation and deposition share experimental evidence.

### Effect of p.Thr148Met on sodium coordination

evidence: unknown. Targets: ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f.

Methionine retains the peptide carbonyl that contacts sodium in 4EN4. Whether its side chain alters local geometry, sodium affinity or kinase activity remains open in these sources.

Neon rated the risk of interpreting clinical segregation as a biochemical mechanism moderate. Both clinical citations refer to the same Thr148Met family.

### Structural evidence shared across sources and author residue numbering

provenance: supported. Targets: ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f.

Neon flagged shared 4EN4 provenance and numbering as minor interpretive limitations. Author residue 148 has an empty insertion code. The explicit SIFTS cross-reference fixes its position in O00764. UniProt's independent annotation cites 4EN4 among its supporting structures.

The wwPDB coordinates carry a CC0 dedication. The UniProt Consortium provides its annotation under CC BY 4.0. Credit for the SIFTS mapping belongs to PDBe and UniProt under the applicable EMBL-EBI and source terms. Repository access to the MetalPDB API leaves the redistribution rights for provider-specific assignments unresolved.

### Native selection, public control and production authorization

scope: supported. Targets: ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f.

The reviewed selection is the original native 2026_04 candidate. A different candidate rehearses the public single-feature control. The historical reference reuse changes the effective installed ID. The native approval register is empty at this revision.

## Findings

No findings recorded within this review's declared scope.

## Recommended Actions And Acceptance Checks

## Category Boundaries


## Evidence

| Evidence | Reference / locator | Support | Observation |
| --- | --- | --- | --- |
| neon-advisory | Antigravity Gemini 4 Neon advisory review, 2026-12-07; SHA-256 of the original machine-readable result, completed approximately 21:31:11 UTC, model gemini-4-neon-xhigh, effort xhigh. | supports | The independent reviewer accepted the public reference-site intersection and found the accession, residue and contact consistent. Its advisory verdict applies to the bounded structural claim. |
| native-selection | research/pdxk-promotion-preflight.md; PDXK identity table, native column. See also the identifier table in research/pdxk-4en4-site-canary.md. | supports | The selected 2026_04 candidate and its native resolution digest identify the reviewed proposal. The qualified evidence identifier is ug-evidence:72fba8beed277bd3df48073abb42ede3b6c92f568f937cce29622961967af456. The full resolved.jsonl has a separate SHA-256 of 12c850a59411a05c91a20487f7badfd577f07a3de259dca14bc0d56d45d98732. Reusing the sequence-identical installed 2026_03 reference yields effective candidate ug-742b8c46789a1e9fa610ff4e9d3560d0ad2afb2b66cb64d8a8c43d119dcf5896. The public UniProt control is a separate candidate. |
| structural-contact | https://files.rcsb.org/download/4EN4.cif; Revision 1.3, model 1, _struct_conn metalc3 and atom IDs 1169 and 4892 in the public-thr148 manifest. | supports | In the 2.15 Å X-ray structure of unmutated human PDXK in complex with ginkgotoxin and MgATP, the peptide carbonyl oxygen of author chain A Thr148 contacts sodium A402 at 2.433 Å. |
| sifts | https://ftp.ebi.ac.uk/pub/databases/msd/sifts/xml/4en4.xml.gz; Entry dated 2026-11-30, fetched 2026-12-06 UTC. The cross-reference is in data/grounding_snapshots/pdxk-4en4/public-thr148/manifest.json. | supports | SIFTS maps PDBe residue 148 and author A:148 THR to O00764 residue 148 T. |
| uniprot | https://www.uniprot.org/uniprotkb/O00764/entry; Archived O00764.json.gz from 2026_04, /features/9, /sequence and /organism/taxonId. | supports | The reviewed 312-residue human sequence has threonine at 148. Its sodium-binding feature spans exactly residue 148 and cites 4EN4 among its sources. |
| dismech | https://github.com/monarch-initiative/dismech/blob/b59041c85843a7bdde1591dbf31dd37608d4e714/kb/disorders/Neuropathy_Hereditary_Motor_And_Sensory_Type_VIc_With_Optic_Atrophy.yaml; MONDO:0032792, /genetic/0/variants/4. | supports | DisMech records human PDXK c.443C&gt;T p.Thr148Met as pathogenic, citing the Arora family report and the Subbotin review. |
| arora | https://doi.org/10.1007/s12098-025-05940-w; PMID:41483399, page 198, clinical letter describing the two siblings and parental genotypes. | supports | The affected proband was homozygous for p.Thr148Met, both parents were heterozygous, and the affected sibling carried the same variant. The letter reports clinical findings and family genotypes. |
| subbotin | https://pubmed.ncbi.nlm.nih.gov/41888341/; Abstract results and Figure 3 for the RNA experiment. Literature review for the previously reported p.Thr148Met family. | context_only | Subbotin et al. recount the previously reported PDXK allele. Their RNA experiment demonstrated a splice effect for c.826G&gt;C (p.Ala276Pro) in a different family. |
| gates | scripts/pdxk_registered_approvals.py; REGISTERED_APPROVALS and the Promotion boundary section of research/pdxk-promotion-preflight.md at the reviewed commit. | supports | The register is empty at the reviewed commit. Native approval requires a curator decision bound to the original row and its ledger digest. Production promotion requires owner authorization and source-rights clearance. |

## Limits And Additional Notes

- The family report and its later citation provide one family observation. The mutant's biochemical effect and the physiological metal identity require separate evidence.
- Scope is limited to the public evidence for Thr148. The native donor assignments, private receipt and human approval ledger lie outside this review.
- The two clinical publications provide no direct measurement of sodium binding by p.Thr148Met PDXK.
- The native source's redistribution terms require resolution before any public promotion of provider-derived assignments.
- Curator review of the original native row and explicit owner authorization remain open.
- Neon recorded moderate and minor interpretive limitations and an informational release observation. The assessments preserve each point. The reviewer identified no defect in the reference-site overlap.

## Complete Structured Record

The sibling review.yaml is authoritative.

```yaml
schema_version: 1.0.0
review_id: 20261207T213340Z-pdxk-thr148-reference-site-advisory
kind: record
repository: CultureBotAI/proteintraitsmech
title: PDXK Thr148Met and the reference sodium contact in 4EN4
started_at: '2026-12-07T21:25:39Z'
finished_at: '2026-12-07T21:33:40Z'
reviewer:
  identity: Antigravity Gemini 4 Neon (gemini-4-neon-xhigh), with source verification
    by Codex
  kind: agent
  independence: independent
  independence_basis: Neon assessed the supplied evidence packet in a separate read-only
    run at xhigh effort. It inspected the deposited contact and SIFTS extracts and
    relied on the packet for the clinical and native-source accounts. Codex checked
    the family letter, Subbotin study, DisMech entry, archived coordinates and UniProt
    annotation.
skill: ground-protein-example
completion: completed
verdict: pass_with_limitations
native_verdict: ACCEPT (advisory, reference-protein site intersection only)
scientific_review: true
summary: Human PDXK p.Thr148Met maps to a residue whose backbone carbonyl contacts
  sodium in the reference structure 4EN4. The family report supports the disease association.
  Neither it nor the second paper measured the allele's effect on sodium coordination.
  Neon accepted the reference-site overlap. The complete native site still awaits
  curator adjudication.
scope:
  description: Scientific evidence for a single human PDXK reference-site overlap
    at the pinned preflight revision.
  selection: The original native candidate in the preflight identity table for proteintraitsmech:METAL_BINDING_SITE.
  coverage: full
  population_size: 1
  reviewed_target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  exclusions:
  - target: Full MetalPDB assignment and provider receipt
    reason: This review covers the deposited Thr148 contact and its canonical position.
      Adjudication of the full native two-metal site requires direct inspection of
      the provider assignments and private receipt.
  - target: Independent clinical variant classification
    reason: The disease label is attributed to DisMech. This review assesses the structural
      overlap.
source:
  git_revision: ca9047cbbd53b5a42bd135f2ca4aa494459ab5dc
  state: git_commit
  inputs:
  - path: data/grounding_snapshots/pdxk-4en4/public-thr148/O00764.json.gz
    sha256: b0e95bbbde94390bef26854af57953ee44c8aa37d1f3ac742623d05088ec4de0
    role: context
  - path: data/grounding_snapshots/pdxk-4en4/public-thr148/README.md
    sha256: f1f388793fe2430072c3248ebd53753c3e0195474f7787eec8a1930760d03081
    role: context
  - path: data/grounding_snapshots/pdxk-4en4/public-thr148/manifest.json
    sha256: af92bd7ee7b7c35cbe41881a1d7f1677891fc7a04c374919b62bcdaacbe0e850
    role: context
  - path: data/traits/structure/metal_site/metal-binding-site.yaml
    sha256: 3f58424adb4b1c50bbcb82aa404210c1fb5af1af783b69de23cf8451e8274219
    role: context
  - path: docs/record-review-profile.md
    sha256: 06cec6693ded193231a378bba04e7c1ad3e295f88903ee8b7c30b3238daab9df
    role: context
  - path: research/pdxk-4en4-site-canary.md
    sha256: 1c5833c2affbd037cf3acd07d3f24dcce599205556677840b7f1df924859d60a
    role: context
  - path: research/pdxk-promotion-preflight.md
    sha256: 53d9d6a0d22e383fafbbf62cd78d2bbb57a4e0ced38e582496a52a3fdf505292
    role: target
  - path: schema/record_review.yaml
    sha256: 229baf9b69118a1fe318e4c31085c0820e4e3d1365e7b04d6ace451b7c35f9bb
    role: context
  - path: scripts/ground_uniprot_examples.py
    sha256: fbd83c81739d34e14e91870d33537584dc3c88a0420de280dcf660c45b0016a2
    role: context
  - path: scripts/pdxk_registered_approvals.py
    sha256: 0f0beba0e34877742bd2e237f4ae11e56b78dca1380859304b78d3e56145bbe3
    role: context
targets:
- target_id: ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  path: research/pdxk-promotion-preflight.md
  selector: PDXK identity table, Native MetalPDB column, Original 2026_04 candidate
    row
  label: Human PDXK reference metal-binding site at the position of p.Thr148Met
  kind: snapshot_row
  semantic_digest:
    algorithm: ground_uniprot_examples._resolution_digest
    sha256: 40a82fc12efc2d4a321eeee80e064f6ec254e894bc5b383022933e283c1576ac
    description: SHA-256 of the original native resolver row's canonical JSON after
      excluding resolution_digest and record_preimage. The canary operator notes report
      this digest.
  owner_paths:
  - repository: CultureBotAI/proteintraitsmech
    path: scripts/ground_uniprot_examples.py
    role: Resolver and registered promoter of qualified occurrences
checks:
- check_id: inspect
  name: Inspect the candidate identity and checksum-pinned inputs
  required: true
  status: passed
  exit_code: 0
  command: python scripts/record_review.py inspect --targets .temp/pdxk-advisory/targets.yaml
    --input research/pdxk-4en4-site-canary.md --input data/grounding_snapshots/pdxk-4en4/public-thr148/manifest.json
    --input data/grounding_snapshots/pdxk-4en4/public-thr148/O00764.json.gz --input
    data/grounding_snapshots/pdxk-4en4/public-thr148/README.md --input data/traits/structure/metal_site/metal-binding-site.yaml
    --input scripts/ground_uniprot_examples.py --input scripts/pdxk_registered_approvals.py
    --input docs/record-review-profile.md --input schema/record_review.yaml
  summary: The shared inspector bound the review target and nine context files to
    the preflight commit.
  target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  evidence_ids:
  - native-selection
  - structural-contact
  - uniprot
  - gates
evidence:
- evidence_id: neon-advisory
  kind: prior_review
  reference: Antigravity Gemini 4 Neon advisory review, 2026-12-07
  locator: SHA-256 of the original machine-readable result, completed approximately
    21:31:11 UTC, model gemini-4-neon-xhigh, effort xhigh.
  accessed_at: '2026-12-07T21:32:09Z'
  support: supports
  snapshot_sha256: dc17fe4b7bbc9f0c439b9279f907280adec96709c0e13cead1797d92894d18c6
  summary: The independent reviewer accepted the public reference-site intersection
    and found the accession, residue and contact consistent. Its advisory verdict
    applies to the bounded structural claim.
- evidence_id: native-selection
  kind: record_content
  reference: research/pdxk-promotion-preflight.md
  locator: PDXK identity table, native column. See also the identifier table in research/pdxk-4en4-site-canary.md.
  accessed_at: '2026-12-07T21:28:22Z'
  support: supports
  summary: The selected 2026_04 candidate and its native resolution digest identify
    the reviewed proposal. The qualified evidence identifier is ug-evidence:72fba8beed277bd3df48073abb42ede3b6c92f568f937cce29622961967af456.
    The full resolved.jsonl has a separate SHA-256 of 12c850a59411a05c91a20487f7badfd577f07a3de259dca14bc0d56d45d98732.
    Reusing the sequence-identical installed 2026_03 reference yields effective candidate
    ug-742b8c46789a1e9fa610ff4e9d3560d0ad2afb2b66cb64d8a8c43d119dcf5896. The public
    UniProt control is a separate candidate.
- evidence_id: structural-contact
  kind: primary_source
  reference: https://files.rcsb.org/download/4EN4.cif
  locator: Revision 1.3, model 1, _struct_conn metalc3 and atom IDs 1169 and 4892
    in the public-thr148 manifest.
  accessed_at: '2026-12-07T21:28:22Z'
  support: supports
  summary: In the 2.15 Å X-ray structure of unmutated human PDXK in complex with ginkgotoxin
    and MgATP, the peptide carbonyl oxygen of author chain A Thr148 contacts sodium
    A402 at 2.433 Å.
- evidence_id: sifts
  kind: database
  reference: https://ftp.ebi.ac.uk/pub/databases/msd/sifts/xml/4en4.xml.gz
  locator: Entry dated 2026-11-30, fetched 2026-12-06 UTC. The cross-reference is
    in data/grounding_snapshots/pdxk-4en4/public-thr148/manifest.json.
  accessed_at: '2026-12-07T21:28:22Z'
  support: supports
  summary: SIFTS maps PDBe residue 148 and author A:148 THR to O00764 residue 148
    T.
- evidence_id: uniprot
  kind: database
  reference: https://www.uniprot.org/uniprotkb/O00764/entry
  locator: Archived O00764.json.gz from 2026_04, /features/9, /sequence and /organism/taxonId.
  accessed_at: '2026-12-07T21:28:22Z'
  support: supports
  summary: The reviewed 312-residue human sequence has threonine at 148. Its sodium-binding
    feature spans exactly residue 148 and cites 4EN4 among its sources.
- evidence_id: dismech
  kind: record_content
  reference: https://github.com/monarch-initiative/dismech/blob/b59041c85843a7bdde1591dbf31dd37608d4e714/kb/disorders/Neuropathy_Hereditary_Motor_And_Sensory_Type_VIc_With_Optic_Atrophy.yaml
  locator: MONDO:0032792, /genetic/0/variants/4.
  accessed_at: '2026-12-07T21:28:22Z'
  support: supports
  summary: DisMech records human PDXK c.443C>T p.Thr148Met as pathogenic, citing the
    Arora family report and the Subbotin review.
- evidence_id: arora
  kind: primary_source
  reference: https://doi.org/10.1007/s12098-025-05940-w
  locator: PMID:41483399, page 198, clinical letter describing the two siblings and
    parental genotypes.
  accessed_at: '2026-12-07T21:28:22Z'
  support: supports
  summary: The affected proband was homozygous for p.Thr148Met, both parents were
    heterozygous, and the affected sibling carried the same variant. The letter reports
    clinical findings and family genotypes.
- evidence_id: subbotin
  kind: primary_source
  reference: https://pubmed.ncbi.nlm.nih.gov/41888341/
  locator: Abstract results and Figure 3 for the RNA experiment. Literature review
    for the previously reported p.Thr148Met family.
  accessed_at: '2026-12-07T21:28:22Z'
  support: context_only
  summary: Subbotin et al. recount the previously reported PDXK allele. Their RNA
    experiment demonstrated a splice effect for c.826G>C (p.Ala276Pro) in a different
    family.
- evidence_id: gates
  kind: record_content
  reference: scripts/pdxk_registered_approvals.py
  locator: REGISTERED_APPROVALS and the Promotion boundary section of research/pdxk-promotion-preflight.md
    at the reviewed commit.
  accessed_at: '2026-12-07T21:28:22Z'
  support: supports
  summary: The register is empty at the reviewed commit. Native approval requires
    a curator decision bound to the original row and its ledger digest. Production
    promotion requires owner authorization and source-rights clearance.
assessments:
- assessment_id: overlap
  area: grounding
  topic: Canonical position of the crystallographic sodium contact
  outcome: supported
  target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  evidence_ids:
  - structural-contact
  - sifts
  - uniprot
  - dismech
  - neon-advisory
  summary: The disease-associated substitution maps to the residue whose backbone
    carbonyl contacts sodium in reference PDXK. UniProt cites the same structure,
    so the database annotation and deposition share experimental evidence.
  dimensions:
  - name: accession
    value: UniProtKB:O00764
    definition: Canonical protein identifier
    evidence_ids:
    - uniprot
  - name: taxon
    value: NCBITaxon:9606
    definition: Human reference organism
    evidence_ids:
    - uniprot
  - name: release
    value: '2026_04'
    definition: Release at original candidate selection
    evidence_ids:
    - native-selection
    - uniprot
  - name: frame
    value: UNIPROT_CANONICAL
    definition: SIFTS residue mapping coordinate system
    evidence_ids:
    - sifts
  - name: tier
    value: B
    definition: Native structural grounding tier required by the SIFTS resolver in
      scripts/ground_uniprot_examples.py
    evidence_ids:
    - native-selection
- assessment_id: allele-effect
  area: evidence
  topic: Effect of p.Thr148Met on sodium coordination
  outcome: unknown
  target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  evidence_ids:
  - structural-contact
  - arora
  - subbotin
  - neon-advisory
  summary: Methionine retains the peptide carbonyl that contacts sodium in 4EN4. Whether
    its side chain alters local geometry, sodium affinity or kinase activity remains
    open in these sources.
  details: Neon rated the risk of interpreting clinical segregation as a biochemical
    mechanism moderate. Both clinical citations refer to the same Thr148Met family.
- assessment_id: source-scope
  area: provenance
  topic: Structural evidence shared across sources and author residue numbering
  outcome: supported
  target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  evidence_ids:
  - structural-contact
  - uniprot
  - sifts
  - native-selection
  - neon-advisory
  summary: Neon flagged shared 4EN4 provenance and numbering as minor interpretive
    limitations. Author residue 148 has an empty insertion code. The explicit SIFTS
    cross-reference fixes its position in O00764. UniProt's independent annotation
    cites 4EN4 among its supporting structures.
  details: The wwPDB coordinates carry a CC0 dedication. The UniProt Consortium provides
    its annotation under CC BY 4.0. Credit for the SIFTS mapping belongs to PDBe and
    UniProt under the applicable EMBL-EBI and source terms. Repository access to the
    MetalPDB API leaves the redistribution rights for provider-specific assignments
    unresolved.
- assessment_id: approval-state
  area: scope
  topic: Native selection, public control and production authorization
  outcome: supported
  target_ids:
  - ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f
  evidence_ids:
  - native-selection
  - gates
  - neon-advisory
  summary: The reviewed selection is the original native 2026_04 candidate. A different
    candidate rehearses the public single-feature control. The historical reference
    reuse changes the effective installed ID. The native approval register is empty
    at this revision.
findings: []
actions: []
limitations:
- The family report and its later citation provide one family observation. The mutant's
  biochemical effect and the physiological metal identity require separate evidence.
- Scope is limited to the public evidence for Thr148. The native donor assignments,
  private receipt and human approval ledger lie outside this review.
- The two clinical publications provide no direct measurement of sodium binding by
  p.Thr148Met PDXK.
- The native source's redistribution terms require resolution before any public promotion
  of provider-derived assignments.
- Curator review of the original native row and explicit owner authorization remain
  open.
notes:
- Neon recorded moderate and minor interpretive limitations and an informational release
  observation. The assessments preserve each point. The reviewer identified no defect
  in the reference-site overlap.
```
