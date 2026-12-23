# Pfam profiles with multiple Swiss-Prot leads after the two-cohort checkpoint

**The two M5 screens yielded 28 ISA examples for 28 previously empty traits.**
The selected examples cover 28 distinct proteins in 24 taxa. There are
1,720 profiles still to screen. The 28 remaining in the first priority
group are different from the 28 measured here.

## Which profiles remain?

The [audit](../data/methods/pfam-multiple-lead-backlog.json) starts from
the [two previous screens](human-mouse-pfam-expansion.md) at
`1c4783c9acfbd2a0e6348fc1b84c0dc6c75c256d`, the 391-profile checkpoint
in #1869 before #1871. The combined stack covers 419 profiles.
Each of the 1,748 profiles at the checkpoint had
at least two distinct leads in Swiss-Prot overall. The following groups
count how many of those proteins come from the
[13 reference taxa](human-mouse-pfam-expansion.md#selection).
Two proteins in a single taxon qualify for the first group.

| Proteins in the reference taxa | Before | Screened | Remaining | Remaining lead pairs |
| --- | ---: | ---: | ---: | ---: |
| Two or more | 33 | 5 | 28 | 210 |
| One | 66 | 6 | 60 | 256 |
| None | 1,649 | 17 | 1,632 | 16,223 |
| All | 1,748 | 28 | 1,720 | 16,689 |

**Only one of the 33 profiles had leads in multiple reference taxa.**
The other 32 had at least two proteins from a single reference taxon.
Six of the 33 spanned taxa when counting the entire panel. In the audit,
`multiple_reference_taxa` and `multiple_taxa_overall` count profiles under
these two definitions. The `distinct_*` fields count the union of proteins
or taxa within each group.

The first group began with 264 protein–trait pairs, 175 of them in the 13
reference taxa. The [first selection](../data/methods/yeast-maize-pfam-expansion.tsv)
covers yeast cell division and telomere maintenance and maize seed development.
The remaining 28 include defense, toxin and mobile-element annotations. They
are counted in the audit and excluded from these searches.

The [second selection](../data/methods/cellular-pfam-expansion.tsv) takes
23 of the other 1,715 profiles, including photosynthesis, metabolism and cell
organization. Both selections were manual. Their recovery rates do not
estimate performance on the rest of the queue. The next group with a
reference lead comprises 60 profiles. A further 1,632 require reviewing
leads outside the reference taxa. Single-lead profiles are outside this audit.

The [audit code](../scripts/adhoc/audit_pfam_backlog.py) binds the three
previous catalogues to the frozen census by versioned model, trait digest
and complete lead list. It checks every remaining multi-lead trait for
unchanged bytes and empty canonical examples at that checkpoint. It
rechecks the unique, nonfragment Swiss-Prot representatives and their taxa
against the pinned 2026_04 ledger. Cross-release sequence identity comes
from the [original reconciliation](all-taxa-pfam-expansion.md).
The 16,869 original lead pairs span 13,078 distinct proteins. A protein
can support several profiles in different groups. Add pair counts across
groups and count distinct proteins from the union.

## Measured results

| Observation | Yeast and maize | Wider selection | Both |
| --- | ---: | ---: | ---: |
| Selected examples | [5](../data/methods/yeast-maize-pfam-examples.tsv) | [23](../data/methods/cellular-pfam-examples.tsv) | 28 |
| Recovered lead pairs | 54 of 54 | 126 of 126 | 180 of 180 |
| Reviewed protein–trait pairs | [54](../data/methods/yeast-maize-pfam-counts.tsv) | [147](../data/methods/cellular-pfam-counts.tsv) | 201 |
| Reviewed intervals | 54 | 153 | 207 |
| Reviewed pairs with multiple intervals | 0 | 6 | 6 |
| Discovery pairs | 12 | 17 | 29 |
| Discovery intervals | 12 | 17 | 29 |
| Additional traits from the eight proteomes | 0 | 0 | 0 |

M5 used the existing 1,006,274 distinct sequences and Pfam 38.2 gathering
thresholds. The first control, Nod1, recovered both leads and selected
residues 59–203. The second, peridinin-chlorophyll A binding protein,
recovered four leads and found five reviewed pairs spanning nine intervals.
Its selected example spans residues 216–360. Both examples and their
per-profile counts matched the corresponding batch rows byte for byte.

Each example comes from a measured Swiss-Prot lead, ranked by aligned
profile span, domain score, accession and coordinates. All eligible leads
compete, so only one of the 23 wider examples comes from the reference
taxa. The 21 additional reviewed pairs were outside the initial list of
leads. Discovery hits remain separate. No canonical examples changed.
The scanner now supports 419 profiles, up from 391. UniProt Consortium
data are used under CC BY 4.0 and Pfam profiles under CC0.

## Reproduce the audit

Use the private inputs from the [frozen census](all-taxa-pfam-expansion.md#reproduce-the-screen).
Set `LEADS` to its `leads.json`, `PANEL` to the 2026_04 panel, `PFAM` to
the 38.2 archive and `OUT` to a fresh private directory. Keep the ledgers,
sequences, native files and receipts private. The aggregate audit can be
replayed without running any sequence searches.

Use a full-history checkout. A squash on `main` preserves the content but
can omit the intermediate commits. Fetch the complete pull-request histories
below and check that the historical scanner and audit commits are available.
A depth-one fetch of the final head can omit the two-cohort checkpoint.
The counts describe those frozen inputs even when later trait records change.

```bash
set -euo pipefail
umask 077
git fetch --no-tags origin refs/pull/1838/head refs/pull/1869/head
git --no-replace-objects cat-file -e '4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c^{commit}'
git --no-replace-objects cat-file -e '1c4783c9acfbd2a0e6348fc1b84c0dc6c75c256d^{commit}'
audit=(uv run python scripts/adhoc/audit_pfam_backlog.py --leads "$LEADS" --panel "$PANEL")
"${audit[@]}" --control yeast-maize --plan
"${audit[@]}" --control yeast-maize > "$OUT/yeast-maize.json"
jq -e '.tiers.multiple_reference.selected.lead_pairs == 2' "$OUT/yeast-maize.json"
"${audit[@]}" --control cellular --plan
"${audit[@]}" --control cellular > "$OUT/cellular.json"
jq -e '.tiers.outside_reference.selected.lead_pairs == 4' "$OUT/cellular.json"
"${audit[@]}" --plan
"${audit[@]}" > "$OUT/all-audit.json"
cmp data/methods/pfam-multiple-lead-backlog.json "$OUT/all-audit.json"
```

## Verify the two screens

Set `group` and `control` from the table below, one row at a time.
The audit above replaces the previous selector. Load the pinned catalogue
and rebuild the control from the frozen census.

```bash
dest="$OUT/$group"
mkdir "$dest"
catalogue="data/methods/$group-pfam-expansion.tsv"
cut -f1 "$catalogue" | tail -n +2 | cut -d. -f1 > "$dest/ids"
build=(uv run python scripts/adhoc/build_plant_pfam_catalogue.py --cohort all-taxa "$LEADS" "$PFAM")
"${build[@]}" "${control%.*}" > "$dest/control-catalogue.tsv"
awk -F '\t' -v id="$control" '$1 == id' "$catalogue" | cmp - <(tail -1 "$dest/control-catalogue.tsv")
ids=()
while IFS= read -r id; do ids+=("$id"); done < "$dest/ids"
"${build[@]}" "${ids[@]}" > "$dest/catalogue.tsv"
cmp "$catalogue" "$dest/catalogue.tsv"
```

| Order | `group` | `control` | Expected count rows |
| --- | --- | --- | ---: |
| First | `yeast-maize` | `PF17114.11` | 5 |
| Second | `cellular` | `PF02429.21` | 23 |

Continue with the [existing replay commands](human-mouse-pfam-expansion.md#reproduce-the-two-screens)
starting at `extract=(uv run python scripts/pfam_isa_inputs.py ...)`.
Finish the control and compare both exported TSVs before running the full
catalogue. Complete the first catalogue before moving to the second.

The scanner reconstructs the run before writing the example table.
Both `--verify --counts` and `--verify --summarize` require a byte-identical
example table. Compare the two exported TSVs for each group with the
corresponding files under `data/methods/`.
