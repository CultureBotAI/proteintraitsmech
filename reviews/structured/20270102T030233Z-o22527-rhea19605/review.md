# Does Arabidopsis chlorophyllase-1 support RHEA:19605?

- Review: 20270102T030233Z-o22527-rhea19605
- Repository: CultureBotAI/proteintraitsmech
- Started UTC: 2027-01-02T02:52:27Z
- Finished UTC: 2027-01-02T03:02:33Z
- Reviewer: Codex (self_review)
- Completion: completed
- Verdict: pass_with_limitations
- Scientific review: true

## Summary

Recommend O22527 as a protein-level example of RHEA:19605 without coordinates. The assayed Arabidopsis gene maps to the exact reviewed protein, and Swiss-Prot attributes the master reaction directly to that experiment. The private curator decision remains blank. No installation is authorized.

## Scope And Provenance

One proposed protein association for the empty Rhea chlorophyll hydrolysis class.

Selection: The named Arabidopsis control in issue 2006 has one eligible Rhea candidate. The paired GO observation remains withheld for qualifier review and is not a second Rhea candidate. No wider extrapolation was attempted.
Coverage: full; 1 reviewed / 1 in the declared population.
Source: working_tree at Git base 3b6fd6eb9369f212e1304e430aa11797c0f3fe61.
Working-tree hashes do not imply those bytes were committed.

| Target | Path / selector | Kind | Label |
| --- | --- | --- | --- |
| RHEA:19605 | data/traits/function/enzymatic_activity/rhea/a-chlorophyll-h2o-a-chlorophyllide-phytol-h-rhea19605.yaml # RHEA:19605 and its proposed O22527 association, resolved.jsonl row 1, ug-bfab41aa045809675b412d5be8608b04ef4793415e85c470f22057676c8c191f | generated | Chlorophyll hydrolysis by Arabidopsis chlorophyllase-1 |

## Validation

| Check | Status | Required | Targets | Result |
| --- | --- | --- | --- | --- |
| Reconstruct the archived control on M1 and M5 | passed | True | RHEA:19605 | Independent replays agreed on all seven files and stopped at the blank decision. Zero examples installed. |
| Closed schema and grounding | passed | True | RHEA:19605 | One trait passed with zero schema errors and zero semantic findings. The validator loaded 24,027 qualified bindings. |
| LinkML reference validation | passed | True | RHEA:19605 | The reference validator found no issues. |
| Repository history | passed | True | RHEA:19605 | History validation passed. This check cannot establish human sign-off on a protein example. |
| Control and replay tests | passed | True | RHEA:19605 | All 69 tests passed, including rejection of conflicting prior reviews. |
| Primary evidence and reaction identity | passed | True | RHEA:19605 | The same cDNA accession links the recombinant assay and the primary Swiss-Prot entry. The master reaction and all five chemical participants agree. |

## Scientific And Domain Assessments

### Which protein was tested?

identity: supported. Targets: RHEA:19605.

AF021244 connects the active recombinant CORI1 product in the paper to AtCLH1 and O22527. The experiment distinguishes the second Arabidopsis enzyme. The named plant control was intentional. E. coli was the expression host.

### What the assay supports

evidence: supported. Targets: RHEA:19605.

The measured product supports chlorophyll hydrolysis. The direct Swiss-Prot master assertion establishes the exact class link. The narrower RHEA:38011 assertion for chlorophyll a and the RHEA:19606 direction alone would not establish it. The primary study and its two database citations describe one experiment.

### How to represent the example

grounding: supported. Targets: RHEA:19605.

Use SOURCE_MEMBERSHIP at WHOLE_PROTEIN scope. Leave the frame, intervals and residue positions unset or empty as staged. Do not create a 1–324 interval, transfer active sites from another protein, or infer an in vivo requirement for senescence.

### Release and review boundaries

provenance: supported. Targets: RHEA:19605.

Retain the earlier 2026_04 conflict. The independently replayed 2026_03 observation uses the registry release and preserves its bytes. The matching checksum does not authorize cross-release substitution. Keep GO:0047746 separate and retain the blank review template.

