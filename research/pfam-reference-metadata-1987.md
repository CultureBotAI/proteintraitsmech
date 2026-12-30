# Pfam profiles with one reference lead after #1987

**All 57 profiles remain deferred.** The 45 domain and 12 family records
match the archived bytes and still have no canonical examples. Every record
has a definition source and a license field. All 249 archived profile–lead
pairs passed the ledger metadata checks.

The [424-entry catalogue inventory](pfam-inventory-1981.md) left 58 profiles
with multiple leads overall and exactly one protein from the 13 reference
taxa. Two reservation lists flagged the same profile. Removing it once
reduced 251 pairs to 249 and 218 distinct leads to 216. The other reference
tiers and all reservations stayed outside this review.

## What the archive supports

Each group below follows the sole reference protein. The pair count includes
all leads for those profiles. The reuse column counts profiles whose reference
protein also occurs on another profile in this review.

| Reference group | Profiles | Lead pairs | Distinct reference proteins | Profiles with reuse | Pfam definitions | Mapped definitions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Animals | 19 | 52 | 16 | 5 | 2 | 17 |
| Plants | 5 | 13 | 4 | 2 | 1 | 4 |
| Yeasts | 33 | 184 | 26 | 13 | 1 | 32 |
| **Total** | **57** | **249** | **46** | **20** | **4** | **53** |

Four records name Pfam directly as their definition source. The other 53
explicitly cite InterPro through a mapping. This distinction accounts for
every provenance flag in the audit. All 57 had the expected version metadata,
archived names and exact synonyms.

An [independent attribution check](../scripts/adhoc/pfam_definition_review_1987.py)
compared each flag with the original record. All 53 flagged records have
an InterPro abstract credit matching the same entry in `mapped_xrefs` and
the wording emitted by the [enrichment script](../scripts/enrich_pfam_definitions.py).
No record lacked attribution. The four directly credited records had
no shared reference protein in this group and no lead overlap with the
outside group checked. Attribution alone cannot settle reuse rights,
membership or pilot eligibility.

Of the 216 distinct leads, 27 recur within the 57 profiles. Three of the
216 also occur elsewhere in the historical remainder, affecting three
yeast-group profiles. Review of shared leads, source attribution and scope
remains open. The archive alone cannot establish current sequence identity,
biological suitability or eligibility. No model or protein was retrieved,
no screening took place and no record or catalogue changed.

## Replay the metadata audit

Use the [audit helper](../scripts/adhoc/m5_pfam_reference_metadata_1987.py)
and [focused tests](../tests/test_m5_pfam_reference_metadata_1987.py) as
the only untracked files in a clean private checkout at
`3c17229e591f6ec8beaf43ab8633ade45e6719e7` on
`m5/isa-reference-metadata-after-1987`. Use offline Python with `-B`,
`GIT_NO_LAZY_FETCH=1`, `GIT_NO_REPLACE_OBJECTS=1` and `GIT_OPTIONAL_LOCKS=0`.
The original private archive layout and independent decision are required.

1. Supply the prior inventory directory via `--archive` throughout. Save
   `plan` as `plan.json` in the checkout's parent directory. Check the
   catalogue, ordered membership digest and zero visits.
2. Use `control` with `--plan-sha256` twice. Verify `control.json` against
   the archived ledger and Git record and compare it with `repeat.json`.
3. The independent lead records exactly `PASS inventory PLAN CONTROL`
   and one newline in `lead/inventory-control.md`, replacing PLAN and
   CONTROL with the lowercase SHA-256 digests of the plan and control
   files. Keep the rationale separate. Run `full` with that plan pin,
   `--control-sha256` and `--release-sha256`. The helper reproduces the
   first row before visiting the other 56. Check ranks, distinct paths,
   group totals and source fields on those paths. A second full run
   reproduced the first receipt byte for byte.
4. On the same base, supply a pinned private receipt on stdin to
   `pfam_definition_review_1987.py`. Run `plan` on both receipt sizes.
   Run `check` on the control, confirm its entry and mapping match the
   credit and then run `check` on the full receipt.

The attribution check accepts the archived control and full receipts
from the original audit and the repeat after #1989. The plan includes
the helper and test digests. The repeat had a new plan and an independent
decision using the exact format above. Both audits returned identical
rows for all 57 profiles.
