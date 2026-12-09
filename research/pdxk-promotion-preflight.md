# PDXK installed-state verification

Codex (AI curator) approved the original MetalPDB selection on 2026-12-08 UTC after checking the full assignment against both wwPDB coordinate files and the protein donor mappings against SIFTS. The decision covers the provider-defined site in reference human PDXK. The effect of p.Thr148Met on metal coordination remains unmeasured in the cited studies. The separate UniProt Thr148 feature serves as the single-residue CI control for #655. [Full-site curator review](../reviews/structured/20261208T005226Z-pdxk-native-site-curation/review.md) · [Sources and acquisition pins](pdxk-4en4-site-canary.md)

| PDXK identity | Native MetalPDB | Open control |
| --- | --- | --- |
| Complete original resolved.jsonl SHA-256 | `12c850a59411a05c91a20487f7badfd577f07a3de259dca14bc0d56d45d98732` | `ac362573a2e7fd401581441bf483b600dfe7ac8bbf84b2e9fb212736e784e3f2` |
| Original 2026_04 candidate | `ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f` | `ug-7ccfd2dbbae139eda1559468cd5c7b2ef7ee9c1f35de466d635e321c015ca51c` |
| Effective candidate with installed 2026_03 reference | `ug-742b8c46789a1e9fa610ff4e9d3560d0ad2afb2b66cb64d8a8c43d119dcf5896` | `ug-809a9f72011f0d79ecf2196054cca69de8133396113bd01829030e7fe917b2ba` |

## What an installed binding proves

The standalone validator and promoter reconstruct the installed scientific identity from the protein and occurrence registries. They compare both the top-level candidate ID and the complete projected candidate using canonical JSON, including numeric types. The PANTHER controls change an interval or change `sequence_length` from `312` to `312.0`, then regenerate the affected digests. The audit over the 24,026 existing bindings reconciles the historical InterPro whole-protein rows with their provider-entry interval digests. This verifies internal identity consistency. Those rows contain no independent ledger of earlier curator decisions. [Identity and tampering regressions](../tests/test_binding_scientific_identity.py)

On 2026-12-08 UTC the project owner cleared the project-derived 4EN4 resolver row and its installed evidence for public release. The row maps three residues in human PDXK. The installed version 2 binding identifies the original candidate and the resolution digest the curator approved. The public register records the reviewer, date and hashes of the private source receipt, approval file and approval row. Keep the full MetalPDB assignment, source receipt and curator approval TSV private. [Released resolver row](../data/grounding_snapshots/pdxk-4en4/reviewed-native/resolved.jsonl) · [Scientific approval and redistribution register](../scripts/pdxk_registered_approvals.py)

Pull requests validate the installed evidence offline against the released resolver row, reference sequence and registered decision. Unrelated changed traits use the ordinary grounding diagnostics. On the upstream `main` merge queue and on `main` itself, `validate-strict` verifies all eight historical inputs and reconstructs the curator's selection. When PDBe serves a newer SIFTS XML, it must corroborate the residue mapping in the archived 4EN4 entry. The original compressed bytes supply the historical receipt. CI removes staging before validating the installed evidence. Operators who supply source files or an approval TSV also verify those inputs. [CI workflow](../.github/workflows/validate-strict.yaml) · [Source replay](../scripts/adhoc/check_pdxk_live.py) · [Archived SIFTS source](../data/grounding_snapshots/pdxk-4en4/sifts-2026-11-30/README.md)

## Promotion boundary

On 2026-12-08 UTC, the ordinary promoter on M5 verified the approval and installed one PDXK example, one evidence row and one qualified-record binding. Repeating the same command reported one candidate already present and zero record writes. All five generated files, including both shard manifests, had identical SHA-256 values across the second run. The two earlier O00764 bindings still point to the sequence-identical `2026_03` protein reference. [Installed example](../data/traits/structure/metal_site/metal-binding-site.yaml) · [Evidence shard](../data/grounding/occurrence_evidence.jsonl.d/72.jsonl) · [Binding shard](../data/grounding/qualified_record_bindings.jsonl.d/72.jsonl)

Production writes require the original resolution, registered scientific approval, matching redistribution clearance, the private approved TSV with its independent SHA-256, staged registries and both native replay roots. The unedited review template cannot authorize a write. The disposable rehearsal uses a separately labeled fixture decision and checks its own installed state after removing staging. [Production guard](../scripts/pdxk_fixture_promotion.py) · [Native transaction test](../tests/test_pdxk_installed_preflight.py)

On an authorized machine, set `approved_sha256` to the released candidate's registered `ledger_sha256`. The first command verifies the genuine private approval and prints the public decision fields. The second runs the promoter in dry-run mode. Adding `--apply` to that command installs the reference-protein example, its derived evidence and the binding to the reviewed candidate.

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

CERM documents programmatic access by site code and requests citation of Andreini et al. (2013) and Putignano et al. (2018). The release register covers the project-derived records for this 4EN4 candidate only. Other MetalPDB entries require their own rights determination. The provenance for the separate UniProt control credits wwPDB, PDBe SIFTS and UniProt and records their respective terms. [CERM API](https://metalpdb.cerm.unifi.it/api_help) · [CERM citation request](https://metalpdb.cerm.unifi.it/) · [Open-source provenance and licenses](../data/grounding_snapshots/pdxk-4en4/public-thr148/README.md)
