# Compare the #1569 batch control receipts with the original seven M5 results (2026-12-12).
# Input: batch JSON and --slurpfile rubisco / chloroplast; --arg control TRAIT or all.
# Output: checked trait IDs. Invoke with jq -e to fail on any missing or changed field.
([$rubisco[], $chloroplast[][]] | map(. as $protein | .records[] as $record
 | {key: $record.trait, value: ($protein | .records = [$record])}) | from_entries) as $prior
| (if $control == "all" then ($prior | keys) else [$control] end) as $wanted
| if ($prior | length) != 7 or (.rows | map(.trait_id) | sort) != $wanted
     or any(.rows[]; .status != "already_linked" or .legacy_receipt != $prior[.trait_id])
  then error("selected batch controls differ from original pilot receipts")
  else {verified_controls: $wanted}
  end
