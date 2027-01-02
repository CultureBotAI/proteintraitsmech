"""Refresh just the two copies of the stale AAC assertion from the ARO release (#464)."""

import argparse
from datetime import datetime, timezone
from pathlib import Path

import yaml

import promote_family_drafts as promoter
import rewrite_aro_aac_ib_cr_graphs as aac
from record_io import append_to_section, replace_block, write_validated_record


def refresh(text: str, path: Path, terms: dict) -> str:
    doc = yaml.safe_load(text)
    target = aac.target_for_record(doc, path)
    drug = "ARO:0000016"
    expected = promoter._drug_assertion(target.identifier, drug, terms)
    if not expected or expected[0] != "ARO:3005113":
        raise ValueError(f"{path}: unexpected source for {drug} in ARO")
    source, snippet, note = expected
    graphs = doc["causal_graphs"]
    old_block = aac._dump({"causal_graphs": graphs})
    changed = copies = 0
    for graph in graphs:
        ids = {n["node_id"]: n.get("grounding") for n in graph["nodes"]}
        for edge in graph["edges"]:
            for ev in edge["evidence"]:
                if ev["snippet"] != snippet or ids[edge["object"]] != drug:
                    continue
                copies += 1
                if ev["reference"] == source and ev["notes"] == note:
                    continue
                if ev["reference"] != "ARO:3000345":
                    raise ValueError(f"{path}: unexpected previous assertion")
                ev.update(reference=source, notes=note)
                changed += 1
    if copies != 2:
        raise ValueError(f"{path}: expected both copies of the ARO assertion")
    if not changed:
        return text
    if old_block not in text:
        raise ValueError(f"{path}: graph layout changed")
    text = replace_block(text, "causal_graphs", aac._dump({"causal_graphs": graphs}))
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "curator": "codex",
        "action": f"Corrected the source and note for {drug} to {source} using the ARO release (#464).",
        "llm_assisted": True,
    }
    return append_to_section(text, "curation_history", aac._dump({"curation_history": [event]}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--obo", type=Path, default=promoter.E.OBO)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    terms = promoter.E.parse_obo(args.obo)
    for path in aac.iter_target_paths(aac.ARO_DIR):
        before = path.read_bytes()
        after = refresh(before.decode(), path, terms)
        if after.encode() != before:
            print("Updating" if args.apply else "Would update", path.name)
            if args.apply:
                write_validated_record(path, after, expected_bytes=before)


if __name__ == "__main__":
    main()
