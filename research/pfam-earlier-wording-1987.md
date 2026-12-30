# Pfam source review for 20 traits matched by earlier wording

**Sixteen traits had one source-supported example each, across 15 proteins.**
They remain under review. Four other traits account for five held options.
We added no links and made no eligibility decisions.

## What the counts mean

The [original priority data](registry-review-priorities-1971.md) contained
55 Pfam traits. The [previous review](pfam-source-review-1981.md) covered
35 that matched the current vocabulary. The other 20 matched only the
earlier wording rules. Those rules defined the review set. Source support
required separate checks of the existing example and its archived evidence.

| Outcome | Traits | Original options | Distinct proteins |
| --- | ---: | ---: | ---: |
| One supported option, review only | 16 | 16 | 15 |
| One option held | 3 | 3 | 3 |
| Two options held, choice unresolved | 1 | 2 | 2 |
| Total | 20 | 21 | 20 |

The set comprised 15 families and five domains. One protein appeared on
two supported traits with consistent identity evidence. The record scope
check stopped three options, including both alternatives on the unresolved
trait. The source scope check stopped two more. A hold leaves the
association unverified. Neither alternative was chosen or replaced.

The two reviews shared no traits or proteins. The prior review's
[30 existing links](pfam-thirty-sequence-links.md), four context holds
and one unresolved choice remain unchanged.

## Evidence and replay

For each supported option we checked the original example position,
stored classification snapshot, profile membership, Pfam cross-reference,
reviewed Swiss-Prot 2026_03 identity and required description and FUNCTION
context. Registry, flat-file and FASTA sequences agreed. These checks
establish no role, site, qualification or new sequence annotation.

To reproduce the 2026-12-30 review with authorized private inputs, use
revision `3c17229e591f6ec8beaf43ab8633ade45e6719e7` on
`m5/pfam-earlier-names-after-1987` in a fresh `pfam/work` checkout.
Add only the [helper](../scripts/adhoc/m5_pfam_earlier_1987.py) and
[tests](../tests/test_m5_pfam_earlier_1987.py) as untracked files.
Keep the registry and historical Git objects local. Use an external
Python environment with `-B`, `umask 077`, `GIT_NO_LAZY_FETCH=1`,
`GIT_NO_REPLACE_OBJECTS=1` and `GIT_OPTIONAL_LOCKS=0`.

1. Run `plan` with `--dry-run` and the frozen `--priority`, `--prior`,
   `--cdd`, `--archive`, `--preflight`, `--profiles`, `--dat` and `--fasta`
   inputs. Retain these arguments throughout.
2. Inspect the plan. Run `control` with `--plan-sha256`, then add
   `--control-sha256` for `verify-control` and `repeat`. Compare the
   control bytes and stop for independent approval.
3. The independent lead records exactly `PASS pfam PLAN CONTROL` and a
   single newline in `lead/pfam-control.md`. Replace PLAN and CONTROL
   with the lowercase SHA-256 digests of the plan and control files.
   Keep explanations in a separate note. After approval supply this
   decision file's digest via `--qa-sha256` and run `full`.
   Add `--full-sha256` for `verify-full` and `full-repeat`. Keep all
   receipts private.

Each full run reviewed the remaining 19 traits and included the saved
control once in original order. The two receipts matched byte for byte.

## Independent check of the stored examples

On a separate checkout of the same revision, the [position check](../scripts/adhoc/review_slots_1987.py)
used the original inventory, priorities, comparison and decisions.
It reproduced 21 Pfam and [124 InterPro](interpro-ambiguity-1987.md)
positions across 80 records. It checked each Git blob, example index,
accession and organism. The native validators reported no schema or
grounding errors. The graph audit found no inline graphs in this set.

For each source, run `plan`, then `control`, and inspect the saved
target with `record_review.py inspect` before running `full`. Preserve
the inspected inputs and validation outputs. The [private review formatter](../scripts/adhoc/review_bindings_1987.jq)
prepares the technical assessment for validation and saving. Pass
`--slurpfile positions` with the same inspected target file. It checks
each selector and record path and requires the saved target and graph
log digests for that source and stage. These checks confirm the stored
associations only. The source and vocabulary reviews remain separate.
