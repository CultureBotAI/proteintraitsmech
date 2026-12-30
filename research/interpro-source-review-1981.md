# Source checks for four InterPro wording variants

All four references in the [earlier name comparison](interpro-vocabulary-review-1973.md)
agree with the saved protein records and the reviewed Swiss-Prot 2026_03
release. **Leave all three traits unchanged.** The result establishes
source identity for the named options. It cannot decide between proteins
or establish a biological role.

| Earlier comparison | Traits | References checked here | Disposition |
| --- | ---: | ---: | --- |
| Two wording variants | 1 | 2 | Both have direct support. Keep both unresolved. |
| One wording variant and one ambiguous label | 2 | 2 | Keep the other two labels deferred and the original routing intact. |
| Total | 3 | 4 | No links installed. |

The second row counts only the wording variants. Neither of the two
previously deferred partners was reassessed. The four checked references
use four distinct proteins, three in Arabidopsis and one in budding yeast.
The [synthetic name tests](interpro-wording-tests-1975.md) remain separate.
This check ran no new matching rule and supplies no estimate of its precision.

## What the checks establish

On 2026-12-29 Pacific, we pinned the post-#1981 revision
`6e27a5f50031f6e66b4608cfe4e6560c4b0056ea`. We compared the saved
judgments with the original trait files, exact example positions, registry
entries and profile memberships. For each protein we checked the reviewed
release, taxon, sequence version, length and residue identity across the
registry and the archived flat file and FASTA. The direct InterPro entry,
classification snapshot and source context were consistent in all four cases.

A single reference from a trait with one flagged wording variant reproduced
exactly. The full run rechecked it first and counted it once. A second full
run reproduced the private receipt byte for byte. All legacy qualifications
stand. We inferred no coordinates and made no role or site assignments.

## Replaying the check with the archived inputs

Use a clean checkout of that revision on `m5/interpro-link-review-after-1981`
with the registry available. Add only the [audit](../scripts/adhoc/interpro_source_after_1981.py)
and its [test](../tests/test_interpro_source_after_1981.py) as untracked files.
Use the PTM Python environment with `-B`, `umask 077`, `GIT_OPTIONAL_LOCKS=0`,
`GIT_NO_REPLACE_OBJECTS=1` and `GIT_NO_LAZY_FETCH=1`.

1. Run the audit in `plan` mode. Supply `--dry-run`, the existing archive
   root via `--work-root`, the frozen profile file via `--profiles` and a
   fresh absolute sibling directory via `--out` for every stage.
2. Inspect the plan and supply its SHA-256 via `--plan-pin` to `control`.
   Use the same inputs for `repeat` with `--control-pin` added. Compare
   both receipts and stop for independent review.
3. After release, run `full` with both pins and `--release-full`. Use
   `full-repeat` with the same arguments plus `--full-pin`. Compare the
   outputs. Keep all receipts, source excerpts and identifiers private.

The synthetic tests can run without the archived inputs. A replay needs the
original private files and Git history. No source data is fetched.
