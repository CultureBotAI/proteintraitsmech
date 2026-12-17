# Review of Cobalamin

- Review: 20261021T072442Z-cobalamin-kw-0846
- Repository: CultureBotAI/proteintraitsmech
- Started UTC: 2026-10-21T07:11:11Z
- Finished UTC: 2026-10-21T07:24:42Z
- Reviewer: Codex (unknown)
- Completion: completed
- Verdict: pass_with_limitations
- Scientific review: true

## Summary

The mixed cobalamin-cofactor, binding and transport identity, parent and synonym are supported. UniProt associates the keyword with GO:0031419. Exact equivalence remains provisional for the transport branch. Two minor findings qualify ancillary anemia and axial-coordination background.

## Scope And Provenance

Field-by-field scientific review of one complete ProteinTraitRecord.

Selection: Path-order position 10 in batch 003. Fresh main inventory has 429359 records; union with validated published batch-001 at b36c4b5ad6c1ee1f31f1cc8c4da5cad94651719d and batch-002 at 357a22ff037976ab142a6bf2267191b5f4a98d21 covers 20 record paths, leaving 429339 before this batch. Published branch coverage is not described as merged main. Snapshot-row context paths are excluded.
Coverage: full; 1 reviewed / 1 in the declared population.
Source: working_tree at Git base 6cbcac34bb17f44ea7516dd3308d890367014e2b.
Working-tree hashes do not imply those bytes were committed.

| Target | Path / selector | Kind | Label |
| --- | --- | --- | --- |
| UniProtKB-KW:KW-0846 | data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml | generated | Cobalamin |

## Validation

| Check | Status | Required | Targets | Result |
| --- | --- | --- | --- | --- |
| Closed schema | passed | True | UniProtKB-KW:KW-0846 | Single target validated in closed mode. |
| Closed schema and UniProt semantics | passed | True | UniProtKB-KW:KW-0846 | One shared invocation scanned all ten listed batch targets; target SHA256 matches before and after execution. Registry consistency is not protein qualification for this target. |
| Causal graph integrity | passed | True | UniProtKB-KW:KW-0846 | No graphs in target; no molecular-mechanism coverage is inferred. |
| Curation history validity | passed | True | UniProtKB-KW:KW-0846 | Full history gate; this review adds no history event. |
| Source identity and asserted references | passed | True | UniProtKB-KW:KW-0846 | Official UniProt resolves KW-0846 and asserted parent KW-0170. QuickGO resolves nonobsolete GO:0031419; the primary coordination study resolves to PMID:10563814 and DOI:10.1021/bi9914762. The NIH page supplies bounded medical-background evidence. |

## Scientific And Domain Assessments

### Ownership

ownership: supported. Targets: UniProtKB-KW:KW-0846.

The maintained UniProt keyword seeder owns future changes; this review does not modify emitted records.

### Provenance

provenance: supported. Targets: UniProtKB-KW:KW-0846.

Source identity and CC-BY 4.0 attribution are present. Current official source release is 2026_03; the original seed release is not claimed to be established.

### Completeness

completeness: supported. Targets: UniProtKB-KW:KW-0846.

This is a class record, with no instance sequence or specimen substituted for a trait. Optional motifs, structures, detection methods and canonical examples are not automatically required for this keyword.

### Graph

graph: not_applicable. Targets: UniProtKB-KW:KW-0846.

No causal_graphs or graph nodes occur in the target; no molecular mechanism or node-grounding coverage is claimed.

### Scope

scope: supported. Targets: UniProtKB-KW:KW-0846.

The record remains SEEDED. Review-bundle validation neither promotes scientific status nor qualifies any protein example.

### Identity

identity: supported. Targets: UniProtKB-KW:KW-0846.

The class explicitly includes cobalamin-dependent enzymes and nonenzymatic binders or transporters. Its identity must retain all these branches.

### Grounding

grounding: unknown. Targets: UniProtKB-KW:KW-0846.

UniProt associates KW-0846 with GO:0031419, which describes direct cobalamin binding. The keyword also includes transporters. Exact equivalence remains provisional until the membership rules are checked in both directions, including whether every qualifying transporter must bind cobalamin directly.

### Consistency

consistency: supported. Targets: UniProtKB-KW:KW-0846.

The immediate Cobalt parent resolves locally and upstream and explicitly includes this child. The broad cobalt-dependent parent does not require direct coordination of cobalt by every cobalamin-binding protein.

### Representation

representation: supported. Targets: UniProtKB-KW:KW-0846.

FUNCTION/binding capacity accommodates the explicitly stated cofactor-containing, binding and transport branches. No geometry, particular active site, localized sequence site or enzyme activity is encoded as a membership requirement.

### Nomenclature

nomenclature: supported. Targets: UniProtKB-KW:KW-0846.

The Vitamin B12 alias is source-supported in the protein keyword context and agrees with the inspected GO cobalamin-binding terminology.

### Evidence

evidence: concern. Targets: UniProtKB-KW:KW-0846.

The core class is supported, but two ancillary background generalizations need qualifications: pernicious anemia is not synonymous with every B12 deficiency, and intramolecular DMB ligation is not universal in protein-bound cofactor.

