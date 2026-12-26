# Sequence identities for ten yeast InterPro examples

The 26 December 2026 reconciliation links ten existing examples on nine
reviewed *Saccharomyces cerevisiae* S288C proteins to the PTM sequence
registry. Each record gains only `uniprot_release`, `sequence_version` and
`sequence_sha256` on one example. The examples remain `LEGACY_UNVERIFIED`.
The links establish sequence identity. They provide no residue coordinates,
ISA results or new qualified occurrences.

## Selection and exclusions

The bounded reassessment in [#1887](https://github.com/CultureBotAI/proteintraitsmech/issues/1887)
revisited 22 historical pairs. It considered reviewed participation in
intracellular trafficking alongside component names. Ten pairs entered
the reviewed list, eight stayed in reserve and four remained unresolved.
Ranks 7 and 10 retain their earlier hold reasons in the private ledger.
Their selection depends on the corrected decision. Previous registry
holds and Pfam reservations remain excluded.

Each identity was checked against the historical profile, the exact
InterPro cross-reference, the registry and both the flat file and FASTA
from UniProt Consortium Swiss-Prot 2026_03 (CC BY 4.0). Checks covered
primary accession, organism, sequence, length, version, dates and the
stored classification list. The registry itself is unchanged.

## Scope and verification

The base is `3f829ae397431b4c7fdf92f5606a72ae82527e51`.
The registered writer installed the eL24A control on `InterPro:IPR000988`
with `UniProtKB:P04449`. A separate clean checkout reproduced that same
control through the batch installer before expansion. The working checkout
then retained the control and wrote nine more links.

| Check | Result |
|---|---:|
| Traits gaining their first sequence-backed example | 10 |
| Existing examples across these records | 78 |
| Unchanged sibling examples | 68 |
| YAML lines added / removed | 30 / 0 |
| Records restored byte for byte by reversing the additions | 10 |
| Writes on repeat | 0 |

The public test dereferences each selected example independently and checks
its sequence checksum. Run it with
`uv run pytest -q tests/test_yeast_interpro_links.py`.
The private replay also checks the frozen source files and decisions. It
requires the original isolated checkouts at the base revision, source
archives and private ledgers. The dated control and batch helpers under
`scripts/adhoc/` describe the replay order and reject changed inputs.

| SHA-256 input or result | Digest |
|---|---|
| Corrected selection | `39b132bfc60e720a7b03a142496abad94dfb308c0c490d42b01c9e403a0bef4a` |
| Batch installer | `0b07cb2e1155b534884b0687f0b77860c90a41799bf577fb58d645d7f4fc9469` |
| Data-only patch with the recorded Git diff settings | `de5bbd6c1567e18ec34ade044297d3236397d7da8c4d1c9da317bcb9be79d87a` |
