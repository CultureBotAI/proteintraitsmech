---
date: 2026-07-28
issue: "#7 follow-up — what the protein map should be built from"
---

# The protein map was 44% GO, and it was measurably worse for it

## CATH labels on the current map (#731)

The protein and sequence maps now use the most frequent top-level class
among a protein’s distinct CATH assignments. Ties go to the lower class
number. On the protein map, 3,545 of 68,657 labels changed. The coordinates
and point order stayed the same.

On the 58,999 proteins with a CATH assignment, I used the same 25 nearest
neighbours for both label sets in the saved 50-dimensional TF-IDF/SVD
space. The query protein is excluded. The share of neighbours in the same
class rose from 84.28% to 84.61%. Dividing by the sum of squared class
frequencies gives 2.408× and 2.434× respectively.

The historical comparisons below used the first CATH assignment in sorted
order. Their input matrices and protein sets differ from the current map.
The numbers below describe those earlier runs.

## Original feature comparison

> **Corrected for #751 on 2027-01-01.** The original neighbour lists sometimes
> contained the query protein. Removing it by row index changed organism lift
> from 2.27× to 2.26× with GO/EC and from 1.86× to 1.78× without them.
> Both CATH lifts were unchanged at two decimal places.

The protein map positions each Swiss-Prot protein by the corpus traits it
carries. It was built from *every* corpus trait the protein has — signatures
(Pfam / InterPro / CDD / PROSITE / CATH / NCBIfam …) **and** GO/EC annotations.
By vocabulary that made it **44% GO/EC**: 15,613 of 35,507 features.

That is the confound phases 6, 9 and 14 each ran into from a different angle: GO
density tracks curation effort, not biology. Mouse averages **16.1** GO terms to
human's **12.6** — the effect that forced within-proteome normalisation on the
exemplar ranking, because absolute GO counts were handing every pick to whichever
community annotates hardest.

`cluster_trait_families.py` excluded GO/EC from the start for exactly this
reason. The map did not. That inconsistency was never deliberate — the two were
written five phases apart.

## Measured both ways

The table reports neighbour purity divided by the chance match rate from label
proportions. The rerun used the historical binary incidence matrices (minimum
support 5, including zero rows), 50-dimensional truncated SVD with seed 42 and
25 neighbours. The old rule retained self in 10,039 and 44,642 lists respectively.
The corrected lists contained no self matches.

| feature space | features | proteins | organism | CATH class |
|---|--:|--:|--:|--:|
| signatures + GO/EC | 35,507 | 78,296 | 2.26× | 2.34× |
| **signatures only** | 19,894 | 75,714 | **1.78×** | **3.12×** |

Removing GO/EC cuts organism lift by **21%** and raises structural-class lift
by **34%**. Both move in the direction the confound predicts: GO was carrying
organism-specific annotation practice into the geometry and diluting the
structural signal the map exists to show.

Cost: 2,582 proteins (3.3%) drop out because their only corpus traits were GO/EC.
That is the right outcome rather than a loss — a protein with no signature trait
has no architecture to place on an architecture map.

## This partly reinstates a claim phase 9 withdrew

Phase 8 reported that structural class organises the protein map more strongly
than organism does. Phase 9 withdrew it: on ten organisms the gap had closed to
2.34× versus 2.27× in that report (2.34× versus 2.26× after correction), and the withdrawal was correct **for the
feature space then in use**.

On signature-only features the gap is **3.12× versus 1.78×** — structure clearly
dominates again. So the honest position is narrower than either previous one:

* Phase 8's claim was directionally right but rested on a 4-organism sample, two
  of them mammals.
* Phase 9's withdrawal was right about that sample, and was measured on a feature
  space that was itself 44% annotation practice.
* With the confound removed and ten organisms in place, structure organises the
  map about **1.75×** more strongly than organism.

Three measurements, each correct about its own inputs. The claim only stabilised
once the inputs stopped carrying a confound nobody had checked for.

## Correction (2026-07-28, PR #72): right conclusion, blind measurement

The recommendation above holds — signatures-only is still the feature space the
map should use. The original comparison measured **only in the 50-d SVD space**, and shipped without rendering the map.

Cutting the vocabulary 35,507 → 19,894 left **7,057 proteins (9.3%)** whose every
trait falls below `--min-support`. An all-zero row projects to the origin, so
PaCMAP drew them as a single dense ball surrounded by void. In 50-d that collapse
is invisible; it only exists in the 2-D output nobody looked at.

The artefact was not created here — it predates this change at 1,245 points
(1.6%), matching the GO+sig densest cell exactly. Dropping GO grew it 5.7×, which
made a long-standing blemish impossible to miss.

The line above — "a protein with no signature trait has no architecture to place
on an architecture map" — was correct and under-applied. It was enforced against
the *corpus* index but not against the *`--min-support` vocabulary*, which is the
cut that actually decides placeability. `build_protein_map.py` now drops
unplaceable rows. PR #72 reported a densest cell change from 10.0% to 5.8%.
The #751 rerun of the binary SVD comparison measured CATH-class purity of
0.818 before and 0.827 after dropping those rows. The historical 0.816 and
0.823 values did not reproduce exactly even with the old neighbour rule.
The 2-D layout was not rebuilt.

**The transferable lesson: a purity metric computed in the reduced space cannot
see a 2-D projection artefact.** Render the map and look at it — the dataviz
skill's step 7 — before trusting a number that went the right way.
