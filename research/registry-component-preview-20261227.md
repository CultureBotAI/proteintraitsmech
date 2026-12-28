# Registry matches after #1939

On 2026-12-27 a private preview on M5 found **55 existing examples** that
could gain a verified sequence identity. Each is the first such example on
its trait. No records changed. The census on the merged #1939 tree still
has 29,774 covered traits, 399,647 gaps and 48,149 gaps with a registry
accession match. The [census notes](../NEXT_TASKS.md#m5-sequence-examples)
give the counting method.

| Organism | CDD traits | InterPro traits | Total traits | Distinct proteins |
| --- | ---: | ---: | ---: | ---: |
| S. cerevisiae S288C | 0 | 30 | 30 | 21 |
| A. thaliana | 9 | 16 | 25 | 14 |
| Total | 9 | 46 | 55 | 35 |

## How the 116 traits were chosen

Start with the reviewed Swiss-Prot 2026_03 profile associations and the
existing registry. Limit the search to CDD and InterPro sequence traits for
these two taxa. Use the existing name patterns for ribosomal proteins,
translation factors and proteasome components, plus the plant carbon and
photosynthesis patterns for Arabidopsis. Names prioritize records for
inspection. They establish no functional participation.

Exclude all 337 reserved traits, the entire 1,763-trait historical visit
prefix across both taxa, the earlier plant registry cohorts, the scope
under review in #1889 and traits with grounding evidence. These exclusions
can overlap. This leaves 147 profile associations on 74 proteins across
116 traits. The starting set can include traits that already have links
or lack the matching canonical example. It is **not** a random sample of
the 48,149 registry matches.

For each trait, consider yeast before Arabidopsis and sort accessions within
each taxon. Check the first shortlisted protein already present in the
record. If that match fails a check, stop on that trait. Count a single
disposition per trait.

| Disposition | Traits |
| --- | ---: |
| Reversible identity projection | 55 |
| No shortlisted accession in the stored examples | 26 |
| No nonempty Swiss-Prot FUNCTION block | 25 |
| Already linked or qualified | 7 |
| Exact family outside the 12 stored classifications | 3 |

The private receipt records each skipped trait's position and first reason
(#1946). The 25 missing-context cases are distinct from explicit source
exclusions, which accounted for zero skips. A missing FUNCTION block does
not establish a biological absence. The 61 skips and 55 projections
partition the 116 traits with no overlap.

## What a projection verifies

Each projection requires a unique legacy Swiss-Prot profile example and
an exact family cross-reference in the archived DAT entry. The registry,
DAT and canonical FASTA must agree on the primary accession, sequence,
length, version and taxon. The profile, stored snapshot, historical date
and first 12 classifications are checked. The registry and frozen
source files are verified by digest.

The in-memory change adds only `uniprot_release`, `sequence_version`
and `sequence_sha256`. All 308 sibling examples remain unchanged. Each
record passes schema and semantic checks before and after projection
and reverses to the original bytes. The control counts once among the
55. No ISA assertion, occurrence, coordinate or qualification is added.
Installing these links requires a separate decision on the reviewed set.

## Private replay

Use a clean, disposable checkout at
`290cec8ea1199eee7fe2235476f6b6faaba963a8`. Export only
[`m5_registry_component_preview.py`](../scripts/adhoc/m5_registry_component_preview.py)
from this change to the same relative path in that checkout. Use the
existing PTM Python environment with bytecode disabled. The full main
checkout supplies the frozen profiles. The private work root supplies
the historical ledgers, catalog and Swiss-Prot archive. Keep both output
streams outside the checkout in a new private directory.

Run the helper with `--work-root` and `--main` pointing to those absolute
directories at each stage.

1. Run `plan`. Check the base, code, order and exclusion hashes and the
   scope of 116 traits. This stage does not scan DAT or FASTA.
2. Run `control`. Check the saved row against the base, all three added
   fields, seven unchanged siblings and full reversal. Save its SHA-256
   independently.
3. Run `batch` with `--control` pointing to that absolute file and
   `--control-sha256` set to the verified digest. The helper reproduces
   the control before attempting another projection.
4. Repeat into a fresh file and compare both receipts byte for byte.
   Verify the counts above and zero writes and promotions. Both runs on
   M5 produced identical bytes. Keep the receipts and identifiers private.

Public tests use invented inputs. Reproducing the counts requires the
private frozen sources.
