# Pfam source review for 35 existing examples

**Thirty traits have one source-verified option each, across 26 distinct
proteins.** They merit a separate identity-link review. Four traits need
more context and one has two supported alternatives. No examples, links
or coordinates were added.

## What we counted

We examined the 35 traits with current name matches in the
[Pfam review queue](registry-review-priorities-1971.md) on 2026-12-29
Pacific. They comprise 19 families and 16 domains. The other 20 traits
in that queue were outside scope. The unit of review is an original
canonical example position. One protein can occur on multiple records.

| Outcome | Traits | Example positions | Distinct proteins |
| --- | ---: | ---: | ---: |
| One verified option | 30 | 30 | 26 |
| Missing Swiss-Prot FUNCTION context | 4 | 4 | 4 |
| Two verified options, decision deferred | 1 | 2 | 2 |
| Total | 35 | 36 | 32 |

The 36 positions include 25 from budding yeast and 11 from Arabidopsis.
All four holds concern the absence of the required context in the frozen
release. The holds say nothing about whether the proteins have the trait.
Both options on the remaining trait checked out independently. Neither
was chosen. All previously excluded proteins and records stayed excluded.

## Evidence and limits

The audit used revision `6e27a5f50031f6e66b4608cfe4e6560c4b0056ea`
after #1981. We reconciled the original file, example position, protein
and taxon against the archived inventory and registry. Each of the 32
verified associations also had an exact Pfam cross-reference in the
reviewed Swiss-Prot 2026_03 flat file, one matching profile membership,
an intact classification snapshot, source context and matching sequence
identity across the registry, flat file and FASTA.

We checked a single option on a protein used only once and reproduced it
before opening the rest. The full receipt counted the control once and
matched a second run byte for byte. Independent QA checked all 35 records,
36 registry bindings, shared proteins and the four holds. These results
do not establish a biological role or a residue interval. They are separate
from inference by sequence annotation (ISA).

## Reproduction with private inputs

Use a clean checkout of the stated revision on
`m5/pfam-link-review-after-1981` with the registry present. Add only the
[audit](../scripts/adhoc/m5_pfam_review_1981.py) and its
[test](../tests/test_m5_pfam_review_1981.py) as untracked files.
Use the project Python with `-B`, `umask 077`, `GIT_NO_LAZY_FETCH=1`,
`GIT_NO_REPLACE_OBJECTS=1` and `GIT_OPTIONAL_LOCKS=0`.

1. Run `plan` with `--dry-run`, the original `--priority` receipt,
   `--prior` archive directory, `--cdd` review receipt, `--profiles`,
   `--dat`, `--fasta` and a fresh absolute sibling directory for `--out`.
   Reuse these arguments in each stage of the run.
2. Inspect the plan and pass its digest as `--plan-sha256` to `control`.
   Run `repeat` with `--control-sha256` as well. Verify equality and
   stop for independent review.
3. After release run `full` with both pins and `--release-full`. Repeat
   the stages in a second sibling directory and compare the receipts.
   Keep inputs, outputs and individual decisions private.

For separate local validation the [target exporter](../scripts/adhoc/review_slots_1981.py)
reconstructs the original Pfam and InterPro positions from pinned archives.
Use `plan`, `control` and `full` in order, then run `record_review.py inspect`
on the exact targets. The [observation formatter](../scripts/adhoc/source_observation_1981.jq)
applies only to these two original private review receipts. It requires
the inspected full and replay digests, independent QA and local checks.
It supplies no scientific approval or installation authority.
