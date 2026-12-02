# Pilot: disease variants at protein trait sites (dismech × ProteinTraitsMech)

Run 2026-12-02. An exploratory analysis, not KB content: nothing here edits a
trait record in this repository or a disease entry in dismech.

**Question.** Do pathogenic missense variants in dismech's causal genes fall
preferentially on the residues that protein trait annotations mark (active,
metal, binding sites, disulfides, membrane spans, domains)? Does where they fall
agree with the mechanism dismech records for the gene (loss of function, gain of
function, dominant negative)? Can mutant PDB structures and UniProt
mutagenesis records be used to validate site annotations?

## Inputs (all pinned by date of retrieval, 2026-12-02)

| Input | Source | Used for |
| --- | --- | --- |
| dismech causal genes and `functional_impact_category` | `kb/disorders/*.yaml` (`genetic[]`, `pathophysiology[].genetic_context`) | gene set and mechanism class |
| HGNC → UniProt | dismech `kb/genes/ingest/hgnc.tsv` | accession mapping |
| PTM qualified trait occurrences | `data/grounding/occurrence_evidence.jsonl.d/`, `protein_registry.jsonl` | the PTM-qualified residue layer (`PTMQ:*` labels) |
| UniProt site features, routed to PTM trait categories | rest.uniprot.org, routed with `scripts/fetch_residue_frame.py::entry_intervals` | site-level residue layer (`STRUCT_*`, `SEQ_*`, `MIXED_*`) |
| ClinVar missense on UniProt canonical coordinates | EBI Proteins API `/variation/{acc}` | P/LP and B/LB variants |
| AlphaFold DB v6 models | alphafold.ebi.ac.uk | pLDDT and a burial proxy |
| PDB mutant entities | RCSB search + GraphQL (`rcsb_polymer_entity_feature` type `mutation`, aligned to UniProt) | structural validation |

## Gene set

- dismech names 4,333 HGNC genes; 1,174 carry a `functional_impact_category` on
  some pathophysiology node.
- 1,509 dismech genes have a protein in PTM's human grounding registry (4,939
  human proteins); 403 of those also carry a mechanism call.
- The analysis uses the 1,025 mechanism-annotated genes with a UniProt accession.
  988 have at least one classified ClinVar missense variant; 833 have both
  pathogenic and benign ones.
- Variants: 24,186 pathogenic/likely pathogenic (P/LP) and 35,141 benign/likely
  benign (B/LB) unique missense, after dropping 125 whose reference residue does
  not match the current UniProt sequence. Conflicting and VUS calls are excluded.

## Results

### 1. Pathogenic variants are concentrated on annotated sites

Mantel–Haenszel odds ratio of P/LP vs B/LB inside each residue category,
stratified by gene, so a gene with many variants does not dominate.

| Residue category | P/LP in | B/LB in | % residues | MH OR [95% CI] |
| --- | ---: | ---: | ---: | --- |
| STRUCT_DISULFIDE (cysteine pair) | 1,396 | 11 | 0.5 | 182 [78–423] |
| STRUCT_ACTIVE_SITE | 29 | 1 | <0.1 | 67 [2.3–1,948] |
| STRUCT_METAL_SITE | 162 | 10 | 0.1 | 17.1 [7.7–38] |
| UniProt zinc finger / DNA-binding region | 957 | 217 | 1.6 | 15.3 [12.3–19.2] |
| STRUCT_BINDING_SITE | 620 | 57 | 0.5 | 10.5 [7.6–14.4] |
| MIXED_TRANSMEMBRANE | 1,945 | 617 | 3.5 | 3.3 [2.9–3.7] |
| UniProt Domain | 7,594 | 6,076 | 21.8 | 2.4 [2.3–2.6] |
| PTMQ:SEQ_MOTIF (PTM-qualified) | 706 | 346 | 1.0 | 1.9 [1.6–2.3] |
| PTMQ:SEQ_DOMAIN (PTM-qualified) | 1,810 | 2,031 | 6.6 | 1.4 [1.25–1.56] |
| MIXED_COILED_COIL | 179 | 598 | 1.8 | 0.83 [0.64–1.08] |
| SEQ_MODIFIED_RESIDUE | 173 | 233 | 0.6 | 0.79 [0.61–1.02] |
| SEQ_SIGNAL_PEPTIDE | 130 | 287 | 0.6 | 0.59 [0.46–0.74] |
| SEQ_COMPOSITION | 773 | 3,142 | 5.8 | 0.35 [0.32–0.39] |
| SEQ_PROPEPTIDE | 127 | 399 | 0.6 | 0.28 [0.22–0.36] |
| SEQ_DISORDER | 2,066 | 7,658 | 13.9 | 0.24 [0.22–0.26] |
| SEQ_TRANSIT_PEPTIDE | 37 | 150 | 0.3 | 0.16 [0.10–0.24] |