## Findings

### F1: Distinguish vitamin B12 deficiency from pernicious anemia

minor / open / confirmed; issue key: uniprot-keyword.KW-0846.pernicious-anemia-background.

The final sentence presents dietary deficiency or failure to absorb B12 as giving rise to pernicious anemia. NIH distinguishes general B12 deficiency from the intrinsic-factor-related cause called pernicious anemia. This is ancillary medical background, not a failure of the core protein-class identity.

### F2: Qualify solution versus protein-bound cobalamin coordination

minor / open / confirmed; issue key: uniprot-keyword.KW-0846.axial-coordination-background.

The chemical background states intramolecular dimethylbenzimidazole axial ligation without qualification. The primary abstract explicitly contrasts this solution/base-on geometry with base-off, protein-histidine ligation in methylmalonyl-CoA mutase, which the target itself names, and methionine synthase. The record does not encode this geometry as a membership rule, so this is a background wording defect.

## Recommended Actions And Acceptance Checks

### A1

Correct the background through a maintained definition correction consumed by scripts/seed_uniprot_keywords.py. Describe B12-deficiency anemia generally and identify pernicious anemia as a specific intrinsic-factor-related cause, or omit the unnecessary disease detail while preserving source provenance.

- Regenerated text does not equate dietary deficiency or generic malabsorption with pernicious anemia.
- Retain the enzyme, binder and transporter branches, the Cobalt parent and the GO association attributed to UniProt. Exact equivalence remains provisional.
- Run strict validation and review the corrected source-supported wording.

### A2

Qualify DMB ligation as the usual free/base-on coordination context and acknowledge protein-bound alternatives through the maintained definition correction. Preserve the broad cobalamin-associated protein identity and keep evidence for the distinction.

- The corrected prose does not require every protein-bound cobalamin to retain intramolecular DMB axial ligation.
- The named methylmalonyl-CoA mutase example remains compatible with its supported base-off/histidine-ligated cofactor.
- No enzyme-only category, geometry detector, protein example or mechanism graph is introduced without separate support; run strict validation.
- Verify the scope of the cobalt(III) wording independently of axial ligation. Retain a class-wide oxidation-state statement only if the evidence supports it. Otherwise qualify or omit that wording while preserving the keyword’s protein classes.

## Category Boundaries


## Evidence

