# Spacing of identifiers in the FAD, Fe and Fe-S cluster reviews (#1641)

- Review: 20270101T235035Z-review-prose-1641
- Repository: CultureBotAI/proteintraitsmech
- Started UTC: 2027-01-01T23:41:50Z
- Finished UTC: 2027-01-01T23:50:35Z
- Reviewer: Codex (not_applicable)
- Completion: completed
- Verdict: not_assessed
- Scientific review: false

## Summary

Each entry gives the corrected reading of a field in the linked observation. Field indexes start at zero. The original reviews, identifiers, values, URLs and verdicts remain unchanged.

## Scope And Provenance

This correction covers the specified fields at Git revision e38176acac50ec69ce37a6732e1e970f6b551de5.

Selection: All 3 saved review pairs identified in issue #1641.
Coverage: full; 3 reviewed / 3 in the declared population.
Source: git_commit at Git base e38176acac50ec69ce37a6732e1e970f6b551de5.
Working-tree hashes do not imply those bytes were committed.

| Target | Path / selector | Kind | Label |
| --- | --- | --- | --- |
| 20261021T120310Z-fad-chebi16238 | reviews/structured/20261021T120310Z-fad-chebi16238/review.yaml | source | Review of requires FAD |
| 20261021T120310Z-fe-chebi18248 | reviews/structured/20261021T120310Z-fe-chebi18248/review.yaml | source | Review of requires Fe |
| 20261021T120311Z-fe-s-cluster-chebi30408 | reviews/structured/20261021T120311Z-fe-s-cluster-chebi30408/review.yaml | source | Review of requires Fe-S cluster |

## Validation

| Check | Status | Required | Targets | Result |
| --- | --- | --- | --- | --- |
| Compare each original pair with the reviewed revision | passed | True | 20261021T120310Z-fad-chebi16238, 20261021T120310Z-fe-chebi18248, 20261021T120311Z-fe-s-cluster-chebi30408 | Both files of each pair match the committed originals. |

## Scientific And Domain Assessments

### Review of requires FAD

representation: supported. Targets: 20261021T120310Z-fad-chebi16238.

Only spaces have been inserted in the following fields. ChEBI references in these fields include CHEBI:57692, CHEBI:23357, CHEBI:52206, CHEBI:16238.

evidence[5].summary

The official ChEBI Introduction and Licensing sections identify a chemical-entity ontology and CC BY 4.0. This supports chemical-source attribution, not equality to a synthesized protein requirement.

evidence[6].summary

Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16. Original actual access time and digest are preserved; this is not a release pin for the live backend or original seed.

evidence[8].summary

CHEBI:16238 is neutral oxidized FAD, C27H33N9O15P2, charge 0, with a 5-prime adenosyldiphosphoribityl substituent at flavin N10. The two phosphate OH groups, imide N3-H and seven specified ribityl/ribose stereocentres are encoded in the exact structure. Direct roles include cofactor and prosthetic group plus organism-metabolite roles. The trianion 57692 is its conjugate base, not a reduced form.

evidence[9].summary

Cofactor is a biochemical role for an organic molecule or ion required by an enzyme, under biochemical role 52206. It is not itself a chemical molecule or a protein-requirement class.

evidence[10].summary

Prosthetic group denotes a tightly bound specific nonpolypeptide unit involved in protein biological activity; its explicit parent is cofactor 23357.

evidence[11].summary

The broader flavin adenine dinucleotide chemical class has null prose, formula and default structure in this response, with direct cofactor role and flavin/flavin-nucleotide/dinucleotide parents. It is distinct from the exact neutral entry 16238.

evidence[13].summary

CHEBI:57692 has C27H30N9O15P2 and charge −3, with two phosphate O− groups and one imide N3 anion. It retains the same stereochemistry and oxidized connectivity; its three-proton difference is acid-base chemistry, not FAD reduction.

evidence[17].summary

PMID 24643482, DOI 10.1007/s10719-014-9518-x: the complete abstract reports rabbit antibodies to D-ribitol conjugates and riboflavin/capsular-polysaccharide recognition. It does not establish a FAD enzyme requirement or the exact neutral FAD state.

evidence[18].summary

PMID 25108762, DOI 10.1007/s10719-014-9539-5: the complete abstract reports D-ribitol 5 phosphate antibody cross-reactivity, including 3.4 percent with FAD. Antibody recognition is not cofactor-dependence evidence, and FMN-specific conclusions are not transferred to FAD.

evidence[19].summary

PMID 21988831, DOI 10.1038/msb.2011.65: complete indexed abstract describes iJO1366 E.coli metabolic reconstruction and knockout growth screening. This is source-origin context, not direct FAD neutral-state measurement.

evidence[20].summary

