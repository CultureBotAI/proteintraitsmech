# What alternate names clarify in the InterPro review

**Keep the seven name rules unchanged.** Among 29 deferred references,
one archived entry gave a complete alternate name for the same protein.
Its compound primary name remains ambiguous. On a second entry the
matching phrase described a cooperating protein. A search across the
whole paragraph would have treated that phrase as another match.

## Scope and results

The [original two-organism review](interpro-vocabulary-review-1973.md)
covered 60 traits, 124 references, 96 proteins and 89 distinct primary
labels. We reconciled all original positions against merged #1987 on
2026-12-30. The 91 references describing other classes and the
[four previously reviewed variants](interpro-source-review-1981.md)
retain their earlier decisions. Only the 29 earlier deferrals received
additional review.

| Observation | Traits touched | References | Proteins | Distinct primary labels |
| --- | ---: | ---: | ---: | ---: |
| Complete alternate name on the same entry | 1 | 1 | 1 | 1 |
| Different designation or separate subject | 5 | 7 | 6 | 5 |
| Still ambiguous | 7 | 13 | 11 | 10 |
| Withheld under existing checks | 5 | 8 | 8 | 8 |
| Distinct total | 17 | 29 | 26 | 24 |

One trait has both a withheld reference and a different designation.
Three references lacked complete commentary. Scope checks withheld
five others. No substitutes entered the set.

## How to interpret the names

Read the complete name together with its qualifiers. Dropping a term
from one coordinated alternate name would change the meaning. On another
trait, a synonym connects two different primary names that both fall
outside the seven groups. Even identical primary names can have different
alternate names across organisms.

For manual review, compare the complete alternate name on the same
entry with the cooperating-protein example as a negative control.
Keep both original references deferred. A wording match alone cannot
establish the identity, function or qualification of an example.
The provisional AI assessments changed no priority, selector or record.

## Private replay

Use the [helper](../scripts/adhoc/interpro_ambiguity_1987.py) and its
[tests](../tests/test_interpro_ambiguity_1987.py) as the only untracked
files in a fresh `interpro/work` checkout at
`3c17229e591f6ec8beaf43ab8633ade45e6719e7` on
`m5/interpro-ambiguity-after-1987`. Use offline Python with `-B`, an
external environment, a private sibling `audit` directory, a private
umask, `GIT_NO_LAZY_FETCH=1`, `GIT_NO_REPLACE_OBJECTS=1` and
`GIT_OPTIONAL_LOCKS=0`. The archive, original decisions and separate
lead review are required. Keep every packet and label private.

1. Use `--dry-run` and the original `--work-root` throughout. Run `plan`
   and check for zero visits. Supply each required SHA-256 with the
   corresponding `--<name>-pin` argument.
2. Run `packet` for one mixed case, verify the two original references
   and bind the control notes to its digest. Run `control` and `repeat`.
   Compare both receipts before independent review.
3. The independent lead records exactly `PASS interpro PLAN CONTROL`
   and one newline in `lead/interpro-control.md`. PLAN and CONTROL stand
   for the lowercase SHA-256 digests of the plan and control files. Use
   `--qa-pin` for the digest of the decision file. Keep narrative notes
   separate.
4. With the accepted control and decision pins, use `full-packet` for the
   remaining 59 sets. Bind the remaining decisions in `balance.json`.
   Run `full` and `full-repeat`. The complete receipts matched byte for
   byte and included the control once in its original position.
