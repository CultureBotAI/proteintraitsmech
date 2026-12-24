# Render the #1569 M5 reconciliation JSON as a per-trait review table (2026-12-12).
# jq -r -f scripts/adhoc/plant_registry_batch_table.jq dry-run.json > dry-run.tsv
(["trait_id", "protein_id", "disposition", "sequence_backed_before", "source", "release",
  "sequence_version", "sequence_sha256", "coordinate_disposition", "hold_reason", "record_path"],
 (.rows[] | [.trait_id, .protein_id, .status, .sequence_backed_before, .source,
             .pins.uniprot_release, .pins.sequence_version, .pins.sequence_sha256,
             .coordinate_disposition, .reason, .record_path])) | @tsv
