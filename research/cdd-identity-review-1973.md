# Eight CDD examples passed a sequence identity dry run

On 2026-12-29 we checked all ten CDD name matches from the
[registry review order](registry-review-priorities-1971.md). Eight existing
Arabidopsis examples on five proteins could carry a sequence reference.
**No example changed.** Two other proteins remain on hold.

| Outcome | Traits | Distinct proteins |
| --- | ---: | ---: |
| Reversible identity preview | 8 | 5 |
| Hold for missing Swiss-Prot FUNCTION context | 1 | 1 |
| Hold under the source scope rule | 1 | 1 |
| Total | 10 | 7 |

This was a selected set of name matches. The yield does not estimate
coverage for the other CDD traits. No replacement entered the set.

## What passed

1. The first protein occurred once. Its preview repeated byte for byte,
   and all seven other examples in its record stayed unchanged. A separate
   readback checked this result before the other nine visits.
2. We checked the frozen trait, file, example position and registry entry.
   Two proteins occurred in multiple records, one twice and one three
   times. We screened each group together before producing its previews.
   Prior exclusions and all 14 reservations on 12 proteins stayed in force.
3. For each passing example we confirmed the reviewed primary accession,
   taxon, release `2026_03`, sequence version, length and residue agreement
   across Swiss-Prot DAT, FASTA and the registry. We checked direct CDD
   membership in the profile and original DAT. The stored list stops at
   12 classifications. One original list contained 31.
4. Only `uniprot_release`, `sequence_version` and `sequence_sha256` were
   proposed. All eight records passed schema and semantic checks before
   and after the in-memory change. All 33 other examples stayed unchanged.
   Removing the three fields restored each original file byte for byte.
   The independent readback reconstructed all eight projected file hashes.
   A second full run returned the same receipt.

These checks establish sequence identity for existing examples. They
assign no function, binding site, coordinates or evidence status. All eight
remain `LEGACY_UNVERIFIED`. The actual writer still needs a separate test
if installation is authorized. Revalidate against the target revision,
check one write and a no-op repeat, then compare the remaining seven
against the reviewed projections. Preserve both holds.

## Private replay

Use a separate clean checkout of `3153e1bf719d75d3d70fdae62fb34c2adf213278`
on branch `m5/cdd-ten-after-1973`. Copy only the
[helper](../scripts/adhoc/m5_cdd_review_1973.py) and its
[test](../tests/test_m5_cdd_review_1973.py) from this change as untracked
files. The guard also checks ignored files. Use the project environment
outside that checkout. Keep all inputs and outputs private.

Supply absolute paths for the #1973 priority JSON (`PRIORITY`), prior
inventory and preflight directory (`PRIOR`), frozen `PROFILES`, `DAT` and
`FASTA`. Choose a new directory `OUT` beside the checkout.

```bash
set -euo pipefail
umask 077
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_NO_REPLACE_OBJECTS=1
review=(--dry-run --priority "$PRIORITY" --prior "$PRIOR" --profiles "$PROFILES"
        --dat "$DAT" --fasta "$FASTA" --out "$OUT")
helper=scripts/adhoc/m5_cdd_review_1973.py
python -B "$helper" plan "${review[@]}"
jq -e '(.rows | length) == 10 and .carriers == 7 and .visits == 0' "$OUT/plan.json"
```

Check the order and exclusions before the first visit.

```bash
review+=(--plan-sha256 "$(shasum -a 256 "$OUT/plan.json" | cut -d' ' -f1)")
python -B "$helper" control "${review[@]}"
review+=(--control-sha256 "$(shasum -a 256 "$OUT/control.json" | cut -d' ' -f1)")
python -B "$helper" repeat "${review[@]}"
cmp "$OUT/control.json" "$OUT/repeat.json"
jq -e '.examined == 1 and .pending == 9 and .projected == 1 and
  .rows[0].full_byte_reversal and .writes == 0' "$OUT/control.json"
```

Stop for independent verification. After release of the remaining visits,
retain the control and inspect the aggregate result.

```bash
python -B "$helper" full "${review[@]}" --release-full
jq -e '.examined == 10 and .pending == 0 and .projected == 8 and
  .held == 2 and .writes == 0 and .qualification_changes == 0' "$OUT/full.json"
```