| Evidence | Reference / locator | Support | Observation |
| --- | --- | --- | --- |
| record | data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml; Entire target YAML | supports | Complete record inspected: stable keyword identity, definition/source, FUNCTION axis, FUNC_BINDING_CAPACITY category, CLASS kind, SEEDED status, parent list, synonyms, xrefs and CC-BY 4.0 licence; optional representations, examples, citations and graphs are absent from this YAML. |
| schema | src/proteintraitsmech/schema/proteintraitsmech.yaml; ProteinTraitRecord, parent_traits, xrefs and FUNC_BINDING_CAPACITY | supports | FUNC_BINDING_CAPACITY is a protein-level ability to bind a ligand, distinct from localized sequence binding sites. parent_traits are broader classes; xrefs assert true source-direct equivalents. Optional examples and graphs are not mandatory for this class. |
| owner | scripts/seed_uniprot_keywords.py; route, immediate_parent, build_yaml, main | supports | Ligand keywords route to FUNC_BINDING_CAPACITY; definitions are copied; first immediate parent only is retained if seeded; untyped source aliases become EXACT_SYNONYM and source GO associations become xrefs. |
| licence | https://rest.uniprot.org/help/license; Inspected source response captured at the recorded UTC time | supports | UniProt permits copyrightable database content under Creative Commons Attribution 4.0; the record licence is compatible. |
| local-parent-1 | data/traits/function/binding_capacity/uniprot_keywords/cobalt-kw-0170.yaml; Entire local parent YAML | supports | Complete local parent record inspected for identifier, class, definition and broader-parent chain. |
| keyword | https://rest.uniprot.org/keywords/KW-0846.json; Complete keyword JSON and X-UniProt-Release response header | supports | UniProt 2026_03 resolves Cobalamin KW-0846 and reproduces the complete local definition. It explicitly includes cofactor-containing enzymes, cobalamin binders and transporters; it supplies the Vitamin B12 synonym, Cobalt parent and GO:0031419 association. |
| parent | https://rest.uniprot.org/keywords/KW-0170.json; Inspected source response captured at the recorded UTC time | supports | Cobalt KW-0170 resolves and covers cobalt-binding or cobalt-dependent proteins; it explicitly lists Cobalamin as a child. |
| go | https://www.ebi.ac.uk/QuickGO/services/ontology/go/terms/GO:0031419; Inspected source response captured at the recorded UTC time | supports | GO:0031419 is nonobsolete cobalamin binding, identifies a cobalt-containing corrin nucleus and has vitamin B12 binding as an exact synonym. This supports the direct-binding branch of the keyword. |
| anemia | https://www.nhlbi.nih.gov/health/anemia/vitamin-b12-deficiency-anemia; What is vitamin B12-deficiency anemia; What causes vitamin B12-deficiency anemia; page last updated March 24, 2022 | supports | The NIH NHLBI page distinguishes general vitamin B12 deficiency from pernicious anemia. Its causes section links pernicious anemia specifically to absent intrinsic factor, while dietary insufficiency and several other absorption problems can cause B12 deficiency. |
| coordination | https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A10563814+AND+SRC%3AMED&amp;format=json&amp;resultType=core; Complete Europe PMC indexed primary abstract, especially the solution versus enzyme-active-site contrast | supports | Chowdhury and Banerjee (1999), PMID:10563814, DOI:10.1021/bi9914762, explicitly distinguish solution alkylcobalamin base-on coordination from protein-bound base-off/histidine-ligated cofactor in methylmalonyl-CoA mutase and methionine synthase. The complete indexed abstract was inspected; full paper access was not claimed. |
| validation-1 | just validate data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml; Executed 2026-10-21T07:23:27Z through 2026-10-21T07:23:28Z; exit 0 | supports | === validate-strict summary ===<br>  files scanned:      1<br>  files with ERROR:   0<br>  total ERROR rows:   0<br>  TSV:                reports/instance_validation_failures.tsv |
| validation-2 | just validate-all data/traits/function/binding_capacity/uniprot_keywords/calcium-phospholipid-binding-kw-0111.yaml data/traits/function/binding_capacity/uniprot_keywords/camp-binding-kw-0116.yaml data/traits/function/binding_capacity/uniprot_keywords/camp-kw-0114.yaml data/traits/function/binding_capacity/uniprot_keywords/cgmp-binding-kw-0142.yaml data/traits/function/binding_capacity/uniprot_keywords/cgmp-kw-0140.yaml data/traits/function/binding_capacity/uniprot_keywords/chitin-binding-kw-0147.yaml data/traits/function/binding_capacity/uniprot_keywords/chloride-kw-0868.yaml data/traits/function/binding_capacity/uniprot_keywords/chlorophyll-kw-0148.yaml data/traits/function/binding_capacity/uniprot_keywords/chromophore-kw-0157.yaml data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml; Executed 2026-10-21T07:11:35Z through 2026-10-21T07:13:12Z; exit 0 | supports | === validate-strict summary ===<br>  files scanned:      10<br>  files with ERROR:   0<br>  total ERROR rows:   0<br>  TSV:                reports/instance_validation_failures.tsv<br>files scanned: 10<br>registry proteins: 12700<br>source evidence objects: 21048<br>qualified record bindings: 21048<br>UniProt membership objects: 431<br>hierarchy records: 0<br>semantic findings: 0<br>TSV: /private/tmp/ptm-record-reviews-20261021/repo/reports/uniprot-grounding/validation.tsv |
| validation-3 | just audit-graphs data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml; Executed 2026-10-21T07:23:28Z through 2026-10-21T07:23:28Z; exit 0 | supports | causal-graph audit: 0 records, 0 graphs, 0 nodes, 0 edges &#124; grounded nodes 0/0, snippet-cited edges 0/0 &#124; 0 errors, 0 warnings |
| validation-4 | just validate-history; Executed 2026-10-21T07:13:12Z through 2026-10-21T07:13:13Z; exit 0 | supports | No issues found |

## Limits And Additional Notes

- The original keywlist release used in the July seed is not recoverable from this record. Current API release 2026_03 is a comparison snapshot, not an asserted historical seed release.
- External responses were inspected and SHA256-captured in session scratch; the bundle retains URLs, access times, digests and bounded observations, not full response bodies.
- This is one record review, not a source-wide audit. No examples or mechanisms are qualified. iModulonDB is not applicable to this generic ligand class without a gene, organism or expression dataset.
- The 1999 coordination study was inspected as its complete indexed abstract, not full text. It establishes specific protein-bound alternatives rather than a universal replacement geometry for all cobalamin proteins.
- No prevalence estimate for dietary versus absorption causes of B12 deficiency was verified. The review qualifies terminology, not patient care, and does not qualify any disease association, protein instance or mechanism graph.

## Complete Structured Record

The sibling review.yaml is authoritative.

