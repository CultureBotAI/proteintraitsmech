# Reproducible review of the disulfide assignment in recombinant velmanase alfa

- Review: 20261212T042203Z-man2b1-velmanase-alfa-disulfide-replay
- Repository: CultureBotAI/proteintraitsmech
- Started UTC: 2026-12-12T04:21:21Z
- Finished UTC: 2026-12-12T04:22:03Z
- Reviewer: OpenAI Codex AI evidence reviewer (independent)
- Completion: completed
- Verdict: pass_with_limitations
- Scientific review: true

## Summary

WHO lists a disulfide from Cys219 to Cys224 in mature velmanase alfa produced in Chinese hamster ovary cells. The complete mature sequence matches residues 50–1011 of the human MAN2B1 precursor, placing the endpoints at Cys268 and Cys273. This observation recommends the staged product-specific example for curator approval.

## Scope And Provenance

One product-specific MAN2B1 disulfide candidate and its reference data at the merged Git revision 9417f9784445fd6683823daeadc3565e34161644.

Selection: The candidate object in the MAN2B1 product evidence packet merged in PR 1548.
Coverage: full; 1 reviewed / 1 in the declared population.
Source: git_commit at Git base 9417f9784445fd6683823daeadc3565e34161644.
Working-tree hashes do not imply those bytes were committed.

| Target | Path / selector | Kind | Label |
| --- | --- | --- | --- |
| ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108 | data/curation/man2b1_disulfide_candidate.json # $.candidate | snapshot_row | Disulfide between Cys219 and Cys224 in mature velmanase alfa |

## Validation

| Check | Status | Required | Targets | Result |
| --- | --- | --- | --- | --- |
| Bind the selected candidate and context to the reviewed revision | passed | True | ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108 | The inspector captured the candidate and seven context files, including the retained protein registry. |
| Verify all eight inspected files against the historical main revision | passed | True | ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108 | All eight checked-in inputs were byte-identical to the historical tree. The source manifest uses the original main commit. |
| Verify each original file against its pinned digest | passed | True | ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108 | The original bytes matched all three digests recorded in the candidate. |
| Compare the retained protein registry to its bytes at the original merge | passed | True | ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108 | The complete registry file matched the Git blob at the original merge revision. |
| Compare the full mature sequence to the reference window | passed | True | ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108 | Independent extraction yielded the expected SHA-256 for both the published WHO mature sequence and the 962-residue reference window. |
| Recreate the candidate from the three original source files | passed | True | ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108 | The regenerated packet and its decision template matched the tracked packet byte for byte. |
| Check the target record against the native validator | passed | True | ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108 | The strict validator checked one record and found zero error rows. |
| Check the structure and grounding of the target trait graph | passed | True | ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108 | The audit counted one graph, four grounded nodes and three edges with evidence snippets, with zero errors or warnings. |

## Scientific And Domain Assessments

### Source of the residue-pair assignment

evidence: supported. Targets: ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108.

WHO supplies the specific pairing for the recombinant drug substance. EMA corroborates the aggregate disulfide characterization. UniProt records a matching annotation inferred from the bovine homolog.

### Discrete cysteine positions in the product and reference precursor

grounding: supported. Targets: ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108.

I extracted all 962 residues of the WHO product sequence and the corresponding window from the UniSave sequence. Both have SHA-256 a4d8a5472416a3d6f74c8f225bd77291f216616c57629bae48a53030dc8119ca. Both residues are cysteines in both frames. The 49-residue offset maps mature Cys219 and Cys224 to precursor Cys268 and Cys273.

### Scope of the proposed disulfide example

scope: supported. Targets: ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108.

The paired cysteines in this CHO-produced material instantiate the structural disulfide class. Evidence supports this product-specific occurrence. Extending that assignment to endogenous human tissues or a particular disease or folding mechanism requires additional evidence.

## Findings

No findings recorded within this review's declared scope.

## Recommended Actions And Acceptance Checks

## Category Boundaries


## Evidence

