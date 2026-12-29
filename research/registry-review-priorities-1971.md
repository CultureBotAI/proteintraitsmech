# Which registry leads should be reviewed next?

Start with **ten CDD traits on seven Arabidopsis proteins**. In parallel,
review the protein names for **60 InterPro traits represented in both yeast
and Arabidopsis**. Neither group has passed record or source review. This
audit adds no sequence links and changes no selection rules.

## Why the last InterPro run stopped at 14

The existing [InterPro selector](../scripts/adhoc/m5_interpro_next50_1966.py)
calls its seven groups of protein names priorities. In `propose`, a
protein only enters the list of choices if `priority(label)` returns a
rule number. An unmatched name therefore excludes that protein entirely.

The audit reproduced all 14 proposals in their original order, including
the chosen example positions and registry references. After reserving
those 14 traits and all 12 proteins, the unchanged selector returned zero.
Of the 1,504 remaining InterPro traits, 126 fall outside the identifier or
category rules, 35 fail the path screen, and 84 have no reference left
after the protein label screen. The remaining **1,259** pass these checks
but match none of the current or earlier name patterns. Repeating the same
selection with a larger limit would return the same empty list.

## Order of review

1. **CDD**. All ten traits have a stored sequence-domain example and a
   protein name matching the current vocabulary. The existing
   [membership check](../scripts/adhoc/m5_registry_tail_20261228.py)
   supports CDD and InterPro. Start with one trait on a protein used
   once across the shortlist. Two meet that condition. Five proteins
   occur once within CDD, one twice and one three times. Four of the
   seven also occur in another source in this shortlist. Review shared
   proteins together and preserve any protein-wide hold. Recheck the
   original record, exact profile and Swiss-Prot membership, FUNCTION
   context, sequence identity and classification snapshot before
   proposing any link.
2. **InterPro vocabulary**. Of the 1,259 traits, 180 have more than one
   distinct reference, including 60 with both organisms. Review the 60
   first, then the 120 with several references in a single organism.
   Compare the missed names to the seven groups. Document any proposed
   wording change and test it against prior holds before changing the
   selector. Preserve subject exclusions and uncertainty checks.
3. **Pfam**. Check source compatibility for 55 sequence traits, beginning
   with the 35 that match current names. Keep registry links separate
   from hits inferred by sequence annotation (ISA). This inventory does
   not measure detector yield.
4. **NCBIfam, PROSITE and CATH**. Only one of the 38 NCBIfam matches is
   on the sequence axis. The other 37 need function-specific review.
   PROSITE has five vocabulary cases and no name match. All 70 CATH
   matches are structural. The [profile builder](../scripts/build_swissprot_profiles.py)
   translates Gene3D identifiers to CATH and removes the `G3DSA:` prefix.
   A source-specific structural check must account for that mapping.

## Where the 3,743 leads went

Each row counts distinct traits. The six columns after the input count
partition that input. Current and earlier names refer to the vocabulary
that matched the protein label. No record, role or scientific status was
approved by a text match.

| Source | Input | Current names | Earlier names only | Neither vocabulary | Category or ID | Path | Label |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| InterPro | 1,504 | 0 | 0 | 1,259 | 126 | 35 | 84 |
| CDD | 297 | 10 | 0 | 240 | 0 | 26 | 21 |
| Pfam | 813 | 35 | 20 | 701 | 0 | 1 | 56 |
| NCBIfam | 300 | 24 | 14 | 237 | 0 | 5 | 20 |
| PROSITE | 5 | 0 | 0 | 5 | 0 | 0 | 0 |
| CATH | 824 | 38 | 32 | 688 | 0 | 18 | 48 |
| **Total** | **3,743** | **107** | **66** | **3,130** | **126** | **85** | **229** |

The 173 name matches contribute 181 distinct trait–protein pairs on 120
proteins in the strongest matching group per trait. Seven traits have
multiple references in that group. Two of those span both organisms.
These numbers describe review workload. They cannot predict the number
of links that would survive verification.

### Counting and ordering rules

- The [frozen inventory](registry-example-scope-1969.md) used the trait
  tree before #1971. It already reserved all 14 visits, including the
  ten subsequently installed. The audit checks that only those reserved
  records changed and that grounding data stayed identical. Subtracting
  the ten again would undercount.
- A single existing example must have both the profile and stored
  classification flags. Its accession must remain unreserved, reviewed
  in 2026_03 and in S288C or Arabidopsis. A repeated accession within a
  trait counts once. The stored list is capped at 12 classifications.
  Absence from that list does not prove absence from a source.
- Apply the InterPro and CDD identifier and path requirements first.
  Screen paths and protein labels for exclusions, uncertainty and
  fragments. For each trait, use references in the first group that
  matches, current names before the [earlier vocabulary](../scripts/adhoc/m5_registry_round_20261228.py).
  The earlier photosynthesis rule is restricted to Arabidopsis. Only the
  names are compared across sources. CDD and the other sources remain
  outside the frozen InterPro selector.
- The private output orders name matches separately from vocabulary
  review. Start with sources that have an existing membership check.
  Within a source, prefer sequence records, current names, both taxa,
  more distinct references, then lower maximum protein reuse across
  the entire shortlist and the trait ID.
  The vocabulary list orders traits by source, taxon breadth, reference
  count and trait ID. It contains no protein identifiers. The 440
  exclusions appear only in aggregate.

## Reproduce the offline audit

Use the project environment, the private #1971 inventory and preflight
plan directory as `LANE`, a new private `OUT` directory and the saved
single-line CDD control file as `CHOICE`. Keep that file private. The
[helper](../scripts/adhoc/triage_registry_leads_1971.py) checks the
pinned inputs and Git trees from
`b6c9489690908a90dddf270969a2fb7cfccb4301`. Keep the JSON files private.

```bash
set -euo pipefail
set -C
umask 077
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_NO_REPLACE_OBJECTS=1
mkdir "$OUT"
audit=(python -B scripts/adhoc/triage_registry_leads_1971.py "$LANE")
"${audit[@]}" plan > "$OUT/plan.json"
jq -e '(.counts | add) == 3743' "$OUT/plan.json"
"${audit[@]}" control --control-file "$CHOICE" > "$OUT/control.json"
jq -e '.summary.traits == 1 and .summary.totals.name_review == 1 and
  (.private_review_order | length) == 1 and
  .private_review_order[0].trait_id == .control' "$OUT/control.json"
```

Inspect the single CDD result before proceeding. It tests the ranked
output for one previously unreserved reference. The full run also checks
the previous selection and the absence of remaining InterPro choices.

```bash
control=$(shasum -a 256 "$OUT/control.json" | cut -d' ' -f1)
"${audit[@]}" full --control-file "$CHOICE" --control-sha256 "$control" > "$OUT/full.json"
jq -e '.replayed == 14 and .remaining == 0 and
  (.summary.totals | add) == 3743' "$OUT/full.json"
jq '.summary' "$OUT/full.json"
```

The plan, control and full outputs matched byte for byte on M1 and M5.
The aggregate summary digest from
`jq -cS '.summary' "$OUT/full.json" | shasum -a 256` was
`c12538371b4e5fa2c7aa746cdcd15246aba20fdd812e8aeec32a74c1058db1d7`.
