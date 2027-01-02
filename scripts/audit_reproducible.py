#!/usr/bin/env python3
r"""Does each promoter-owned record still match what its config would emit today? (#408)

Nothing related a record on disk to the config that claims it. `--verify-all` checks that a
config's CURIEs RESOLVE -- that it grounds nodes to things that are records -- and never
that the records it owns match what it would write. So config edits landed without a
`--repromote` and the corpus drifted silently: at filing, 443 of 1,142 records no longer
reproduced.

That gap is the read-side of #204 (re-promotion overwriting a curator's later edits).
Together they bracket the same hole, and this is the half that can be measured.

WHY BUCKETS AND NOT A COUNT
---------------------------
A scalar would have been useless here, and measurably so. When #408 was first classified,
449 records differed by TEXT and only 78 differed once parsed -- the other 371 were pure
YAML layout from records written before the dumper was standardised (#194). A single number
mixes those, so re-promoting 371 no-ops would have looked like progress and a real semantic
drift could hide inside the same total.

So this compares PARSED graphs and reports what differs:

    reproduces          some claiming config would emit exactly this graph
    order               same edges and evidence in a different sequence
    description         only the graph-level prose moved (config text evolved)
    evidence            an edge's evidence differs -- a snippet, reference or note
    structure           nodes or edges differ: the graph itself is not the same
    uncovered           every claiming config declines: no snippet for its mechanism id
    orphaned            NO config claims it -- a precondition tightened after promotion
    failed              a claiming config CRASHED. Never expected; gated separately.

BEST BUCKET ACROSS EVERY CLAIMING CONFIG, because 5,433 of 7,211 records are claimed by
more than one. The first version excluded those as "undefined" and gated 1,142 -- 16% of
the population -- which sounded tight and measured the wrong slice. #280 says the damage
concentrates exactly where family terms are deep ancestors, i.e. in the excluded set, and
it did: 4,664 records carry `serine β-lactam hydrolysis` while the promoter has emitted
`serine beta-lactam hydrolysis` since #194. A gate reporting "31 drifted (2.7%)" over that
is not wrong so much as answering a different question.

The rule is "reproduces if ANY claiming config reproduces", which is the right one because
the promoter runs ONE family at a time: whichever family was last promoted is the one that
wrote the graph, so agreement with any of them means a re-promotion of that family is a
no-op.

`structure` is the bucket that matters. `mdfA` and `tet(M)` sit in it because a curator
added literature the config does not have -- re-promoting them would DESTROY that (#204),
which is why this reports rather than repairs.

THREE GATES, for the reasons the sibling audits already record:
  --max-drift    a ceiling, so the number cannot grow
  --baseline     the IDENTITY of each known drifted record, because a ceiling masks a swap
                 (#411: fix one, break one, total unchanged, gate green)
  and a refusal to report a clean corpus when it examined nothing (#418, #432)

LOCAL ONLY -- needs `data/raw/aro/aro.obo`. Without it there is nothing to rebuild against
and this exits 1 rather than reporting 0 drift over 0 records.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import promote_family_drafts as P  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

IDENT = re.compile(r'^identifier:\s*"?(ARO:[^"\s]+)"?\s*$', re.M)
LABEL = re.compile(r'^label:\s*"?(.+?)"?\s*$', re.M)

# The promoter identifies its own output STRUCTURALLY, by the graph id it writes and the
# curator it stamps, and this must use the same test or the two disagree about what is
# owned. Both are short single-token lines, so PyYAML cannot fold either -- which is what
# makes a raw substring check safe HERE and not in general. #462: the same reasoning
# applied to a long phrase silently skipped 28 records, so the distinction is written down
# rather than assumed.
OWNED = ("graph_id: resistance\n", "curator: edison-causal-graphs")

COMPARABLE_DRIFT = ("order", "description", "evidence", "structure")
DRIFT_BUCKETS = (*COMPARABLE_DRIFT, "orphaned")
BUCKETS = ("reproduces", *COMPARABLE_DRIFT, "uncovered", "orphaned", "failed")


def classify(old: dict, new: dict) -> str:
    """Which bucket a record's difference falls in. `old`/`new` are parsed graphs."""
    if old == new:
        return "reproduces"
    differing = (old.keys() ^ new.keys()) | {k for k in old.keys() & new.keys() if old[k] != new[k]}

    def edges(graph, *, evidence=True):
        # Compare a multiset, including the endpoints, predicate and any qualifiers.
        # Parallel edges may share a triple and differ only in their evidence.
        return Counter(
            json.dumps(edge if evidence else {k: v for k, v in edge.items() if k != "evidence"},
                       sort_keys=True)
            for edge in graph["edges"]
        )

    if "edges" in differing and isinstance(old.get("edges"), list) and isinstance(new.get("edges"), list):
        if edges(old) == edges(new):
            differing.remove("edges")
        elif differing == {"edges"} and edges(old, evidence=False) == edges(new, evidence=False):
            return "evidence"
    if not differing:
        # Equal multisets still change the emitted graph fingerprint when reordered.
        return "order"
    if differing <= {"description", "title"}:
        return "description"
    return "structure"


