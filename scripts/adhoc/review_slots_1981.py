"""PTM after #1981, 2026-12-29. Rehydrate only the two frozen sets of review slots.

Inputs are the saved private #1971 inventory, #1973 audit or #1975 comparison
and decisions. Redirect JSON stdout to a private file outside the checkout.
The targets are inputs to record_review.py inspect, never a selection or
authority to write records. No protein sequence is read by this helper.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path


PINS = {
    "inventory": "96db100b49893cddddd5f9dce09c12dd2936a7ac23f523d5d6373fa15f422508",
    "priority": "eea2227583d5dee62b56d3884c17853d3cd823f9931bbcfb388caeac191d766a",
    "comparison": "d77423d5ec7702b206e785c1aff092dc759559e5f94ab33eea00b067c4fa6a70",
    "decisions": "062ab713e2c67e1bb8788112fc6b45c9731681fd9efab0a4957fd004297a4562",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def receipt(args, key):
    path = getattr(args, key)
    require(path is not None and path.is_file(), "expected private receipt")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == PINS[key], "changed private receipt")
    return json.loads(raw)


def cohort(args):
    if args.source == "Pfam":
        for row in receipt(args, "priority")["private_review_order"]:
            if row["source"] == "Pfam" and row["name"] == "current":
                require(row["route"] == "source_review", "different review tier")
                yield row["trait_id"], row["blob"], row["options"]
        return
    prior = receipt(args, "comparison")["rows"]
    notes = receipt(args, "decisions")["rows"]
    for row, decision in zip(prior, notes, strict=True):
        trait = row["slot"]["trait_id"]
        require(row["rank"] == decision["rank"] and trait == decision["trait_id"],
                "comparison order changed")
        choices = {c["protein_id"]: c for c in row["choices"]}
        options = []
        for item in decision["judgments"]:
            if item["reason"] == "wording_variant":
                c = choices[item["protein_id"]]
                require(item["taxon"] == c["taxon"], "taxon changed")
                options.append((c["protein_id"], c["example"], c["taxon"]))
        if options:
            yield trait, row["inventory_blob"], options


def slots(args):
    data = receipt(args, "inventory")["rows"]
    inventory = {r["trait_id"]: r for r in data}
    require(len(inventory) == len(data), "duplicate inventory entry")
    output = []
    for trait, blob, options in cohort(args):
        item = inventory[trait]
        require(item["blob"] == blob and item["source"] == args.source, "inventory drift")
        slots = []
        for protein, number, taxon in options:
            require(any(m["protein_id"] == protein and m["number"] == number
                        and m["stored"] is True and m["profile"] is True for m in item["matches"]),
                    "missing original association")
            require(type(number) is int and number > 0, "invalid example index")
            slots.append(f"canonical_examples[{number - 1}] {protein} {taxon}")
        require(slots and len(set(slots)) == len(slots), "empty or duplicated alternatives")
        output.append(dict(target_id=trait, path=item["path"], selector=" | ".join(slots),
                           kind="generated", label=trait, record_class="ProteinTraitRecord",
                           ownership_note="Legacy profile example. Any identity change requires "
                                          "a separately reviewed and registered PTM writer."))
    require(len({r["path"] for r in output}) == len(output), "duplicate trait")
    counts = [1 + r["selector"].count(" | ") for r in output]
    require(sorted(counts) == [1] * (34 if args.source == "Pfam" else 2) + [2],
            "unexpected trait or alternative counts")
    return output, counts.index(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", choices=("Pfam", "InterPro"))
    parser.add_argument("stage", choices=("plan", "control", "full"))
    for key in PINS:
        parser.add_argument("--" + key, type=Path, required=key == "inventory")
    args = parser.parse_args()
    rows, first = slots(args)
    if args.stage == "plan":
        print(json.dumps(dict(records=len(rows), first=first + 1, records_inspected=0)))
    else:
        print(json.dumps({"targets": rows[first:first + 1] if args.stage == "control" else rows},
                         sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
