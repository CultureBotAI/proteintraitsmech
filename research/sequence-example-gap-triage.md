# Which traits can gain a sequence example next?

## Count traits, sequences and inferred occurrences separately

This census uses PTM commit `d06673b4c7e4416e2351020d99fd540e058a02b5` and the retained Swiss-Prot 2026_03 ISA export. The denominator is **429,421 distinct trait records**. A canonical example is an entry in a trait's `canonical_examples` list. An ISA occurrence is a separate prediction with coordinates on a particular sequence. A protein accession or database cross-reference can supply an input to test.

**400,056 traits (93.16%) lack a sequence-backed canonical example.** A sequence-backed example has usable amino acids on the example itself, or a validated link from that example to a matching sequence snapshot in PTM's registry. An accession shared with a registry row only establishes a lead until the original example has been reconciled with that sequence. The census checks sequence availability and identity. Evidence for a particular trait occurrence has its own review.

| Current state | Traits |
|---|---:|
| Sequence-backed canonical example | 29,365 |
| Canonical example names a UniProt accession, with no stored or pinned sequence on the example | 113,039 |
| No canonical example | 287,017 |
| **Total** | **429,421** |

Among the 29,365 sequence-backed traits, 5,933 have inline sequences only, 22,250 have qualified registry examples only, and 1,182 have both. Among the 113,039 accession-only traits, **85,417** name a primary accession present in Swiss-Prot 2026_03. This includes **48,558** with an accession already in PTM's validated registry and **36,859** more recoverable from the frozen release. The remaining **27,622** need a secondary-accession, isoform, unreviewed or historical lookup before judging availability.

**Reconcile one existing legacy example to its pinned protein sequence first.** Check the cited accession, taxon, isoform, sequence version or source release and any claimed residue positions before attaching the reference. Reuse the 14,024-protein registry and cache each distinct sequence once. The 85,417 traits span 80,615 reviewed accessions. Report how many traits gain their first matching sequence and keep unresolved associations visible. Adding a sequence reference alone leaves the original occurrence's evidence status intact.

