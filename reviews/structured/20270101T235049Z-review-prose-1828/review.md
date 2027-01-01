# Spacing of cofactor identifiers, chemical locants and pH values (#1828)

- Review: 20270101T235049Z-review-prose-1828
- Repository: CultureBotAI/proteintraitsmech
- Started UTC: 2027-01-01T23:41:50Z
- Finished UTC: 2027-01-01T23:50:49Z
- Reviewer: Codex (not_applicable)
- Completion: completed
- Verdict: not_assessed
- Scientific review: false

## Summary

Each entry gives the corrected reading of a field in the linked observation. Field indexes start at zero. The original reviews, identifiers, values, URLs and verdicts remain unchanged.

## Scope And Provenance

This correction covers the specified fields at Git revision e38176acac50ec69ce37a6732e1e970f6b551de5.

Selection: All 4 saved review pairs identified in issue #1828.
Coverage: full; 4 reviewed / 4 in the declared population.
Source: git_commit at Git base e38176acac50ec69ce37a6732e1e970f6b551de5.
Working-tree hashes do not imply those bytes were committed.

| Target | Path / selector | Kind | Label |
| --- | --- | --- | --- |
| 20261021T114708Z-divinyl-chlorophyll-b-chebi73115 | reviews/structured/20261021T114708Z-divinyl-chlorophyll-b-chebi73115/review.yaml | source | Review of requires divinyl chlorophyll b |
| 20261021T114709Z-echinenone-chebi4746 | reviews/structured/20261021T114709Z-echinenone-chebi4746/review.yaml | source | Review of requires echinenone |
| 20261021T114709Z-enterobactin-1-chebi77805 | reviews/structured/20261021T114709Z-enterobactin-1-chebi77805/review.yaml | source | Review of requires enterobactin(1−) |
| 20261021T114709Z-enterobactin-6-chebi38150 | reviews/structured/20261021T114709Z-enterobactin-6-chebi38150/review.yaml | source | Review of requires enterobactin(6−) |

## Validation

| Check | Status | Required | Targets | Result |
| --- | --- | --- | --- | --- |
| Compare each original pair with the reviewed revision | passed | True | 20261021T114708Z-divinyl-chlorophyll-b-chebi73115, 20261021T114709Z-echinenone-chebi4746, 20261021T114709Z-enterobactin-1-chebi77805, 20261021T114709Z-enterobactin-6-chebi38150 | Both files of each pair match the committed originals. |

## Scientific And Domain Assessments

### Review of requires divinyl chlorophyll b

representation: supported. Targets: 20261021T114708Z-divinyl-chlorophyll-b-chebi73115.

Only spaces have been inserted in the following fields. ChEBI references in these fields include CHEBI:73115.

evidence[5].summary

The official ChEBI Introduction and Licensing sections describe chemical entities/classes and CC BY 4.0. This supports chemical-source attribution, not a synthesized protein requirement.

evidence[6].summary

Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16, with original actual access timestamp retained. It does not assign a release to live backend responses or the original seed.

evidence[14].locator

PMID 15695432; DOI 10.1093/pcp/pci053; complete indexed abstract

evidence[15].locator

PMID 9452521; DOI 10.1007/pl00006294; complete indexed abstract

evidence[16].locator

PMID 20484022; DOI 10.1104/pp.110.158477; complete indexed abstract

evidence[17].locator

EC 2.5.1.62 reaction and comments

evidence[17].summary

The complete official EC 2.5.1.62 entry distinguishes chlorophyllide a from its chlorophyll a ester and uses phytyl diphosphate as donor. This is general ester/biosynthesis context, not an exact divinyl-b substrate assay.

actions[0].acceptance_checks[0]

Preserve neutral 73115, formyl substituent, both vinyl groups, Mg and stereochemistry. Do not transfer a-pigment reductase evidence to b or replace the ester with its precursor/monoanion.

### Review of requires echinenone

representation: supported. Targets: 20261021T114709Z-echinenone-chebi4746.

Only spaces have been inserted in the following fields.

evidence[5].summary

The official ChEBI Introduction and Licensing sections describe chemical entities/classes and CC BY 4.0. This supports chemical-source attribution, not a synthesized protein requirement.

evidence[6].summary

Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16, with original actual access timestamp retained. It does not assign a release to live backend responses or the original seed.

evidence[12].summary

The separate 3′-hydroxyechinenone is C40H54O2 with an additional stereospecified OH substituent; it is not the target one-oxygen echinenone. OCP evidence is not transferred solely from this hydroxylated congener.

evidence[16].locator

PMID 19366615; DOI 10.1016/j.bbabio.2009.01.011; complete indexed abstract

evidence[17].locator