| Evidence | Reference / locator | Support | Observation |
| --- | --- | --- | --- |
| who | https://cdn.who.int/media/docs/default-source/international-nonproprietary-names-%28inn%29/rl75.pdf; WHO Drug Information 30(1), Recommended INN List 75 (2016). Velmanase alfa identity on printed page 163 and product sequence and disulfide table on page 164 (PDF pages 71–72). | supports | WHO identifies a CHO-produced human lysosomal alpha-mannosidase and assigns the disulfide pair 219 and 224 in the printed 962-residue product sequence. |
| ema | https://www.ema.europa.eu/en/documents/assessment-report/lamzede-epar-public-assessment-report_en.pdf; CHMP Lamzede assessment EMA/205473/2018, section 2.2.2.2, Characterisation, printed page 14. | partial | The report describes four disulfides in the active substance and describes LC-MS/MS investigation of its bridges. The public passage gives aggregate characterization. |
| unisave | https://rest.uniprot.org/unisave/O00754?format=txt&amp;versions=235; O00754, entry version 235, sequence version 3. DT, SQ and FT fields, including SIGNAL 1..49, CHAIN 50..1011 and DISULFID 268..273. | supports | The canonical precursor is 1,011 residues long. The signal peptide annotation cites PMID:19722277. The disulfide annotation cites bovine UniProtKB:Q29451 by similarity (ECO:0000250). |
| packet | data/curation/man2b1_disulfide_candidate.json; candidate, including coordinate_projection, material, residue_positions, sources and scope_exclusions. | supports | The candidate identifies WHO as the source of the pair assignment and preserves both coordinates, the human protein accession, the expression host and the limits of the assertion. |
| trait | data/traits/structure/disulfide/disulfide-bond.yaml; identifier, trait_axis, trait_category, definition and CG_DISULFIDE_BOND. | context_only | The target is a structure-axis class of covalent disulfide bonds between cysteines. Its mechanistic graph describes the class. |
| registry | data/grounding/protein_registry.jsonl; Row for UniProtKB:O00754 in the retained registry for the selected candidate. | supports | The registry contains the reviewed human O00754 reference for release 2026_03, sequence version 3, length 1,011. Its sequence SHA-256 is 5bb8a08e43567ae3f6f41578f190d1d224de14c5f7094097ecc267899fddcda5. |

## Limits And Additional Notes

- The EMA passage reports the method and bridge count. It provides no pair-specific mass spectra for independent reanalysis.
- The reviewed sources do not measure endogenous human-tissue occupancy, establish bond-specific folding or catalytic effects, or test disease variants.
- This observation records an AI recommendation. Curator adjudication and authorization to promote the example are separate steps.
- Run the recorded Bash commands from the repository root in its Python development environment with just, jq, pdftotext, rg and shasum available. Set WHO_PDF, EMA_PDF and UNISAVE_ENTRY to the original files identified in the evidence entries.

## Complete Structured Record

The sibling review.yaml is authoritative.

