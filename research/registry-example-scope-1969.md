# Where the stored protein classifications can help next

Of the 47,946 traits still missing sequence backing despite a registry
match after #1969, 20,528 have an existing Swiss-Prot profile example
that lists the trait in its stored classifications. After accounting
for the next 14 InterPro visits and earlier exclusions, 3,743 traits
still have at least one such reference in yeast S288C or Arabidopsis.

These counts describe the inventory at
`327b3eeec6df0c39994b53126f4c7b1ac69829a9`, before the next installation.
They cannot be added directly to sequence coverage. A stored classification
alone does not verify the sequence identity, source context or suitability
of the example.

| Source | Stored profile | Reserved trait | No remaining reference | Yeast or Arabidopsis | Other taxa only |
| --- | ---: | ---: | ---: | ---: | ---: |
| InterPro | 8,256 | 820 | 60 | 1,504 | 5,872 |
| CDD | 3,395 | 318 | 44 | 297 | 2,736 |
| CATH | 3,335 | 0 | 116 | 824 | 2,395 |
| Pfam | 3,282 | 18 | 98 | 813 | 2,353 |
| NCBIfam | 2,230 | 0 | 29 | 300 | 1,901 |
| PROSITE | 30 | 0 | 1 | 5 | 24 |
| **Total** | **20,528** | **1,156** | **348** | **3,743** | **15,281** |

## What the columns mean

Each trait enters the first column once if a single accession match
has both `profile` and `stored`. The last four columns partition that
count. Remove reserved traits first. Among the rest, ignore reserved
proteins and retain only reviewed 2026_03 registry references. Count a
trait with references in several taxa in the yeast or Arabidopsis
column if either organism is represented. A trait with no usable
reference left goes in the third column.

The reservation sets include all 14 proposed traits on 12 proteins,
regardless of their disposition. In total they exclude 25,476 trait
identifiers and 380 protein accessions, including the eight Pfam leads.
Only 1,156 of these traits overlap the stored-profile inventory.

The narrower InterPro selector exhausted its choices at 14 because it
also checks record paths, categories, protein labels and prior review
decisions. Repeating it unchanged cannot fill another 50 slots on these
inputs. Review the exclusion reasons before defining another group.
For a second source, CATH and Pfam have similar two-organism counts.
Test source-specific membership on one record before estimating yield.
A Swiss-Prot family classification and an alignment in a Pfam ISA
screen have different evidence requirements.

## Reproduce the count

Use the private lane containing `inventory/` and `preflight/plan/`
from the [inventory](../scripts/adhoc/m5_interpro_inventory_1969.py)
and [selection](../scripts/adhoc/m5_interpro_prefix_1969.py). The
[counter](../scripts/adhoc/count_stored_profile_gaps_1969.py) verifies
the sealed plan, inventory, reservations and registry. It outputs
aggregate counts without enumerating proteins or updating records.
Run in a new private output directory.

```bash
set -euo pipefail
set -C
umask 077
mkdir "$OUT"
count=(python -B scripts/adhoc/count_stored_profile_gaps_1969.py "$LANE")
"${count[@]}" plan
"${count[@]}" control > "$OUT/control.json"
jq -e '.totals.stored == 1 and .totals.other_taxa_only == 1' "$OUT/control.json"
control=$(shasum -a 256 "$OUT/control.json" | cut -d' ' -f1)
"${count[@]}" full --control-sha256 "$control" > "$OUT/full.json"
jq '{totals, by_source}' "$OUT/full.json"
```