## Findings

No findings recorded within this review's declared scope.

## Recommended Actions And Acceptance Checks

## Category Boundaries


## Evidence

| Evidence | Reference / locator | Support | Observation |
| --- | --- | --- | --- |
| assay | DOI:10.1073/pnas.96.26.15362; Tsuchiya et al. (1999), Enzyme Assay, Results on CORI1, and Figure 2. PMID 10611389, PMCID PMC24824. | supports | The authors identify the Arabidopsis gene CORI1 as AF021244 and its product as AtCLH1. They report recombinant activity, distinguish AtCLH2 and the Chenopodium enzyme, and describe an optical readout of chlorophyllide a formation at 667 nm. The Figure 2 caption identifies the empty-vector control. |
| identity | UniProtKB:O22527; Swiss-Prot 2026_03, CLH1_ARATH, entry version 165, ID, AC, DT, GN, OX, RN 6, DR EMBL and CATALYTIC ACTIVITY | supports | The complete reviewed record connects CLH1, CORI1, At1g19670 and AF021244 (AAC13947.1) to the same primary accession. Its first catalytic assertion attaches ECO:0000269 and PMID:10611389 directly to the master RHEA:19605. The directional entry and the narrower chlorophyll a reaction have separate identifiers. |
| limits | UniProtKB:O22527; Same release, FUNCTION, DR GO:0047746 and FT ACT_SITE | context_only | UniProt distinguishes enzymatic activity from necessity for chlorophyll loss during senescence. Three residue annotations rely on similarity to Q9LE89. The flat GO cross-reference supplies a term and evidence code without the original qualifier context. |
| reaction | RHEA:19605; Rhea RDF resources 19605, 19605_L, 19605_R and 19606. Reaction export and directions row 2286, rhea2ec row 2295. | supports | The master links EC 3.1.1.14, GO:0047746 and five publications including PMID:10611389. The left-to-right child assigns chlorophyll and water to the substrate side, and chlorophyllide, phytol and a proton to the product side. All five ChEBI identifiers and the equation agree with the protein annotation. |
| target | RHEA:19605; Trait YAML, identifier, definition, participants, mapped_xrefs, causal_graphs, evidence and curation_history | supports | The class describes catalysis, has no canonical example in the reviewed revision, and uses the directional child for five participant edges. The two other edges connect the GO and EC classes. The existing graph review predates this proposal. |
| replay | ProteinTraitsMech PR 2028; Private single-control receipt, original DAT entry, resolved.jsonl row 1, review.tsv row 1 and native verification on M1 and M5 | supports | Both hosts reconstructed the same seven private files. The replay verified the primary DAT record and FASTA sequence, registry identity, Rhea direction map, evidence binding, proposed YAML and original candidate. The promoter rejected a blank review. No decision or registry change was made. |
| archive-policy | scripts/archived_rhea_control.py; check_history, build, verify_form and verify | context_only | The prior-decision check examines the primary checkout, including ignored review batches. It stops on any matching candidate or trait in structured reviews. This observation will require explicit reconciliation once present in that checkout. |

## Limits And Additional Notes

- Only the proposed O22527 association was judged. The 144 other Rhea candidates, GO identity and qualification, and the wider reaction family remain outside this review.
- The publication supports recombinant activity. It does not establish activity for every chlorophyll derivative, every residue, or an exact sequence for the tested preparation.
- The five Rhea citation identifiers were checked against the source RDF and the four DOI mappings against the local bibliography. Only the paper tied to the direct protein assertion was assessed for this candidate.
- No human approval, data installation, or change to the pre-existing REVIEWED status is implied. This observation is separate from the private decision form.
- Reconcile this exact observation with the primary checkout history before a reviewed promotion dry run. Retain other holds and require separate owner clearance for a write.
- The article text was inspected online. The private library record contains Europe PMC metadata and the abstract. No paper or private ledger is distributed with this review.

