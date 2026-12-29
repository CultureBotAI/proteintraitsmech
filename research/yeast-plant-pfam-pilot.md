# Five yeast and plant Pfam profiles

On 2026-12-28 the PTM scanner recovered the eight preselected matches
from [#1954](https://github.com/CultureBotAI/proteintraitsmech/pull/1954).
All five traits lacked canonical examples at
`b8a36b1807d7ae83545bb9a35451f3cbcefc7990`. The
[catalogue](../data/methods/yeast-plant-pfam-expansion.tsv) binds their
trait files, Pfam 38.2 model hashes and Swiss-Prot lead identifiers. It
expands the scanner from 419 to 424 profiles, with the same set of
identifiers in the ISA schema.

| Profile | Name | Trait category | Reproduced pairs |
| --- | --- | --- | ---: |
| PF30011.1 | EXP1 | Family | 1 |
| PF28697.1 | DGAT3_N | Domain | 3 |
| PF28735.1 | UQCR11 | Family | 2 |
| PF30240.1 | CIM1 | Family | 1 |
| PF30744.1 | Pex17 | Family | 1 |

## What the eight measurements establish

The original search used sequence-identical representatives from the
2026_04 panel. The check here reconstructed each model's one to three
targets directly from the reviewed canonical 2026_03 FASTA. Each target
matched the original primary accession, taxon, sequence version, length
and sequence hash. The independent source review also checked the
reviewed records, original alignment tables and Pfam archive members.
Sources are Pfam 38.2 (CC0-1.0) and the UniProt Consortium (UniProtKB,
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). The catalogue
selects identifiers and records derived hashes. Both archives stay local.

HMMER 3.4 used the sequence and domain gathering thresholds of 27 bits.
The scanner reproduced the original alignment and profile endpoints
(1-based, inclusive) and both bit scores for all eight distinct proteins
across four taxa. The independent readback reproduced the same receipt.
Each targeted search used just the original leads for one model.
The [subsequent full-panel search](yeast-plant-pfam-panel.md) recovered
the eight reviewed pairs and found four further candidate pairs.

Selection used known cross-references. The result cannot estimate recall
or specificity on new proteins. DGAT3_N includes partial model coverage,
and one source function annotation relies on similarity. A profile match
does not establish the protein's function. The new catalogue supplies
scanner inputs only. The eight ISA occurrences stay private. The seven
published tables still contain 508 distinct pairs across 402 traits, and
this pilot adds zero canonical examples. Publishing selected occurrences
would need a separate review of the target set, provenance and evidence.

## Reproduce with local inputs

Use a checkout containing the pinned base commit, an offline project
environment and a new private directory `OUT` with an absolute path.
`LEADS` is the pinned [all-taxa shortlist](all-taxa-pfam-expansion.md).
`PFAM` is its original compressed model archive. The separate
`yeast-plant` selection allows exactly the control or all five models.
The all-taxa selection still requires multiple leads.

```bash
set -euo pipefail
set -C
umask 077
mkdir "$OUT"
build=(python -B scripts/adhoc/build_plant_pfam_catalogue.py --cohort yeast-plant "$LEADS" "$PFAM")
"${build[@]}" PF30011 > "$OUT/one.tsv"
catalogue=data/methods/yeast-plant-pfam-expansion.tsv
sed -n '1p;/^PF30011\.1/p' "$catalogue" | cmp - "$OUT/one.tsv"
"${build[@]}" PF30011 PF28735 PF28697 PF30744 PF30240 > "$OUT/five.tsv"
cmp "$catalogue" "$OUT/five.tsv"
```

The following replay also requires the private #1954 directory `SAVED`
with its original plan, hits and model partitions, the original
`HMMSEARCH` binary and the frozen 2026_03 `FASTA` archive. The plan and
hits are hash-pinned. Inspect each plan and the verified control before
continuing. Save and compare the receipt digests outside the run directory.

```bash
scan=(python -B scripts/adhoc/verify_yeast_plant_pfam.py --source "$SAVED" --out "$OUT" --hmmsearch "$HMMSEARCH" --fasta "$FASTA")
"${scan[@]}" one > "$OUT/one-plan.json"
jq -e '.models == 1 and .pairs == 1' "$OUT/one-plan.json"
one=(one --plan-sha256 "$(jq -er .plan_sha256 "$OUT/one-plan.json")")
"${scan[@]}" "${one[@]}" --apply > "$OUT/one.json"
first=$(shasum -a 256 "$OUT/one.json" | cut -d' ' -f1)
"${scan[@]}" "${one[@]}" --verify --receipt-sha256 "$first" | cmp - "$OUT/one.json"
jq -e '.pairs == 1 and .partitions[0].model == "PF30011.1"' "$OUT/one.json"
rest=(rest --control-sha256 "$(jq -er .partitions[0].manifest_sha256 "$OUT/one.json")")
"${scan[@]}" "${rest[@]}" > "$OUT/rest-plan.json"
jq -e '.models == 4 and .pairs == 7' "$OUT/rest-plan.json"
rest+=(--plan-sha256 "$(jq -er .plan_sha256 "$OUT/rest-plan.json")")
"${scan[@]}" "${rest[@]}" --apply > "$OUT/eight.json"
all=$(shasum -a 256 "$OUT/eight.json" | cut -d' ' -f1)
"${scan[@]}" "${rest[@]}" --verify --receipt-sha256 "$all" | cmp - "$OUT/eight.json"
jq -e '.pairs == 8 and (.partitions | length) == 5' "$OUT/eight.json"
```

The two `m5_pfam_1966_*` helpers record the earlier read-only review on
M5 before adding these profiles. They run in the original private layout
on branch `m5/pfam-five-1966` at the base commit above. The review
helpers and receipts live under `../pinned/` with the base checkout's
`scripts/adhoc` and `scripts` on `PYTHONPATH`. The published control
uses a digest of the private hit and synthetic test measurements. The
historical checks deliberately reject an expanded catalogue.
Use `verify_yeast_plant_pfam.py` for the scanner replay on this revision.