Site-level annotations are sparse: 9.1% of P/LP variants and 0.2% of B/LB
variants sit on an active, metal, binding or disulfide residue. The disulfide
figure largely reflects cysteine substitution as a class and should not be read
as a property of the trait alone.

The strongest signal comes from site-level categories. These were obtained here by
routing UniProt features through PTM's own category mapping. They are **not**
qualified PTM occurrences on these proteins: the qualified layer on human
disease proteins is almost entirely domain, family and motif matches (8,462
occurrences on 4,939 proteins, all InterPro or source membership).

### 2. Burial separates pathogenic from benign, and loss-of-function from gain-of-function

The burial proxy is the number of Cβ atoms within 10 Å in the AlphaFold
model. "Buried" means 20 or more, the top tertile of 393,221 residues with
pLDDT ≥ 70 (846 of 862 models matched the UniProt sequence exactly).

- P/LP: 48.7% buried; B/LB: 22.9% buried.

The mechanism comparison is shown two ways. The second is the defensible one.

*All genes with a single mechanism class* (gene-weighted, genes with ≥3 P/LP):
buried fraction LOF 0.47 (427 genes), GOF 0.38 (84), DN 0.32 (34); LOF vs GOF
p = 0.011, LOF vs DN p = 0.002 (Mann–Whitney).

This version is confounded. dismech's mechanism call is per disease, while
ClinVar pools a gene's variants across all its diseases. F9 and F8 are
classified GOF from the `Thrombophilia` entry, so their hemophilia variants were
counted as GOF; SCN1A is GOF from `Familial_Hemiplegic_Migraine`, so its Dravet
variants were too; COL1A1 is GOF from a fusion oncogene in
`Dermatofibrosarcoma_Protuberans`.

*Strict set* — genes whose every dismech disease carries the same class:
- LOF 0.51 (187 genes) vs GOF 0.22 (9 genes), p = 0.0035.
- DN 0.44 (13 genes), not different from LOF (p = 0.31).
- At variant level, GOF P/LP variants are no more buried than benign variants in the
  same genes (22% vs 32%).
- GOF P/LP fall on binding sites more often than LOF (gene-weighted 15.5% vs
  2.9%), but only as a trend (p = 0.08, 15 genes).

The LOF-buried / GOF-surface pattern matches the published observation that the
three mechanisms differ in structural impact. Here it is reproduced from dismech's
own curated mechanism labels, which is evidence that those labels carry
real signal. The GOF and DN strict sets are small.

### 3. PDB mutant structures

| | P/LP | B/LB |
| --- | ---: | ---: |
| Exact substitution deposited in PDB | 199 (0.82%) | 71 (0.20%) |
| … labelled `variant` by RCSB | 54 | 49 |
| … labelled `engineered mutation` | 183 | 28 |
| Any PDB mutant at the same residue | 564 (2.3%) | 136 (0.39%) |

The 54 natural-variant matches are concentrated in heavily studied genes (TP53,
SOD1, KRAS, PIK3CA, HBB, EGFR, NRAS, HRAS). RCSB's `engineered mutation` label
also covers disease mutants introduced on purpose (SNCA A53T, E46K, H50Q and
G51D are all deposited this way). So the label does not separate artificial from
pathogenic substitutions.

**Validation of active-site annotations:** in the 83 genes with both an
annotated active site and at least one engineered PDB mutant, 29 of 133
active-site residues (22%) carry an engineered mutation, against 514 of 74,437
other residues (0.69%); odds ratio 40, p = 4×10⁻³⁴. Structural biologists
mutate the residues the annotation calls catalytic. The PDB is therefore a usable
corroboration channel for function-axis site traits. It is a poor test set for
disease variants: under 1% of P/LP have an exact structure.

### 4. UniProt mutagenesis as functional validation

UniProt single-residue mutagenesis descriptions were classed by keyword. The table
shows the fraction reporting loss or abolition of activity:

| Residue category | loss / all | % |
| --- | --- | ---: |
| STRUCT_ACTIVE_SITE | 68 / 87 | 78 |
| STRUCT_METAL_SITE | 70 / 125 | 56 |
| STRUCT_BINDING_SITE | 217 / 422 | 51 |
| STRUCT_DISULFIDE | 25 / 50 | 50 |
| UniProt nucleic-acid binding region | 70 / 151 | 46 |
| PTMQ:SEQ_DOMAIN | 112 / 334 | 34 |
| no site annotation | 1,011 / 3,025 | 33 |
| MIXED_TRANSMEMBRANE | 73 / 304 | 24 |