```yaml
schema_version: 1.0.0
review_id: 20261021T072442Z-cobalamin-kw-0846
kind: record
repository: CultureBotAI/proteintraitsmech
title: Review of Cobalamin
started_at: '2026-10-21T07:11:11Z'
finished_at: '2026-10-21T07:24:42Z'
reviewer:
  identity: Codex
  kind: agent
  independence: unknown
  independence_basis: Unchanged target bytes assessed against inspected primary sources
    and repository rules, with independent source-acquisition and scope checks. Prior
    authorship independence is not established; this is not human sign-off.
skill: .claude/skills/review-yaml-record/SKILL.md
completion: completed
verdict: pass_with_limitations
scientific_review: true
summary: The mixed cobalamin-cofactor, binding and transport identity, parent and
  synonym are supported. UniProt associates the keyword with GO:0031419. Exact equivalence
  remains provisional for the transport branch. Two minor findings qualify ancillary
  anemia and axial-coordination background.
source:
  git_revision: 6cbcac34bb17f44ea7516dd3308d890367014e2b
  state: working_tree
  inputs:
  - path: .claude/skills/curate-yaml-record/references/review-checklist.md
    sha256: 59f39fad3e6447e7be30da72667befd3d2e383b68bea5f497952f2ab080da90d
    role: context
  - path: .claude/skills/review-yaml-record/SKILL.md
    sha256: ac1094d8aef512845dbe56ee041e62e62aeeed32326578ff3f7dd8455495f303
    role: context
  - path: CLAUDE.md
    sha256: 0fe3358571b7e3fc0016a94bd514719202ddfb6b8ea020df4431348ed518bc42
    role: context
  - path: LICENSE
    sha256: d920683ada4ab4646467cbe49944e08172d8f10c92ce3e631d6f3460b4b40a52
    role: context
  - path: LICENSE-DATA
    sha256: 9e5f1b3c610b9c2da5c313bf81d577a7d1acec686bdb0384edefa6df0f90cd94
    role: context
  - path: conf/record_review.yaml
    sha256: d3fd2e272546bf2505ded4ef86f7340753c4e422c691bd69f8e79f577b2c5f59
    role: context
  - path: data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml
    sha256: 809fe09ceba80745f2b8afca81b8c419f13a7ec8a43fc0d1f83a1dafc1b5fd6c
    role: target
  - path: data/traits/function/binding_capacity/uniprot_keywords/cobalt-kw-0170.yaml
    sha256: 8632c439ee75195d92baebd65d589733d111968eab3d20865a6afd46e79f2100
    role: context
  - path: docs/fetch-migration.md
    sha256: 11718531ccc1346002cfafbe62e8cfdc3859271ded178c34a17e26dabc70b55c
    role: context
  - path: docs/record-review-profile.md
    sha256: 06cec6693ded193231a378bba04e7c1ad3e295f88903ee8b7c30b3238daab9df
    role: context
  - path: docs/record-reviews.md
    sha256: 452a19ab688276747b7c4308523a14d4d99c1c39ef6909ae8a90b85b7a9b3e9b
    role: context
  - path: download.yaml
    sha256: 63a62092f919dc534d7b5d9087ada35dea39ed88579f3fd281f8f0ffe6ef4417
    role: context
  - path: history/README.md
    sha256: db3db1da49f08244c863689856f31bc764aadb6e629b25aff45b3b4598dbef2c
    role: context
  - path: justfile
    sha256: 090b16ab565dbc137f589ab913e57efac5cb37bb7511547391267ba6ea96dd5b
    role: context
  - path: schema/record_review.yaml
    sha256: 229baf9b69118a1fe318e4c31085c0820e4e3d1365e7b04d6ace451b7c35f9bb
    role: context
  - path: scripts/build_docs_index.py
    sha256: 926f593f6d3c81b16ff72148f1777d0b6d81cabe5fe806f4667c5745f28bb818
    role: context
  - path: scripts/seed_uniprot_keywords.py
    sha256: 8b21fb8f61aea278c593f5afd22f0d137f159d66a75dad1067cc8eca44def576
    role: context
  - path: src/proteintraitsmech/schema/proteintraitsmech.yaml
    sha256: 7d29139f696497dffa018b8d68b3f72d4e1adbadd4f67f7904ddbb4b12275418
    role: context
scope:
  description: Field-by-field scientific review of one complete ProteinTraitRecord.
  selection: Path-order position 10 in batch 003. Fresh main inventory has 429359
    records; union with validated published batch-001 at b36c4b5ad6c1ee1f31f1cc8c4da5cad94651719d
    and batch-002 at 357a22ff037976ab142a6bf2267191b5f4a98d21 covers 20 record paths,
    leaving 429339 before this batch. Published branch coverage is not described as
    merged main. Snapshot-row context paths are excluded.
  coverage: full
  population_size: 1
  reviewed_target_ids:
  - UniProtKB-KW:KW-0846
targets:
- kind: generated
  label: Cobalamin
  owner_paths:
  - path: scripts/seed_uniprot_keywords.py
    repository: CultureBotAI/proteintraitsmech
    role: Maintained source parser, category routing, parent selection and YAML emitter
  path: data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml
  record_class: ProteinTraitRecord
  target_id: UniProtKB-KW:KW-0846
checks:
- check_id: gate-1
  name: Closed schema
  command: just validate data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml
  exit_code: 0
  status: passed
  required: true
  summary: Single target validated in closed mode.
  target_ids:
  - UniProtKB-KW:KW-0846
  evidence_ids:
  - validation-1
- check_id: gate-2
  name: Closed schema and UniProt semantics
  command: just validate-all data/traits/function/binding_capacity/uniprot_keywords/calcium-phospholipid-binding-kw-0111.yaml
    data/traits/function/binding_capacity/uniprot_keywords/camp-binding-kw-0116.yaml
    data/traits/function/binding_capacity/uniprot_keywords/camp-kw-0114.yaml data/traits/function/binding_capacity/uniprot_keywords/cgmp-binding-kw-0142.yaml
    data/traits/function/binding_capacity/uniprot_keywords/cgmp-kw-0140.yaml data/traits/function/binding_capacity/uniprot_keywords/chitin-binding-kw-0147.yaml
    data/traits/function/binding_capacity/uniprot_keywords/chloride-kw-0868.yaml data/traits/function/binding_capacity/uniprot_keywords/chlorophyll-kw-0148.yaml
    data/traits/function/binding_capacity/uniprot_keywords/chromophore-kw-0157.yaml
    data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml
  exit_code: 0
  status: passed
  required: true
  summary: One shared invocation scanned all ten listed batch targets; target SHA256
    matches before and after execution. Registry consistency is not protein qualification
    for this target.
  target_ids:
  - UniProtKB-KW:KW-0846
  evidence_ids:
  - validation-2
- check_id: gate-3
  name: Causal graph integrity
  command: just audit-graphs data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml
  exit_code: 0
  status: passed
  required: true
  summary: No graphs in target; no molecular-mechanism coverage is inferred.
  target_ids:
  - UniProtKB-KW:KW-0846
  evidence_ids:
  - validation-3
- check_id: gate-4
  name: Curation history validity
  command: just validate-history
  exit_code: 0
  status: passed
  required: true
  summary: Full history gate; this review adds no history event.
  target_ids:
  - UniProtKB-KW:KW-0846
  evidence_ids:
  - validation-4
- check_id: source-resolution
  name: Source identity and asserted references
  status: passed
  required: true
  summary: Official UniProt resolves KW-0846 and asserted parent KW-0170. QuickGO
    resolves nonobsolete GO:0031419; the primary coordination study resolves to PMID:10563814
    and DOI:10.1021/bi9914762. The NIH page supplies bounded medical-background evidence.
  target_ids:
  - UniProtKB-KW:KW-0846
  evidence_ids:
  - keyword
  - parent
  - go
  - anemia
  - coordination
evidence:
- evidence_id: record
  kind: record_content
  reference: data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml
  locator: Entire target YAML
  accessed_at: '2026-10-21T07:11:11Z'
  snapshot_sha256: 809fe09ceba80745f2b8afca81b8c419f13a7ec8a43fc0d1f83a1dafc1b5fd6c
  support: supports
  summary: 'Complete record inspected: stable keyword identity, definition/source,
    FUNCTION axis, FUNC_BINDING_CAPACITY category, CLASS kind, SEEDED status, parent
    list, synonyms, xrefs and CC-BY 4.0 licence; optional representations, examples,
    citations and graphs are absent from this YAML.'
- evidence_id: schema
  kind: record_content
  reference: src/proteintraitsmech/schema/proteintraitsmech.yaml
  locator: ProteinTraitRecord, parent_traits, xrefs and FUNC_BINDING_CAPACITY
  accessed_at: '2026-10-21T07:11:11Z'
  snapshot_sha256: 7d29139f696497dffa018b8d68b3f72d4e1adbadd4f67f7904ddbb4b12275418
  support: supports
  summary: FUNC_BINDING_CAPACITY is a protein-level ability to bind a ligand, distinct
    from localized sequence binding sites. parent_traits are broader classes; xrefs
    assert true source-direct equivalents. Optional examples and graphs are not mandatory
    for this class.
- evidence_id: owner
  kind: record_content
  reference: scripts/seed_uniprot_keywords.py
  locator: route, immediate_parent, build_yaml, main
  accessed_at: '2026-10-21T07:11:11Z'
  snapshot_sha256: 8b21fb8f61aea278c593f5afd22f0d137f159d66a75dad1067cc8eca44def576
  support: supports
  summary: Ligand keywords route to FUNC_BINDING_CAPACITY; definitions are copied;
    first immediate parent only is retained if seeded; untyped source aliases become
    EXACT_SYNONYM and source GO associations become xrefs.
- evidence_id: licence
  kind: authority
  reference: https://rest.uniprot.org/help/license
  accessed_at: '2026-10-21T06:55:09.358488Z'
  snapshot_sha256: 5960c22bf17f22286504b927dbb3ca41713c571ed91a10fe7a88ddd964b416ce
  support: supports
  locator: Inspected source response captured at the recorded UTC time
  summary: UniProt permits copyrightable database content under Creative Commons Attribution
    4.0; the record licence is compatible.
- evidence_id: local-parent-1
  kind: record_content
  reference: data/traits/function/binding_capacity/uniprot_keywords/cobalt-kw-0170.yaml
  locator: Entire local parent YAML
  accessed_at: '2026-10-21T07:11:11Z'
  snapshot_sha256: 8632c439ee75195d92baebd65d589733d111968eab3d20865a6afd46e79f2100
  support: supports
  summary: Complete local parent record inspected for identifier, class, definition
    and broader-parent chain.
- evidence_id: keyword
  kind: database
  reference: https://rest.uniprot.org/keywords/KW-0846.json
  accessed_at: '2026-10-21T07:11:07.422213Z'
  snapshot_sha256: 448fd5d3dde555e9647f6cd77cbd66a48100b805ed565cdcf127e7b2c1dcc9a7
  support: supports
  locator: Complete keyword JSON and X-UniProt-Release response header
  summary: UniProt 2026_03 resolves Cobalamin KW-0846 and reproduces the complete
    local definition. It explicitly includes cofactor-containing enzymes, cobalamin
    binders and transporters; it supplies the Vitamin B12 synonym, Cobalt parent and
    GO:0031419 association.
- evidence_id: parent
  kind: database
  reference: https://rest.uniprot.org/keywords/KW-0170.json
  accessed_at: '2026-10-21T07:11:54.293932Z'
  snapshot_sha256: eedc9cba22af74d0da09b2a1bd11efa13f5a34dc78e6ac8b32e1e13a332f6180
  support: supports
  locator: Inspected source response captured at the recorded UTC time
  summary: Cobalt KW-0170 resolves and covers cobalt-binding or cobalt-dependent proteins;
    it explicitly lists Cobalamin as a child.
- evidence_id: go
  kind: database
  reference: https://www.ebi.ac.uk/QuickGO/services/ontology/go/terms/GO:0031419
  accessed_at: '2026-10-21T07:11:54.284946Z'
  snapshot_sha256: f21708274543ed46f27f6083c6508e0d94e40ed9a5a7fb8062de1eda0e4dd80b
  support: supports
  locator: Inspected source response captured at the recorded UTC time
  summary: GO:0031419 is nonobsolete cobalamin binding, identifies a cobalt-containing
    corrin nucleus and has vitamin B12 binding as an exact synonym. This supports
    the direct-binding branch of the keyword.
- evidence_id: anemia
  kind: authority
  reference: https://www.nhlbi.nih.gov/health/anemia/vitamin-b12-deficiency-anemia
  accessed_at: '2026-10-21T07:11:54.894713Z'
  snapshot_sha256: 679864df5ca971de05104f9567878d59ec382d1164ce62a14ba718b36b2b7d54
  support: supports
  locator: What is vitamin B12-deficiency anemia; What causes vitamin B12-deficiency
    anemia; page last updated March 24, 2022
  summary: The NIH NHLBI page distinguishes general vitamin B12 deficiency from pernicious
    anemia. Its causes section links pernicious anemia specifically to absent intrinsic
    factor, while dietary insufficiency and several other absorption problems can
    cause B12 deficiency.
- evidence_id: coordination
  kind: primary_source
  reference: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A10563814+AND+SRC%3AMED&format=json&resultType=core
  accessed_at: '2026-10-21T07:14:04.641315Z'
  snapshot_sha256: 6c46bf637a2fd8bbf8e55abf0574e6d6c0276d15992c077114649cadcbf956aa
  support: supports
  locator: Complete Europe PMC indexed primary abstract, especially the solution versus
    enzyme-active-site contrast
  summary: Chowdhury and Banerjee (1999), PMID:10563814, DOI:10.1021/bi9914762, explicitly
    distinguish solution alkylcobalamin base-on coordination from protein-bound base-off/histidine-ligated
    cofactor in methylmalonyl-CoA mutase and methionine synthase. The complete indexed
    abstract was inspected; full paper access was not claimed.
- evidence_id: validation-1
  kind: validation
  reference: just validate data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml
  locator: Executed 2026-10-21T07:23:27Z through 2026-10-21T07:23:28Z; exit 0
  accessed_at: '2026-10-21T07:23:28Z'
  support: supports
  summary: "=== validate-strict summary ===\n  files scanned:      1\n  files with\
    \ ERROR:   0\n  total ERROR rows:   0\n  TSV:                reports/instance_validation_failures.tsv"
- evidence_id: validation-2
  kind: validation
  reference: just validate-all data/traits/function/binding_capacity/uniprot_keywords/calcium-phospholipid-binding-kw-0111.yaml
    data/traits/function/binding_capacity/uniprot_keywords/camp-binding-kw-0116.yaml
    data/traits/function/binding_capacity/uniprot_keywords/camp-kw-0114.yaml data/traits/function/binding_capacity/uniprot_keywords/cgmp-binding-kw-0142.yaml
    data/traits/function/binding_capacity/uniprot_keywords/cgmp-kw-0140.yaml data/traits/function/binding_capacity/uniprot_keywords/chitin-binding-kw-0147.yaml
    data/traits/function/binding_capacity/uniprot_keywords/chloride-kw-0868.yaml data/traits/function/binding_capacity/uniprot_keywords/chlorophyll-kw-0148.yaml
    data/traits/function/binding_capacity/uniprot_keywords/chromophore-kw-0157.yaml
    data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml
  locator: Executed 2026-10-21T07:11:35Z through 2026-10-21T07:13:12Z; exit 0
  accessed_at: '2026-10-21T07:13:12Z'
  support: supports
  summary: "=== validate-strict summary ===\n  files scanned:      10\n  files with\
    \ ERROR:   0\n  total ERROR rows:   0\n  TSV:                reports/instance_validation_failures.tsv\n\
    files scanned: 10\nregistry proteins: 12700\nsource evidence objects: 21048\n\
    qualified record bindings: 21048\nUniProt membership objects: 431\nhierarchy records:\
    \ 0\nsemantic findings: 0\nTSV: /private/tmp/ptm-record-reviews-20261021/repo/reports/uniprot-grounding/validation.tsv"
- evidence_id: validation-3
  kind: validation
  reference: just audit-graphs data/traits/function/binding_capacity/uniprot_keywords/cobalamin-kw-0846.yaml
  locator: Executed 2026-10-21T07:23:28Z through 2026-10-21T07:23:28Z; exit 0
  accessed_at: '2026-10-21T07:23:28Z'
  support: supports
  summary: 'causal-graph audit: 0 records, 0 graphs, 0 nodes, 0 edges | grounded nodes
    0/0, snippet-cited edges 0/0 | 0 errors, 0 warnings'
- evidence_id: validation-4
  kind: validation
  reference: just validate-history
  locator: Executed 2026-10-21T07:13:12Z through 2026-10-21T07:13:13Z; exit 0
  accessed_at: '2026-10-21T07:13:13Z'
  support: supports
  summary: No issues found
assessments:
- area: ownership
  outcome: supported
  summary: The maintained UniProt keyword seeder owns future changes; this review
    does not modify emitted records.
  evidence_ids:
  - owner
  target_ids:
  - UniProtKB-KW:KW-0846
  assessment_id: assessment-1
  topic: Ownership
- area: provenance
  outcome: supported
  summary: Source identity and CC-BY 4.0 attribution are present. Current official
    source release is 2026_03; the original seed release is not claimed to be established.
  evidence_ids:
  - record
  - licence
  - keyword
  target_ids:
  - UniProtKB-KW:KW-0846
  assessment_id: assessment-2
  topic: Provenance
- area: completeness
  outcome: supported
  summary: This is a class record, with no instance sequence or specimen substituted
    for a trait. Optional motifs, structures, detection methods and canonical examples
    are not automatically required for this keyword.
  evidence_ids:
  - record
  - schema
  target_ids:
  - UniProtKB-KW:KW-0846
  assessment_id: assessment-3
  topic: Completeness
- area: graph
  outcome: not_applicable
  summary: No causal_graphs or graph nodes occur in the target; no molecular mechanism
    or node-grounding coverage is claimed.
  evidence_ids:
  - record
  target_ids:
  - UniProtKB-KW:KW-0846
  assessment_id: assessment-4
  topic: Graph
- area: scope
  outcome: supported
  summary: The record remains SEEDED. Review-bundle validation neither promotes scientific
    status nor qualifies any protein example.
  evidence_ids:
  - record
  target_ids:
  - UniProtKB-KW:KW-0846
  assessment_id: assessment-5
  topic: Scope
- area: identity
  outcome: supported
  summary: The class explicitly includes cobalamin-dependent enzymes and nonenzymatic
    binders or transporters. Its identity must retain all these branches.
  evidence_ids:
  - record
  - keyword
  target_ids:
  - UniProtKB-KW:KW-0846
  assessment_id: assessment-6
  topic: Identity
- area: grounding
  outcome: unknown
  summary: UniProt associates KW-0846 with GO:0031419, which describes direct cobalamin
    binding. The keyword also includes transporters. Exact equivalence remains provisional
    until the membership rules are checked in both directions, including whether every
    qualifying transporter must bind cobalamin directly.
  evidence_ids:
  - record
  - keyword
  - go
  target_ids:
  - UniProtKB-KW:KW-0846
  assessment_id: assessment-7
  topic: Grounding
- area: consistency
  outcome: supported
  summary: The immediate Cobalt parent resolves locally and upstream and explicitly
    includes this child. The broad cobalt-dependent parent does not require direct
    coordination of cobalt by every cobalamin-binding protein.
  evidence_ids:
  - record
  - keyword
  - parent
  - local-parent-1
  target_ids:
  - UniProtKB-KW:KW-0846
  assessment_id: assessment-8
  topic: Consistency
- area: representation
  outcome: supported
  summary: FUNCTION/binding capacity accommodates the explicitly stated cofactor-containing,
    binding and transport branches. No geometry, particular active site, localized
    sequence site or enzyme activity is encoded as a membership requirement.
  evidence_ids:
  - record
  - schema
  - keyword
  target_ids:
  - UniProtKB-KW:KW-0846
  assessment_id: assessment-9
  topic: Representation
- area: nomenclature
  outcome: supported
  summary: The Vitamin B12 alias is source-supported in the protein keyword context
    and agrees with the inspected GO cobalamin-binding terminology.
  evidence_ids:
  - record
  - keyword
  - go
  target_ids:
  - UniProtKB-KW:KW-0846
  assessment_id: assessment-10
  topic: Nomenclature
- area: evidence
  outcome: concern
  summary: 'The core class is supported, but two ancillary background generalizations
    need qualifications: pernicious anemia is not synonymous with every B12 deficiency,
    and intramolecular DMB ligation is not universal in protein-bound cofactor.'
  evidence_ids:
  - record
  - keyword
  - anemia
  - coordination
  target_ids:
  - UniProtKB-KW:KW-0846
  assessment_id: assessment-11
  topic: Evidence
findings:
- issue_key: uniprot-keyword.KW-0846.pernicious-anemia-background
  category: scope
  severity: minor
  title: Distinguish vitamin B12 deficiency from pernicious anemia
  description: The final sentence presents dietary deficiency or failure to absorb
    B12 as giving rise to pernicious anemia. NIH distinguishes general B12 deficiency
    from the intrinsic-factor-related cause called pernicious anemia. This is ancillary
    medical background, not a failure of the core protein-class identity.
  evidence_ids:
  - record
  - keyword
  - anemia
  finding_id: F1
  status: open
  target_ids:
  - UniProtKB-KW:KW-0846
  owner_paths:
  - path: scripts/seed_uniprot_keywords.py
    repository: CultureBotAI/proteintraitsmech
    role: Maintained source parser, category routing, parent selection and YAML emitter
  certainty: confirmed
  rule_id: ProteinTraitRecord field checklist
  native_severity: minor
  normalization_reason: The core identity is intact; bounded wording, hierarchy completeness
    or interpretation needs follow-up.
- issue_key: uniprot-keyword.KW-0846.axial-coordination-background
  category: scope
  severity: minor
  title: Qualify solution versus protein-bound cobalamin coordination
  description: The chemical background states intramolecular dimethylbenzimidazole
    axial ligation without qualification. The primary abstract explicitly contrasts
    this solution/base-on geometry with base-off, protein-histidine ligation in methylmalonyl-CoA
    mutase, which the target itself names, and methionine synthase. The record does
    not encode this geometry as a membership rule, so this is a background wording
    defect.
  evidence_ids:
  - record
  - keyword
  - coordination
  finding_id: F2
  status: open
  target_ids:
  - UniProtKB-KW:KW-0846
  owner_paths:
  - path: scripts/seed_uniprot_keywords.py
    repository: CultureBotAI/proteintraitsmech
    role: Maintained source parser, category routing, parent selection and YAML emitter
  certainty: confirmed
  rule_id: ProteinTraitRecord field checklist
  native_severity: minor
  normalization_reason: The core identity is intact; bounded wording, hierarchy completeness
    or interpretation needs follow-up.
actions:
- action_id: A1
  description: Correct the background through a maintained definition correction consumed
    by scripts/seed_uniprot_keywords.py. Describe B12-deficiency anemia generally
    and identify pernicious anemia as a specific intrinsic-factor-related cause, or
    omit the unnecessary disease detail while preserving source provenance.
  finding_ids:
  - F1
  target_ids:
  - UniProtKB-KW:KW-0846
  owner_paths:
  - path: scripts/seed_uniprot_keywords.py
    repository: CultureBotAI/proteintraitsmech
    role: Maintained source parser, category routing, parent selection and YAML emitter
  acceptance_checks:
  - Regenerated text does not equate dietary deficiency or generic malabsorption with
    pernicious anemia.
  - Retain the enzyme, binder and transporter branches, the Cobalt parent and the
    GO association attributed to UniProt. Exact equivalence remains provisional.
  - Run strict validation and review the corrected source-supported wording.
- action_id: A2
  description: Qualify DMB ligation as the usual free/base-on coordination context
    and acknowledge protein-bound alternatives through the maintained definition correction.
    Preserve the broad cobalamin-associated protein identity and keep evidence for
    the distinction.
  finding_ids:
  - F2
  target_ids:
  - UniProtKB-KW:KW-0846
  owner_paths:
  - path: scripts/seed_uniprot_keywords.py
    repository: CultureBotAI/proteintraitsmech
    role: Maintained source parser, category routing, parent selection and YAML emitter
  acceptance_checks:
  - The corrected prose does not require every protein-bound cobalamin to retain intramolecular
    DMB axial ligation.
  - The named methylmalonyl-CoA mutase example remains compatible with its supported
    base-off/histidine-ligated cofactor.
  - No enzyme-only category, geometry detector, protein example or mechanism graph
    is introduced without separate support; run strict validation.
  - Verify the scope of the cobalt(III) wording independently of axial ligation. Retain
    a class-wide oxidation-state statement only if the evidence supports it. Otherwise
    qualify or omit that wording while preserving the keyword’s protein classes.
limitations:
- The original keywlist release used in the July seed is not recoverable from this
  record. Current API release 2026_03 is a comparison snapshot, not an asserted historical
  seed release.
- External responses were inspected and SHA256-captured in session scratch; the bundle
  retains URLs, access times, digests and bounded observations, not full response
  bodies.
- This is one record review, not a source-wide audit. No examples or mechanisms are
  qualified. iModulonDB is not applicable to this generic ligand class without a gene,
  organism or expression dataset.
- The 1999 coordination study was inspected as its complete indexed abstract, not
  full text. It establishes specific protein-bound alternatives rather than a universal
  replacement geometry for all cobalamin proteins.
- No prevalence estimate for dietary versus absorption causes of B12 deficiency was
  verified. The review qualifies terminology, not patient care, and does not qualify
  any disease association, protein instance or mechanism graph.
tags:
- unreviewed-path-order
- batch-003
- uniprot-keywords
```
