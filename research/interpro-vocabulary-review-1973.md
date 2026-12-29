# Why 60 InterPro traits missed the protein name rules

Keep the selector unchanged. Four of 96 distinct proteins had names
that might express an existing rule in different words. They occur across
three traits. A targeted wording test is worth considering before another
batch. **This review adds no sequence links.**

The [priority audit](registry-review-priorities-1971.md) identified 1,259
InterPro traits outside both name vocabularies. On 2026-12-29 we examined
the 60 with eligible stored references in both Arabidopsis and S288C.
The results describe this two-organism subset only. All prior exclusions,
including 14 visits on 12 proteins, remain in effect.

## Count proteins separately from references

The 60 traits have 124 trait–protein references. Twenty proteins appear
twice and four appear three times. The remaining 72 appear once. The
96 proteins have 89 distinct label strings.

| Distinct proteins | Possible wording variant | Different class | Ambiguous | Total |
| --- | ---: | ---: | ---: | ---: |
| Arabidopsis | 3 | 33 | 13 | 49 |
| Yeast | 1 | 33 | 13 | 47 |
| Both organisms combined | 4 | 66 | 26 | 96 |

“Different class” means the label describes something outside the seven
current name groups. “Ambiguous” means the wording alone cannot resolve
the comparison. Neither judgment rules out membership in the InterPro
classification. We counted each reference in its own trait below.

| InterPro category | Traits | Possible wording variant | Different class | Ambiguous | References |
| --- | ---: | ---: | ---: | ---: | ---: |
| Domain | 33 | 1 | 45 | 20 | 66 |
| Homologous superfamily | 27 | 3 | 46 | 9 | 58 |
| Total | 60 | 4 | 91 | 29 | 124 |

Of the 60 traits, 42 had only different classes, 11 had only ambiguous
labels and one had two possible variants. Six had mixed judgments,
including two with a possible variant and an ambiguous partner. Each
decision applies to the named protein alone. There were 47 distinct
combinations of proteins across the 60 traits.

## What to test next

All four possible variants concern the sixth group in the
[current rules](../scripts/adhoc/m5_interpro_next50_1966.py).

- Three miss a word boundary after `TFI` inside the longer designation
  `TFIID`. Test a complete transcription initiation factor phrase with
  an explicit TFIID subunit. Include negative controls for a generic
  factor, an arbitrary suffix and a compound label missing the full stem.
  Preserve the boundary on existing alternatives.
- One reverses the coordinated terms in `cleavage and polyadenylation`.
  Compare both orders with the same head noun and retain any qualifier.
  Include a partner-only negative and keep this case for manual review.

These are proposals for synthetic tests. The selector, eligible pool and
source requirements stay fixed. A lexical match could prioritize review.
It cannot establish sequence identity or transfer a role between proteins.

## How to check the result

The M5 worker used frozen registry metadata. An AI reviewer recorded
comparisons against all seven groups, with a reason per name and a
recommendation per trait. The M5 lead independently checked the first
trait and its repeats before releasing the remaining 59, then reviewed
the completed comparisons. M1 reproduced the diagnostics and replayed
the same written decisions byte for byte. This tests reproducibility of
the counts. Human curation and original source verification are separate.

Private replay requires the frozen inventory and preflight directory,
the #1973 priority JSON, the authored comparisons and their saved hashes.
Keep the identifiers, comparisons and receipts outside the repository.
Use a clean checkout of `3153e1bf719d75d3d70fdae62fb34c2adf213278`
on `m5/interpro-vocabulary-60-after-1973` with the registry available.
Copy the two helpers from this change as untracked files. Run in the
project environment with Python `-B`, `jq`, a private umask of `077`,
`GIT_NO_LAZY_FETCH=1`, `GIT_NO_REPLACE_OBJECTS=1` and `GIT_OPTIONAL_LOCKS=0`.

1. Run the [diagnostic helper](../scripts/adhoc/interpro_vocabulary_1973.py)
   with `--dry-run`, `--prior`, `--frozen`, `--sha256` for the priority file,
   `--base`, `--tree`, `--branch` and a new absolute sibling `--out`.
   Inspect `plan` for 60 slots and zero visits. Run `control` with
   `--plan-sha256`, then `repeat` with `--control-sha256` added. Confirm
   identical outputs and one trait with three references.
2. Place the reviewed `notes.json` in the output directory. Add
   `--notes-sha256` for `manual` and `--manual-sha256` for `manual-repeat`.
   Verify equal outputs. Stop for independent review. After release run
   `full` with all four pins. Reproduce in a second directory and compare.
3. Run the [decision checker](../scripts/adhoc/interpro_manual_1973.py)
   with the same Git identifiers, `--controls` and `--replay` pointing to
   those directories, and a separate existing private sibling `--out`.
   For `gate` supply `--plan-pin`, `--diagnostic-pin` for the singleton
   control and `--manual-pin` for the first written decision. Inspect the
   gate. Retain the original `names.psv` and `sets.psv` in this last
   directory. Run `full` with `--gate-pin`, `--full-pin` for the complete
   diagnostic and both `--names-pin` and `--sets-pin` added. For `repeat`
   add `--result-pin` for the checked decisions. Compare both receipts.

The checker binds each judgment to its ordered slot, protein, label and
organism. It checks consistency on repeated proteins. It cannot determine
whether a written interpretation is scientifically correct.
