# Pfam inventory at 424 catalogue models

**1,718 of the 1,720 profiles in the [previous multi-lead backlog](pfam-multiple-lead-backlog.md)
remain outside the catalogue.** Only two of the five models added in #1968
belonged to that backlog. The other three never contributed to its denominator.

This is a reconciliation of saved metadata on 2026-12-29 Pacific. No detector
ran and no example was added. All 1,720 historical trait files are byte-identical
to their earlier versions and still have zero canonical examples.

## Catalogue coverage and remaining leads

A lead is a reviewed protein associated with a profile in the frozen census.
Each profile here had at least two distinct leads overall. The rows count how
many of those proteins came from the 13 reference taxa. Two different proteins
from the same reference taxon count twice.

| Reference proteins per profile | Outside catalogue at 419 | Newly catalogued | Outside catalogue at 424 | Remaining profile–protein pairs |
| --- | ---: | ---: | ---: | ---: |
| Two or more | 28 | 0 | 28 | 210 |
| One | 60 | 2 | 58 | 251 |
| None | 1,632 | 0 | 1,632 | 16,223 |
| Total | 1,720 | 2 | 1,718 | 16,684 |

Distinct proteins fell from 12,990 to 12,985. The two overlapping profiles
account for five of the eight previously recovered pairs in the
[private panel results](yeast-plant-pfam-panel.md). Those five intervals
and four separate discovery intervals add zero rows to the seven public
inferred-by-sequence-annotation (ISA) tables.

## What remains unresolved

| Disjoint group outside the catalogue | Profiles | Lead pairs |
| --- | ---: | ---: |
| Excluded group with multiple reference proteins | 28 | 210 |
| Other holds or reservations | 2 | 7 |
| Unresolved | 1,688 | 16,467 |
| Total | 1,718 | 16,684 |

The two reservations are counted once each even where several prior lists
overlap. One has a single reference protein and the other has none.
The unresolved group spans 12,780 distinct proteins. It includes 57 profiles
with one reference protein and 1,631 with none. These counts do not establish
eligibility or predict screening yield. All exclusions remain in force.

## Reproduction

Use the frozen archive layout and Git history in a private checkout at
`6e27a5f50031f6e66b4608cfe4e6560c4b0056ea` on
`m5/isa-inventory-after-1981`. Put the checkout at
`<archive-root>/<review>/inventory/work` and the two helpers in
`scripts/adhoc`. Run from the checkout with the project Python, `-B`,
`umask 077` and `GIT_NO_LAZY_FETCH=1`. Save stdout to fresh files in the
parent directory, stopping if any stage fails.

1. Use the [original control](../scripts/adhoc/m5_pfam_inventory_1981.py)
   for `plan` and `control`, writing `plan.json` and `control.json`.
   Supply the saved plan digest via `--plan-sha256` after the plan.
   Run `verify` with `--control-sha256` added. Rerun `control` to
   `repeat.json`, compare the bytes and stop for independent review.
2. Use the [aggregate helper](../scripts/adhoc/m5_pfam_inventory_totals_1981.py)
   with its own plan and control pins. Repeat the same stages with filenames
   `plan2.json`, `control2.json`, `verify2.json` and `repeat2.json`.
   Run `compare` with both pins to `compare2.json`. Check the original
   and updated control agree before authorizing the full accounting.
3. Run `full` twice with both second-stage pins. Compare the receipts
   byte for byte. Verify that the baseline groups reconcile to the
   [published audit](../data/methods/pfam-multiple-lead-backlog.json)
   and that the remaining groups are disjoint.

The input files include the archived lead census, review decisions, catalogue
history, taxon ledger and previous panel summaries. The synthetic tests
require no private archives. The audit emits counts without a candidate list.