PMID 19425150: complete indexed abstract describes a Mus musculus genome-scale metabolic reconstruction and in-silico growth. The response supplies no DOI. This is origin/model context, not direct isolation or neutral FAD population evidence.

evidence[21].summary

DOI 10.1038/nbt.2488 resolves to PMID 23455439, the Recon2 human metabolic reconstruction. Its complete abstract reports integration, predictions and cell-type models; it does not determine the exact FAD protonation state.

evidence[22].summary

The complete IUBMB EC 1.1.3.4 entry identifies glucose oxidase as an FAD flavoprotein and supplies its glucose/oxygen reaction. This is positive FAD-enzyme context, not a measurement of the exact neutral chemical in a protein.

evidence[23].locator

Successful full-text XML: free-flavin methods, pH results, Fig 1/Table 1 and Conclusions; supplementary material not inspected

evidence[23].summary

PMID 39263436, DOI 10.1039/d4ra05540c: inspected primary free-solution fluorescence/CD/pH results and Fig 1/Table 1 distinguish N3 deprotonation from adenine protonation and molecular conformation. FAD fitted alkaline transitions near 10.8 are condition-dependent; no universal protein-bound pKa or exact neutral physiological population is inferred.

actions[0].description

Update build in scripts/seed_chebi_cofactor.py to remove chemical-to-protein-trait equality from xrefs while preserving supported chemical grounding and provenance. Retain the exact neutral chemical as source grounding while explicitly adjudicating whether the intended protein requirement is that state or a broader FAD concept; do not automatically substitute 57692 or reduced flavin forms. Adjudicate the activity-relative role before adding a COFACTOR chemical_participant. If that role is not supported, retain provenance and explicit uncertainty without inventing a participant. Do not relocate the equality to mapped_xrefs, merge chemical states or promote protein examples or native status.

### Review of requires Fe

representation: supported. Targets: 20261021T120310Z-fe-chebi18248.

Only spaces have been inserted in the following fields. ChEBI references in these fields include CHEBI:18248, CHEBI:24875, CHEBI:29033, CHEBI:29034, CHEBI:52206.

evidence[5].locator

Header and exact row 71

evidence[5].summary

The captured row 71 persists CHEBI:18248, Fe, iron_ion and metals. This corroborates local alignment output provenance, not an independently inspected upstream table release or protein requirement.

evidence[7].summary

The official ChEBI Introduction and Licensing sections identify a chemical-entity ontology and CC BY 4.0. This supports chemical-source attribution, not equality to a synthesized protein requirement.

evidence[8].summary

Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16. Original actual access time and digest are preserved; this is not a release pin for the live backend or original seed.

evidence[10].summary

CHEBI:18248 is iron atom: atomic number 26, formula Fe, charge 0, SMILES [Fe], InChI=1S/Fe. Fe/iron aliases and the copied definition agree. Direct roles are micronutrient and E.coli metabolite, with iron-group-element-atom parent; the inspected outgoing relations do not directly assert cofactor. This is the same element as the label, not a wrong-element collision.

evidence[11].summary

Cofactor is a biochemical role for an organic molecule or ion required by an enzyme, under biochemical role 52206. It is not itself a chemical molecule or a protein-requirement class.

evidence[15].summary

Iron cation is a generic chemical class with formula Fe but null specified charge and default structure. It directly has cofactor role and is distinct from neutral iron atom.

evidence[16].summary

Iron(2+) is the monatomic Fe2+ chemical, charge +2 and SMILES [Fe+2], with direct cofactor role. It is a comparison, not an automatically selected repair for the unresolved alignment scope.

evidence[17].summary

Iron(3+) is the monatomic Fe3+ chemical, charge +3 and SMILES [Fe+3], with direct cofactor role. It is chemically distinct from neutral iron and Fe2+; role membership alone does not select the intended state.

evidence[18].summary

The inspected RSC element identity and fact box give Fe, atomic number 26 and CAS 7439-89-6, agreeing with the source element. Only elemental identity is used; broad statements about universal life/biological need are not promoted to exact-state requirements.

evidence[19].summary

The complete IUBMB EC 1.14.11.2 entry explicitly requires Fe2+ and ascorbate for procollagen-proline 4-dioxygenase. It provides positive ion-specific enzyme context, not evidence for neutral iron atom 18248. Original experimental papers in its reference list were not independently inspected.

evidence[20].summary

PMID 21988831, DOI 10.1038/msb.2011.65: the complete abstract describes the iJO1366 metabolic reconstruction and growth screen. It is source-origin context, not direct measurement of elemental neutral iron in an enzyme.

assessments[4].summary

