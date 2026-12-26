# Yeast sequence example preflights, 26 December 2026

Both checks used the tree at `3f829ae397431b4c7fdf92f5606a72ae82527e51`
and the existing UniProt Consortium Swiss-Prot 2026_03 release (CC BY 4.0).
Neither check writes a trait, changes the sequence registry or establishes an occurrence.

## Existing examples

The selector proposed 25 identity links across 20 *Saccharomyces cerevisiae*
S288C proteins. It reached its cap in yeast before reaching *Arabidopsis*.
The 25 traits comprise 18 CDD and seven InterPro records. Their 125 examples
include 100 siblings that must remain unchanged. The projected increase in
sequence-backed traits is 25. The installed increase is zero.

The selection excludes all 337 traits reserved by previous work, including
the 53 prior registry holds, the full 22-pair InterPro assessment and five
Pfam observations. Eight proteins recur on other reserved traits. No selected
trait or trait–protein pair recurs. The selector tests primary accessions in
lexical order within each trait and keeps at most one passing carrier.

The first control, `CDD:cd05793` with `UniProtKB:P38912`, reproduced the
first 420 associations and all 33 logged skips. The capped run visited 2,805
associations on 1,763 traits. The role and subject filters excluded 2,649
associations. Of the remaining 156, 87 lacked a unique existing example,
41 already had sequence coverage, qualification or bindings, and three had
ambiguous or indirect role evidence. Independent replay supported all
25 proposed identities, including 16 trafficking, seven ribosomal and two
translation factor pairs. No installation was authorized.

### Selection limitations

Independent QA found at least **24 additional pairs on 17 proteins** with
relevant role descriptions among the 2,551 associations the wording filter
missed. The filter expects an action at the start of a sentence and a
recognized trafficking expression. It misses a role noun before the action
and fails to recognize the adjective *vesicular*. An excluded description
can still contain direct evidence.

QA screened 703 pairs on 494 proteins within the visited prefix and checked
selected counterexamples against the archived sources. The 24 are a lower
bound. They have no approved projection. They are outside the 25 and the 131
logged skips. The result establishes the order of this particular filter
only. It cannot establish biological priority or predict yield elsewhere.
Track the separate review of the missed pairs in
[#1902](https://github.com/CultureBotAI/proteintraitsmech/issues/1902).

The checks compare the original profile, archived cross-reference, primary
accession, taxon, historical classification list, sequence version, dates
and full sequence against the registry. A proposed identity link has to
reproduce the original bytes when reversed. A reviewer checks trafficking
roles that reach review against the archived FUNCTION text. The role decision is separate from
the evidence needed to qualify an occurrence.

## PET54

The independent preflight confirmed a Swiss-Prot lead for the empty
`Pfam:PF28459` record on `UniProtKB:P10834`. It compared the Pfam 38.2
member with the frozen source receipt. The 419-model catalogue and schema
agree and exclude PET54. The durable registry lacks this protein. Its
original profile lacks that Pfam association. The preflight generated no
search result, coordinates or ISA annotation. Any model admission, target
staging and execution would need separate review.

## Replay limits

The dated helpers in `scripts/adhoc/` expect the original isolated worktrees
at the revision above. They require the private archives, reservations,
control receipts and role decisions. No downloads occur. Public tests use
synthetic fixtures to check evidence binding, source drift, disjointness
and refusal to expand with a changed control. Preserve both registry scripts
byte for byte, including their trailing blank lines. The original receipts
bind the complete source files by SHA-256.

1. In the registry worktree, run `m5_registry_discovery_20261226.py` with
   `plan`, `control`, then `verify`. Use `--dry-run`, `--work-root` and
   `--profiles` on every call.
2. Run `m5_registry_cohort_20261226.py` with the same inputs and
   `--limit 1` through `plan`, `run`, then `verify`. Inspect the persisted
   evidence before repeating those stages with `--limit 25`. The latter run
   requires role decisions. Verification consumes the recorded decisions.
   The resulting private checksum list has SHA-256
   `1026ca18af3fa353a26623b18739fc3bf3e25e253be00c80dcf3d5cf9d99588e`.
3. In the separate Pfam worktree, run `check_pet54_admission.py` with
   the project Python and `-B`. It reads the existing archives from the
   primary checkout and checks the single reserved pair.
