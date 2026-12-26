# Yeast roles missed by the original wording filter

## Why a separate review

The [original preflight](yeast-sequence-preflights-20261226.md) checked
25 identities. Its ordering depends on a text filter. For example, a
sentence can start with a machinery name and put the action later. The
old expression for *vesicle* also misses *vesicular*. Neither failure
answers whether the protein participates in trafficking.

For [#1902](https://github.com/CultureBotAI/proteintraitsmech/issues/1902)
we reconstructed the same 2,805 visits to 1,763 yeast traits, preserving
the stopping point and 337 reservations. Each visit kept its old disposition.

| Historical disposition | Pairs |
| --- | ---: |
| Selected in the preflight | 25 |
| Skipped with an explicit reason | 131 |
| Excluded by the subject check | 98 |
| Missed by the wording filter | 2,551 |

The separate review queue includes **every wording miss**. Only the
authorized subset received a new reading. The 24 previously reported
leads on 17 proteins were found during a targeted screen. They cannot
estimate the frequency of missed roles or the yield of a broader run.

## First control

One historical wording miss went through the complete review before
the remaining cases. The worker and the independent reviewer each
reproduced the first receipt byte for byte. The control counts once
in the 24. Its identifier and source evidence remain private.

## What the bounded review found

All **32 pairs on 24 proteins** kept their original order. The follow-up
used the first control once and presented 29 new assessments. The 30
assessments are provisional AI judgments. Two additional rows remained
withheld under the stricter complete-description check.

| Group | Pairs | Outcome |
| --- | ---: | --- |
| Previously reported leads | 22 | Direct protein-level role supported on 16 proteins |
| Other previously reported leads | 2 | One protein withheld without a role assessment |
| Comparison cases with unresolved or unsupported roles | 6 | Prior holds retained |
| Comparison cases with supported roles | 2 | Stored example requirements failed |

Across all 30 assessments, 28 matched the stored example and 24
supported a protein or machinery role. Only 22 met both checks.
The comparison cases tested ambiguity, cargo, indirect effects,
classification limits and an earlier skip on a trait with another
selected carrier. All eight remained on hold. Participation in a
complex does not establish individual catalysis.
The original 24 were **leads**, and the 22 with support are still
unapproved for sequence linking. The review produced **zero projections,
installations or promotions**. It neither certifies a domain-specific
function nor changes the 25 previously selected identities.

The revised run preserved the two prior attempts, repeated the first
control under the updated code and reproduced the complete receipt byte
for byte. Any later proposal for links needs an independent decision
on the exact identities and a separate preflight against the target tree.
Wider discovery remains paused.

## How to reproduce the review

Use the archived checkout at `e882ea3c63595a389a10d2a4614b64b2275c9aae`
and the private inputs from the December 26 preflight. The adapter
requires branch `m5/yeast-interpro-1902-20261226`, a matching local main and the
recorded file hashes. The source is UniProt Consortium Swiss-Prot
2026_03 (CC BY 4.0). Keep input files, releases, prompts, excerpts,
responses and receipts private.

The original base predates the review tools. To replay the **dated
receipt**, fetch the full history of `refs/pull/1907/head` and extract the
three `scripts/adhoc/m5_filtered_role_*.py` modules from its ancestor
`4ccb0fe7007109b55e0ede1257821a0c6a45f405`. Place them at the same
relative paths on the historical base without staging them. Verify their
hashes and those of the three existing dependencies against the release.
Use an isolated environment that reproduces the original absolute paths.
That version expects the profile archive under the original clone's
`data/profiles` directory. Keep the active project checkout untouched.
Reproduction requires the private dispatch, manifests and review decisions.

For a **new review**, the revised adapter can run in a separate clone at
the historical base. It reads the absolute profile path from the verified
plan and checks the full stream against the pinned digest. Keep the private
archive at the recorded paths. A code change requires a new release and
a freshly reviewed and replayed first control. Never relabel a saved
decision with new code hashes.

The first follow-up exposed an additional complete-description
exclusion that stopped all decisions. The [#1904](https://github.com/CultureBotAI/proteintraitsmech/issues/1904)
fix keeps each such row in position with a hold reason and provenance
hashes. It produces no prompt, excerpt or role judgment for that row.
A scope violation, changed source or failed control still stops the run.
Missing FUNCTION evidence also stops the run, even when a description
would independently trigger withholding. A description hold applies only
when the other integrity checks pass.

In the revised receipts, a comparison retains its category and position.
An assessed comparison always has a `comparison_control` hold, even when
the provisional role is supported. A withheld comparison has status
`withheld` and no assessment. A verified classification limit remains a
separate hold even on a withheld comparison. The renderer checks each
line prefix before joining wrapped fields. A supplied decision file must contain a
nonempty map of released positions to explicit, packet-bound decisions.
The reviewer checks these before prompting for any remaining positions.

1. Run `scripts/adhoc/m5_filtered_role_adapter.py review` with
   `--work-root`, `--release`, `--release-sha256` and an independently
   confirmed `--scope-sha256`. The control covers one historical miss.
   Save stdout privately. Repeat with `replay`, `--receipt` and
   `--receipt-sha256` and compare the bytes.
2. After independent review, use the separately pinned follow-up release
   and `--control` pointing to the verified first receipt. Rebuild the
   first assessment before opening any further records. Replay the
   completed follow-up against its own digest.
3. Check each complete name and FUNCTION description, including other
   sentences that may qualify the role. Distinguish proteins acting on
   cargo from the cargo itself. Retain tentative, joint or indirect
   evidence for further review. Read historical classification rank,
   identity and exclusion reasons separately from the role judgment.

The adapter reconstructs the original order without changing the dated
selector. It cannot install links or select replacement examples.
The offline tests use synthetic inputs and require no private archive.
