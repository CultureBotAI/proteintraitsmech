# InterPro name matching on 48 synthetic cases

Both [wording proposals](interpro-vocabulary-review-1973.md) matched
their intended examples. **Keep production selection unchanged.** The
existing rule also accepts a partner description and a hyphenated
suffix. Those cases need a separate review before expanding selection.

## Results on 2026-12-29

We compared the frozen name rules with each proposal alone and then
with both together. The 48 cases use 47 invented strings. One string
appears twice to check the effect of the organism context.

| Comparison | Group 6 matches | Newly matched | Still unmatched |
| --- | ---: | ---: | ---: |
| Frozen rules | 6 | 0 | 33 |
| TFIID subunit wording | 8 | 2 | 31 |
| Reversed terms | 9 | 3 | 30 |
| Both proposals | 11 | 5 | 28 |

The other nine cases kept their original outcome in every comparison.
Three matched another current group, two matched earlier rules and
four were excluded. The five new matches were disjoint. Each came
from the 33 previously unmatched cases. All 43 other outcomes stayed
the same, including the six existing group 6 matches.

- The subunit test requires the full transcription initiation factor
  phrase, the exact TFIID designation, the word `subunit` and a suffix.
  A generic transcription factor, an extended token, an incomplete
  phrase or a compound description did not add a match.
- The second test reverses the order of cleavage and polyadenylation
  while keeping the head noun `factor`. The examples preserve the
  optional `homolog` qualifier and the suffix. The test rejects a
  changed head, reordered qualifier and trailing partner description.
- Both expressions use a full-string comparison with case-insensitive
  ASCII text. The artificial suffix is one or two digits starting
  above zero and an optional letter. This bound describes the fixtures.
  It has not been validated against real naming conventions.

## What remains open

The original forward-order rule already matched the synthetic label
ending in `partner`. A hyphen also let an invented TFI suffix match.
Both proposed alternatives apply only after the original rules leave
a label unmatched, so they preserve those outcomes. [Issue #1977](https://github.com/CultureBotAI/proteintraitsmech/issues/1977)
tracks whether they should be deferred. Compare any future change
against existing priorities before admitting real examples.

These tests establish behavior on the selected strings only. They do
not estimate precision, confirm protein identity or justify a function
or occurrence claim. No real label, trait or protein was screened.

## Reproduce the checks

Run the [ordinary test](../tests/test_interpro_wording_1975.py) with
the four checked-in rule sources. It reads the expressions without
running the original workflows. This also works in a source export
without Git history, the case covered by [#1976](https://github.com/CultureBotAI/proteintraitsmech/issues/1976).

```bash
python -I -B -S tests/test_interpro_wording_1975.py
```

For the original comparison, use a clean checkout of
`7eec25f85148dcba5677b49abafebce2bffa4f61` on
`m5/interpro-lexical-tests-after-1975`. Copy only the
[helper](../scripts/adhoc/interpro_wording_1975.py) and its test as
untracked files. The helper reads frozen Git objects. It accepts no
label or accession input. Choose a new absolute sibling directory
`OUT` outside the checkout.

```bash
set -euo pipefail
umask 077
export GIT_NO_LAZY_FETCH=1 GIT_NO_REPLACE_OBJECTS=1 GIT_OPTIONAL_LOCKS=0
tool=(python -I -B -S scripts/adhoc/interpro_wording_1975.py)
opts=(--dry-run --out "$OUT")
"${tool[@]}" plan "${opts[@]}"
jq -e '.cases == 48 and .evaluated == 0' "$OUT/plan.json"
```

Inspect the plan. Run one case, confirm its outcome and compare its repeat.

```bash
opts+=(--plan-pin "$(shasum -a 256 "$OUT/plan.json" | cut -d' ' -f1)")
"${tool[@]}" control "${opts[@]}"
jq -e '.evaluated == 1 and .pending == 47 and
  .rows[0].addition == "extension"' "$OUT/control.json"
opts+=(--control-pin "$(shasum -a 256 "$OUT/control.json" | cut -d' ' -f1)")
"${tool[@]}" repeat "${opts[@]}"
cmp "$OUT/control.json" "$OUT/repeat.json"
```

Have the control independently checked before running the remaining cases.

```bash
"${tool[@]}" full "${opts[@]}" --released-full
opts+=(--full-pin "$(shasum -a 256 "$OUT/full.json" | cut -d' ' -f1)")
"${tool[@]}" full-repeat "${opts[@]}" --released-full
cmp "$OUT/full.json" "$OUT/full-repeat.json"
jq -cS '.rows' "$OUT/full.json" | shasum -a 256
```

The 48 result rows had the same digest on M5 and M1,
`a32cecf82f1682b1b20e0ab0104f74e17d10f48e0608977968d1f822bcd08bc0`.
The complete receipts include hashes that depend on the Python version.
