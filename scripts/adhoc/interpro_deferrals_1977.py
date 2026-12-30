"""PTM #1977, 2026-12-29. Compare a manual hold with frozen name priorities.

Offline inputs are synthetic cases or two exact private proposal lists and
their registry. Output is a private JSON comparison without protein labels or
identifiers. Never rerank, backfill, admit a new match or write a trait.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
try:
    import interpro_wording_1975 as frozen
    from interpro_wording_1975 import check, digest, encoded, read
finally:
    sys.path.pop(0)

TEST = ROOT / "tests/test_interpro_deferrals_1977.py"
RULES = (frozen.CURRENT, frozen.EARLIER, frozen.TAIL, frozen.GUARDS)
SOURCES = "cf6dc5adbb5d43b7581a65c5d88006b22346aaa22b0dfadebcf3c69bdf7cb29e"
PROPOSALS = (
    (50, "88da9e4118e777fd4f8d8245ccec8d3977d0a381a5dda6f8667cf0b251c23b3d"),
    (14, "df41ac8777bc5b512afda2de51d6a06a3c8677c2b551eb78371a1a259d7c6311"),
)
REGISTRY = "beca7bd5768ef4727a42bb0e33eeb288dfc835feb00a44041bb2196a96f3d4db"

# Use the historical Unicode word boundaries for scope. Only complete,
# narrowly specified fixture forms escape the *additional* ambiguity flag.
SCOPE = re.compile(r"\b(?:transcription initiation factor TFI|"
                   r"cleavage and polyadenylation|polyadenylation factor)\b", re.I)
PLAIN = re.compile(r"(?:transcription initiation factor TFI(?: subunit)?|"
                   r"(?:cleavage and )?polyadenylation factor(?: homolog)?) "
                   + frozen.NUMBER, re.I | re.ASCII)


def compare(case, rules):
    cohort, rank, text, plant, expected = case
    original = frozen.baseline(text, plant, rules)
    check(original == expected, "historical priority or fixture drift")
    scoped = original == "group-6" and bool(SCOPE.search(text))
    return dict(cohort=cohort, rank=rank, original=original, in_scope=scoped,
                defer=scoped and PLAIN.fullmatch(text) is None)


def history(paths):
    """Bind each occupied slot to its original registry line, including newline."""
    registry = read(ROOT / "data/grounding/protein_registry.jsonl", REGISTRY).splitlines(True)
    cases = []
    for path, (size, pin) in zip(paths, PROPOSALS, strict=True):
        rows = json.loads(read(path, pin))
        check(len(rows) == size, "cohort size drift")
        for rank, row in enumerate(rows, 1):
            number = row["registry_line"]
            check(row["rank"] == rank and 1 <= number <= len(registry), "rank or line drift")
            raw = registry[number - 1]
            check(digest(raw) == row["registry_row_sha256"], "registry row drift")
            ref = json.loads(raw)
            check(ref["protein_id"] == row["protein_id"] and ref["taxon_id"] == row["taxon_id"]
                  and ref["uniprot_release"] == "2026_03" and ref["reviewed"] is True,
                  "registry identity drift")
            cases.append((f"prior-{size}", rank, ref["protein_label"],
                          ref["taxon_id"] == "NCBITaxon:3702", f"group-{row['name_rule']}"))
    return cases


def inputs(paths):
    blobs = {name: read(ROOT / name) for name in RULES}
    old = read(frozen.TEST)
    check(digest(b"".join(blobs.values()) + read(Path(frozen.__file__)) + old) == SOURCES,
          "frozen source drift")
    tests = read(TEST)
    if paths:
        cases = history(paths)
    else:
        cases = [("controls", tag, label, bool(context), before)
                 for tag, label, before, _, *context in frozen.literal(old, "CASES")]
        cases.extend(("extra", tag, label, False, before)
                     for tag, label, before, _ in frozen.literal(tests, "EXTRA"))
    first = next(i for i, (_, key, _, _, group) in enumerate(cases)
                 if (group == "group-6" if paths else key == "old-forward-partner"))
    plan = dict(stage="plan", evaluated=0, count=len(cases), first=cases[first][:2],
                private_history=bool(paths), helper=digest(read(HERE)), tests=digest(tests),
                sources=SOURCES, proposals=PROPOSALS if paths else (), registry=REGISTRY if paths else None)
    return encoded(plan), cases, first, blobs


def report(stage, state, out):
    plan, cases, first, blobs = state
    if stage == "plan":
        return plan
    check(read(out / "plan.json") == plan, "plan changed")
    rules = frozen.vocabulary(blobs)
    one = compare(cases[first], rules)
    control = encoded(dict(stage="control", plan=digest(plan), evaluated=1, rows=[one]))
    if stage == "control":
        return control
    check(read(out / "control.json") == control, "control changed")
    rows = [one if i == first else compare(case, rules) for i, case in enumerate(cases)]
    return encoded(dict(stage="full", plan=digest(plan), control=digest(control),
                        evaluated=len(rows), groups=Counter(row["original"] for row in rows),
                        scoped=sum(row["in_scope"] for row in rows),
                        deferred=sum(row["defer"] for row in rows), rows=rows))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("stage", choices=("plan", "control", "full", "repeat"))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--history", nargs=2, metavar=("FIRST50", "NEXT14"), type=Path)
    args = parser.parse_args()
    out = args.out
    check(out.resolve() == out and out.parent == ROOT.parent and out != ROOT, "use a private sibling")
    state = inputs(args.history)
    if args.stage == "plan":
        out.mkdir(mode=0o700)
    check(out.is_dir() and not out.stat().st_mode & 0o077, "private directory required")
    raw = report(args.stage, state, out)
    if args.stage == "repeat":
        check(read(out / "full.json") == raw, "replay changed")
    target = out / (args.stage + ".json")
    with target.open("xb") as stream:
        stream.write(raw)
    check(read(target) == raw, "output drift")
    print(target.name, digest(raw))


if __name__ == "__main__":
    main()
