#!/usr/bin/env python3
"""Emit a derived protein-centric JSONL view; raw sequences remain in the registry.

This is a report projection of existing LinkML TraitOccurrence objects, not a new
ProteinProfile class or a durable writer. Regenerates from validated inputs, never
accepts an unverified ranking output as qualification evidence. Writes stdout only.
"""
from rank_cooccurring_trait_proteins import canonical, generate, parser


def profiles(index):
    for row in sorted(index["track_a"], key=lambda p: p["protein_id"]):
        if not row["localized_occurrences"]:
            continue
        occurrences = []
        for occurrence in row["localized_occurrences"]:
            if occurrence.get("scope") != "LOCALIZED" or occurrence.get("qualification_status") != "QUALIFIED":
                raise ValueError("profiles require qualified localized occurrences")
            occurrences.append({"intervals": [], "residue_positions": [],
                                "expected_residues": None, **occurrence})
        yield {"schema_version": 1,
               **{k: row[k] for k in ("protein_id", "sequence_sha256", "taxon_id", "taxon_label")},
               "input_pins": index["input_pins"],
               "trait_occurrences": occurrences}


def main():
    for row in profiles(generate(parser().parse_args())):
        print(canonical(row))


if __name__ == "__main__":
    main()