Mutagenesis records are biased toward residues somebody already suspected. Read
this as consistency (sites behave like sites), not as an unbiased rate.

### 5. dismech's own variants

The genes analysed carry 1,182 variant names in dismech `genetic[].variants`:
- 634 parse to a protein substitution whose reference residue matches UniProt;
- 34 parse but mismatch, most likely transcript or legacy numbering;
- 514 do not parse, being free text, nonsense, splice or multi-variant names.

Of the 634 mapped variants:
- 396 are in ClinVar;
- 29 fall on a site-level residue (for example PDXK T148M at a metal site,
  CCN6/KLKB1/LAMB2/FBLN5 cysteines in disulfides, CLPB R561 at a binding site);
- 21 have an exact PDB mutant (SNCA A30P/E46K/H50Q/G51D/A53T, PCSK9 D374Y,
  PTH1R H223R, TRPV3 Q580P, ALK R1275Q).

Fifteen dismech variants are classified benign or likely benign in ClinVar,
four of them recorded in dismech as pathogenic or likely pathogenic: KIF5C
A268S, PLD1 I668F, HAVCR2 T101I in `Subcutaneous_Panniculitis-like_T-cell_Lymphoma`,
SRRM2 Q1554L. These are leads for review, not errors. A ClinVar classification
can be outdated or submitter-specific. Full list: `results/dismech_variant_map.json`.

## What this means for each repository

**dismech**
- `functional_impact_category` is recorded per disease, so a gene can carry a
  call in one entry and none in another. For example, `Hemophilia_B` has no
  mechanism call on F9, while `Thrombophilia` has GOF. Of the 1,174
  mechanism-annotated genes, 440 lack a call in at least one of their dismech
  diseases, 71 mix classes across diseases, and 32 have only `UNKNOWN`. Backfilling the missing calls would make any variant-level
  analysis much cleaner.
- `Variant` has no structured protein position, so variant names are free
  text, and 43% of those here could not be parsed. A protein-change slot (HGVS
  p. notation plus UniProt accession) would make variant-to-site links
  computable. Proposing it is a schema change, which is the `extend-schema` skill's job.

**ProteinTraitsMech**
- The categories with the strongest disease signal (active, metal, binding,
  disulfide) are exactly the ones not qualified as occurrences on human disease
  proteins. Qualified human occurrences are domain, family and motif matches.
  Grounding site-level traits on these proteins would make PTM directly usable
  for variant interpretation.
- PDB engineered mutants at catalytic residues are a cheap corroboration signal
  for `STRUCT_ACTIVE_SITE` records (odds ratio 40 above).
- `scripts/fetch_residue_frame.py::entry_intervals` returns a disulfide bond
  (and a cross-link) as one `[start, end]` interval. UniProt encodes those two
  numbers as the two bonded residues, not a span. The pilot used the endpoints
  instead. Whether the span form reaches grounding as a `STRUCT_DISULFIDE`
  localization was not checked.

## Limitations

- ClinVar B/LB variants are enriched for common, often disordered-region
  variants. Comparing P/LP against B/LB within gene controls for gene, not for
  ascertainment.
- Site-level categories come from UniProt features. Different curation of different
  proteins becomes part of the signal.
- The burial proxy is a Cβ count, not solvent accessibility, and ignores
  quaternary context. Interface variants (expected for DN) look exposed in a
  monomer model.
- The strict GOF and DN sets are 9 and 13 genes with enough variants. Treat
  those comparisons as indicative.
- External data were retrieved live on one date. Rerunning will give slightly
  different counts.

## Reproducing

Scripts are in `scripts/`, run in order from an empty working directory with
both repositories checked out at `/home/user/dismech` and
`/home/user/proteintraitsmech` (paths are hard-coded for this pilot). The
scripts need `numpy` and `scipy`. `s3_fetch.py`, `s4_pdb.py` and `s6_af.py`
download about 1 GB of API responses into the working directory; nothing is
written to either repository.

```
s1_occ.py      PTM human proteins and qualified occurrences
s1b_traits.py  PTM trait id -> record category
s2_dismech.py  dismech genes, mechanism calls, variant names
s2b_h2u.py     HGNC -> UniProt for those genes
s3_fetch.py    ClinVar-mapped missense (EBI Proteins) + UniProt features
s4_pdb.py      RCSB mutant entities aligned to UniProt
s6_af.py       AlphaFold pLDDT and burial proxy
s5_analyze.py  merge
s7_stats.py    enrichment, burial, mechanism, PDB, mutagenesis -> results/stats.json
s8_dmvars.py   dismech variant names -> sites/ClinVar/PDB -> results/dismech_variant_map.json
s9_strict.py   mechanism comparison on disease-consistent genes -> results/stats_strict.json
```