Fe and the copied atomic-number 26 definition correctly identify iron, and CHEBI 18248 specifically encodes a neutral atom. The local iron_ion token is RELATED_SYNONYM, so it is not treated as an exact-equivalence assertion or a wrong-element blocker. Ionic and element-level scope still require adjudication.

assessments[9].summary

Captured crosswalk row 71 and the maintained alignment emitter explain Fe/iron_ion/metals output. Current official chemistry agrees with the element name but leaves physiological state unresolved. The upstream MGA table/release was not independently inspected; neither the crosswalk nor the model-origin annotation is experimental qualification.

findings[0].description

The neutral iron chemical 18248 is asserted in the xrefs field of a protein-requirement class. Chemical/elemental identity and positive Fe2+ enzyme evidence cannot make the neutral atom and protein requirement equivalent.

actions[0].description

Update build_aligned in scripts/seed_cofactor_alignment.py and its maintained input/registered override to remove chemical-to-protein-trait equality from xrefs while preserving supported chemical grounding and provenance. Resolve the intended elemental/ionic scope from maintained curation evidence before choosing a participant; do not automatically replace 18248 with 24875, 29033 or 29034. Adjudicate the activity-relative role before adding a COFACTOR chemical_participant. If that role is not supported, retain provenance and explicit uncertainty without inventing a participant. Do not relocate the equality to mapped_xrefs, merge chemical states or promote protein examples or native status.

### Review of requires Fe-S cluster

representation: supported. Targets: 20261021T120311Z-fe-s-cluster-chebi30408.

Only spaces have been inserted in the following fields. ChEBI references in these fields include CHEBI:30408, CHEBI:25214, CHEBI:26348, CHEBI:23357, CHEBI:52206, CHEBI:33892.

evidence[5].locator

Header and exact row 126

evidence[5].summary

The captured row 126 persists CHEBI:30408, Fe-S cluster, iron_sulfur_clusters and metals. This corroborates local alignment output provenance, not an independently inspected upstream table release or protein requirement.

evidence[7].summary

The official ChEBI Introduction and Licensing sections identify a chemical-entity ontology and CC BY 4.0. This supports chemical-source attribution, not equality to a synthesized protein requirement.

evidence[8].summary

Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16. Original actual access time and digest are preserved; this is not a release pin for the live backend or original seed.

evidence[10].summary

CHEBI:30408 is the generic iron-sulfur-cluster class, defined by two or more iron atoms with bridging sulfur ligands. Its formula/charge and default structure are null, appropriate for variable composition. Outgoing structural parents are metal-sulfur cluster 25214 and iron coordination entity 33892. The displayed prosthetic-group role is inherited through 25214, not a direct has_role edge on 30408.

evidence[11].summary

Cofactor is a biochemical role for an organic molecule or ion required by an enzyme, under biochemical role 52206. It is not itself a chemical molecule or a protein-requirement class.

evidence[12].summary

Metal-sulfur cluster is a unit with two or more metal atoms and bridging sulfur ligands. Its outgoing relations directly assert prosthetic-group role 26348 and heteronuclear-cluster parent; this supplies the inherited role context for 30408.

evidence[14].summary

Prosthetic group is a tightly bound specific nonpolypeptide unit involved in protein activity, with cofactor 23357 as parent. This is role ancestry, not a molecule or qualified universal requirement.

evidence[15].summary

The source Fe2S2 cluster class explicitly contains two iron and two sulfur atoms, with 30408 as parent. No unique formula, charge or default structure is supplied in this class response.

evidence[16].summary

The source Fe4S4 cluster class explicitly contains four iron and four sulfur atoms, with 30408 as parent. It is one cluster subclass, not a replacement for the generic class or every protein-bound state.

evidence[17].summary

PMID 2726740, DOI 10.1073/pnas.86.10.3639: the complete abstract compares activated pig-heart aconitase containing a 4Fe4S cluster at 2.5 angstrom resolution with inactive 3Fe4S enzyme. Activation inserts iron isomorphously; the additional iron has a water/hydroxyl ligand, consistent with no free cysteine at that position. This is positive catalytic-cluster context, not evidence that every Fe-S cluster has one stoichiometry or all-cysteine ligation.

assessments[5].summary

The primary abstract supplies a concrete active 4Fe4S versus inactive 3Fe4S aconitase comparison and identifies solvent ligation of the inserted iron. It supports an Fe-S enzyme-cofactor example in that experimental context without making all clusters electron-transfer-only, all-cysteine-ligated or universally required.

assessments[6].summary

Although the actual local emitter is the alignment script, current source hierarchy independently supplies prosthetic-group context: 30408 is_a 25214, 25214 has_role 26348, and 26348 is_a 23357. The broad local cofactor-requirement parent is not contradicted by that path. The role display is not misreported as a direct 30408 edge or per-protein qualification.

