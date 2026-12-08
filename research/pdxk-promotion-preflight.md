# PDXK installed-state verification

Codex (AI curator) approved the original MetalPDB selection on 2026-12-08 UTC after checking the full assignment against both wwPDB coordinate files and the protein donor mappings against SIFTS. The decision covers the provider-defined site in reference human PDXK. The effect of p.Thr148Met on metal coordination remains unmeasured in the cited studies. The separate UniProt Thr148 feature serves as the single-residue CI control for #655. [Full-site curator review](../reviews/structured/20261208T005226Z-pdxk-native-site-curation/review.md) · [Sources and acquisition pins](pdxk-4en4-site-canary.md)

| PDXK identity | Native MetalPDB | Open control |
| --- | --- | --- |
| Complete original resolved.jsonl SHA-256 | `12c850a59411a05c91a20487f7badfd577f07a3de259dca14bc0d56d45d98732` | `ac362573a2e7fd401581441bf483b600dfe7ac8bbf84b2e9fb212736e784e3f2` |
| Original 2026_04 candidate | `ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f` | `ug-7ccfd2dbbae139eda1559468cd5c7b2ef7ee9c1f35de466d635e321c015ca51c` |
| Effective candidate with installed 2026_03 reference | `ug-742b8c46789a1e9fa610ff4e9d3560d0ad2afb2b66cb64d8a8c43d119dcf5896` | `ug-809a9f72011f0d79ecf2196054cca69de8133396113bd01829030e7fe917b2ba` |

## What an installed binding proves

The standalone validator and promoter reconstruct the installed scientific identity from the protein and occurrence registries. They compare both the top-level candidate ID and the complete projected candidate using canonical JSON, including numeric types. The PANTHER controls change an interval or change `sequence_length` from `312` to `312.0`, then regenerate the affected digests. The audit over the 24,026 existing bindings reconciles the historical InterPro whole-protein rows with their provider-entry interval digests. This verifies internal identity consistency. Those rows contain no independent ledger of earlier curator decisions. [Identity and tampering regressions](../tests/test_binding_scientific_identity.py)

For the PDXK release pair, a version 2 binding retains the original candidate and resolution digest. The owner authorized public release of the curator decision. The register records the decision, reviewer, UTC date and SHA-256 hashes of the private approval TSV and its canonical row. The verifier checks the full TSV against the native renderer and the registered metadata. The complete provider assignment, receipt and approval TSV remain private. [Review verification](../scripts/qualifying_resolution.py) · [Decision register](../scripts/pdxk_registered_approvals.py)

When the exact native occurrence appears in the durable registry, routine `validate-strict` obtains the eight pinned inputs through the single-unit anonymous fetcher. It uses the authenticated pre-installation YAML to reproduce the original selection, removes staging and invokes the ordinary validator with the independent source, receipt and original ledger. The validator checks the binding's approval digests against the authorized decision register. An explicitly supplied approval file and independent pin must verify, including when a registration exists. The hosted replay checks the registered commitment without regenerating private notes. An unavailable source, changed digest or absent approval fails the installed check. The ranking reader accepts the same verified inputs. Hosted pull requests run the open control. The routine validator fails closed if an untrusted execution requires the native occurrence. Live access is restricted to upstream pushes or dispatches at the reviewed integration or default branch. Other data continue through the usual validator. [Workflow](../.github/workflows/validate-strict.yaml) · [Transient replay](../scripts/adhoc/check_pdxk_live.py)

## Promotion boundary

On 2026-12-08 UTC, the ordinary promoter on M5 verified the genuine approval against the original resolution, receipt and pinned source files. Its dry run reported one approved candidate, one proposed trait-record write and zero already present. The trait records and durable registries were unchanged after verification.

The unedited native review TSV stops `promote` before any writes. The ordinary dry run takes the original resolution, the approved TSV and its independent SHA-256, staged registries, and both native replay roots. The disposable test also exercises an isolated apply and repeat apply. It compares durable file contents across both runs and validates all three bindings after removing staging. The fixture reviewer is labeled `AUTOMATED TEST FIXTURE ONLY`. Public installation of the CERM-derived site still requires a documented basis for redistributing those assignments. [Native transaction and post-install CI test](../tests/test_pdxk_installed_preflight.py)

On an authorized machine, set `approved_sha256` to the public register's `ledger_sha256`. The first command verifies the genuine private approval and prints the public decision fields. The second runs the promoter in dry-run mode.

```sh
uv run python scripts/adhoc/verify_pdxk_native_approval.py \
  --resolved "$stage/resolved.jsonl" --approved "$approved_tsv" \
  --approved-sha256 "$approved_sha256"

uv run python scripts/ground_uniprot_examples.py promote \
  --resolved "$stage/resolved.jsonl" --approved "$approved_tsv" \
  --approved-sha256 "$approved_sha256" \
  --protein-registry "$stage/qualified-proteins.jsonl" \
  --evidence-registry "$stage/qualified-evidence.jsonl" \
  --pdxk-source-root "$source_root" --pdxk-receipt-root "$receipt_root"
```

CERM documents programmatic access by site code and requests citation of Andreini et al. (2013) and Putignano et al. (2018). These access and citation provisions do not establish a grant to redistribute CERM-specific assignments. The retained 889-byte UniProt HTTP capture contains public response headers and has been checked for user identifiers and secrets. The CORS fields list permitted header names. The archived response date and release accompany the original digest. Attribution and measurements for the separate open control are recorded with its public inputs. [CERM API](https://metalpdb.cerm.unifi.it/api_help) · [CERM citation request](https://metalpdb.cerm.unifi.it/) · [Open-source provenance and licenses](../data/grounding_snapshots/pdxk-4en4/public-thr148/README.md)