## Complete Structured Record

The sibling review.yaml is authoritative.

```yaml
schema_version: 1.0.0
review_id: 20270102T030233Z-o22527-rhea19605
kind: record
repository: CultureBotAI/proteintraitsmech
title: Does Arabidopsis chlorophyllase-1 support RHEA:19605?
started_at: '2027-01-02T02:52:27Z'
finished_at: '2027-01-02T03:02:33Z'
reviewer:
  identity: Codex
  kind: agent
  independence: self_review
  independence_basis: The same agent worked on the archive staging code. This assessment
    checked the primary article and the source records separately from the resolver.
skill: ground-protein-example
completion: completed
verdict: pass_with_limitations
native_verdict: RECOMMEND_PROTEIN_ASSOCIATION_ONLY
scientific_review: true
summary: Recommend O22527 as a protein-level example of RHEA:19605 without coordinates.
  The assayed Arabidopsis gene maps to the exact reviewed protein, and Swiss-Prot
  attributes the master reaction directly to that experiment. The private curator
  decision remains blank. No installation is authorized.
scope:
  description: One proposed protein association for the empty Rhea chlorophyll hydrolysis
    class.
  selection: The named Arabidopsis control in issue 2006 has one eligible Rhea candidate.
    The paired GO observation remains withheld for qualifier review and is not a second
    Rhea candidate. No wider extrapolation was attempted.
  coverage: full
  population_size: 1
  reviewed_target_ids:
  - RHEA:19605
targets:
- target_id: RHEA:19605
  path: data/traits/function/enzymatic_activity/rhea/a-chlorophyll-h2o-a-chlorophyllide-phytol-h-rhea19605.yaml
  selector: RHEA:19605 and its proposed O22527 association, resolved.jsonl row 1,
    ug-bfab41aa045809675b412d5be8608b04ef4793415e85c470f22057676c8c191f
  label: Chlorophyll hydrolysis by Arabidopsis chlorophyllase-1
  record_class: ProteinTraitRecord
  kind: generated
  semantic_digest:
    algorithm: PTM _resolution_digest SHA-256
    sha256: a3dcefcd15e532a546bcd9b38fdca922cf3ceee6a58c6fa58f3bded09d514837
    description: Digest of the sole staged native resolution excluding resolution_digest
      and record_preimage. This binds the proposed example to the original source
      locations and trait preimage.
  owner_paths:
  - repository: CultureBotAI/proteintraitsmech
    path: scripts/seed_rhea.py
    role: Rhea class import
  - repository: CultureBotAI/proteintraitsmech
    path: scripts/build_rhea_causal_graphs.py
    role: Reaction and cross-reference graph
  - repository: CultureBotAI/proteintraitsmech
    path: scripts/ground_uniprot_examples.py
    role: Registered promotion of reviewed examples
checks:
- check_id: native
  name: Reconstruct the archived control on M1 and M5
  status: passed
  required: true
  target_ids:
  - RHEA:19605
  command: PYTHONPATH=scripts python -B scripts/adhoc/stage_archived_rhea_control.py
    --inventory "$INVENTORY" --dat "$DAT" --fasta "$FASTA" --directions "$DIRECTIONS"
    --control "$CONTROL" --history "$HISTORY" --verify "$STAGE"
  scope_note: Private paths represented by variables. Both runs used the repository
    environment and the original stable staging directory.
  exit_code: 0
  evidence_ids:
  - replay
  summary: Independent replays agreed on all seven files and stopped at the blank
    decision. Zero examples installed.
- check_id: record
  name: Closed schema and grounding
  status: passed
  required: true
  target_ids:
  - RHEA:19605
  command: just validate-all data/traits/function/enzymatic_activity/rhea/a-chlorophyll-h2o-a-chlorophyllide-phytol-h-rhea19605.yaml
  exit_code: 0
  evidence_ids:
  - target
  summary: One trait passed with zero schema errors and zero semantic findings. The
    validator loaded 24,027 qualified bindings.
  scope_note: Earlier sparse runs could not load all binding inputs. The successful
    run used a complete checkout.
- check_id: reference
  name: LinkML reference validation
  status: passed
  required: true
  target_ids:
  - RHEA:19605
  command: just validate-reference data/traits/function/enzymatic_activity/rhea/a-chlorophyll-h2o-a-chlorophyllide-phytol-h-rhea19605.yaml
  exit_code: 0
  summary: The reference validator found no issues.
- check_id: history
  name: Repository history
  status: passed
  required: true
  target_ids:
  - RHEA:19605
  command: just validate-history
  exit_code: 0
  summary: History validation passed. This check cannot establish human sign-off on
    a protein example.
- check_id: regression
  name: Control and replay tests
  status: passed
  required: true
  target_ids:
  - RHEA:19605
  command: uv run pytest -q tests/test_archived_rhea_control.py tests/test_archived_rhea_preview.py
    tests/test_replay_archived_functions.py
  exit_code: 0
  summary: All 69 tests passed, including rejection of conflicting prior reviews.
- check_id: literature
  name: Primary evidence and reaction identity
  status: passed
  required: true
  target_ids:
  - RHEA:19605
  evidence_ids:
  - identity
  - assay
  - reaction
  summary: The same cDNA accession links the recombinant assay and the primary Swiss-Prot
    entry. The master reaction and all five chemical participants agree.
evidence:
- evidence_id: assay
  kind: primary_source
  reference: DOI:10.1073/pnas.96.26.15362
  locator: Tsuchiya et al. (1999), Enzyme Assay, Results on CORI1, and Figure 2. PMID
    10611389, PMCID PMC24824.
  accessed_at: '2027-01-02T02:57:56Z'
  support: supports
  summary: The authors identify the Arabidopsis gene CORI1 as AF021244 and its product
    as AtCLH1. They report recombinant activity, distinguish AtCLH2 and the Chenopodium
    enzyme, and describe an optical readout of chlorophyllide a formation at 667 nm.
    The Figure 2 caption identifies the empty-vector control.
- evidence_id: identity
  kind: database
  reference: UniProtKB:O22527
  locator: Swiss-Prot 2026_03, CLH1_ARATH, entry version 165, ID, AC, DT, GN, OX,
    RN 6, DR EMBL and CATALYTIC ACTIVITY
  accessed_at: '2027-01-02T02:58:33Z'
  support: supports
  snapshot_sha256: 6003f3d17a70d75982ed12a6333e1a015a0f9d5abf108fc49db574efa0973fcb
  summary: The complete reviewed record connects CLH1, CORI1, At1g19670 and AF021244
    (AAC13947.1) to the same primary accession. Its first catalytic assertion attaches
    ECO:0000269 and PMID:10611389 directly to the master RHEA:19605. The directional
    entry and the narrower chlorophyll a reaction have separate identifiers.
- evidence_id: limits
  kind: database
  reference: UniProtKB:O22527
  locator: Same release, FUNCTION, DR GO:0047746 and FT ACT_SITE
  accessed_at: '2027-01-02T02:58:33Z'
  support: context_only
  summary: UniProt distinguishes enzymatic activity from necessity for chlorophyll
    loss during senescence. Three residue annotations rely on similarity to Q9LE89.
    The flat GO cross-reference supplies a term and evidence code without the original
    qualifier context.
- evidence_id: reaction
  kind: authority
  reference: RHEA:19605
  locator: Rhea RDF resources 19605, 19605_L, 19605_R and 19606. Reaction export and
    directions row 2286, rhea2ec row 2295.
  accessed_at: '2027-01-02T02:59:22Z'
  support: supports
  summary: The master links EC 3.1.1.14, GO:0047746 and five publications including
    PMID:10611389. The left-to-right child assigns chlorophyll and water to the substrate
    side, and chlorophyllide, phytol and a proton to the product side. All five ChEBI
    identifiers and the equation agree with the protein annotation.
- evidence_id: target
  kind: record_content
  reference: RHEA:19605
  locator: Trait YAML, identifier, definition, participants, mapped_xrefs, causal_graphs,
    evidence and curation_history
  accessed_at: '2027-01-02T02:59:22Z'
  support: supports
  summary: The class describes catalysis, has no canonical example in the reviewed
    revision, and uses the directional child for five participant edges. The two other
    edges connect the GO and EC classes. The existing graph review predates this proposal.
- evidence_id: replay
  kind: validation
  reference: ProteinTraitsMech PR 2028
  locator: Private single-control receipt, original DAT entry, resolved.jsonl row
    1, review.tsv row 1 and native verification on M1 and M5
  accessed_at: '2027-01-02T02:59:32Z'
  support: supports
  summary: Both hosts reconstructed the same seven private files. The replay verified
    the primary DAT record and FASTA sequence, registry identity, Rhea direction map,
    evidence binding, proposed YAML and original candidate. The promoter rejected
    a blank review. No decision or registry change was made.
- evidence_id: archive-policy
  kind: record_content
  reference: scripts/archived_rhea_control.py
  locator: check_history, build, verify_form and verify
  accessed_at: '2027-01-02T02:59:51Z'
  support: context_only
  summary: The prior-decision check examines the primary checkout, including ignored
    review batches. It stops on any matching candidate or trait in structured reviews.
    This observation will require explicit reconciliation once present in that checkout.
assessments:
- assessment_id: identity
  area: identity
  topic: Which protein was tested?
  target_ids:
  - RHEA:19605
  outcome: supported
  evidence_ids:
  - assay
  - identity
  - replay
  summary: AF021244 connects the active recombinant CORI1 product in the paper to
    AtCLH1 and O22527. The experiment distinguishes the second Arabidopsis enzyme.
    The named plant control was intentional. E. coli was the expression host.
  dimensions:
  - name: accession
    value: UniProtKB:O22527
    definition: Reviewed primary protein
    evidence_ids:
    - identity
  - name: taxon
    value: NCBITaxon:3702
    definition: Arabidopsis thaliana source organism
    evidence_ids:
    - assay
    - identity
  - name: release
    value: '2026_03'
    definition: Swiss-Prot release of the matched 324-residue sequence version 1
    evidence_ids:
    - identity
    - replay
  - name: literature_channel
    value: Article text and PubMed figure captions
    definition: Methods and results inspected separately from the database assertion
    evidence_ids:
    - assay
- assessment_id: chemistry
  area: evidence
  topic: What the assay supports
  target_ids:
  - RHEA:19605
  outcome: supported
  evidence_ids:
  - assay
  - identity
  - reaction
  - target
  summary: The measured product supports chlorophyll hydrolysis. The direct Swiss-Prot
    master assertion establishes the exact class link. The narrower RHEA:38011 assertion
    for chlorophyll a and the RHEA:19606 direction alone would not establish it. The
    primary study and its two database citations describe one experiment.
  dimensions:
  - name: evidence_tier
    value: A
    definition: Native resolution tier for the direct assertion
    evidence_ids:
    - identity
    - replay
  - name: chemical_scope
    value: CHEBI:139291 to CHEBI:139292
    definition: Generic chlorophyll and chlorophyllide classes in the master reaction
    evidence_ids:
    - reaction
- assessment_id: extent
  area: grounding
  topic: How to represent the example
  target_ids:
  - RHEA:19605
  outcome: supported
  evidence_ids:
  - identity
  - limits
  - replay
  summary: Use SOURCE_MEMBERSHIP at WHOLE_PROTEIN scope. Leave the frame, intervals
    and residue positions unset or empty as staged. Do not create a 1–324 interval,
    transfer active sites from another protein, or infer an in vivo requirement for
    senescence.
  dimensions:
  - name: coordinate_frame
    value: none
    definition: No localized coordinates are claimed
    evidence_ids:
    - limits
    - replay
  - name: mapping_method
    value: SOURCE_MEMBERSHIP
    definition: Direct master reaction assertion on the exact accession
    evidence_ids:
    - identity
    - reaction
- assessment_id: provenance
  area: provenance
  topic: Release and review boundaries
  target_ids:
  - RHEA:19605
  outcome: supported
  evidence_ids:
  - target
  - replay
  - archive-policy
  summary: Retain the earlier 2026_04 conflict. The independently replayed 2026_03
    observation uses the registry release and preserves its bytes. The matching checksum
    does not authorize cross-release substitution. Keep GO:0047746 separate and retain
    the blank review template.
findings: []
actions: []
limitations:
- Only the proposed O22527 association was judged. The 144 other Rhea candidates,
  GO identity and qualification, and the wider reaction family remain outside this
  review.
- The publication supports recombinant activity. It does not establish activity for
  every chlorophyll derivative, every residue, or an exact sequence for the tested
  preparation.
- The five Rhea citation identifiers were checked against the source RDF and the four
  DOI mappings against the local bibliography. Only the paper tied to the direct protein
  assertion was assessed for this candidate.
- No human approval, data installation, or change to the pre-existing REVIEWED status
  is implied. This observation is separate from the private decision form.
notes:
- Reconcile this exact observation with the primary checkout history before a reviewed
  promotion dry run. Retain other holds and require separate owner clearance for a
  write.
- The article text was inspected online. The private library record contains Europe
  PMC metadata and the abstract. No paper or private ledger is distributed with this
  review.
links:
- https://pubmed.ncbi.nlm.nih.gov/10611389/
- https://doi.org/10.1073/pnas.96.26.15362
- https://www.researchgate.net/publication/235616732_Cloning_of_chlorophyllase_the_key_enzyme_in_chlorophyll_degradation_Finding_of_a_lipase_motif_and_the_induction_by_methyl_jasmonate
- https://www.uniprot.org/uniprotkb/O22527/entry
- https://www.rhea-db.org/rhea/19605
- https://github.com/CultureBotAI/proteintraitsmech/issues/2006
- https://github.com/CultureBotAI/proteintraitsmech/pull/2028
source:
  git_revision: 3b6fd6eb9369f212e1304e430aa11797c0f3fe61
  state: working_tree
  inputs:
  - path: .temp/PMID10611389.json
    sha256: e335e51b4023203b13ff789041535520107430ae42dc7fdb6e9494f71419192c
    role: context
  - path: .temp/control.json
    sha256: 42d0dcf11748b766bd0465d8eb641dc97d5ef2868b123c13339b46c5cd9e6f20
    role: context
  - path: .temp/control/entry.dat
    sha256: 6003f3d17a70d75982ed12a6333e1a015a0f9d5abf108fc49db574efa0973fcb
    role: context
  - path: .temp/control/occurrence_evidence.jsonl
    sha256: b7b68eb63cb609935657531968593f74506649f35c27e1957d2ea35028224516
    role: context
  - path: .temp/control/protein_registry.jsonl
    sha256: 5585a568efdfd7e3e9384400796f1e037ac3b6419e25db48b6fac2a476aa9988
    role: context
  - path: .temp/control/resolved.jsonl
    sha256: b960e0504cb0dd2e6d0c191a1f007bba969bc1aa14c9c3ef70abc62894a0582b
    role: context
  - path: .temp/control/review.tsv
    sha256: 6aeef37d214bae74b7b390f8dc84ad52b3232e31cb2860a18712a2a098f4c70a
    role: context
  - path: .temp/control/source.jsonl
    sha256: e3fd0d704c186c0a3f23162f91e8c8a4f4ef6d3281d3fb8114787dcfbe35c5fa
    role: context
  - path: .temp/control/uniprot_memberships.jsonl
    sha256: e0b48d49441edb36d4ea195536178d81b41b6b14c4a8de2e1129a5033280baf6
    role: context
  - path: data/grounding/protein_registry.jsonl
    sha256: beca7bd5768ef4727a42bb0e33eeb288dfc835feb00a44041bb2196a96f3d4db
    role: context
  - path: data/raw/pmid2doi.json
    sha256: d025fda42c19c954e29b73c5bd66dc48cc45c4bdccc15d47cd3468031e61aae2
    role: context
  - path: data/raw/rhea/rhea-directions.tsv
    sha256: 0b62f0cd92991b89e7b6e05707e671e80787527c30192b3d44cf7fc05a5c748f
    role: context
  - path: data/raw/rhea/rhea-reactions.tsv
    sha256: 94b8a17bfc84951badf6f9a1f1594356f5a2091e27f6556646810e7a983bc066
    role: context
  - path: data/raw/rhea/rhea.rdf.gz
    sha256: c5ece10984a2f7c4c95c241cde134b108f0dc865335b232bdd77e67e5f074078
    role: context
  - path: data/raw/rhea/rhea2ec.tsv
    sha256: 2b449ac148ab155880fd0c751ba5a76b0448f05e42a5079e1877392304a7055a
    role: context
  - path: data/traits/function/enzymatic_activity/ec/3-1-1-14-ec3-1-1-14.yaml
    sha256: cc6f445da9086dac498f4424c97e5c6cc24b1b9310d25f17b7d01e7d74addf52
    role: context
  - path: data/traits/function/enzymatic_activity/rhea/a-chlorophyll-h2o-a-chlorophyllide-phytol-h-rhea19605.yaml
    sha256: d42bf5c8cfa4def7b2624ab8f7273d934b32d2c35278957f824a61b1b2b3c7b5
    role: target
  - path: data/traits/function/molecular_function/go/chlorophyllase-activity-go0047746.yaml
    sha256: bb1542fed031a5512997aa0b4561ab1645112a048894a72c8ce7651bb0dc9a2c
    role: context
  - path: download.yaml
    sha256: f4213e56161a7a5f4dd127d56e8f156d953839f7a740925f549192b9f9bd5180
    role: context
  - path: research/archived-rhea-control.md
    sha256: 8d905a6d6047da5c9d531aa792f012c3ebc3d154b0bc1c881118f26c98871f13
    role: context
  - path: scripts/adhoc/preview_archived_rhea.py
    sha256: 14aaedee69d0bc2dd930340f9375ed6c609fab794c5f821b8f8a47c61b4aeffe
    role: context
  - path: scripts/adhoc/replay_archived_functions.py
    sha256: 6d5ed0a52f79e4665070f6ab3b18acc773f683161b8a792d71626402d02c1ac9
    role: context
  - path: scripts/adhoc/stage_archived_rhea_control.py
    sha256: 5ab9d966da6aed359c223c15aa3292250310d669f6fdde90421c28842eedd8f6
    role: context
  - path: scripts/archived_rhea_control.py
    sha256: c08a8cfd72f36c0c8b2c73c3121759e023853093cb985c5c17965980d106b8b3
    role: context
  - path: scripts/build_rhea_causal_graphs.py
    sha256: ac1785a1d65e4f747f3e0f6661a2c97cea8df20aefdbab9bbe12c7e236ded5f8
    role: context
  - path: scripts/ground_uniprot_examples.py
    sha256: e1069be3c0c7390580959da22473917b28c9a5f078e98691a63bbbbb57f48b63
    role: context
  - path: scripts/seed_rhea.py
    sha256: ebd0485202ebe3ab2a5351b670a03c517a84a03124b722f15ef7463139487292
    role: context
  - path: scripts/uniprot_membership_snapshot.py
    sha256: 3d3901ca159f29f559fc2471f457f028133ba4c669a53d31993ae79967781e72
    role: context
  - path: scripts/validate_uniprot_grounding.py
    sha256: 29f33e3170a7e8a414b3956a4ff6254c1c1f94ffff6d03a2282304740a298ebd
    role: context
  - path: src/proteintraitsmech/schema/proteintraitsmech.yaml
    sha256: 476a4c247a763c96c880d7673d3db534ae64ecaa2b79902affedd0d936781c73
    role: context
```
