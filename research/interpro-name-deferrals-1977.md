# When an InterPro name match needs a closer look

**Defer ambiguous group 6 descriptions for manual review.** A name can
describe a binding partner or contain a hyphenated token that starts with
the expected letters. Neither identifies the subject on its own. A blanket
ban on hyphens would also flag four previously linked examples.

This is an offline comparison for [#1977](https://github.com/CultureBotAI/proteintraitsmech/issues/1977).
The [historical selector](../scripts/adhoc/m5_interpro_next50_1966.py)
stays frozen. Keep broader selection paused.

## How the comparison works

1. Replay the original exclusions and first matching name group. Leave
   all other outcomes alone, including unmatched names. The two
   [wording proposals](interpro-wording-tests-1975.md) remain disabled.
2. Within group 6, inspect only descriptions containing the historical
   TFI phrase, `cleavage and polyadenylation` or `polyadenylation factor`.
   Check the entire label before interpreting a word boundary as the
   end of the subject.
3. Flag additional context for manual review. In this experiment the
   only unflagged forms in scope are `transcription initiation factor TFI`
   with optional `subunit`, and `polyadenylation factor` with optional
   preceding `cleavage and` and optional following `homolog`. Each needs
   the synthetic suffix from the earlier tests, one or two digits
   starting above zero and an optional letter. Matching ignores ASCII
   case. These limits describe the fixtures and have no biological
   standing.

The flag is an extra reason to stop. An unflagged name still needs
independent verification. Every saved slot keeps its original rank,
including holds. A flag cannot promote an unmatched name, move a lower
priority into the slot or release a held protein.

## Results on 2026-12-29

| Inputs | Positions | Group 6 | In scope | Flagged |
| --- | ---: | ---: | ---: | ---: |
| Original synthetic cases | 48 | 6 | 6 | 3 |
| Additional synthetic cases | 22 | 16 | 15 | 11 |
| First InterPro priorities from #1969 | 50 | 16 | 0 | 0 |
| Next InterPro priorities from #1971 | 14 | 2 | 0 | 0 |

Both reported cases triggered review. The frozen matcher stopped before
`partner` in `Cleavage and polyadenylation factor homolog 89q partner`
and at the hyphen in `Transcription initiation factor TFI-mock 87q`.
The third flag in the original cases shows the cost of using a narrow
pattern. The prefix in `Mock polyadenylation factor 89q` also triggers
review even though it need not indicate a different subject.

Ordinary examples with a complete head and suffix kept their priority.
Reversed terms and the longer TFIID token stayed unmatched. The extra
controls exercise punctuation, changes of head, compounds, earlier
groups and exclusions. Unrelated group 6 terms remain out of scope.

The [comparison](../scripts/adhoc/interpro_deferrals_1977.py) reproduced
the first matching group in all 64 saved positions across 44 proteins.
An independent check of the original receipts confirmed 51 links and
13 holds, including 15 links and three holds in group 6. Four of those
15 links have a hyphen elsewhere in the name. **None of the 18 historical
group 6 positions exercised the phrases under review.** The replay shows
no change to those priorities. It cannot establish how often real names
would trigger a flag or how many such flags would be useful.

## Before proposing any link

A reviewer must identify the subject independently from the original
classification and the release-pinned reviewed entry. Check the exact
membership, accession, organism, version, sequence and FUNCTION context
against the saved example and registry. Record the decision for that
specific example, retain earlier holds and require independent review
of the evidence. A name match conveys no qualification, role or site.
Use the [reviewed promotion workflow](uniprot-organism-protein-grounding-plan.md)
only after those checks and separate approval. No new link was proposed.

## Reproduce

Run the [public tests](../tests/test_interpro_deferrals_1977.py) with
Python 3.10 or later from this revision. No Git history, private data
or network access is needed for these tests.

```bash
python3 -I -B -S tests/test_interpro_wording_1975.py
python3 -I -B -S tests/test_interpro_deferrals_1977.py
```

For the synthetic comparison choose a fresh absolute sibling directory
`OUT` outside the repository. For the historical comparison use a second
fresh `OUT` and set `FIRST50` and `NEXT14` to absolute paths to the two
private, ordered `proposal.json` files. The helper checks their exact
digests and the registry and verifies every saved row before comparison.

```bash
set -euo pipefail
umask 077
tool=(python3 -I -B -S scripts/adhoc/interpro_deferrals_1977.py --out "$OUT")
# For the private historical run only, add the two pinned inputs.
# tool+=(--history "$FIRST50" "$NEXT14")
"${tool[@]}" plan
jq '{count, first, evaluated}' "$OUT/plan.json"
"${tool[@]}" control
jq -e '.evaluated == 1 and (.rows | length) == 1' "$OUT/control.json"
jq '.rows' "$OUT/control.json"
```

Check the single row before continuing. The synthetic partner case
must be flagged. For the first historical group 6 case, rank 34 in
the first set, the flag must be false.

```bash
"${tool[@]}" full
"${tool[@]}" repeat
cmp "$OUT/full.json" "$OUT/repeat.json"
jq '{evaluated, scoped, deferred}' "$OUT/full.json"
```

Both machines produced byte-identical results for each comparison.
The historical receipts contain only cohort, rank and name-rule
outcomes per row. The separate evidence and disposition files stay private.