assessments[9].summary

Captured row 126 and build_aligned explain the name/category output, while the ChEBI helper supplies source chemistry and licence. Current inherited role support is separately inspected; it does not establish which original upstream MGA table/release was used or certify the chemical-to-protein transform.

## Findings

No findings recorded within this review's declared scope.

## Recommended Actions And Acceptance Checks

## Category Boundaries


## Evidence

| Evidence | Reference / locator | Support | Observation |
| --- | --- | --- | --- |
| original-1 | reviews/structured/20261021T120310Z-fad-chebi16238/review.yaml; evidence[5].summary, evidence[6].summary, evidence[8].summary, evidence[9].summary, evidence[10].summary, evidence[11].summary, evidence[13].summary, evidence[17].summary, evidence[18].summary, evidence[19].summary, evidence[20].summary, evidence[21].summary, evidence[22].summary, evidence[23].locator, evidence[23].summary, actions[0].description | supports | The YAML and its Markdown rendering contain the same original text. The recorded verdict remains needs_curation. |
| original-2 | reviews/structured/20261021T120310Z-fe-chebi18248/review.yaml; evidence[5].locator, evidence[5].summary, evidence[7].summary, evidence[8].summary, evidence[10].summary, evidence[11].summary, evidence[15].summary, evidence[16].summary, evidence[17].summary, evidence[18].summary, evidence[19].summary, evidence[20].summary, assessments[4].summary, assessments[9].summary, findings[0].description, actions[0].description | supports | The YAML and its Markdown rendering contain the same original text. The recorded verdict remains needs_curation. |
| original-3 | reviews/structured/20261021T120311Z-fe-s-cluster-chebi30408/review.yaml; evidence[5].locator, evidence[5].summary, evidence[7].summary, evidence[8].summary, evidence[10].summary, evidence[11].summary, evidence[12].summary, evidence[14].summary, evidence[15].summary, evidence[16].summary, evidence[17].summary, assessments[5].summary, assessments[6].summary, assessments[9].summary | supports | The YAML and its Markdown rendering contain the same original text. The recorded verdict remains needs_curation. |

## Limits And Additional Notes

- Literature support was not reassessed. No scientific finding or recommendation is revised.

## Complete Structured Record

The sibling review.yaml is authoritative.

