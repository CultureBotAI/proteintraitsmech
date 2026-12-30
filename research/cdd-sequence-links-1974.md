# Eight CDD examples linked to registered sequences

Eight existing Arabidopsis examples now reference five sequences from
Swiss-Prot `2026_03`. The [earlier dry run](cdd-identity-review-1973.md)
covered ten traits on seven proteins. We kept both holds, one for missing
FUNCTION context and one for source scope. No replacement entered the set.

Only `uniprot_release`, `sequence_version` and `sequence_sha256` were added
to each selected example. The existing sequence length was already on
file. All eight remain `LEGACY_UNVERIFIED`. The change establishes which
sequence the example refers to. It assigns no site, coordinates or role.

## What changed in the census

We ran the [canonical census from #1569](https://github.com/CultureBotAI/proteintraitsmech/blob/0f5cdd91af0240867fa2564f2bfcb9c709b99720/scripts/adhoc/count_sequence_example_gaps.py)
on both complete revisions on 2026-12-29, without an ISA ledger.
Each count below is a count of traits. A single file from the reviewed
set moved from a registry-only match to an exact legacy sequence snapshot
in the two control runs before the complete counts.

| Measure | Before | After |
| --- | ---: | ---: |
| Traits with a sequence-backed canonical example | 29,987 | 29,995 |
| Traits missing a sequence-backed canonical example | 399,434 | 399,426 |
| Of those gaps, traits with a matching registry accession | 47,936 | 47,928 |
| Traits with a qualified example | 23,432 | 23,432 |
| Traits with no canonical example | 287,017 | 287,017 |

All eight gains were in CDD, from 4,235 to 4,243 of 38,218 traits.
The other source counts stayed fixed. The two censuses used the same
14,024 registry proteins and included all 429,421 traits.

- Base commit `7eec25f85148dcba5677b49abafebce2bffa4f61` had trait tree
  `1cd4a0c9027a0ba809aa11b02fb1d385fdb3d00d`.
- Installation commit `d81f24af6630b8382254c18cdf2dc62801cf88c2` had trait tree
  `8b34248d13ec79f8137f6904b3658d60eb378774`.

## Check the installation

The [batch helper](../scripts/adhoc/m5_cdd_writer_1974.py) verifies the
two dry-run outputs, accepted control, review manifest and
independent lead readback. It compares each original file and example position,
classification list, registry entry and projected file digest with the
private review. The [registered editor](../scripts/plant_registry_link_apply.py)
writes the approved fields.

| Phase | Records written | Repeat writes | Total newly covered | Other examples unchanged to date |
| --- | ---: | ---: | ---: | ---: |
| First example | 1 | 0 | 1 | 7 |
| Remaining seven | 7 | 0 | 8 | 33 |

The lead checked the first write, its reversal and a repeat before
releasing the other seven. The second plan required the first write
and repeat receipts. All eight resulting files matched their previews
byte for byte. Removing the fields recovered all eight original files.
The two held records and all 33 other examples were unchanged.

The first local semantic check stopped before any writes because a sparse
validation snapshot lacked the records referenced by existing evidence
bindings and the tracked source contract. After restoring the pinned
inputs, the validator checked 24,027 evidence objects and 24,027
bindings. It found no semantic issues before the first write, after that
write or across the final eight. For a local check, use a complete
checkout with the required grounding inputs.

The following read-only comparison expects this change on top of the
reviewed base. It checks only the trait files.

```bash
set -euo pipefail
base=7eec25f85148dcba5677b49abafebce2bffa4f61
git diff --check "$base" HEAD -- data/traits
git diff --shortstat "$base" HEAD -- data/traits
git diff --no-ext-diff --no-textconv --no-renames --no-color --full-index \
    "$base" HEAD -- data/traits | shasum -a 256
```

Expect eight files, 24 additions, zero deletions and SHA-256
`6a1602a2ed72fbc301ec42b4fa62e39a22bda47878723b9248be9e766fe2c004`.
The [synthetic tests](../tests/test_m5_cdd_writer_1974.py) exercise the
editor, receipt checks, protected records and no-op repeats without
needing private material.

## Private replay requirements

An authorized replay needs a separate checkout of the base above
on `m5/cdd-eight-links-after-1975` with the final directories
`cdd/work`. Copy only the helper and its test as untracked files.
Materialize the ten original records and the registry. Use an external
project environment, `python -B`, a private umask, `GIT_NO_LAZY_FETCH=1`,
`GIT_NO_REPLACE_OBJECTS=1` and `GIT_OPTIONAL_LOCKS=0`. Keep all receipts
private beside the checkout.

The helper expects `--review` pointing to the original private CDD
review directory, `--released-base` and `--code-sha256`. The last argument
is the SHA-256 of the two lines from `shasum -a 256` on the helper and
test, in that order, using their repository-relative paths. Save stdout
in new `../writer-one` and `../writer-rest` directories as `plan.json`,
`apply.json` and `repeat.json`. The plan stage writes no records.

Use the `one` scope first. Inspect the saved plan before supplying
`--plan-sha256` to `apply`. Add `--apply-sha256` for `repeat`. Independently
verify the installed bytes, validation results and zero-write repeat
before releasing `rest`. Each stage of `rest` also needs `--first-sha256`
and `--first-repeat-sha256` from the first application and its repeat.