```yaml
schema_version: 1.0.0
review_id: 20261212T042203Z-man2b1-velmanase-alfa-disulfide-replay
kind: record
repository: CultureBotAI/proteintraitsmech
title: Reproducible review of the disulfide assignment in recombinant velmanase alfa
started_at: '2026-12-12T04:21:21Z'
finished_at: '2026-12-12T04:22:03Z'
reviewer:
  identity: OpenAI Codex AI evidence reviewer
  kind: agent
  independence: independent
  independence_basis: A separate Codex agent inspected the original product documents
    and the archived sequence and feature, and calculated the coordinate projection
    independently of the staging code. The agent reviewed a candidate it did not author.
skill: ground-protein-example
completion: completed
verdict: pass_with_limitations
native_verdict: Advisory recommendation for approval of the two-site disulfide assignment
  in recombinant velmanase alfa
scientific_review: true
summary: WHO lists a disulfide from Cys219 to Cys224 in mature velmanase alfa produced
  in Chinese hamster ovary cells. The complete mature sequence matches residues 50–1011
  of the human MAN2B1 precursor, placing the endpoints at Cys268 and Cys273. This
  observation recommends the staged product-specific example for curator approval.
scope:
  description: One product-specific MAN2B1 disulfide candidate and its reference data
    at the merged Git revision 9417f9784445fd6683823daeadc3565e34161644.
  selection: The candidate object in the MAN2B1 product evidence packet merged in
    PR 1548.
  coverage: full
  population_size: 1
  reviewed_target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
  exclusions:
  - target: The other three bridges in velmanase alfa and the class-level causal graph
    reason: The candidate selects one residue pair. Other bonds and the trait’s general
      mechanistic claims require separate evidence reviews.
source:
  git_revision: 9417f9784445fd6683823daeadc3565e34161644
  state: git_commit
  inputs:
  - path: data/curation/man2b1_disulfide_candidate.json
    sha256: 0b1950fcd7a45e02072b4fa7ec83f334d8243563297f28e059dcf0d77821fba0
    role: target
  - path: data/grounding/protein_registry.jsonl
    sha256: beca7bd5768ef4727a42bb0e33eeb288dfc835feb00a44041bb2196a96f3d4db
    role: context
  - path: data/traits/structure/disulfide/disulfide-bond.yaml
    sha256: 6c32b021b6660169462bd3563d4e0e2046b2463a54478ed3925089da65763bae
    role: context
  - path: docs/record-review-profile.md
    sha256: 06cec6693ded193231a378bba04e7c1ad3e295f88903ee8b7c30b3238daab9df
    role: context
  - path: schema/record_review.yaml
    sha256: 229baf9b69118a1fe318e4c31085c0820e4e3d1365e7b04d6ace451b7c35f9bb
    role: context
  - path: scripts/ground_uniprot_examples.py
    sha256: 85107a6d3e32cad0ef630c959f1d1203e8821ef855526a1684acb52603bf984c
    role: context
  - path: scripts/stage_man2b1_disulfide.py
    sha256: 045836089645d65a0434d906f31addfd0655aba137562a60c2f0b9a95200f55d
    role: context
  - path: src/proteintraitsmech/schema/proteintraitsmech.yaml
    sha256: 225b729349a558492181ee156420feb123e47a236ddb424d9fe621abd602eb53
    role: context
targets:
- target_id: ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
  path: data/curation/man2b1_disulfide_candidate.json
  selector: $.candidate
  kind: snapshot_row
  label: Disulfide between Cys219 and Cys224 in mature velmanase alfa
  semantic_digest:
    algorithm: ground_uniprot_examples._resolution_digest
    sha256: 491fda97d4df223869db28b180645bbb7dee47f7cb4faf4a4bb660f1d52a159d
    description: SHA-256 of the candidate object serialized as sorted, compact UTF-8
      JSON after excluding resolution_digest and record_preimage.
  owner_paths:
  - repository: CultureBotAI/proteintraitsmech
    path: scripts/stage_man2b1_disulfide.py
    role: Builds and verifies the localized product assignment
checks:
- check_id: inspect
  name: Bind the selected candidate and context to the reviewed revision
  command: 'python scripts/record_review.py inspect --targets <(jq ''.candidate |
    {targets: [{target_id: .candidate_id, path: "data/curation/man2b1_disulfide_candidate.json",
    selector: "$.candidate", kind: "snapshot_row", label: "Disulfide between Cys219
    and Cys224 in mature velmanase alfa", semantic_digest: {algorithm: "ground_uniprot_examples._resolution_digest",
    sha256: .resolution_digest, description: "SHA-256 of the candidate object serialized
    as sorted, compact UTF-8 JSON after excluding resolution_digest and record_preimage."},
    owner_paths: [{repository: "CultureBotAI/proteintraitsmech", path: "scripts/stage_man2b1_disulfide.py",
    role: "Builds and verifies the localized product assignment"}]}]}'' data/curation/man2b1_disulfide_candidate.json)
    --input data/grounding/protein_registry.jsonl --input data/traits/structure/disulfide/disulfide-bond.yaml
    --input scripts/stage_man2b1_disulfide.py --input scripts/ground_uniprot_examples.py
    --input docs/record-review-profile.md --input schema/record_review.yaml --input
    src/proteintraitsmech/schema/proteintraitsmech.yaml'
  status: passed
  required: true
  exit_code: 0
  summary: The inspector captured the candidate and seven context files, including
    the retained protein registry.
  target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
  evidence_ids:
  - packet
- check_id: frozen
  name: Verify all eight inspected files against the historical main revision
  command: git diff --exit-code 9417f9784445fd6683823daeadc3565e34161644 -- data/curation/man2b1_disulfide_candidate.json
    data/grounding/protein_registry.jsonl data/traits/structure/disulfide/disulfide-bond.yaml
    scripts/stage_man2b1_disulfide.py scripts/ground_uniprot_examples.py docs/record-review-profile.md
    schema/record_review.yaml src/proteintraitsmech/schema/proteintraitsmech.yaml
  summary: All eight checked-in inputs were byte-identical to the historical tree.
    The source manifest uses the original main commit.
  required: true
  status: passed
  exit_code: 0
  target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
  evidence_ids:
  - packet
  - registry
  - trait
- check_id: source-hashes
  name: Verify each original file against its pinned digest
  command: 'set -o pipefail

    printf ''%s  %s\n'' 1bf044f0b7057194c7bfbb92832b6129ccff4505db2c4309735d1f2affce39f3
    "$WHO_PDF" f2830aaa54e7683631d9d23a954d41f894d5b5e29a6a371322dacf01d83108c8 "$EMA_PDF"
    cdac1489a2b5907de41d7221e6afdfd0af4e4fa24e75d9f3a478d3be76ec49fa "$UNISAVE_ENTRY"
    | shasum -a 256 --check --status -'
  status: passed
  required: true
  exit_code: 0
  summary: The original bytes matched all three digests recorded in the candidate.
  target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
  evidence_ids:
  - who
  - ema
  - unisave
- check_id: registry-comparison
  name: Compare the retained protein registry to its bytes at the original merge
  summary: The complete registry file matched the Git blob at the original merge revision.
  evidence_ids:
  - registry
  command: 'set -o pipefail

    git cat-file blob 9417f9784445fd6683823daeadc3565e34161644:data/grounding/protein_registry.jsonl
    | cmp - data/grounding/protein_registry.jsonl'
  status: passed
  required: true
  exit_code: 0
  target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
- check_id: projection
  name: Compare the full mature sequence to the reference window
  summary: Independent extraction yielded the expected SHA-256 for both the published
    WHO mature sequence and the 962-residue reference window.
  evidence_ids:
  - who
  - unisave
  command: 'set -o pipefail

    expected=a4d8a5472416a3d6f74c8f225bd77291f216616c57629bae48a53030dc8119ca

    pdftotext -f 72 -l 72 -layout "$WHO_PDF" - | sed -n ''14,33p'' | tr -cd ''A-Z''
    | shasum -a 256 | rg -x "$expected  -" &&

    sed -n ''/^SQ /,/^\/\//p'' "$UNISAVE_ENTRY" | sed ''1d;$d'' | tr -d ''[:space:]''
    | cut -b 50-1011 | tr -d ''\n'' | shasum -a 256 | rg -x "$expected  -"'
  status: passed
  required: true
  exit_code: 0
  target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
- check_id: replay
  name: Recreate the candidate from the three original source files
  command: 'set -o pipefail

    just stage-man2b1-disulfide --who-pdf "$WHO_PDF" --ema-pdf "$EMA_PDF" --uniprot-entry
    "$UNISAVE_ENTRY" | cmp - data/curation/man2b1_disulfide_candidate.json'
  status: passed
  required: true
  exit_code: 0
  summary: The regenerated packet and its decision template matched the tracked packet
    byte for byte.
  target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
  evidence_ids:
  - who
  - ema
  - unisave
  - packet
- check_id: trait-validation
  name: Check the target record against the native validator
  command: just validate data/traits/structure/disulfide/disulfide-bond.yaml
  status: passed
  required: true
  exit_code: 0
  summary: The strict validator checked one record and found zero error rows.
  target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
  evidence_ids:
  - trait
- check_id: graph-audit
  name: Check the structure and grounding of the target trait graph
  command: just audit-graphs data/traits/structure/disulfide/disulfide-bond.yaml
  status: passed
  required: true
  exit_code: 0
  summary: The audit counted one graph, four grounded nodes and three edges with evidence
    snippets, with zero errors or warnings.
  target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
  evidence_ids:
  - trait
evidence:
- evidence_id: who
  kind: authority
  reference: https://cdn.who.int/media/docs/default-source/international-nonproprietary-names-%28inn%29/rl75.pdf
  locator: WHO Drug Information 30(1), Recommended INN List 75 (2016). Velmanase alfa
    identity on printed page 163 and product sequence and disulfide table on page
    164 (PDF pages 71–72).
  accessed_at: '2026-12-12T04:19:17Z'
  snapshot_sha256: 1bf044f0b7057194c7bfbb92832b6129ccff4505db2c4309735d1f2affce39f3
  support: supports
  summary: WHO identifies a CHO-produced human lysosomal alpha-mannosidase and assigns
    the disulfide pair 219 and 224 in the printed 962-residue product sequence.
- evidence_id: ema
  kind: authority
  reference: https://www.ema.europa.eu/en/documents/assessment-report/lamzede-epar-public-assessment-report_en.pdf
  locator: CHMP Lamzede assessment EMA/205473/2018, section 2.2.2.2, Characterisation,
    printed page 14.
  accessed_at: '2026-12-12T04:19:17Z'
  snapshot_sha256: f2830aaa54e7683631d9d23a954d41f894d5b5e29a6a371322dacf01d83108c8
  support: partial
  summary: The report describes four disulfides in the active substance and describes
    LC-MS/MS investigation of its bridges. The public passage gives aggregate characterization.
- evidence_id: unisave
  kind: database
  reference: https://rest.uniprot.org/unisave/O00754?format=txt&versions=235
  locator: O00754, entry version 235, sequence version 3. DT, SQ and FT fields, including
    SIGNAL 1..49, CHAIN 50..1011 and DISULFID 268..273.
  accessed_at: '2026-12-12T04:19:17Z'
  snapshot_sha256: cdac1489a2b5907de41d7221e6afdfd0af4e4fa24e75d9f3a478d3be76ec49fa
  support: supports
  summary: The canonical precursor is 1,011 residues long. The signal peptide annotation
    cites PMID:19722277. The disulfide annotation cites bovine UniProtKB:Q29451 by
    similarity (ECO:0000250).
- evidence_id: packet
  kind: record_content
  reference: data/curation/man2b1_disulfide_candidate.json
  locator: candidate, including coordinate_projection, material, residue_positions,
    sources and scope_exclusions.
  accessed_at: '2026-12-12T04:21:49Z'
  snapshot_sha256: 0b1950fcd7a45e02072b4fa7ec83f334d8243563297f28e059dcf0d77821fba0
  support: supports
  summary: The candidate identifies WHO as the source of the pair assignment and preserves
    both coordinates, the human protein accession, the expression host and the limits
    of the assertion.
- evidence_id: trait
  kind: record_content
  reference: data/traits/structure/disulfide/disulfide-bond.yaml
  locator: identifier, trait_axis, trait_category, definition and CG_DISULFIDE_BOND.
  accessed_at: '2026-12-12T04:21:49Z'
  snapshot_sha256: 6c32b021b6660169462bd3563d4e0e2046b2463a54478ed3925089da65763bae
  support: context_only
  summary: The target is a structure-axis class of covalent disulfide bonds between
    cysteines. Its mechanistic graph describes the class.
- evidence_id: registry
  kind: record_content
  reference: data/grounding/protein_registry.jsonl
  locator: Row for UniProtKB:O00754 in the retained registry for the selected candidate.
  accessed_at: '2026-12-12T04:21:49Z'
  snapshot_sha256: beca7bd5768ef4727a42bb0e33eeb288dfc835feb00a44041bb2196a96f3d4db
  support: supports
  summary: The registry contains the reviewed human O00754 reference for release 2026_03,
    sequence version 3, length 1,011. Its sequence SHA-256 is 5bb8a08e43567ae3f6f41578f190d1d224de14c5f7094097ecc267899fddcda5.
assessments:
- assessment_id: product-assignment
  area: evidence
  topic: Source of the residue-pair assignment
  outcome: supported
  summary: WHO supplies the specific pairing for the recombinant drug substance. EMA
    corroborates the aggregate disulfide characterization. UniProt records a matching
    annotation inferred from the bovine homolog.
  target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
  evidence_ids:
  - who
  - ema
  - unisave
  - packet
  dimensions:
  - name: material
    value: Velmanase alfa from Chinese hamster ovary cells
    definition: Experimentally characterized product and expression host
    evidence_ids:
    - who
    - ema
  - name: target_taxon
    value: NCBITaxon:9606
    definition: Organism of the reference MAN2B1 sequence expressed in the product
    evidence_ids:
    - who
    - unisave
    - packet
- assessment_id: projection
  area: grounding
  topic: Discrete cysteine positions in the product and reference precursor
  outcome: supported
  summary: I extracted all 962 residues of the WHO product sequence and the corresponding
    window from the UniSave sequence. Both have SHA-256 a4d8a5472416a3d6f74c8f225bd77291f216616c57629bae48a53030dc8119ca.
    Both residues are cysteines in both frames. The 49-residue offset maps mature
    Cys219 and Cys224 to precursor Cys268 and Cys273.
  target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
  evidence_ids:
  - who
  - unisave
  - packet
  - registry
  dimensions:
  - name: reference
    value: UniProtKB:O00754, release 2026_03, entry 235, sequence version 3
    definition: Human canonical precursor used to express reference coordinates
    evidence_ids:
    - unisave
    - packet
    - registry
  - name: reference_sites
    value: 268, 273
    definition: Two discrete one-based positions on the canonical precursor
    evidence_ids:
    - who
    - unisave
    - packet
- assessment_id: representation
  area: scope
  topic: Scope of the proposed disulfide example
  outcome: supported
  summary: The paired cysteines in this CHO-produced material instantiate the structural
    disulfide class. Evidence supports this product-specific occurrence. Extending
    that assignment to endogenous human tissues or a particular disease or folding
    mechanism requires additional evidence.
  target_ids:
  - ug-acb0382c22e1f50d746efa9acc2801928aea4a54c40c20eacc8d7b0286acf108
  evidence_ids:
  - who
  - ema
  - unisave
  - trait
  - packet
findings: []
actions: []
limitations:
- The EMA passage reports the method and bridge count. It provides no pair-specific
  mass spectra for independent reanalysis.
- The reviewed sources do not measure endogenous human-tissue occupancy, establish
  bond-specific folding or catalytic effects, or test disease variants.
- This observation records an AI recommendation. Curator adjudication and authorization
  to promote the example are separate steps.
related_reviews:
- repository: CultureBotAI/proteintraitsmech
  review_id: 20261212T041547Z-man2b1-velmanase-alfa-disulfide
  relationship: Corrects the recorded replay command and adds the retained protein
    registry to input provenance. The scientific recommendation is unchanged.
links:
- https://github.com/CultureBotAI/proteintraitsmech/issues/1563
- https://github.com/CultureBotAI/proteintraitsmech/issues/1564
notes:
- Run the recorded Bash commands from the repository root in its Python development
  environment with just, jq, pdftotext, rg and shasum available. Set WHO_PDF, EMA_PDF
  and UNISAVE_ENTRY to the original files identified in the evidence entries.
```
