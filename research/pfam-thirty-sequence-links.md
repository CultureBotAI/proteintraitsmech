# Sequence links for 30 Pfam traits

**Thirty existing examples now point to exact sequences for 26 proteins.**
This covers 16 Pfam families and 14 domains. Budding yeast accounts for
24 links on 21 proteins and Arabidopsis for six links on five proteins.
Three proteins occur on more than one trait. We checked each shared
protein against a single registry identity.

The [source review in #1986](pfam-source-review-1981.md) identified one
eligible example in each of these records. We kept all five remaining
records unchanged, including their 24 examples. Four records lack the
required Swiss-Prot FUNCTION context. One has two supported alternatives
and still needs a choice. We used no substitutes.

Each change adds `uniprot_release` (`2026_03`), `sequence_version` and
`sequence_sha256` to one existing example. The sequence length was
already present. All 30 examples retain `LEGACY_UNVERIFIED` status.
These links establish sequence identity only. They add no site, coordinate,
functional assertion, ISA occurrence or evidence qualification.

## Coverage on 2026-12-30

We ran the [canonical census from #1569](https://github.com/CultureBotAI/proteintraitsmech/blob/0f5cdd91af0240867fa2564f2bfcb9c709b99720/scripts/adhoc/count_sequence_example_gaps.py)
on both complete Git revisions without an ISA ledger. The single-record
control moved from a registry accession match to an exact legacy snapshot.
Both full counts used 429,421 traits and the same 14,024 registry proteins.

| Traits | Before | After |
| --- | ---: | ---: |
| With a sequence-backed canonical example | 29,995 | 30,025 |
| Without a sequence-backed canonical example | 399,426 | 399,396 |
| Of those gaps, with a registry accession match | 47,928 | 47,898 |
| With a qualified example | 23,432 | 23,432 |
| With no canonical example | 287,017 | 287,017 |

All 30 gains were in Pfam. Coverage rose from 1,247 to 1,277 of its
31,025 traits. Counts for every other source were unchanged.

- Base commit `bf9f71c0cb8d139d50579602e8a736bc54754a33` had trait tree
  `8b34248d13ec79f8137f6904b3658d60eb378774`.
- Installation commit `2b5269b4dc58899e8e70ae88b81e8663da601b9f` had trait tree
  `9019458fbb387684518146fa40690353c31a5163`.

## How we verified the changes

M5 completed the source review and preflight. M1 performed the writes
with the same registry and a byte-identical copy of the profile data.
The [writer](../scripts/adhoc/m5_pfam_writer_1986.py) verified all three
source receipt manifests and compared the two complete runs byte for byte.
M1 used the pinned final QA and preflight notes to confirm the digest
of the supplementary log index. The index itself remained on M5.
The [registered editor](../scripts/plant_registry_link_apply.py) wrote
only the three fields above.

| Phase | Writes | Repeat writes | Other examples unchanged in phase |
| --- | ---: | ---: | ---: |
| First eligible record | 1 | 0 | 7 |
| Remaining records | 29 | 0 | 83 |

Independent review checked the first plan, actual write and repeat
before the second plan. The second plan required both first-phase receipts.
All 30 files matched their previews. Removing the 90 inserted lines
recovered every original file byte for byte.

The initial isolated validation copy omitted part of the existing eLife
curation contract. Restoring all four tracked files from the base cleared
the baseline errors before the first write. Strict and UniProt checks
passed before and after that write, then on the 30 final records. Each
semantic check included 24,027 evidence objects and 24,027 bindings.

## Public verification

From the PR head, use the original base to check just the record changes.

```bash
set -euo pipefail
base=bf9f71c0cb8d139d50579602e8a736bc54754a33
git diff --check "$base" HEAD -- data/traits
git diff --shortstat "$base" HEAD -- data/traits
git diff --no-ext-diff --no-textconv --no-renames --no-color --full-index \
    "$base" HEAD -- data/traits | shasum -a 256
```

Expect 30 files, 90 insertions, zero deletions and SHA-256
`911d4b50610b93cd43e742dff0418226ea1b8ec352d49b90003876b161c01b06`.
The [fixture tests](../tests/test_m5_pfam_writer_1986.py) exercise the
editor, exclusions, receipt checks and repeat behavior with synthetic data.

## Private replay

Use an isolated checkout of the base on `m5/pfam-30-links-after-1986`
in a directory ending in `pfam/work`. Materialize the 35 original records,
the registry, code and tests. Keep the historical Git objects available
locally. Copy only the helper and its test into this checkout as untracked
files. Use a private umask, an external environment, `python -B`,
`GIT_NO_LAZY_FETCH=1`, `GIT_NO_REPLACE_OBJECTS=1` and `GIT_OPTIONAL_LOCKS=0`.

Supply `--review` for the private Pfam archive and `--profiles` for the
reviewed profile file. Place the three pinned notes in the archive's
sibling `lead` directory.
Use the base commit for `--released-base` and its repository tree
`28ad97634026cd4b66ef1502a27fa037f64c65cf` for `--released-tree`.
For `--code-sha256`, hash the output of `shasum -a 256` on the writer
and its test in that order using repository-relative paths.

Save each stage's stdout privately under `../writer-one` or
`../writer-rest` as `plan.json`, `apply.json` and `repeat.json`.
Start with `one plan`. Verify the plan before passing `--write-scope one`
and `--plan-sha256` to `one apply`. Add `--apply-sha256` for `one repeat`.
Verify the persisted file, validation results and zero-write repeat
independently. For the second phase use scope `rest`, include the original
`--first-sha256` and `--first-repeat-sha256` on all three calls and
check the second plan before writing.
