# Published Pfam ISA example coverage

At [7c65c18](https://github.com/CultureBotAI/proteintraitsmech/commit/7c65c18a07268ff3428ed573be568196f0f2200d),
seven public tables contain **508 selected ISA occurrences for 402 distinct
traits on 455 UniProt accessions**. All selected protein–trait pairs are
distinct. None of the 402 traits had a canonical example. All 402 Git records matched
the trait digests in the expansion catalogues at that revision.

| Selection | Distinct traits | Selected occurrences |
| --- | ---: | ---: |
| [Plant](../data/methods/plant-pfam-examples.tsv) | 40 | 40 |
| [Cell architecture](../data/methods/structure-pfam-examples.tsv) | 28 | 28 |
| [All organisms](../data/methods/all-taxa-pfam-examples.tsv) | 100 | 100 |
| [Human and mouse](../data/methods/human-mouse-pfam-examples.tsv) | 106 | 212 |
| [Other model organisms](../data/methods/model-organism-pfam-examples.tsv) | 100 | 100 |
| [Yeast and maize](../data/methods/yeast-maize-pfam-examples.tsv) | 5 | 5 |
| [Wider selection](../data/methods/cellular-pfam-examples.tsv) | 23 | 23 |
| **Total** | **402** | **508** |

Only the human and mouse table selects two proteins per trait, one in each
requested taxon. The first plant table lacks taxon IDs and sequence digests
on all 40 rows. The ledger counts those missing fields without filling them.
The [earlier plant panel](plant-pfam-panel.md#five-examples-for-curator-review),
individual controls, additional alignments and discovery hits are outside
this seven-table measurement. Scanner support and the
[multi-lead backlog](pfam-multiple-lead-backlog.md) have different denominators.

## Reproduce the comparison

The [read-only audit](../scripts/adhoc/audit_pfam_isa_coverage.py) reads
the committed tables from HEAD, even in a sparse checkout. It checks each
table digest, model version, trait identifier, selected lead, coordinate
bounds and occurrence ID format and uniqueness. It reports aggregate counts
without reading private sequences or rerunning the underlying alignments.
The native evidence checks remain in the individual screen reports.

```bash
uv run python scripts/adhoc/audit_pfam_isa_coverage.py --plan
uv run python scripts/adhoc/audit_pfam_isa_coverage.py --control
uv run python scripts/adhoc/audit_pfam_isa_coverage.py
```

The one-model control should give one selection and one missing sequence
digest. Supply `--traits-revision` with a locally available commit to
compare its records with the published selections. Without that
option the audit compares the tables and records at the same HEAD.

A nonempty canonical list counts once per trait regardless of qualification.
An exact accession in that list also counts as an overlapping pair. Neither
measure verifies sequence identity or promotes an ISA result. A changed
trait digest is counted separately and calls for review before reusing the
historical interpretation.

A renamed file is found by its stable Pfam identifier in the requested Git
revision. A record marked `mapping_status: DEPRECATED` appears in
`retired_traits`. Its historical selections remain in the totals, while
live canonical counts and overlap exclude it. An unexplained missing
identifier, a conflicting identity or a different axis or category stops the audit.

## YAML input limits

Write fields out explicitly. The audit refuses YAML merge keys (`<<`) in
any mapping, even when the merged fields are disjoint and the strict
validator can read the result. It stops without reporting coverage.

Omit `canonical_examples` or give it a list. An omitted field and an
empty list both count as zero examples. An explicit
`canonical_examples: null` stops the audit as a malformed list.

The audit checks for duplicate and non-string keys in every mapping.
It checks field-name spelling, including trailing spaces, only at the
trait root and in each canonical example. A misspelled synonym field
can pass this audit. Use the strict validator to check the full schema.