PMID 17765578; DOI 10.1016/j.cbpb.2007.07.012; complete indexed abstract

evidence[17].summary

The complete primary abstract measures sea-urchin Paracentrotus lividus pigments and explicitly detects both all-trans and 9′-cis echinenone. The 9′-cis form predominates in the gonad. This supports bounded marine-invertebrate occurrence, not all-trans dominance in every tissue or a requirement in all invertebrates.

evidence[18].locator

PMID 5473895; DOI 10.1128/jb.104.1.272-274.1970; complete indexed abstract

evidence[19].locator

PMID 11697247; DOI 10.1639/0044-7447(2001)030[0179:cpatoc]2.0.co;2; complete indexed abstract

evidence[20].locator

PMID 23160982; DOI 10.1007/s00253-012-4570-6; complete indexed abstract

assessments[9].summary

The inspected OCP replacement experiment directly supports echinenone-bound photoactivation and photoprotection in the tested mutants. This is positive functional chromophore evidence, not merely evidence for 3′-hydroxyechinenone. The tested preparation/organism and carbonyl interpretation remain bounded; no universal protein dependence or native example promotion follows.

assessments[10].summary

Primary sea-urchin measurements support echinenone occurrence while distinguishing all-trans and dominant 9′-cis pools. Bacterial, algal and sediment studies support their own occurrence contexts. The source broad distribution and orange-red crystal background is retained as source provenance, not independently established for every taxon/isomer or isolated crystal preparation.

actions[0].acceptance_checks[0]

Preserve one-ketone echinenone and its source geometry. Keep 9′-cis occurrence and 3′-hydroxyechinenone separate, and qualify any protein/activity only against the tested exact pigment and native evidence workflow.

### Review of requires enterobactin(1−)

representation: supported. Targets: 20261021T114709Z-enterobactin-1-chebi77805.

Only spaces have been inserted in the following fields. ChEBI references in these fields include CHEBI:28855, CHEBI:28199, CHEBI:38150.

summary

Exact enterobactin(1−) ligand identity and bounded iron-chelation context are supported. One major finding concerns chemical-to-protein-trait equivalence. The source-attributed pH 7.3 prediction remains independently unresolved.

evidence[5].summary

The official ChEBI Introduction and Licensing sections describe chemical entities/classes and CC BY 4.0. This supports chemical-source attribution, not a synthesized protein requirement.

evidence[6].summary

Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16, with original actual access timestamp retained. It does not assign a release to live backend responses or the original seed.

evidence[12].summary

The external neutral enterobactin is C30H27N3O15 with six phenolic OH groups and source (3S,7S,11S) macrotriolide stereochemistry. Its explicit conjugate-base relations include both −1 and −6 target states.

evidence[15].summary

Ferrienterobactin(3−) has C30H21FeN3O15 and an explicit has-part relation to ligand 38150. Definition/InChI identify FeIII; net −3 is complex charge, while the SMILES Fe−3 notation is bonding bookkeeping, not oxidation state−III. There is no separate has-part iron edge in this captured outgoing array.

evidence[16].locator

PMID 16819888; DOI 10.1021/ja062046j; complete indexed abstract

evidence[16].summary

The complete primary abstract compares catecholate ferrienterobactin3− with protonated neutral ferric enterobactin, using ferric/gallium complexes and salicylate model ligands. It reports spectroscopic/thermodynamic support for coordination change upon complex protonation. These measurements concern metal complexes/model ligands, not free monoanion prevalence at pH 7.3 or a free ligand serving as a protein cofactor.

assessments[8].summary

CHEBI:77805 is the iron-free ligand C30H26N3O15, net −1, with one source-encoded phenolate and five remaining phenolic OH groups. The cyclic triester/three amide scaffold and (3S,7S,11S) stereochemistry are retained. Its copied definition matches the exact source state. Neutral 28855 and ferric 28199 are distinct entities.

assessments[9].summary

The ferric-complex comparison and primary coordination work positively support a chemically specific iron-chelation context. Ligand −6 plus FeIII yields complex −3; subsequent complex protonation can change coordination. This does not equate free ligand, ferric complex, protonated complex or salicylate model analogues.

assessments[11].summary

The target explicitly attributes the pH 7.3-major-microspecies assertion to Marvin v6.2.0. That is a source-reported computational prediction, not a newly reproduced calculation or experimental free-ligand titration. The inspected ferric-complex protonation experiments neither independently establish nor directly refute that free-monoanion population.

assessments[11].topic

Marvin-predicted free-ligand population at pH 7.3

actions[0].acceptance_checks[0]

Preserve CHEBI:77805, its −1 charge and one phenolate, and (3S,7S,11S) scaffold. Distinguish neutral 28855, alternate ligand charge and ferrienterobactin 28199; source prediction or complex recognition must not qualify an exact free-anion COFACTOR role.

