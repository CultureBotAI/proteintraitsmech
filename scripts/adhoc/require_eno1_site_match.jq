# Check the generic SFLD verification against the registered ENO1 positive control (#1488, 2026-12-09).
# Read one verification JSON object on stdin; jq -e succeeds only for the expected model, target and site match.
.status == "PASS_EXECUTION_RECEIPT_CONTENT_AND_SEMANTIC_BINDINGS_ONLY"
and .artifact_and_semantic_bindings_verified == true
and .selected_model_accession == "SFLDF00002"
and .selected_target_sequence_identifier == "UniProtKB:P06733"
and .source_native_match_status == "PROFILE_AND_CORRELATED_SITE_MATCH"
