# Published Pfam ISA example coverage

At [7c65c18](https://github.com/CultureBotAI/proteintraitsmech/commit/7c65c18a07268ff3428ed573be568196f0f2200d),
seven public tables contain **508 selected ISA occurrences for 402 distinct
traits on 455 UniProt accessions**. All selected protein–trait pairs are
distinct. None of the 402 traits had a canonical example. Comparing those
same selections with [the registry branch](https://github.com/CultureBotAI/proteintraitsmech/commit/f7612c12ccc9654c15719f4371a215d330267e77)
gave the same result. In both snapshots all 402 Git records matched the
trait digests in the expansion catalogues.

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
digest. Supply `--traits-revision` with either full commit hash above to
compare those records when the commit is available locally. Without that
option the audit compares the tables and records at the same HEAD.

A nonempty canonical list counts once per trait regardless of qualification.
An exact accession in that list also counts as an overlapping pair. Neither
measure verifies sequence identity or promotes an ISA result. A changed
trait digest is counted separately and calls for review before reusing the
historical interpretation. Missing records and mismatched identifiers,
axes or categories stop the audit.