The completed three-profile Swiss-Prot search covered three of the 287,017 traits with empty canonical lists. That leaves **287,014** with neither a canonical entry nor an occurrence in that export, or **400,053** when a canonical entry must also be sequence-backed to count. The 43 alignments represent 29 distinct protein–trait pairs on 28 proteins. Repeated alignments on one protein count once toward pair coverage. [Swiss-Prot cohort](https://github.com/CultureBotAI/proteintraitsmech/pull/1570) · [Scanner](https://github.com/CultureBotAI/proteintraitsmech/pull/1573) · [Third profile](https://github.com/CultureBotAI/proteintraitsmech/pull/1575)

## Triage for the empty canonical lists

The existing recipes include an explicit FASTA input for **247,923** empty traits. Only **141** empty traits specify a recipe on their own record. A source-level template can stand in for several thousand different traits. [Recipe census](recipe-first-uniprot-examples.md)

Five source groups account for all 287,017 empty lists. **92,147** are in seven catalogues that contain sequence signatures (Pfam, NCBIfam, PANTHER, HAMAP, PROSITE, CDD and InterPro), **72,237** in structural classifications (ECOD, SCOPe, CATH and RepeatsDB), **21,348** in reactions and pathways (Rhea and Reactome), **79,966** in the mixed `manual` and `LinkML LSF` groups, and **21,319** in the remaining sources. The counts below refine these groups. Eligibility for a run depends on the individual trait.

| Priority | Empty records | What would establish an example |
|---|---:|---|
| 1. Exact Pfam profiles with a reviewed lead | **4,256**, including the three already screened | Replay one versioned model per trait with its gathering cutoffs. The frozen Swiss-Prot DAT supplies 25,118 distinct accession–profile pairs across these traits. The cross-reference gives a comparison accession. The native alignment supplies sequence coordinates. |
| 2. Other exact Pfam profiles | **7,982** with no matching reviewed Pfam cross-reference | Test selected plant families on the reviewed cohort, then in a taxonomically appropriate reference proteome. An absent cross-reference leaves the search outcome open. A further **891** empty Pfam records are clans, which need explicit member-to-parent rules. |
| 3. Other providers with identifiable models | **31,749** NCBIfam, **7,689** PANTHER families, **820** HAMAP, **211** PROSITE signatures | Implement and validate a provider-specific adapter. All 31,749 NCBIfam keys match PGAP metadata, including 1,932 TIGR identifiers with separate reuse considerations. PROSITE also has 1,448 empty rules and 1,980 empty documentation records that require their own interpretation. |
| 4. Structure, reaction, complex or ontology assertions | **45,113** ECOD, **22,810** SCOPe, **18,465** Rhea, **20,536** ComplexPortal, **20,638** 3did interfaces | Link a protein to a classified structure, evidenced reaction, complex or interface. A family span alone cannot establish a particular interaction, residue contact, binding stoichiometry or measured affinity. |

The 57,379 empty traits grouped as `manual` in the recipe census include the 20,536 ComplexPortal records above, plus 20,000 OrthoDB, 13,578 GO, 2,086 OMA, 557 CAZy, 544 OPM and 78 UniProt keywords. OrthoDB and OMA need the release, orthogroup and taxonomic scope. GO and keyword cases need an evidenced annotation and relation. For the 25,120 empty CDD and 10,001 empty InterPro records, resolve the individual model or member signature and determine whether its coordinates support the PTM claim before enrolling it.

## Run the next tranche on M5

1. **Onboard the tested photosystem II subunit PsbX profile.** The current Pfam scanner accepts five versioned models. Its three canonically empty targets already have ISA results. On M5, native HMMER 3.4 recovered PF06596.17 at residues **1–39** of the 39-residue red-algal P51197 sequence (Swiss-Prot 2026_03, sequence version 1). The domain scored 65.9 bits against a gathering cutoff of 25 bits. This single-target control is ready to test through the production scanner. Pin the model and sequence hashes and verify the same interval before a full-cohort run. [PsbX reference sequence](https://www.uniprot.org/uniprotkb/P51197/entry)
2. **Pilot a small panel of plant and housekeeping profiles on the existing 575,748 reviewed proteins.** Predeclare each model-to-trait mapping and an expected positive. Include held-out proteins and near-neighbour controls where available. The **4,253** reviewed-lead traits beyond the retained screen are the candidate pool. Prioritize exact domain and family mappings. Aligning a protein already annotated by Pfam tests reproducibility. Count additional proteins separately.
3. **Share the target data across models before expanding.** On M5 a complete one-model apply took roughly 19–21 seconds and persisted roughly 0.46 GiB, mostly duplicated input and planning data. Reuse one content-addressed FASTA and its ordered target manifest. Store hit rows and per-partition digests, failures and completion counts. An unavailable or interrupted partition yields an unknown result. Preserve the search-space size for E-value comparisons. Track new traits covered, unique protein–trait pairs, controls recovered, bytes and runtime per newly covered trait.
4. **Then add unreviewed reference-proteome sequences where the biology calls for them.** For plant seed-storage profiles, use sorghum before maize. UniProt 2026_04 lists 41,412 and 63,237 entries respectively. These are planning counts. Freeze both reviewed and reference-proteome inputs at one release, or retrieve both from 2026_03. Record reviewed status, fragments and sequence identity, distinguish isoforms and measure the additional unique targets after deduplication. Run a single end-to-end control through the unreviewed ingestion path before expanding. Report new traits and proteins relative to a same-release reviewed baseline. [Sorghum](https://www.uniprot.org/proteomes/UP000000768) · [Maize](https://www.uniprot.org/proteomes/UP000007305)

HMMER 3.4 and Pfam 38.2 are already available on M5. PANTHER needs the corresponding model library. PROSITE profiles need a matrix scanner such as pfscan and pattern records need their own matcher. A useful independent PROSITE control is the avidin-like matrix PS51326 on chicken avidin P02701. Keep each ISA prediction and each curator-qualified example independently queryable. [PROSITE profile](https://prosite.expasy.org/PS51326)

## Reproduce the counts

Run the [canonical sequence census](../scripts/adhoc/count_sequence_example_gaps.py) with the pinned commit, the reviewed accession/fragment index (SHA-256 `5b3dcf61e80d0f51ac6a0b19f382611bfa1f9592b92aba3cdfe7a1bff300b21c`) and the retained 2026_03 ISA JSONL (`b72faf85b7ad6445341a8689d20dc2fe172df8701d7eb25e4b7bc4ece31fe4c1`). The [Pfam cross-reference census](../scripts/adhoc/audit_empty_pfam_swissprot_xrefs.py) reads the same revision and the compressed 2026_03 Swiss-Prot DAT (`c87208822a56e8ae0d6bf5072c287b35e42a8b9f25e8bd771389abc5b7a29c38`). Its single-record maize P02859 control counted two reported PF01559 domains as one accession–profile pair before processing all 575,748 reviewed records.
