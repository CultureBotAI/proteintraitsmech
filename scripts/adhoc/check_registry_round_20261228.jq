# PTM #1947, 2026-12-28. Cross-check the private inventory and the two dry runs.
# jq -e -s -f scripts/adhoc/check_registry_round_20261228.jq INDEX CONTEXT ROUND
# Inputs are the original JSON receipts, verified by their owners before this join.
# Output contains aggregate counts only. No record or carrier approval.
def require($ok; $why): if $ok then . else error($why) end;
def distinct_count: unique | length;
require(length == 3; "expected exactly three receipts") |
.[0] as $index | .[1] as $context | .[2] as $round |
require($index.inventory_only == true and $index.stage == "full" and
        $context.stage == "batch" and $round.stage == "batch" and
        $context.base == $index.base and
        $round.writes == 0 and $context.writes == 0 and
        $round.promotions == 0 and $context.promotions == 0 and $round.approvals == 0;
        "wrong stage or nonzero actions") |
require(($index.rows|length) == 48094 and ([$index.rows[].trait_id]|distinct_count) == 48094;
        "unexpected inventory") |
INDEX($index.rows[]; .trait_id) as $gaps |
[$context.rows[] | select(.disposition == "identity_only")] as $ribosomal |
($ribosomal + $round.rows) as $candidates |
require(($ribosomal|length) == 23 and ($round.rows|length) == 50 and
        ([$context.rows[].trait_id,$round.rows[].trait_id,$round.skipped[].trait_id] | distinct_count) == 128;
        "wrong scope or repeated trait") |
require(all($candidates[];
    . as $row | $gaps[$row.trait_id] as $gap |
    $row.record_path == $gap.path and $row.blob == $gap.blob and
    $row.full_byte_reversal == true and $row.record_sha256 == $row.reversed_sha256 and
    $row.prior.strict == 0 and $row.projected.strict == 1 and $row.projected.qualified == 0 and
    $row.coordinate_claims == 0 and $row.qualification == "LEGACY_UNVERIFIED" and
    ($row.added_fields | keys) == ["sequence_sha256","sequence_version","uniprot_release"] and
    ([$gap.matches[] | select(.protein_id == $row.protein_id and .number == $row.example_number
                              and .stored == true and .profile == true)] | length) == 1);
    "projection failed inventory join or changed claim type") |
{identity_previews:($candidates|length), unique_proteins:([$candidates[].protein_id]|distinct_count),
 siblings_unchanged:([$candidates[].unchanged_siblings]|add),
 by_source:($candidates|group_by(.trait_id|split(":")[0])|
            map({source:(.[0].trait_id|split(":")[0]),traits:length})),
 by_taxon:($candidates|group_by(.taxon_id // .identity.taxon_id)|
           map({taxon:(.[0].taxon_id // .[0].identity.taxon_id),traits:length})),
 writes:0, promotions:0}
