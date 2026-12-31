# Identity links for 16 Pfam traits matched by earlier names

Sixteen existing examples now point to 15 sequences in the registry. The
[source review](pfam-earlier-wording-1987.md) identified the original
example positions. Each received only `uniprot_release` (`2026_03`),
`sequence_version` and `sequence_sha256`. Each already had a length.

All 16 examples remain `LEGACY_UNVERIFIED`. A sequence link identifies the protein
snapshot. It establishes no coordinates, function, occurrence or evidence
qualification. No detector ran and no registry or ISA entry changed.

## Which examples changed

The 16 traits comprise 12 families and four domains. Fourteen examples
are from budding yeast and two are from Arabidopsis. One yeast protein
appears on two different traits. Both links use identical registry fields.
The original example positions and the separate trait records are preserved.

The control covered one example with three siblings. The remaining 15
changes left 40 more siblings alone. Four other records, with 18 examples
in total, stayed byte-identical. Those records contain all five held options,
including both alternatives for the unresolved trait. No replacement was
selected.

## Verification

The M5 lead checked the original review, the frozen registry and the
profile and example positions against merged #1988. The first dry plan
covered one protein used by only one trait. The registered editor wrote
that record, then ran again with zero writes. Independent checks verified
the saved record and repeat before the remaining 15 were released.

| Phase | Links | Distinct proteins | Repeat writes | Unchanged siblings |
| --- | ---: | ---: | ---: | ---: |
| First record | 1 | 1 | 0 | 3 |
| Remaining records | 15 | 14 | 0 | 40 |

All 16 files matched the reviewed projections. Removing the 48 inserted
lines recovered the original files byte for byte. Strict validation,
the UniProt grounding check and the graph audit passed. The grounding
check verified all 24,027 evidence bindings on a complete checkout.
An initial partial checkout could not resolve the records in those bindings.

## Coverage

We ran the same [canonical census](https://github.com/CultureBotAI/proteintraitsmech/blob/0f5cdd91af0240867fa2564f2bfcb9c709b99720/scripts/adhoc/count_sequence_example_gaps.py)
on the original and updated trait trees without an ISA ledger. Both
contain 429,421 traits and 14,024 registry proteins.

| Trait count | Merged #1988 | With these links |
| --- | ---: | ---: |
| With a sequence-backed canonical example | 30,025 | 30,041 |
| Missing a sequence-backed canonical example | 399,396 | 399,380 |
| Of those missing, with a registry accession match | 47,898 | 47,882 |
| With a qualified example | 23,432 | 23,432 |
| Without any canonical example | 287,017 | 287,017 |

Pfam accounts for the entire change. Across its 31,025 traits, sequence
coverage rose from 1,277 to 1,293. The 29,732 remaining gaps include
8,550 registry matches by accession. The next identity review still
needs to establish support for each individual association.

## Public checks

Run these commands from the PR head. The trait diff contains 16 files,
48 insertions and no deletions. Its SHA-256 is
`a4885e37cf7be0ebb14816e1d1f6fc1a6a23061279b2eb943f326bf0f4bb982b`.

```bash
set -euo pipefail
base=166c4e0a7ccda22bf8724bb098538d0c12ba4b5d
git diff --check "$base" HEAD -- data/traits
git diff --shortstat "$base" HEAD -- data/traits
git -c diff.suppressBlankEmpty=false diff --no-ext-diff --no-textconv \
    --no-renames --no-color --full-index --no-relative -O/dev/null \
    --src-prefix=a/ --dst-prefix=b/ --unified=3 --inter-hunk-context=0 \
    --diff-algorithm=myers --indent-heuristic "$base" HEAD -- data/traits | shasum -a 256
uv run pytest -q tests/test_m5_pfam_writer_1988.py
```

## Private replay

Use the [writer](../scripts/adhoc/m5_pfam_writer_1988.py) and
[tests](../tests/test_m5_pfam_writer_1988.py) as the only untracked files
in a fresh private `pfam/work` checkout of the base above on
`m5/pfam-16-links-after-1988`. Verify the landed base independently.
Use the repository tree `65c5d5a699976d79947972353f741c22a794e229`.
Use an external environment, Python with `-B`, a private umask,
`GIT_NO_LAZY_FETCH=1`, `GIT_NO_REPLACE_OBJECTS=1` and `GIT_OPTIONAL_LOCKS=0`.

Both `--review` and `--profiles` require canonical absolute paths without
symlinks or parent-directory segments. Use the corrected private review
directory ending in `recheck/pfam/review` and the original profile file.
Each input file must be a regular file with a single hard link.
Keep the source review decisions in `recheck/lead`. Keep the independent
preflight and writer decision in `lead` beside the new `pfam` directory.
Pass `--released-base`, `--released-tree` and `--code-sha256` on every
call. For the code digest, hash the output of `shasum -a 256` on the
writer and test in that order with repository-relative paths.

The archived source QA and preflight notes bind their verdicts to the
reviewed revisions and named input digests. They cover source and identity
only. The original installation used the writer and test from
`c2317e5ea98c7e6f50cd9ab7d63a245c4815a920`. The additional checks in
this PR change the code digest. Recompute the plan and receipt digests
for a new run and obtain an independent decision on its own control.

Save JSON stdout in `../writer-one` and `../writer-rest`, with filenames
`plan.json`, `apply.json` and `repeat.json`. Preserve each completed run.

1. Start with `one plan`. Verify its single proposed change independently.
   For `one apply`, add `--write-scope one` and `--plan-sha256`. For
   `one repeat`, also pass `--apply-sha256`.
2. Verify the file on disk, validate it, check the repeat made no writes
   and confirm every other record was preserved. The independent decision
   file `pfam-writer-control.md` contains exactly `PASS pfam-rest PLAN APPLY REPEAT`
   followed by one newline. Replace the three placeholders with the
   lowercase SHA-256 digests of the corresponding first-phase receipts.
3. Run `rest plan` with `--first-sha256`, `--first-repeat-sha256` and
   `--balance-sha256` for the first application, first repeat and decision.
   Retain those arguments for the remaining calls. Independently verify
   all 15 projections before using `rest apply` and `rest repeat` with
   scope `rest` and the corresponding second-phase receipt digests.
   The editor replaces files individually. Stop and inspect the saved
   files if a run is interrupted.