limitations[4]

The primary coordination article was used at complete indexed-abstract level. Its PMC fullTextXML fetch returned 406 and raw PMC HTML was a browser challenge, both excluded as scientific evidence. The DOI-specific search for the older equilibrium paper returned zero results; no conclusion is drawn from that bounded lookup. Exact free-state populations and individual protein requirements are not established.

### Review of requires enterobactin(6−)

representation: supported. Targets: 20261021T114709Z-enterobactin-6-chebi38150.

Only spaces have been inserted in the following fields. ChEBI references in these fields include CHEBI:28855, CHEBI:28199, CHEBI:38150.

evidence[5].summary

The official ChEBI Introduction and Licensing sections describe chemical entities/classes and CC BY 4.0. This supports chemical-source attribution, not a synthesized protein requirement.

evidence[6].summary

Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16, with original actual access timestamp retained. It does not assign a release to live backend responses or the original seed.

evidence[12].summary

The external neutral enterobactin is C30H27N3O15 with six phenolic OH groups and source (3S,7S,11S) macrotriolide stereochemistry. Its explicit conjugate-base relations include both −1 and −6 target states.

evidence[13].summary

The alternate source state is C30H26N3O15,−1, with one phenolic OH deprotonated; its pH 7.3-major-microspecies assertion is explicitly attributed to Marvin 6.2.0, not an inspected experimental population.

evidence[15].summary

Ferrienterobactin(3−) has C30H21FeN3O15 and an explicit has-part relation to ligand 38150. Definition/InChI identify FeIII; net −3 is complex charge, while the SMILES Fe−3 notation is bonding bookkeeping, not oxidation state−III. There is no separate has-part iron edge in this captured outgoing array.

evidence[16].locator

PMID 16819888; DOI 10.1021/ja062046j; complete indexed abstract

evidence[16].summary

The complete primary abstract compares catecholate ferrienterobactin3− with protonated neutral ferric enterobactin, using ferric/gallium complexes and salicylate model ligands. It reports spectroscopic/thermodynamic support for coordination change upon complex protonation. These measurements concern metal complexes/model ligands, not free monoanion prevalence at pH 7.3 or a free ligand serving as a protein cofactor.

assessments[8].summary

CHEBI:38150 is the iron-free ligand C30H21N3O15, net −6, with all six phenolic oxygens deprotonated. The cyclic triester/three amide scaffold and (3S,7S,11S) stereochemistry are retained. Its source prose definition is null; structure, formula, name and relations still establish chemical identity, so no mandatory-prose defect is inferred. Neutral 28855 and ferric 28199 are distinct entities.

assessments[9].summary

The ferric-complex comparison and primary coordination work positively support a chemically specific iron-chelation context. Ligand −6 plus FeIII yields complex −3; subsequent complex protonation can change coordination. This does not equate free ligand, ferric complex, protonated complex or salicylate model analogues.

actions[0].acceptance_checks[0]

Preserve CHEBI:38150, its −6 charge and six phenolates, and (3S,7S,11S) scaffold. Distinguish neutral 28855, alternate ligand charge and ferrienterobactin 28199; source prediction or complex recognition must not qualify an exact free-anion COFACTOR role.

limitations[4]

The primary coordination article was used at complete indexed-abstract level. Its PMC fullTextXML fetch returned 406 and raw PMC HTML was a browser challenge, both excluded as scientific evidence. The DOI-specific search for the older equilibrium paper returned zero results; no conclusion is drawn from that bounded lookup. Exact free-state populations and individual protein requirements are not established.

## Findings

No findings recorded within this review's declared scope.

## Recommended Actions And Acceptance Checks

## Category Boundaries


## Evidence

