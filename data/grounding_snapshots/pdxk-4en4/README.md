# PDXK registry fetch generations

Both directories preserve a genuine one-accession `UNIPROT_REST` fetch at UniProt
release `2026_04`. Each request returned canonical O00764 and two unrequested
isoforms. The ProteinTraitsMech fetcher retained the canonical sequence and
normalized 31 cross-references into memberships. These derived data are
attributed to the UniProt Consortium under CC BY 4.0. [UniProt license](https://rest.uniprot.org/help/license) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

| Directory | Candidate provenance | Manifest SHA-256 |
| --- | --- | --- |
| `site-capture-uniprot-2026_04/` | Active canary, with a digest identifying the MetalPDB site capture | `e4c95e357f07b050ead47d61ea4d5bb685aa71ba75f8a66da1744859d3d52031` |
| `uniprot-2026_04/` | Original acquisition at `aa26132954c`, retained for audit | `e22da8334f2da27fac11d6be17c76fdb9e245a3e24d4958cddc58fc5e8057549` |

Each manifest pins the exact selector, request plan, fetch receipt and three
outputs. The active selector uses a repository-relative queue path. The original
selector retains its historical M5 checkout path for display. Each receipt
preserves its own request-plan binding, URL, HTTP response digest and release.
The separately captured full O00764 entry supplies the native HGNC and feature
evidence. [Canary sources and replay](../../../research/pdxk-4en4-site-canary.md)
