# Where Swiss-Prot can close example gaps

Use the existing Swiss-Prot release before expanding the protein collection.
Two useful questions have different denominators. To reach empty traits,
start with Rhea and ComplexPortal proteins already in the registry. To
improve examples that PTM already names, join each protein's full set of
Swiss-Prot cross-references once, starting with GO and InterPro. Keep
the evidence needed for a protein association separate from the evidence
needed for a residue location.

## What counts as a location

An example can have a known full sequence without any known position for
this trait. The [schema](../src/proteintraitsmech/schema/proteintraitsmech.yaml)
distinguishes `WITH_COORDINATES` from `WITHOUT_COORDINATES`. A qualified
localized occurrence must identify the same trait and protein and provide
positions or intervals. When an example has both kinds of evidence, the
localized evidence supplies the positions. A protein association alone
never marks residues 1 through the protein length. Keep a genuine
full-length match when supported by the source.

The example's `qualification_status` is independent. Legacy records retain
their status. Generic features, a registry checksum and a database cross-reference
cannot establish a location. The browser derives the label from qualified
locations in its detail view. The raw optional field allows new promotions
to declare it explicitly without rewriting historical evidence bindings.

## Baseline on 30 December 2026

The [audit](../scripts/adhoc/audit_example_mappings.py) read the committed
[tree](https://github.com/CultureBotAI/proteintraitsmech/tree/e9c9e1d5c5fcb59c67385b6c12f5d3014547e693)
and the existing 2026_03 Swiss-Prot archive on M5. The baseline is 429,421
traits, 30,041 with a sequence-backed canonical example and 399,380 without
one. Sequence backing follows the [existing census](../scripts/adhoc/plant_registry_coverage.py),
including valid inline sequences, qualified references and exact legacy
snapshots. A bare accession does not qualify as sequence backing.

| Availability | Sequence-backed example entries | Distinct traits |
| --- | ---: | ---: |
| With trait coordinates | 10,771 | 10,450 |
| Without trait coordinates | 28,055 | 20,773 |

There are 1,182 traits with examples in both classes. This leaves 19,591
traits with sequence backing and no localized example. Of those, 12,982
have a qualified association. The other 6,609 have only legacy sequence
backing. The audit counts canonical entries, excluding external candidate
queues and ISA ledgers.

## What one release can recover

The rows are disjoint. Each count is a number of traits with at least
one lead. These are discovery counts before historical reservations,
source review and promotion. **No records were installed.**

| Starting point | Traits | Match counted | Traits with a lead |
| --- | ---: | --- | ---: |
| Existing example with a registry accession | 47,882 | Same example, exact cross-reference and registry sequence checks | 44,500 |
| Existing examples, all outside the registry | 64,481 | Same primary accession and direct trait identifier | 30,172 |
| No canonical example | 287,017 | Any nonfragment reviewed protein with the direct trait identifier | 50,174 |

The three tests differ in strength. Pooling them gives 124,846 traits
for triage, with no implication that all can be linked. Preserve earlier
holds and exclusions across proteins, traits and source releases. Rerun
on the intended base before making a shortlist.

### Existing associations

Of 47,882 registry gaps, 47,881 had a nonfragment reviewed primary accession
and 45,663 also had a direct mapping on that same accession. The 44,500
above further require a reviewed 2026_03 registry row, exact sequence hash,
version, length and taxon against Swiss-Prot and matching length and taxon
on the example. Only 20,334 of those 44,500 also passed the older stored
profile classification test. The full join exposes 24,166 additional leads.
This difference includes GO and other source types outside the profile
classification list. It cannot be attributed solely to the list size cap.

| Direct identifier | Registry gaps | Same reference after identity checks | Of those, category permits a protein-level claim |
| --- | ---: | ---: | ---: |
| GO | 17,870 | 17,599 | 17,599 |
| InterPro | 9,250 | 9,203 | 1,907 |
| Pfam | 8,550 | 8,460 | 2,766 |
| CDD | 3,411 | 3,397 | 0 |
| CATH | 3,335 | 3,317 | 0 |
| NCBIfam | 2,498 | 2,482 | 2,249 |
| PROSITE | 43 | 42 | 0 |

Across all 44,500 matches, the existing category rules allow 24,521
protein-level claims to be considered. The other 19,979 need localization
for qualification. Linking a verified sequence to an existing unverified
example can be useful in either group. Never relabel a domain as a
whole-protein trait to avoid obtaining coordinates.

Among the 64,481 other accession gaps, 36,763 have a nonfragment reviewed
primary match and 30,172 also have a direct trait mapping. Only 88 more
have a secondary accession on a nonfragment entry without a nonfragment
primary match. Secondary accessions can be ambiguous or obsolete. Use
[UniProt batch ID mapping](https://www.ebi.ac.uk/training/online/courses/uniprot-exploring-protein-sequence-and-functional-info/how-to-use-uniprot-tools-clone/batch-retrieval-id-mapping/)
for reconciliation with explicit history, taxon, isoform and checksum
checks. This screen did not query the live service or measure unreviewed
entries. Never substitute a canonical protein for an isoform.

### Empty traits

The 50,174 empty traits with a direct match include 36,429 with at least
two distinct proteins. For 10,310 of the 50,174 at least one protein
also agrees with a current registry sequence. Of those 10,310, the
category gate allows 10,101 to be considered without a location.

| Selected source | Empty | Direct leads | Already in registry | In registry and category permits protein-level evidence |
| --- | ---: | ---: | ---: | ---: |
| Rhea | 18,465 | 13,957 | 5,006 | 5,006 |
| ComplexPortal | 20,536 | 5,163 | 2,741 | 2,741 |
| PRINTS | 2,106 | 2,073 | 1,082 | 1,001 |
| PANTHER | 7,689 | 5,059 | 652 | 652 |
| GO | 13,578 | 3,726 | 238 | 238 |
| NCBIfam | 31,749 | 5,413 | 39 | 37 |
| InterPro | 10,001 | 5,251 | 34 | 8 |
| Pfam | 13,129 | 4,243 | 64 | 23 |
| CDD | 25,120 | 2,464 | 34 | 0 |
| CATH | 4,192 | 1,547 | 18 | 0 |

Category eligibility is only a first gate. Complex membership does not imply
catalytic activity. Match a direct Rhea identifier on the reaction itself,
preserve the evidence and check direction and participant scope. An EC
number alone does not establish the reaction.

## Recommended next batches

1. **Fill empty traits first.** Of the 5,006 Rhea traits with an exact
   registry match, 4,124 have an explicit accepted ECO code on the same
   protein's reaction comment. Start with one reviewed, nonfragment
   protein and one master reaction. Verify the source release, protein
   identity, reaction, evidence and chain scope. Replay the exact
   [membership snapshot](../scripts/uniprot_membership_snapshot.py)
   using the existing resolver. Inspect the resulting coordinate-free
   example and repeat the promotion dry run. If that succeeds, compare
   50 distinct reactions against 50 direct ComplexPortal memberships.
   For the latter, verify the actual complex member, organism and role.
   Keep membership distinct from a property of the assembled complex.
2. **Reconcile existing GO examples in parallel.** Of the 17,599 GO
   traits above, 13,640 have an explicit experimental or curator code on
   the same accession and term. Start with a control and then 50 traits,
   grouped by accession so each entry is reviewed once. Check annotation
   evidence, term identity, qualifiers, prior decisions and taxon. Preserve
   negative and ambiguous records as holds. Measure identity-only links
   separately from newly qualified associations.
3. **Recover positions from existing mappings.** For 7,296 InterPro and
   5,694 Pfam registry matches the category requires localization. Look
   up [InterPro signature matches](https://www.ebi.ac.uk/training/online/courses/interpro-functional-and-structural-analysis/how-to-search-interpro/text-search/searching-with-a-protein-identifier/)
   by exact protein and signature before rerunning a detector. Verify
   source versions, isoform, sequence and every location. Keep repeats
   and discontinuous segments distinct. Reserve ISA for independent
   sequence inference. For CATH and SCOPe, try source domain to PDB
   chain to [SIFTS residue mapping](https://www.ebi.ac.uk/pdbe/docs/sifts/index.html)
   with complete, unambiguous coverage. The census does not estimate
   the yield of this structural route.
4. **Expand the registry selectively.** The other-accession group has
   30,172 traits with a direct link on an existing example. Start with
   the 5,944 GO traits in that group with an explicit accepted code,
   reusing the same workflow. Resolve exact accession histories before
   acquiring new sequences. Defer a larger protein download until the
   measured gain from each source justifies it.

The explicit-code screen uses the existing GO and Rhea allowlists.
It omits conditional exceptions for EC-derived electronic GO annotations
and untagged Swiss-Prot reactions. It does not verify provider receipts
or establish experimental support for every lead. A curator code can
qualify for this screen. Final evidence decisions remain with the native
resolver and review workflow.

For each pilot report unique proteins examined, traits newly covered,
additional qualified traits, localized examples, unresolved conflicts
and review time. Count each newly covered trait once across sources.
Compare yield per reviewed protein and per review hour. Stop on release
or checksum drift, a new eligibility rule, or a failed replay. Obtain
approval before installing reviewed records or expanding the batch.

## Reproduction and limits

Use a complete Git object store and the local Swiss-Prot-only 2026_03
`uniprot_sprot.dat.gz`. Its SHA-256 is
`c87208822a56e8ae0d6bf5072c287b35e42a8b9f25e8bd771389abc5b7a29c38`.
Set `DAT` to that path and `OUT` to a new private directory.
Run the following from the PR checkout with project dependencies installed.

```bash
set -euo pipefail
set -C
umask 077
mkdir "$OUT"
audit=(uv run python -B scripts/adhoc/audit_example_mappings.py
       --revision e9c9e1d5c5fcb59c67385b6c12f5d3014547e693 --dat "$DAT")
"${audit[@]}" plan > "$OUT/plan.json"
"${audit[@]}" control > "$OUT/control.json"
jq -e '.traits.total == 1 and .groups.registry.same_reference == 1
       and .groups.registry.also_stored == 1 and .reviewed_entries == 575748' "$OUT/control.json"
"${audit[@]}" full --control "$OUT/control.json" > "$OUT/full.json"
jq '{traits, backed_examples, groups, by_prefix}' "$OUT/full.json"
shasum -a 256 "$OUT/full.json"
```

The M5 aggregate JSON SHA-256 was
`2cd5aff4e41866220b1081ffcd44dd8e73101ea60688bbebeedd8501f30f1a61`.
The trait counters in JSON assign mixed traits to `WITH_COORDINATES`.
Add `both_example_classes` to `WITHOUT_COORDINATES` to recover the
overlapping count in the first table. The per-prefix counters use
identifier namespaces, including GO and ComplexPortal, independent of
the browser's source labels.

The control checks one InterPro trait against the entire pinned release.
For the census each reviewed entry is parsed once. Flagged fragments are
excluded from direct matches and secondary leads. All primary accessions
remain reserved, including those of fragments, so an alias cannot override
a primary ID. The audit uses the signature and membership
namespaces implemented in PTM, including Gene3D to CATH, GO annotations
excluding ND, complete DE-line EC numbers and direct catalytic-activity Rhea
identifiers. It makes no inference through ontology parents, text matches,
similarly named families, pathway neighbors or cross-database chains.
It counts primary accessions once per trait. Different databases can
describe related biology, so totals are counts of PTM identifiers.

This is a coverage estimate. It does not verify complete entry histories,
old example metadata beyond the stated checks, evidence receipts, source
licenses, historical exclusions or biological suitability. No source
archive, sequence, candidate ledger or approval is included in the PR.