| Evidence | Reference / locator | Support | Observation |
| --- | --- | --- | --- |
| original-1 | reviews/structured/20261021T114708Z-divinyl-chlorophyll-b-chebi73115/review.yaml; evidence[5].summary, evidence[6].summary, evidence[14].locator, evidence[15].locator, evidence[16].locator, evidence[17].locator, evidence[17].summary, actions[0].acceptance_checks[0] | supports | The YAML and its Markdown rendering contain the same original text. The recorded verdict remains needs_curation. |
| original-2 | reviews/structured/20261021T114709Z-echinenone-chebi4746/review.yaml; evidence[5].summary, evidence[6].summary, evidence[12].summary, evidence[16].locator, evidence[17].locator, evidence[17].summary, evidence[18].locator, evidence[19].locator, evidence[20].locator, assessments[9].summary, assessments[10].summary, actions[0].acceptance_checks[0] | supports | The YAML and its Markdown rendering contain the same original text. The recorded verdict remains needs_curation. |
| original-3 | reviews/structured/20261021T114709Z-enterobactin-1-chebi77805/review.yaml; summary, evidence[5].summary, evidence[6].summary, evidence[12].summary, evidence[15].summary, evidence[16].locator, evidence[16].summary, assessments[8].summary, assessments[9].summary, assessments[11].summary, assessments[11].topic, actions[0].acceptance_checks[0], limitations[4] | supports | The YAML and its Markdown rendering contain the same original text. The recorded verdict remains needs_curation. |
| original-4 | reviews/structured/20261021T114709Z-enterobactin-6-chebi38150/review.yaml; evidence[5].summary, evidence[6].summary, evidence[12].summary, evidence[13].summary, evidence[15].summary, evidence[16].locator, evidence[16].summary, assessments[8].summary, assessments[9].summary, actions[0].acceptance_checks[0], limitations[4] | supports | The YAML and its Markdown rendering contain the same original text. The recorded verdict remains needs_curation. |

## Limits And Additional Notes

- Literature support was not reassessed. No scientific finding or recommendation is revised.

## Complete Structured Record

The sibling review.yaml is authoritative.