RANK = {name: rank for rank, name in enumerate(
    ("reproduces", *COMPARABLE_DRIFT, "uncovered", "failed", "orphaned"))}


def audit(terms: dict, names: dict, aro_dir: Path):
    """(rows, counts, claims). One row per examined record: (bucket, identifier, path).

    `promoted_graph_dict` narrates per record -- "edge skipped ... endpoint not on this
    record" -- which is right when it is WRITING and pure noise when it is being asked a
    question. 7,211 records of it buried the report, so it is captured and dropped.

    Only `UncoveredMechanism` is treated as expected. A bare `except Exception` here is a
    trap with a direction: a config edit that made `promoted_graph_dict` raise would move
    drifted records into `uncovered`, DROP the drift count, and make the baseline report
    "27 FIXED" -- a broken promoter reading as a repaired corpus, with the tool suggesting
    `--update-baseline` to bake it in. Anything else lands in `failed`, which is gated at
    zero.
    """
    families = list(P.FAMILY_SNIPPETS)
    rows, counts, claims = [], Counter(), Counter()
    for path in sorted(aro_dir.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        if not all(marker in text for marker in OWNED):
            continue
        m = IDENT.search(text)
        if not m:
            continue
        ident = m.group(1)
        lm = LABEL.search(text)
        label = lm.group(1) if lm else ""
        ancestry = P.E.ancestry(terms, ident)
        claimed = [f for f in families if f in ancestry
                   and P.config_for(f, ident, label, text) is not None]
        claims[len(claimed)] += 1
        if not claimed:
            # NOT "multi-config": zero-claim means every config that could own this record
            # now refuses it, leaving a stale graph with no owner. That is the
            # highest-signal drift there is, and the first version filed it under a label
            # saying the opposite.
            rows.append(("orphaned", ident, path))
            counts["orphaned"] += 1
            continue
        try:
            doc = yaml.safe_load(text) or {}
            old = next(g for g in (doc.get("causal_graphs") or [])
                       if g.get("graph_id") == "resistance")
        except Exception:
            rows.append(("failed", ident, path))
            counts["failed"] += 1
            continue
        best = None
        for family in claimed:
            cfg = P.config_for(family, ident, label, text)
            try:
                mech, drug = P.D.parse_relations(text)
                with contextlib.redirect_stdout(io.StringIO()):
                    new = P.promoted_graph_dict(ident, label, mech, drug, names, cfg, terms)
                    P.preserve_participation_caveats(new, [old])
            except P.UncoveredMechanism:
                bucket = "uncovered"
            except Exception:
                bucket = "failed"
            else:
                bucket = classify(old, new)
            if best is None or RANK[bucket] < RANK[best]:
                best = bucket
            if best == "reproduces":
                break
        rows.append((best, ident, path))
        counts[best] += 1
    return rows, counts, claims


def baseline_key(bucket: str, ident: str) -> str:
    """One key per drifted record. The BUCKET is in the key deliberately: a record moving
    from `description` to `structure` is a new fact, not the same one."""
    return f"{bucket}|{ident}"


def diff_baseline(current: dict, known: dict) -> tuple[list, list]:
    """(fixed, new) by key. Same shape as `audit_snippets.diff_baseline`."""
    # Older pins appended the path. A filename is only a display hint.
    known_ids = {"|".join(key.split("|", 2)[:2]) for key in known}
    return sorted(known_ids - current.keys()), sorted(current.keys() - known_ids)



def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--max-drift", type=int, default=None,
                    help=f"exit 1 if total drift ({', '.join(DRIFT_BUCKETS)}) exceeds N")
    ap.add_argument("--baseline", default="",
                    help="JSON pinning each known drifted record, so a swap fails at an "
                         "unchanged count (#411)")
    ap.add_argument("--update-baseline", action="store_true")
    ap.add_argument("--show", type=int, default=12)
    ap.add_argument("--aro-dir", default="", help="override (for tests)")
    ap.add_argument("--obo", default="", help="override the ARO release (for tests)")
    args = ap.parse_args()

    # Overridable so the empty-tree guard below is REACHABLE IN CI. `data/raw` is
    # gitignored, so with a hardcoded path the OBO check fires first on every CI run and
    # the #418/#432 test can only ever assert the OBO message -- the guard it exists for
    # would be exercised on developer machines and nowhere else.
    obo = Path(args.obo).resolve() if args.obo else P.E.OBO
    if not obo.exists():
        # Not a pass: with no release there is nothing to rebuild against, and reporting
        # 0 drift over 0 records is the lie #432 was filed for.
        print(f"FAIL: {obo} is absent (data/raw is gitignored); run `just fetch-aro`. "
              f"Without it there is nothing to rebuild a graph from.")
        return 1
    aro_dir = Path(args.aro_dir).resolve() if args.aro_dir else P.ARO_DIR
    if not aro_dir.is_dir():
        print(f"FAIL: {aro_dir} is not a directory")
        return 1

    terms = P.E.parse_obo(obo)
    names = P.D.obo_names(obo)
    rows, counts, claims = audit(terms, names, aro_dir)

    examined = sum(counts.values())
    print(f"promoter-owned records examined: {examined:,}")
    if not examined:
        print(f"FAIL: no promoter-owned records under {aro_dir}. A check that examined "
              f"nothing must not report a reproducing corpus.")
        return 1
    for bucket in BUCKETS:
        if counts.get(bucket):
            print(f"  {counts[bucket]:>6}  {bucket}")
    print("  configs claiming each record: "
          + ", ".join(f"{n}x{c:,}" for n, c in sorted(claims.items())))

    drift = sum(counts[b] for b in DRIFT_BUCKETS)
    comparable = drift + counts["reproduces"]
    print(f"\nDRIFTED: {drift:,} of {comparable:,} comparable "
          f"({100 * drift / comparable:.1f}%)" if comparable else "\nDRIFTED: 0")
    for bucket in ("failed", "orphaned", *reversed(COMPARABLE_DRIFT)):
        for b, ident, path in [r for r in rows if r[0] == bucket][:args.show]:
            print(f"  {b:<12} {ident}  {path.name}")

    paths = {baseline_key(b, i): p.relative_to(ROOT) if p.is_relative_to(ROOT) else p
             for b, i, p in rows if b in COMPARABLE_DRIFT}
    current = dict.fromkeys(paths, 1)
    rc = 0
    if counts["failed"]:
        # Never expected, and gated apart from the ceiling on purpose: a crash must not be
        # absorbed into a drift budget, and it moves records OUT of the drift buckets, so
        # the ceiling would read a broken promoter as an improvement.
        print(f"\nFAIL: {counts['failed']} record(s) made a claiming config CRASH. That is "
              f"a promoter defect, not drift, and it lowers the drift count -- do not "
              f"raise --max-drift to accommodate it.")
        rc = 1
    if args.max_drift is not None and drift > args.max_drift:
        print(f"\nFAIL: {drift} drifted, exceeding --max-drift {args.max_drift}")
        rc = 1

    if args.update_baseline and not args.baseline:
        print("\nFAIL: --update-baseline needs --baseline; on its own it writes nothing "
              "and would exit 0 as though it had.")
        return 1
    if args.baseline:
        bpath = Path(args.baseline)
        if args.update_baseline:
            was = json.loads(bpath.read_text(encoding="utf-8")) if bpath.exists() else {}
            fixed, new = diff_baseline(current, was)
            print(f"\nbaseline: {len(was):,} -> {len(current):,}  "
                  f"({len(fixed):,} FIXED, {len(new):,} NEW)")
            for k in new[:args.show]:
                print(f"  NEW    {k}  {paths[k]}")
            bpath.parent.mkdir(parents=True, exist_ok=True)
            bpath.write_text(json.dumps(current, indent=1, sort_keys=True) + "\n",
                             encoding="utf-8")
            print(f"baseline written -> {bpath}")
            if new:
                print("NOTE: newly-blessed drift above. `git diff` the baseline before "
                      "committing -- this command can launder a regression.")
            return rc
        if not bpath.exists():
            print(f"\nFAIL: --baseline {bpath} does not exist; run --update-baseline")
            return 1
        known = json.loads(bpath.read_text(encoding="utf-8"))
        fixed, new = diff_baseline(current, known)
        print(f"\nbaseline: {len(known):,} known · {len(fixed):,} FIXED · {len(new):,} NEW")
        for k in new[:args.show]:
            print(f"  NEW    {k}  {paths[k]}")
        if new:
            print(f"\nFAIL: {len(new)} record(s) newly differ from the config that claims "
                  f"them. Re-promote them, or bless them with --update-baseline and say "
                  f"why in the commit.")
            rc = 1
        elif fixed:
            print("Progress: re-run with --update-baseline to lock it in.")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
