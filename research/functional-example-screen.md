# Screening protein examples for empty Rhea traits and existing GO examples

Resolve the source release for one protein before requesting more entries.
In an Arabidopsis control, two direct annotations persisted across releases.
The sequence also matched, but the production registry check blocked both
proposed links. Fetching the newer release for thousands of proteins would
leave that problem in place.

## Results on 31 December 2026

The [first census](uniprot-example-mapping-coverage.md) counted traits with
at least one lead. This [screen](../scripts/adhoc/screen_functional_examples.py)
used the same data tree at [#1997](https://github.com/CultureBotAI/proteintraitsmech/pull/1997)
and the same Swiss-Prot 2026_03 DAT. Each row in the private inventory is
one distinct trait and primary protein accession. The canonical FASTA
independently matched the sequence, version and taxon for each carrier.

| Cohort | Starting traits | Starting pairs | Traits with only reserved pairs | Pairs passing the narrower screen | Traits with a passing pair | Distinct proteins passing |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rhea, no canonical example | 4,124 | 6,428 | 437 | 5,013 | 3,296 | 2,258 |
| GO, existing accession without sequence backing on the trait | 13,640 | 22,208 | 794 | 9,882 | 7,112 | 4,195 |

These counts describe discovery. A passing pair can still have a release
conflict, missing provenance or an unresolved curator decision. The two
control pairs pass the frozen screen and are on hold. No examples or
approval decisions were written.

| First reason to set a pair aside | Rhea | GO |
| --- | ---: | ---: |
| Reserved trait or protein | 793 | 2,145 |
| Outside the narrower evidence rules | 622 | 10,178 |
| Legacy metadata mismatch or incomplete provenance | 0 | 3 |

A trait can have one reserved carrier and another that passes. Do not
subtract pair counts from trait counts or sum proteins across cohorts.

## What the screen checks

- Start with reviewed nonfragments. Require the registry accession,
  2026_03 release, sequence digest, version, length and taxon to agree
  with the DAT. For GO, match the accession, length and taxon on the
  existing example itself. The trait must still have a sequence gap.
- Set aside the pinned historical exclusions and carrier reservations,
  the four Calvin-cycle cases from [#1776](https://github.com/CultureBotAI/proteintraitsmech/pull/1776),
  carriers in the cross-Mech inventory and installed UniProt membership
  registry, and traits and carriers on records changed since #1971.
  These are conservative exclusions. The historical files are a bounded
  snapshot. Check any subsequent holds before using a shortlist.
- For Rhea, require nonempty reaction text, one direct reaction identifier
  in the primary cross-reference field and an explicit
  `ECO:0000269` with a PubMed identifier on that same reaction. Exclude
  molecule-specific comments and direction-only evidence. For GO,
  require a direct `IDA` annotation with a provider and a unique matching
  legacy Swiss-Prot profile example with a matching protein label. Apply
  the record content gate. These tighter criteria rank the first review
  pass and do not change PTM's general qualification policy.
- No ontology propagation, inferred intervals or claim of whole-sequence
  coverage enters this screen. It does not evaluate GO negation in a
  separate annotation release, all possible chain assignments, experimental
  design, source redistribution rights or scientific suitability.

## Why the control stopped

[O22527](https://www.uniprot.org/uniprotkb/O22527/entry) is the existing
324-residue chlorophyllase-1 reference for Arabidopsis. The frozen DAT
independently supplies the master reaction
[RHEA:19605](../data/traits/function/enzymatic_activity/rhea/a-chlorophyll-h2o-a-chlorophyllide-phytol-h-rhea19605.yaml)
with `ECO:0000269` linked to PMID 10611389 and the direct term
[GO:0047746](../data/traits/function/molecular_function/go/chlorophyllase-activity-go0047746.yaml)
with `IDA:TAIR`. The Rhea record is empty. The GO record already names
O22527 and a second protein. Each association is protein-level and
neither identifies residues.

A separately archived 2026_04 entry reproduced both exact facts through
PTM's membership extractor. The in-memory production merge rejected
the newer reference for both mapping methods even with identical
sequence and sequence version. The downloaded single entry is also
distinct from the [verified batch fetch receipt](../data/grounding/README.md)
required for promotion. Never relabel that entry as 2026_03.

The [receipt check](../scripts/adhoc/check_functional_receipts.py)
verified four local 2026_03 network acquisitions using their original
plans and outputs. The two cross-Mech batches contributed 32 and 275
exact, evidence-eligible matches. The other two contributed zero. Across
the four there were **281 distinct pairs on 200 traits**. Every match
was reserved. None was an original selected trait–protein pair in that
matching batch. This check measures overlap only. It does not authorize
reuse of an old receipt or establish that other archives lack evidence.

## Next decision

First test a [supported route for the frozen release on O22527](https://github.com/CultureBotAI/proteintraitsmech/issues/2006). A new
archive-based evidence path would need to bind the archived entry,
release, exact assertion, candidate and sequence to a replayable receipt.
A reference migration would instead require replay of affected existing
bindings and a fresh same-release fetch. Either option needs explicit
review before promotion. Keep the GO identity-only option separate from
qualification of a GO annotation.

After holding out the control protein and both control traits, 356 Rhea
and 604 GO traits have Arabidopsis leads. **147 proteins occur in both
groups**, covering 277 Rhea and 243 GO traits in the union of their
direct matches. Once one control works end to end, group review by
accession, retain the alternatives for each trait, and verify each
annotation independently. Do not assume the two labels represent
independent experiments.

## Private replay

Run in the PR checkout with the historical Git objects available.
`PRIOR` is the private #1971 selection plan directory with
`excluded-traits.txt` and `avoided-carriers.txt`. `PANEL` is the original
four-row Calvin-cycle discovery JSON. `ENTRY` and `HEADERS` are the
preserved JSON and HTTP headers for the 2026_04 O22527 observation.
`DAT` and `FASTA` are the pinned compressed 2026_03 files. Use a fresh
private directory for `OUT`. The checker's four receipt bundles must
already be present under the original repository-relative paths in
ignored review staging. The scripts verify content locally. No command
below acquires data or writes to a registry.

```bash
set -euo pipefail
set -C
umask 077
mkdir "$OUT"
audit=(uv run python -B scripts/adhoc/screen_functional_examples.py
       --prior "$PRIOR" --panel "$PANEL" --entry "$ENTRY" --headers "$HEADERS"
       --dat "$DAT" --fasta "$FASTA")
"${audit[@]}" plan > "$OUT/plan.json"
"${audit[@]}" control > "$OUT/control.json"
jq -e --slurpfile plan "$OUT/plan.json" '
  .inputs == $plan[0] and (.pairs | length) == 2 and
  all(.pairs[]; .protein == "UniProtKB:O22527" and .status == "HOLD_RELEASE_CONFLICT")
' "$OUT/control.json"
"${audit[@]}" inventory --control "$OUT/control.json" > "$OUT/inventory.json"
jq .counts "$OUT/inventory.json"
check=(uv run python -B scripts/adhoc/check_functional_receipts.py "$OUT/inventory.json")
"${check[@]}" control > "$OUT/one-receipt.json"
jq -e '(.batches | length) == 1 and .batches[0].inventory_pairs == 28636' "$OUT/one-receipt.json"
"${check[@]}" all > "$OUT/overlap.json"
jq 'del(.batches)' "$OUT/overlap.json"
shasum -a 256 "$OUT/inventory.json" "$OUT/overlap.json"
```

The inventory generated independently on M5 and M1 had SHA-256
`b8b5cccf037c97f6ff93c1ac968ca61f615fa2b4b70e4110a1ab5d7920674064`.
The M1 receipt comparison SHA-256 was
`cf05e9550d413eba657cf7f68de5c6e9fd7dce8385eec63b8c9fb9a40b8fd5df`.
The source files, membership rows, private histories and detailed
pair lists remain outside public Git.