```yaml
schema_version: 1.0.0
review_id: 20270101T235049Z-review-prose-1828
kind: repository
repository: CultureBotAI/proteintraitsmech
title: Spacing of cofactor identifiers, chemical locants and pH values (#1828)
started_at: '2027-01-01T23:41:50Z'
finished_at: '2027-01-01T23:50:49Z'
reviewer:
  identity: Codex
  kind: agent
  independence: not_applicable
  independence_basis: This is an editorial correction to saved text.
skill: lbnl-mech-record-review
completion: completed
verdict: not_assessed
scientific_review: false
summary: Each entry gives the corrected reading of a field in the linked observation.
  Field indexes start at zero. The original reviews, identifiers, values, URLs and
  verdicts remain unchanged.
source:
  git_revision: e38176acac50ec69ce37a6732e1e970f6b551de5
  state: git_commit
  inputs:
  - path: docs/record-review-profile.md
    sha256: 06cec6693ded193231a378bba04e7c1ad3e295f88903ee8b7c30b3238daab9df
    role: context
  - path: docs/record-reviews.md
    sha256: 452a19ab688276747b7c4308523a14d4d99c1c39ef6909ae8a90b85b7a9b3e9b
    role: context
  - path: reviews/structured/20261021T114708Z-divinyl-chlorophyll-b-chebi73115/review.md
    sha256: 91af5ce1326c73cf77d00059d1c0767976039cef6684e5955cae15b11624ffea
    role: context
  - path: reviews/structured/20261021T114708Z-divinyl-chlorophyll-b-chebi73115/review.yaml
    sha256: e293deaa692d6386fed60a13d67832bf1726cca850861dc90022f9ee8fc70c00
    role: target
  - path: reviews/structured/20261021T114709Z-echinenone-chebi4746/review.md
    sha256: 2382bdcaf5ea4504cdb470d172a55fec88df3c7af2bd61d6d5a4db5b5d7d2068
    role: context
  - path: reviews/structured/20261021T114709Z-echinenone-chebi4746/review.yaml
    sha256: 34cebf978d2fed3b9d9e86204b359eb2064ce28cdc3a807e2e185308c7e9f4ed
    role: target
  - path: reviews/structured/20261021T114709Z-enterobactin-1-chebi77805/review.md
    sha256: 309fa59daa5010204b491a4d2c7ed8395d33f2e4a8a2e96ead10f4bbd958d156
    role: context
  - path: reviews/structured/20261021T114709Z-enterobactin-1-chebi77805/review.yaml
    sha256: 78be8e16094a63d85d92de8e830b5ba686ccc1eb71d2de8bbe1065213e0d4c0f
    role: target
  - path: reviews/structured/20261021T114709Z-enterobactin-6-chebi38150/review.md
    sha256: 2f75cff90ddd96b25f89cb02ef13466a716a83d2f0a698d17fc2d802cb7a9f27
    role: context
  - path: reviews/structured/20261021T114709Z-enterobactin-6-chebi38150/review.yaml
    sha256: a5ed7f42e2a2744feba216d986ffde3d2ffdcc68f13283fe25e797a8616e21db
    role: target
  - path: schema/record_review.yaml
    sha256: 229baf9b69118a1fe318e4c31085c0820e4e3d1365e7b04d6ace451b7c35f9bb
    role: context
  - path: scripts/record_review.py
    sha256: 95a4ec41e38ec47ba3578e76838c46a0adbf47e49ad3636524735d08cfcb1c4d
    role: context
scope:
  description: This correction covers the specified fields at Git revision e38176acac50ec69ce37a6732e1e970f6b551de5.
  selection: 'All 4 saved review pairs identified in issue #1828.'
  coverage: full
  population_size: 4
  reviewed_target_ids:
  - 20261021T114708Z-divinyl-chlorophyll-b-chebi73115
  - 20261021T114709Z-echinenone-chebi4746
  - 20261021T114709Z-enterobactin-1-chebi77805
  - 20261021T114709Z-enterobactin-6-chebi38150
targets:
- target_id: 20261021T114708Z-divinyl-chlorophyll-b-chebi73115
  path: reviews/structured/20261021T114708Z-divinyl-chlorophyll-b-chebi73115/review.yaml
  label: Review of requires divinyl chlorophyll b
  kind: source
  ownership_note: The saved review is immutable. The shared review saver appends linked
    corrections.
- target_id: 20261021T114709Z-echinenone-chebi4746
  path: reviews/structured/20261021T114709Z-echinenone-chebi4746/review.yaml
  label: Review of requires echinenone
  kind: source
  ownership_note: The saved review is immutable. The shared review saver appends linked
    corrections.
- target_id: 20261021T114709Z-enterobactin-1-chebi77805
  path: reviews/structured/20261021T114709Z-enterobactin-1-chebi77805/review.yaml
  label: Review of requires enterobactin(1−)
  kind: source
  ownership_note: The saved review is immutable. The shared review saver appends linked
    corrections.
- target_id: 20261021T114709Z-enterobactin-6-chebi38150
  path: reviews/structured/20261021T114709Z-enterobactin-6-chebi38150/review.yaml
  label: Review of requires enterobactin(6−)
  kind: source
  ownership_note: The saved review is immutable. The shared review saver appends linked
    corrections.
checks:
- check_id: archive
  name: Compare each original pair with the reviewed revision
  command: git diff --exit-code e38176acac50ec69ce37a6732e1e970f6b551de5 -- reviews/structured/20261021T114708Z-divinyl-chlorophyll-b-chebi73115/review.yaml
    reviews/structured/20261021T114708Z-divinyl-chlorophyll-b-chebi73115/review.md
    reviews/structured/20261021T114709Z-echinenone-chebi4746/review.yaml reviews/structured/20261021T114709Z-echinenone-chebi4746/review.md
    reviews/structured/20261021T114709Z-enterobactin-1-chebi77805/review.yaml reviews/structured/20261021T114709Z-enterobactin-1-chebi77805/review.md
    reviews/structured/20261021T114709Z-enterobactin-6-chebi38150/review.yaml reviews/structured/20261021T114709Z-enterobactin-6-chebi38150/review.md
  exit_code: 0
  status: passed
  required: true
  summary: Both files of each pair match the committed originals.
  target_ids:
  - 20261021T114708Z-divinyl-chlorophyll-b-chebi73115
  - 20261021T114709Z-echinenone-chebi4746
  - 20261021T114709Z-enterobactin-1-chebi77805
  - 20261021T114709Z-enterobactin-6-chebi38150
  evidence_ids:
  - original-1
  - original-2
  - original-3
  - original-4
evidence:
- evidence_id: original-1
  kind: prior_review
  reference: reviews/structured/20261021T114708Z-divinyl-chlorophyll-b-chebi73115/review.yaml
  locator: evidence[5].summary, evidence[6].summary, evidence[14].locator, evidence[15].locator,
    evidence[16].locator, evidence[17].locator, evidence[17].summary, actions[0].acceptance_checks[0]
  accessed_at: '2027-01-01T23:50:49Z'
  support: supports
  snapshot_sha256: e293deaa692d6386fed60a13d67832bf1726cca850861dc90022f9ee8fc70c00
  summary: The YAML and its Markdown rendering contain the same original text. The
    recorded verdict remains needs_curation.
- evidence_id: original-2
  kind: prior_review
  reference: reviews/structured/20261021T114709Z-echinenone-chebi4746/review.yaml
  locator: evidence[5].summary, evidence[6].summary, evidence[12].summary, evidence[16].locator,
    evidence[17].locator, evidence[17].summary, evidence[18].locator, evidence[19].locator,
    evidence[20].locator, assessments[9].summary, assessments[10].summary, actions[0].acceptance_checks[0]
  accessed_at: '2027-01-01T23:50:49Z'
  support: supports
  snapshot_sha256: 34cebf978d2fed3b9d9e86204b359eb2064ce28cdc3a807e2e185308c7e9f4ed
  summary: The YAML and its Markdown rendering contain the same original text. The
    recorded verdict remains needs_curation.
- evidence_id: original-3
  kind: prior_review
  reference: reviews/structured/20261021T114709Z-enterobactin-1-chebi77805/review.yaml
  locator: summary, evidence[5].summary, evidence[6].summary, evidence[12].summary,
    evidence[15].summary, evidence[16].locator, evidence[16].summary, assessments[8].summary,
    assessments[9].summary, assessments[11].summary, assessments[11].topic, actions[0].acceptance_checks[0],
    limitations[4]
  accessed_at: '2027-01-01T23:50:49Z'
  support: supports
  snapshot_sha256: 78be8e16094a63d85d92de8e830b5ba686ccc1eb71d2de8bbe1065213e0d4c0f
  summary: The YAML and its Markdown rendering contain the same original text. The
    recorded verdict remains needs_curation.
- evidence_id: original-4
  kind: prior_review
  reference: reviews/structured/20261021T114709Z-enterobactin-6-chebi38150/review.yaml
  locator: evidence[5].summary, evidence[6].summary, evidence[12].summary, evidence[13].summary,
    evidence[15].summary, evidence[16].locator, evidence[16].summary, assessments[8].summary,
    assessments[9].summary, actions[0].acceptance_checks[0], limitations[4]
  accessed_at: '2027-01-01T23:50:49Z'
  support: supports
  snapshot_sha256: a5ed7f42e2a2744feba216d986ffde3d2ffdcc68f13283fe25e797a8616e21db
  summary: The YAML and its Markdown rendering contain the same original text. The
    recorded verdict remains needs_curation.
assessments:
- assessment_id: correction-1
  area: representation
  topic: Review of requires divinyl chlorophyll b
  outcome: supported
  summary: Only spaces have been inserted in the following fields. ChEBI references
    in these fields include CHEBI:73115.
  details: 'evidence[5].summary


    The official ChEBI Introduction and Licensing sections describe chemical entities/classes
    and CC BY 4.0. This supports chemical-source attribution, not a synthesized protein
    requirement.


    evidence[6].summary


    Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16, with
    original actual access timestamp retained. It does not assign a release to live
    backend responses or the original seed.


    evidence[14].locator


    PMID 15695432; DOI 10.1093/pcp/pci053; complete indexed abstract


    evidence[15].locator


    PMID 9452521; DOI 10.1007/pl00006294; complete indexed abstract


    evidence[16].locator


    PMID 20484022; DOI 10.1104/pp.110.158477; complete indexed abstract


    evidence[17].locator


    EC 2.5.1.62 reaction and comments


    evidence[17].summary


    The complete official EC 2.5.1.62 entry distinguishes chlorophyllide a from its
    chlorophyll a ester and uses phytyl diphosphate as donor. This is general ester/biosynthesis
    context, not an exact divinyl-b substrate assay.


    actions[0].acceptance_checks[0]


    Preserve neutral 73115, formyl substituent, both vinyl groups, Mg and stereochemistry.
    Do not transfer a-pigment reductase evidence to b or replace the ester with its
    precursor/monoanion.'
  target_ids:
  - 20261021T114708Z-divinyl-chlorophyll-b-chebi73115
  evidence_ids:
  - original-1
- assessment_id: correction-2
  area: representation
  topic: Review of requires echinenone
  outcome: supported
  summary: Only spaces have been inserted in the following fields.
  details: 'evidence[5].summary


    The official ChEBI Introduction and Licensing sections describe chemical entities/classes
    and CC BY 4.0. This supports chemical-source attribution, not a synthesized protein
    requirement.


    evidence[6].summary


    Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16, with
    original actual access timestamp retained. It does not assign a release to live
    backend responses or the original seed.


    evidence[12].summary


    The separate 3′-hydroxyechinenone is C40H54O2 with an additional stereospecified
    OH substituent; it is not the target one-oxygen echinenone. OCP evidence is not
    transferred solely from this hydroxylated congener.


    evidence[16].locator


    PMID 19366615; DOI 10.1016/j.bbabio.2009.01.011; complete indexed abstract


    evidence[17].locator


    PMID 17765578; DOI 10.1016/j.cbpb.2007.07.012; complete indexed abstract


    evidence[17].summary


    The complete primary abstract measures sea-urchin Paracentrotus lividus pigments
    and explicitly detects both all-trans and 9′-cis echinenone. The 9′-cis form predominates
    in the gonad. This supports bounded marine-invertebrate occurrence, not all-trans
    dominance in every tissue or a requirement in all invertebrates.


    evidence[18].locator


    PMID 5473895; DOI 10.1128/jb.104.1.272-274.1970; complete indexed abstract


    evidence[19].locator


    PMID 11697247; DOI 10.1639/0044-7447(2001)030[0179:cpatoc]2.0.co;2; complete indexed
    abstract


    evidence[20].locator


    PMID 23160982; DOI 10.1007/s00253-012-4570-6; complete indexed abstract


    assessments[9].summary


    The inspected OCP replacement experiment directly supports echinenone-bound photoactivation
    and photoprotection in the tested mutants. This is positive functional chromophore
    evidence, not merely evidence for 3′-hydroxyechinenone. The tested preparation/organism
    and carbonyl interpretation remain bounded; no universal protein dependence or
    native example promotion follows.


    assessments[10].summary


    Primary sea-urchin measurements support echinenone occurrence while distinguishing
    all-trans and dominant 9′-cis pools. Bacterial, algal and sediment studies support
    their own occurrence contexts. The source broad distribution and orange-red crystal
    background is retained as source provenance, not independently established for
    every taxon/isomer or isolated crystal preparation.


    actions[0].acceptance_checks[0]


    Preserve one-ketone echinenone and its source geometry. Keep 9′-cis occurrence
    and 3′-hydroxyechinenone separate, and qualify any protein/activity only against
    the tested exact pigment and native evidence workflow.'
  target_ids:
  - 20261021T114709Z-echinenone-chebi4746
  evidence_ids:
  - original-2
- assessment_id: correction-3
  area: representation
  topic: Review of requires enterobactin(1−)
  outcome: supported
  summary: Only spaces have been inserted in the following fields. ChEBI references
    in these fields include CHEBI:28855, CHEBI:28199, CHEBI:38150.
  details: 'summary


    Exact enterobactin(1−) ligand identity and bounded iron-chelation context are
    supported. One major finding concerns chemical-to-protein-trait equivalence. The
    source-attributed pH 7.3 prediction remains independently unresolved.


    evidence[5].summary


    The official ChEBI Introduction and Licensing sections describe chemical entities/classes
    and CC BY 4.0. This supports chemical-source attribution, not a synthesized protein
    requirement.


    evidence[6].summary


    Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16, with
    original actual access timestamp retained. It does not assign a release to live
    backend responses or the original seed.


    evidence[12].summary


    The external neutral enterobactin is C30H27N3O15 with six phenolic OH groups and
    source (3S,7S,11S) macrotriolide stereochemistry. Its explicit conjugate-base
    relations include both −1 and −6 target states.


    evidence[15].summary


    Ferrienterobactin(3−) has C30H21FeN3O15 and an explicit has-part relation to ligand
    38150. Definition/InChI identify FeIII; net −3 is complex charge, while the SMILES
    Fe−3 notation is bonding bookkeeping, not oxidation state−III. There is no separate
    has-part iron edge in this captured outgoing array.


    evidence[16].locator


    PMID 16819888; DOI 10.1021/ja062046j; complete indexed abstract


    evidence[16].summary


    The complete primary abstract compares catecholate ferrienterobactin3− with protonated
    neutral ferric enterobactin, using ferric/gallium complexes and salicylate model
    ligands. It reports spectroscopic/thermodynamic support for coordination change
    upon complex protonation. These measurements concern metal complexes/model ligands,
    not free monoanion prevalence at pH 7.3 or a free ligand serving as a protein
    cofactor.


    assessments[8].summary


    CHEBI:77805 is the iron-free ligand C30H26N3O15, net −1, with one source-encoded
    phenolate and five remaining phenolic OH groups. The cyclic triester/three amide
    scaffold and (3S,7S,11S) stereochemistry are retained. Its copied definition matches
    the exact source state. Neutral 28855 and ferric 28199 are distinct entities.


    assessments[9].summary


    The ferric-complex comparison and primary coordination work positively support
    a chemically specific iron-chelation context. Ligand −6 plus FeIII yields complex
    −3; subsequent complex protonation can change coordination. This does not equate
    free ligand, ferric complex, protonated complex or salicylate model analogues.


    assessments[11].summary


    The target explicitly attributes the pH 7.3-major-microspecies assertion to Marvin
    v6.2.0. That is a source-reported computational prediction, not a newly reproduced
    calculation or experimental free-ligand titration. The inspected ferric-complex
    protonation experiments neither independently establish nor directly refute that
    free-monoanion population.


    assessments[11].topic


    Marvin-predicted free-ligand population at pH 7.3


    actions[0].acceptance_checks[0]


    Preserve CHEBI:77805, its −1 charge and one phenolate, and (3S,7S,11S) scaffold.
    Distinguish neutral 28855, alternate ligand charge and ferrienterobactin 28199;
    source prediction or complex recognition must not qualify an exact free-anion
    COFACTOR role.


    limitations[4]


    The primary coordination article was used at complete indexed-abstract level.
    Its PMC fullTextXML fetch returned 406 and raw PMC HTML was a browser challenge,
    both excluded as scientific evidence. The DOI-specific search for the older equilibrium
    paper returned zero results; no conclusion is drawn from that bounded lookup.
    Exact free-state populations and individual protein requirements are not established.'
  target_ids:
  - 20261021T114709Z-enterobactin-1-chebi77805
  evidence_ids:
  - original-3
- assessment_id: correction-4
  area: representation
  topic: Review of requires enterobactin(6−)
  outcome: supported
  summary: Only spaces have been inserted in the following fields. ChEBI references
    in these fields include CHEBI:28855, CHEBI:28199, CHEBI:38150.
  details: 'evidence[5].summary


    The official ChEBI Introduction and Licensing sections describe chemical entities/classes
    and CC BY 4.0. This supports chemical-source attribution, not a synthesized protein
    requirement.


    evidence[6].summary


    Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16, with
    original actual access timestamp retained. It does not assign a release to live
    backend responses or the original seed.


    evidence[12].summary


    The external neutral enterobactin is C30H27N3O15 with six phenolic OH groups and
    source (3S,7S,11S) macrotriolide stereochemistry. Its explicit conjugate-base
    relations include both −1 and −6 target states.


    evidence[13].summary


    The alternate source state is C30H26N3O15,−1, with one phenolic OH deprotonated;
    its pH 7.3-major-microspecies assertion is explicitly attributed to Marvin 6.2.0,
    not an inspected experimental population.


    evidence[15].summary


    Ferrienterobactin(3−) has C30H21FeN3O15 and an explicit has-part relation to ligand
    38150. Definition/InChI identify FeIII; net −3 is complex charge, while the SMILES
    Fe−3 notation is bonding bookkeeping, not oxidation state−III. There is no separate
    has-part iron edge in this captured outgoing array.


    evidence[16].locator


    PMID 16819888; DOI 10.1021/ja062046j; complete indexed abstract


    evidence[16].summary


    The complete primary abstract compares catecholate ferrienterobactin3− with protonated
    neutral ferric enterobactin, using ferric/gallium complexes and salicylate model
    ligands. It reports spectroscopic/thermodynamic support for coordination change
    upon complex protonation. These measurements concern metal complexes/model ligands,
    not free monoanion prevalence at pH 7.3 or a free ligand serving as a protein
    cofactor.


    assessments[8].summary


    CHEBI:38150 is the iron-free ligand C30H21N3O15, net −6, with all six phenolic
    oxygens deprotonated. The cyclic triester/three amide scaffold and (3S,7S,11S)
    stereochemistry are retained. Its source prose definition is null; structure,
    formula, name and relations still establish chemical identity, so no mandatory-prose
    defect is inferred. Neutral 28855 and ferric 28199 are distinct entities.


    assessments[9].summary


    The ferric-complex comparison and primary coordination work positively support
    a chemically specific iron-chelation context. Ligand −6 plus FeIII yields complex
    −3; subsequent complex protonation can change coordination. This does not equate
    free ligand, ferric complex, protonated complex or salicylate model analogues.


    actions[0].acceptance_checks[0]


    Preserve CHEBI:38150, its −6 charge and six phenolates, and (3S,7S,11S) scaffold.
    Distinguish neutral 28855, alternate ligand charge and ferrienterobactin 28199;
    source prediction or complex recognition must not qualify an exact free-anion
    COFACTOR role.


    limitations[4]


    The primary coordination article was used at complete indexed-abstract level.
    Its PMC fullTextXML fetch returned 406 and raw PMC HTML was a browser challenge,
    both excluded as scientific evidence. The DOI-specific search for the older equilibrium
    paper returned zero results; no conclusion is drawn from that bounded lookup.
    Exact free-state populations and individual protein requirements are not established.'
  target_ids:
  - 20261021T114709Z-enterobactin-6-chebi38150
  evidence_ids:
  - original-4
findings: []
actions: []
limitations:
- Literature support was not reassessed. No scientific finding or recommendation is
  revised.
related_reviews:
- repository: CultureBotAI/proteintraitsmech
  review_id: 20261021T114708Z-divinyl-chlorophyll-b-chebi73115
  relationship: corrects spacing only
- repository: CultureBotAI/proteintraitsmech
  review_id: 20261021T114709Z-echinenone-chebi4746
  relationship: corrects spacing only
- repository: CultureBotAI/proteintraitsmech
  review_id: 20261021T114709Z-enterobactin-1-chebi77805
  relationship: corrects spacing only
- repository: CultureBotAI/proteintraitsmech
  review_id: 20261021T114709Z-enterobactin-6-chebi38150
  relationship: corrects spacing only
```