```yaml
schema_version: 1.0.0
review_id: 20270101T235035Z-review-prose-1641
kind: repository
repository: CultureBotAI/proteintraitsmech
title: Spacing of identifiers in the FAD, Fe and Fe-S cluster reviews (#1641)
started_at: '2027-01-01T23:41:50Z'
finished_at: '2027-01-01T23:50:35Z'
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
  - path: reviews/structured/20261021T120310Z-fad-chebi16238/review.md
    sha256: 5738700b576cc654cfa2ee3f50f7f2bfbc72efb32c8160e8b1c80e0bb5d1b0fc
    role: context
  - path: reviews/structured/20261021T120310Z-fad-chebi16238/review.yaml
    sha256: a6b7f1dd962ccac2e31e584eeb32d21ac4fe8052113adac36ec5eb1ed78d9bad
    role: target
  - path: reviews/structured/20261021T120310Z-fe-chebi18248/review.md
    sha256: 9cb132282d8093353175a3f350429d62e5da68240eb824855aa37cd5c24508c2
    role: context
  - path: reviews/structured/20261021T120310Z-fe-chebi18248/review.yaml
    sha256: 1650ebc711fbd14ee2ba17ce8045b007d3d902457c04cb8e47ff3ac8fc746e20
    role: target
  - path: reviews/structured/20261021T120311Z-fe-s-cluster-chebi30408/review.md
    sha256: 48852ffb60755fabb8ffe3016e8cd96f6de61765b2c0236da8ffc0766b45778d
    role: context
  - path: reviews/structured/20261021T120311Z-fe-s-cluster-chebi30408/review.yaml
    sha256: 2ca350845bd7960d9805b90c2ab85be94cd8c192da924cecc52896a25962d8cc
    role: target
  - path: schema/record_review.yaml
    sha256: 229baf9b69118a1fe318e4c31085c0820e4e3d1365e7b04d6ace451b7c35f9bb
    role: context
  - path: scripts/record_review.py
    sha256: 95a4ec41e38ec47ba3578e76838c46a0adbf47e49ad3636524735d08cfcb1c4d
    role: context
scope:
  description: This correction covers the specified fields at Git revision e38176acac50ec69ce37a6732e1e970f6b551de5.
  selection: 'All 3 saved review pairs identified in issue #1641.'
  coverage: full
  population_size: 3
  reviewed_target_ids:
  - 20261021T120310Z-fad-chebi16238
  - 20261021T120310Z-fe-chebi18248
  - 20261021T120311Z-fe-s-cluster-chebi30408
targets:
- target_id: 20261021T120310Z-fad-chebi16238
  path: reviews/structured/20261021T120310Z-fad-chebi16238/review.yaml
  label: Review of requires FAD
  kind: source
  ownership_note: The saved review is immutable. The shared review saver appends linked
    corrections.
- target_id: 20261021T120310Z-fe-chebi18248
  path: reviews/structured/20261021T120310Z-fe-chebi18248/review.yaml
  label: Review of requires Fe
  kind: source
  ownership_note: The saved review is immutable. The shared review saver appends linked
    corrections.
- target_id: 20261021T120311Z-fe-s-cluster-chebi30408
  path: reviews/structured/20261021T120311Z-fe-s-cluster-chebi30408/review.yaml
  label: Review of requires Fe-S cluster
  kind: source
  ownership_note: The saved review is immutable. The shared review saver appends linked
    corrections.
checks:
- check_id: archive
  name: Compare each original pair with the reviewed revision
  command: git diff --exit-code e38176acac50ec69ce37a6732e1e970f6b551de5 -- reviews/structured/20261021T120310Z-fad-chebi16238/review.yaml
    reviews/structured/20261021T120310Z-fad-chebi16238/review.md reviews/structured/20261021T120310Z-fe-chebi18248/review.yaml
    reviews/structured/20261021T120310Z-fe-chebi18248/review.md reviews/structured/20261021T120311Z-fe-s-cluster-chebi30408/review.yaml
    reviews/structured/20261021T120311Z-fe-s-cluster-chebi30408/review.md
  exit_code: 0
  status: passed
  required: true
  summary: Both files of each pair match the committed originals.
  target_ids:
  - 20261021T120310Z-fad-chebi16238
  - 20261021T120310Z-fe-chebi18248
  - 20261021T120311Z-fe-s-cluster-chebi30408
  evidence_ids:
  - original-1
  - original-2
  - original-3
evidence:
- evidence_id: original-1
  kind: prior_review
  reference: reviews/structured/20261021T120310Z-fad-chebi16238/review.yaml
  locator: evidence[5].summary, evidence[6].summary, evidence[8].summary, evidence[9].summary,
    evidence[10].summary, evidence[11].summary, evidence[13].summary, evidence[17].summary,
    evidence[18].summary, evidence[19].summary, evidence[20].summary, evidence[21].summary,
    evidence[22].summary, evidence[23].locator, evidence[23].summary, actions[0].description
  accessed_at: '2027-01-01T23:50:35Z'
  support: supports
  snapshot_sha256: a6b7f1dd962ccac2e31e584eeb32d21ac4fe8052113adac36ec5eb1ed78d9bad
  summary: The YAML and its Markdown rendering contain the same original text. The
    recorded verdict remains needs_curation.
- evidence_id: original-2
  kind: prior_review
  reference: reviews/structured/20261021T120310Z-fe-chebi18248/review.yaml
  locator: evidence[5].locator, evidence[5].summary, evidence[7].summary, evidence[8].summary,
    evidence[10].summary, evidence[11].summary, evidence[15].summary, evidence[16].summary,
    evidence[17].summary, evidence[18].summary, evidence[19].summary, evidence[20].summary,
    assessments[4].summary, assessments[9].summary, findings[0].description, actions[0].description
  accessed_at: '2027-01-01T23:50:35Z'
  support: supports
  snapshot_sha256: 1650ebc711fbd14ee2ba17ce8045b007d3d902457c04cb8e47ff3ac8fc746e20
  summary: The YAML and its Markdown rendering contain the same original text. The
    recorded verdict remains needs_curation.
- evidence_id: original-3
  kind: prior_review
  reference: reviews/structured/20261021T120311Z-fe-s-cluster-chebi30408/review.yaml
  locator: evidence[5].locator, evidence[5].summary, evidence[7].summary, evidence[8].summary,
    evidence[10].summary, evidence[11].summary, evidence[12].summary, evidence[14].summary,
    evidence[15].summary, evidence[16].summary, evidence[17].summary, assessments[5].summary,
    assessments[6].summary, assessments[9].summary
  accessed_at: '2027-01-01T23:50:35Z'
  support: supports
  snapshot_sha256: 2ca350845bd7960d9805b90c2ab85be94cd8c192da924cecc52896a25962d8cc
  summary: The YAML and its Markdown rendering contain the same original text. The
    recorded verdict remains needs_curation.
assessments:
- assessment_id: correction-1
  area: representation
  topic: Review of requires FAD
  outcome: supported
  summary: Only spaces have been inserted in the following fields. ChEBI references
    in these fields include CHEBI:57692, CHEBI:23357, CHEBI:52206, CHEBI:16238.
  details: 'evidence[5].summary


    The official ChEBI Introduction and Licensing sections identify a chemical-entity
    ontology and CC BY 4.0. This supports chemical-source attribution, not equality
    to a synthesized protein requirement.


    evidence[6].summary


    Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16. Original
    actual access time and digest are preserved; this is not a release pin for the
    live backend or original seed.


    evidence[8].summary


    CHEBI:16238 is neutral oxidized FAD, C27H33N9O15P2, charge 0, with a 5-prime adenosyldiphosphoribityl
    substituent at flavin N10. The two phosphate OH groups, imide N3-H and seven specified
    ribityl/ribose stereocentres are encoded in the exact structure. Direct roles
    include cofactor and prosthetic group plus organism-metabolite roles. The trianion
    57692 is its conjugate base, not a reduced form.


    evidence[9].summary


    Cofactor is a biochemical role for an organic molecule or ion required by an enzyme,
    under biochemical role 52206. It is not itself a chemical molecule or a protein-requirement
    class.


    evidence[10].summary


    Prosthetic group denotes a tightly bound specific nonpolypeptide unit involved
    in protein biological activity; its explicit parent is cofactor 23357.


    evidence[11].summary


    The broader flavin adenine dinucleotide chemical class has null prose, formula
    and default structure in this response, with direct cofactor role and flavin/flavin-nucleotide/dinucleotide
    parents. It is distinct from the exact neutral entry 16238.


    evidence[13].summary


    CHEBI:57692 has C27H30N9O15P2 and charge −3, with two phosphate O− groups and
    one imide N3 anion. It retains the same stereochemistry and oxidized connectivity;
    its three-proton difference is acid-base chemistry, not FAD reduction.


    evidence[17].summary


    PMID 24643482, DOI 10.1007/s10719-014-9518-x: the complete abstract reports rabbit
    antibodies to D-ribitol conjugates and riboflavin/capsular-polysaccharide recognition.
    It does not establish a FAD enzyme requirement or the exact neutral FAD state.


    evidence[18].summary


    PMID 25108762, DOI 10.1007/s10719-014-9539-5: the complete abstract reports D-ribitol
    5 phosphate antibody cross-reactivity, including 3.4 percent with FAD. Antibody
    recognition is not cofactor-dependence evidence, and FMN-specific conclusions
    are not transferred to FAD.


    evidence[19].summary


    PMID 21988831, DOI 10.1038/msb.2011.65: complete indexed abstract describes iJO1366
    E.coli metabolic reconstruction and knockout growth screening. This is source-origin
    context, not direct FAD neutral-state measurement.


    evidence[20].summary


    PMID 19425150: complete indexed abstract describes a Mus musculus genome-scale
    metabolic reconstruction and in-silico growth. The response supplies no DOI. This
    is origin/model context, not direct isolation or neutral FAD population evidence.


    evidence[21].summary


    DOI 10.1038/nbt.2488 resolves to PMID 23455439, the Recon2 human metabolic reconstruction.
    Its complete abstract reports integration, predictions and cell-type models; it
    does not determine the exact FAD protonation state.


    evidence[22].summary


    The complete IUBMB EC 1.1.3.4 entry identifies glucose oxidase as an FAD flavoprotein
    and supplies its glucose/oxygen reaction. This is positive FAD-enzyme context,
    not a measurement of the exact neutral chemical in a protein.


    evidence[23].locator


    Successful full-text XML: free-flavin methods, pH results, Fig 1/Table 1 and Conclusions;
    supplementary material not inspected


    evidence[23].summary


    PMID 39263436, DOI 10.1039/d4ra05540c: inspected primary free-solution fluorescence/CD/pH
    results and Fig 1/Table 1 distinguish N3 deprotonation from adenine protonation
    and molecular conformation. FAD fitted alkaline transitions near 10.8 are condition-dependent;
    no universal protein-bound pKa or exact neutral physiological population is inferred.


    actions[0].description


    Update build in scripts/seed_chebi_cofactor.py to remove chemical-to-protein-trait
    equality from xrefs while preserving supported chemical grounding and provenance.
    Retain the exact neutral chemical as source grounding while explicitly adjudicating
    whether the intended protein requirement is that state or a broader FAD concept;
    do not automatically substitute 57692 or reduced flavin forms. Adjudicate the
    activity-relative role before adding a COFACTOR chemical_participant. If that
    role is not supported, retain provenance and explicit uncertainty without inventing
    a participant. Do not relocate the equality to mapped_xrefs, merge chemical states
    or promote protein examples or native status.'
  target_ids:
  - 20261021T120310Z-fad-chebi16238
  evidence_ids:
  - original-1
- assessment_id: correction-2
  area: representation
  topic: Review of requires Fe
  outcome: supported
  summary: Only spaces have been inserted in the following fields. ChEBI references
    in these fields include CHEBI:18248, CHEBI:24875, CHEBI:29033, CHEBI:29034, CHEBI:52206.
  details: 'evidence[5].locator


    Header and exact row 71


    evidence[5].summary


    The captured row 71 persists CHEBI:18248, Fe, iron_ion and metals. This corroborates
    local alignment output provenance, not an independently inspected upstream table
    release or protein requirement.


    evidence[7].summary


    The official ChEBI Introduction and Licensing sections identify a chemical-entity
    ontology and CC BY 4.0. This supports chemical-source attribution, not equality
    to a synthesized protein requirement.


    evidence[8].summary


    Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16. Original
    actual access time and digest are preserved; this is not a release pin for the
    live backend or original seed.


    evidence[10].summary


    CHEBI:18248 is iron atom: atomic number 26, formula Fe, charge 0, SMILES [Fe],
    InChI=1S/Fe. Fe/iron aliases and the copied definition agree. Direct roles are
    micronutrient and E.coli metabolite, with iron-group-element-atom parent; the
    inspected outgoing relations do not directly assert cofactor. This is the same
    element as the label, not a wrong-element collision.


    evidence[11].summary


    Cofactor is a biochemical role for an organic molecule or ion required by an enzyme,
    under biochemical role 52206. It is not itself a chemical molecule or a protein-requirement
    class.


    evidence[15].summary


    Iron cation is a generic chemical class with formula Fe but null specified charge
    and default structure. It directly has cofactor role and is distinct from neutral
    iron atom.


    evidence[16].summary


    Iron(2+) is the monatomic Fe2+ chemical, charge +2 and SMILES [Fe+2], with direct
    cofactor role. It is a comparison, not an automatically selected repair for the
    unresolved alignment scope.


    evidence[17].summary


    Iron(3+) is the monatomic Fe3+ chemical, charge +3 and SMILES [Fe+3], with direct
    cofactor role. It is chemically distinct from neutral iron and Fe2+; role membership
    alone does not select the intended state.


    evidence[18].summary


    The inspected RSC element identity and fact box give Fe, atomic number 26 and
    CAS 7439-89-6, agreeing with the source element. Only elemental identity is used;
    broad statements about universal life/biological need are not promoted to exact-state
    requirements.


    evidence[19].summary


    The complete IUBMB EC 1.14.11.2 entry explicitly requires Fe2+ and ascorbate for
    procollagen-proline 4-dioxygenase. It provides positive ion-specific enzyme context,
    not evidence for neutral iron atom 18248. Original experimental papers in its
    reference list were not independently inspected.


    evidence[20].summary


    PMID 21988831, DOI 10.1038/msb.2011.65: the complete abstract describes the iJO1366
    metabolic reconstruction and growth screen. It is source-origin context, not direct
    measurement of elemental neutral iron in an enzyme.


    assessments[4].summary


    Fe and the copied atomic-number 26 definition correctly identify iron, and CHEBI
    18248 specifically encodes a neutral atom. The local iron_ion token is RELATED_SYNONYM,
    so it is not treated as an exact-equivalence assertion or a wrong-element blocker.
    Ionic and element-level scope still require adjudication.


    assessments[9].summary


    Captured crosswalk row 71 and the maintained alignment emitter explain Fe/iron_ion/metals
    output. Current official chemistry agrees with the element name but leaves physiological
    state unresolved. The upstream MGA table/release was not independently inspected;
    neither the crosswalk nor the model-origin annotation is experimental qualification.


    findings[0].description


    The neutral iron chemical 18248 is asserted in the xrefs field of a protein-requirement
    class. Chemical/elemental identity and positive Fe2+ enzyme evidence cannot make
    the neutral atom and protein requirement equivalent.


    actions[0].description


    Update build_aligned in scripts/seed_cofactor_alignment.py and its maintained
    input/registered override to remove chemical-to-protein-trait equality from xrefs
    while preserving supported chemical grounding and provenance. Resolve the intended
    elemental/ionic scope from maintained curation evidence before choosing a participant;
    do not automatically replace 18248 with 24875, 29033 or 29034. Adjudicate the
    activity-relative role before adding a COFACTOR chemical_participant. If that
    role is not supported, retain provenance and explicit uncertainty without inventing
    a participant. Do not relocate the equality to mapped_xrefs, merge chemical states
    or promote protein examples or native status.'
  target_ids:
  - 20261021T120310Z-fe-chebi18248
  evidence_ids:
  - original-2
- assessment_id: correction-3
  area: representation
  topic: Review of requires Fe-S cluster
  outcome: supported
  summary: Only spaces have been inserted in the following fields. ChEBI references
    in these fields include CHEBI:30408, CHEBI:25214, CHEBI:26348, CHEBI:23357, CHEBI:52206,
    CHEBI:33892.
  details: 'evidence[5].locator


    Header and exact row 126


    evidence[5].summary


    The captured row 126 persists CHEBI:30408, Fe-S cluster, iron_sulfur_clusters
    and metals. This corroborates local alignment output provenance, not an independently
    inspected upstream table release or protein requirement.


    evidence[7].summary


    The official ChEBI Introduction and Licensing sections identify a chemical-entity
    ontology and CC BY 4.0. This supports chemical-source attribution, not equality
    to a synthesized protein requirement.


    evidence[8].summary


    Verified reused OLS metadata reports ChEBI version 256 loaded 2026-10-16. Original
    actual access time and digest are preserved; this is not a release pin for the
    live backend or original seed.


    evidence[10].summary


    CHEBI:30408 is the generic iron-sulfur-cluster class, defined by two or more iron
    atoms with bridging sulfur ligands. Its formula/charge and default structure are
    null, appropriate for variable composition. Outgoing structural parents are metal-sulfur
    cluster 25214 and iron coordination entity 33892. The displayed prosthetic-group
    role is inherited through 25214, not a direct has_role edge on 30408.


    evidence[11].summary


    Cofactor is a biochemical role for an organic molecule or ion required by an enzyme,
    under biochemical role 52206. It is not itself a chemical molecule or a protein-requirement
    class.


    evidence[12].summary


    Metal-sulfur cluster is a unit with two or more metal atoms and bridging sulfur
    ligands. Its outgoing relations directly assert prosthetic-group role 26348 and
    heteronuclear-cluster parent; this supplies the inherited role context for 30408.


    evidence[14].summary


    Prosthetic group is a tightly bound specific nonpolypeptide unit involved in protein
    activity, with cofactor 23357 as parent. This is role ancestry, not a molecule
    or qualified universal requirement.


    evidence[15].summary


    The source Fe2S2 cluster class explicitly contains two iron and two sulfur atoms,
    with 30408 as parent. No unique formula, charge or default structure is supplied
    in this class response.


    evidence[16].summary


    The source Fe4S4 cluster class explicitly contains four iron and four sulfur atoms,
    with 30408 as parent. It is one cluster subclass, not a replacement for the generic
    class or every protein-bound state.


    evidence[17].summary


    PMID 2726740, DOI 10.1073/pnas.86.10.3639: the complete abstract compares activated
    pig-heart aconitase containing a 4Fe4S cluster at 2.5 angstrom resolution with
    inactive 3Fe4S enzyme. Activation inserts iron isomorphously; the additional iron
    has a water/hydroxyl ligand, consistent with no free cysteine at that position.
    This is positive catalytic-cluster context, not evidence that every Fe-S cluster
    has one stoichiometry or all-cysteine ligation.


    assessments[5].summary


    The primary abstract supplies a concrete active 4Fe4S versus inactive 3Fe4S aconitase
    comparison and identifies solvent ligation of the inserted iron. It supports an
    Fe-S enzyme-cofactor example in that experimental context without making all clusters
    electron-transfer-only, all-cysteine-ligated or universally required.


    assessments[6].summary


    Although the actual local emitter is the alignment script, current source hierarchy
    independently supplies prosthetic-group context: 30408 is_a 25214, 25214 has_role
    26348, and 26348 is_a 23357. The broad local cofactor-requirement parent is not
    contradicted by that path. The role display is not misreported as a direct 30408
    edge or per-protein qualification.


    assessments[9].summary


    Captured row 126 and build_aligned explain the name/category output, while the
    ChEBI helper supplies source chemistry and licence. Current inherited role support
    is separately inspected; it does not establish which original upstream MGA table/release
    was used or certify the chemical-to-protein transform.'
  target_ids:
  - 20261021T120311Z-fe-s-cluster-chebi30408
  evidence_ids:
  - original-3
findings: []
actions: []
limitations:
- Literature support was not reassessed. No scientific finding or recommendation is
  revised.
related_reviews:
- repository: CultureBotAI/proteintraitsmech
  review_id: 20261021T120310Z-fad-chebi16238
  relationship: corrects spacing only
- repository: CultureBotAI/proteintraitsmech
  review_id: 20261021T120310Z-fe-chebi18248
  relationship: corrects spacing only
- repository: CultureBotAI/proteintraitsmech
  review_id: 20261021T120311Z-fe-s-cluster-chebi30408
  relationship: corrects spacing only
```
