# Compare the #1569 batch control receipts with the original seven M5 results (2026-12-12).
# Input: batch JSON and --slurpfile rubisco / chloroplast; --arg control TRAIT or all.
# Output: checked trait IDs. Invoke with jq -e to fail on any missing or changed field.
def ids: ["InterPro:IPR024680", "InterPro:IPR036062", "InterPro:IPR036099", "InterPro:IPR036385",
          "InterPro:IPR036863", "InterPro:IPR037267", "InterPro:IPR037271"];

# The original two P10795 receipts predate the explicit release_date field in #1598.
def current_fields:
  if .protein_id == "UniProtKB:P10795" and (has("release_date") | not)
  then .release_date = "2026-09-02" else . end;

([$rubisco[], $chloroplast[][]] | map(. as $protein | .records[] as $record
 | {key: $record.trait, value: ($protein | current_fields | .records = [$record])})) as $entries
| ($entries | from_entries) as $prior
| (if $control == "all" then ids else [$control] end) as $wanted
| if ($entries | length) != 7 or ($prior | keys) != ids or ($wanted - ids | length) != 0
     or (.rows | map(.trait_id) | sort) != $wanted
     or any(.rows[]; .status != "already_linked" or (.legacy_receipt | type) != "object"
            or .protein_id != $prior[.trait_id].protein_id or .legacy_receipt != $prior[.trait_id])
  then error("selected batch controls differ from original pilot receipts")
  else {verified_controls: $wanted}
  end
