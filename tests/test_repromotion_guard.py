"""Re-promotion must not overwrite a graph it did not write (#204).

#205 fixed two thirds of this: re-promotion merges instead of splicing, so OTHER graphs
and the whole `curation_history` survive. It left the case the issue calls the one that
loses work — an edit to the promoter's own `resistance` graph, which is replaced wholesale
on every `--repromote`.

`is_ours` cannot see it. It establishes that this promoter *once* wrote a graph here, not
that the content is still that graph, and a curator who improves a promoted graph leaves
both of its markers in place.

WHY A FINGERPRINT AND NOT "does it still match the config"
-----------------------------------------------------------
Because the second question has two answers and cannot tell them apart: the config moved
(a legitimate re-promotion target) or a curator edited the graph (must not be overwritten).
`emitted_hash` records what the promoter actually wrote, so the two separate.

The fallback for records promoted before the field existed is the weaker test, and it is
deliberately conservative: equal to the config's output means the rewrite is a no-op and
safe whatever the history; anything else is refused and listed.
"""

from __future__ import annotations

import importlib
import pathlib
import re
import sys

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

promote = importlib.import_module("promote_family_drafts")

GRAPH = {"graph_id": "resistance", "nodes": [{"node_id": "determinant"}],
         "edges": [{"subject": "determinant", "object": "resistance",
                    "evidence": [{"reference": "ARO:1", "snippet": "s"}]}]}


# --- the fingerprint itself ---------------------------------------------------------------

def test_the_fingerprint_is_stable_across_calls():
    assert promote.graph_fingerprint(GRAPH) == promote.graph_fingerprint(dict(GRAPH))


def test_the_fingerprint_changes_when_ANY_part_of_the_graph_changes():
    """Including inside an evidence snippet, which is the edit a curator most often makes
    and the one a coarser check (node count, edge count) would miss."""
    edited = {**GRAPH, "edges": [{**GRAPH["edges"][0],
                                  "evidence": [{"reference": "ARO:1", "snippet": "BETTER"}]}]}
    assert promote.graph_fingerprint(edited) != promote.graph_fingerprint(GRAPH)


def test_the_fingerprint_is_over_the_EMITTED_bytes():
    """Hashed over `_dump`, which is what reaches disk -- so it answers "is the file still
    what I wrote" rather than a question about Python object identity."""
    import hashlib
    expected = hashlib.sha256("\n".join(promote._dump(GRAPH)).encode()).hexdigest()
    assert promote.graph_fingerprint(GRAPH) == expected


# LONG ENOUGH TO WRAP, which the first version of this fixture was not: with a short
# graph no line reaches the emitter width, so changing `width=100` left the hash identical
# and the mutation testing this vector passed. A golden vector that cannot detect the
# parameter it claims to pin is decoration. 3 of its dumped lines exceed 80 columns.
GOLDEN_GRAPH = {
    "graph_id": "resistance",
    "description": "A " + ("long " * 30) + "description that must wrap at the emitter "
                                           "width so this vector is sensitive to it.",
    "nodes": [{"node_id": "determinant", "label": "x"}],
    "edges": [{"subject": "determinant", "object": "resistance",
               "evidence": [{"reference": "ARO:1",
                             "snippet": "S " + ("word " * 30) + "end."}]}],
}
GOLDEN = "f07281495546801f788b7d441eee40111034302ca3af678ad2590e6f20e3b269"


def test_the_fingerprint_matches_a_LITERAL_golden_value():
    """A hard-coded expectation, because the test above recomputes its own by calling
    `_dump` -- so it stays green through exactly the change that would break every
    fingerprint already on disk.

    Change `_dump`'s width, sort_keys or allow_unicode, or take a PyYAML emitter change
    (pyproject pins only `pyyaml>=6.0`), and every hashed record starts failing its
    fingerprint at once: the promoter would refuse the entire corpus as "edited" and
    re-promotion would need --repromote-edited everywhere. That is a corpus-wide outage
    produced by a one-word change, and only a literal catches it.

    If this test goes red and the change to `_dump` was intended, the fix is not to update
    this constant quietly -- it is to decide what happens to the fingerprints already
    written, because they are all now wrong.
    """
    assert any(len(line) > 80 for line in promote._dump(GOLDEN_GRAPH)), (
        "the fixture no longer wraps, so this vector cannot detect a width change")
    assert promote.graph_fingerprint(GOLDEN_GRAPH) == GOLDEN, (
        "the emitted bytes changed; every emitted_hash on disk is now stale")


def test_the_curation_entry_carries_the_hash_only_when_given_a_graph():
    """A caller that has no graph must not write a field claiming to fingerprint one."""
    assert "emitted_hash" not in promote.curation_entry({})
    assert promote.curation_entry({}, GRAPH)["emitted_hash"] == promote.graph_fingerprint(GRAPH)


# --- reading it back ----------------------------------------------------------------------

def test_promoter_wrote_this_returns_None_when_the_field_is_absent():
    """None means CANNOT TELL, not "unedited". Every record promoted before #204 lacks the
    field, so a caller that reads None as permission would protect nothing that exists."""
    doc = {"curation_history": [{"curator": "edison-causal-graphs", "action": "x"}]}
    assert promote.promoter_wrote_this(doc, "ARO:1") == (None, None)


def test_promoter_wrote_this_ignores_another_curators_event():
    doc = {"curation_history": [{"curator": "someone-else", "emitted_hash": "deadbeef"}]}
    assert promote.promoter_wrote_this(doc, "ARO:1") == (None, None)


def test_promoter_wrote_this_takes_the_LATEST_of_its_own_events():
    """A record promoted twice carries two events; the current content corresponds to the
    last one. Taking the first would refuse every twice-promoted record forever."""
    doc = {"curation_history": [
        {"curator": "edison-causal-graphs", "emitted_for": "ARO:1", "emitted_hash": "old"},
        {"curator": "edison-causal-graphs", "emitted_for": "ARO:1", "emitted_hash": "new"},
    ]}
    assert promote.promoter_wrote_this(doc, "ARO:1")[0] == "new"


def test_promoter_wrote_this_survives_a_malformed_history_entry():
    doc = {"curation_history": ["not a mapping",
                                {"curator": "edison-causal-graphs",
                                 "emitted_for": "ARO:1", "emitted_hash": "h"}]}
    assert promote.promoter_wrote_this(doc, "ARO:1")[0] == "h"


# --- the guard, end to end through the real CLI -------------------------------------------

FAMILY = "ARO:9999001"
OTHER = "ARO:9999002"


@pytest.fixture
def run_family(tmp_path, monkeypatch, capsys):
    """Exercise the CLI against two overlapping, invented families."""
    monkeypatch.setattr(promote, "ARO_DIR", tmp_path)
    monkeypatch.setattr(promote.E, "parse_obo", lambda _: {})
    monkeypatch.setattr(promote.D, "obo_names", lambda _: {})
    monkeypatch.setattr(promote.E, "ancestry", lambda terms, ident: {FAMILY, OTHER})
    for family in (FAMILY, OTHER):
        monkeypatch.setitem(promote.FAMILY_SNIPPETS, family, {
            "reference": family, "det_res": f"Fixture text from {family}.",
        })

    def run(*args, family=FAMILY, status=0):
        monkeypatch.setattr(sys, "argv", ["promote_family_drafts.py", "--family", family,
                                         "--repromote", *args])
        code = promote.main()
        out = capsys.readouterr().out
        assert code == status, out
        return out

    return run


def _record(root, number, *, owner=FAMILY, edited=False, draft=False):
    ident = f"ARO:{9900000 + number}"
    path = root / f"{number:03}.yaml"
    graph = {"graph_id": "resistance-draft" if draft else "resistance", "title": "Original"}
    history = [] if draft else [promote.curation_entry({}, graph, owner)]
    if edited:
        graph["title"] = "Independent edit"
    doc = {"identifier": ident, "label": f"Fixture {number}",
           "mapping_status": "SEEDED" if draft else "REVIEWED",
           "causal_graphs": [graph], "curation_history": history}
    path.write_text(yaml.safe_dump(doc, sort_keys=False))
    return path


@pytest.mark.parametrize("override", [False, True])
def test_repromotion_writes_exactly_the_allowed_records(tmp_path, run_family, override):
    owned = _record(tmp_path, 1)
    edited = _record(tmp_path, 2, edited=True)
    foreign = _record(tmp_path, 3, owner=OTHER)
    before = {p: p.read_bytes() for p in (owned, edited, foreign)}
    expected = set(before) if override else {owned}
    refused = set() if override else {"ARO:9900002", "ARO:9900003"}
    args = ["--repromote-edited"] if override else []

    preview = run_family(*args)
    assert all(p.read_bytes() == original for p, original in before.items())
    applied = run_family(*args, "--apply")
    for output in (preview, applied):
        assert set(re.findall(r"REFUSED (ARO:\d+):", output)) == refused
        assert f": {len(expected)} records written" in output
    assert {p for p in before if p.read_bytes() != before[p]} == expected
    for path in expected:
        doc = yaml.safe_load(path.read_text())
        fingerprint, owner = promote.promoter_wrote_this(doc, FAMILY)
        assert owner == FAMILY
        assert fingerprint == promote.graph_fingerprint(doc["causal_graphs"][0])


def test_another_familys_hash_is_not_read_as_our_own():
    """A record claimed by three configs carries whichever ran last. Reading only "the
    latest hash" made the broad family treat a narrower family's work as its own to
    overwrite -- the whole harm #204 describes, arriving through the fingerprint that was
    supposed to prevent it."""
    doc = {"curation_history": [
        {"curator": "edison-causal-graphs", "emitted_for": "ARO:3000072", "emitted_hash": "act"},
    ]}
    mine, owner = promote.promoter_wrote_this(doc, "ARO:3000076")
    assert mine is None, "another family's hash was returned as ours"
    assert owner == "ARO:3000072", "the actual owner must be reported, so the run can say why"


def test_our_own_hash_is_found_among_several_families():
    doc = {"curation_history": [
        {"curator": "edison-causal-graphs", "emitted_for": "ARO:3000072", "emitted_hash": "act"},
        {"curator": "edison-causal-graphs", "emitted_for": "ARO:3000076", "emitted_hash": "cls"},
    ]}
    assert promote.promoter_wrote_this(doc, "ARO:3000072")[0] == "act"
    assert promote.promoter_wrote_this(doc, "ARO:3000076")[0] == "cls"


def test_A_then_B_then_A_does_not_refuse_its_own_write(tmp_path, run_family):
    path = _record(tmp_path, 1)
    for family in (FAMILY, OTHER, FAMILY):
        before = path.read_bytes()
        output = run_family("--repromote-edited", "--apply", family=family)
        assert ": 1 records written" in output
        assert path.read_bytes() != before
        doc = yaml.safe_load(path.read_text())
        fingerprint, owner = promote.promoter_wrote_this(doc, family)
        assert owner == family
        assert fingerprint == promote.graph_fingerprint(doc["causal_graphs"][0])

    assert [e["emitted_for"] for e in promote.promoter_events(doc)] == [OTHER, FAMILY]
    assert ": 1 records written" in run_family()


def test_repromotion_refreshes_its_event_before_later_edits(tmp_path, run_family):
    path = _record(tmp_path, 1)
    doc = yaml.safe_load(path.read_text())
    legacy = promote.curation_entry({})
    original = doc["curation_history"][0]
    human = {"curator": "reviewer", "timestamp": "2026-12-21T00:00:00Z", "action": "Edit label"}
    doc["curation_history"] = [legacy, original, human]
    path.write_text(yaml.safe_dump(doc, sort_keys=False))

    assert ": 1 records written" in run_family("--apply")
    first = path.read_bytes()
    updated = yaml.safe_load(first)
    event = promote.curation_entry({}, updated["causal_graphs"][0], FAMILY)
    assert event["emitted_hash"] != original["emitted_hash"]
    assert updated["curation_history"] == [legacy, event, human]
    assert ": 1 records written" in run_family("--apply")
    assert path.read_bytes() == first


@pytest.mark.parametrize(("owned", "options", "rewrites", "blocked"), [
    (25, [], 25, False),
    (26, [], 26, True),
    (25, ["--repromote-edited"], 27, True),
    (26, ["--limit", "25"], 24, False),
])
def test_rewrite_threshold_counts_only_planned_writes(
        tmp_path, run_family, owned, options, rewrites, blocked):
    # Put a draft first so a refused run must also leave earlier drafts intact.
    paths = [_record(tmp_path, 0, draft=True)]
    paths.extend(_record(tmp_path, i + 1) for i in range(owned))
    paths += [_record(tmp_path, 90, edited=True), _record(tmp_path, 91, owner=OTHER)]
    before = {p: p.read_bytes() for p in paths}
    preview = run_family(*options)
    assert f"{rewrites} already-curated re-promoted" in preview
    assert all(p.read_bytes() == old for p, old in before.items())

    if blocked:
        refusal = run_family("--apply", *options, status=1)
        assert f"would rewrite {rewrites} already-curated records against 1 draft" in refusal
        assert all(p.read_bytes() == old for p, old in before.items())
        options = [*options, "--force-repromote"]
    result = run_family("--apply", *options)
    assert f"{rewrites} already-curated re-promoted" in result
    assert {p for p, old in before.items() if p.read_bytes() != old} == set(paths[:rewrites + 1])


@pytest.mark.parametrize("has_snippet", [False, True])
def test_draft_caveat_follows_its_target_on_promotion(tmp_path, run_family, monkeypatch, has_snippet):
    """Model the rpsE report with invented IDs and text, including reordered targets."""
    import audit_reproducible

    path = _record(tmp_path, 1, draft=True)
    doc = yaml.safe_load(path.read_text())
    first, second = "ARO:9999100", "ARO:9999101"
    caveat = {"reference": doc["identifier"],
              "notes": f"aro.obo asserts no participates_in between this determinant and {first}; "
                       "verbatim snippet pending curation."}
    if has_snippet:
        caveat["snippet"] = "Original  source text."
    doc["causal_graphs"][0].update(
        nodes=[{"node_id": "mech0", "grounding": first}, {"node_id": "mech1", "grounding": second}],
        edges=[{"subject": "determinant", "predicate_id": "RO:0000056", "object": "mech0",
                "evidence": [caveat]},
               {"subject": "determinant", "predicate_id": "RO:0000056", "object": "mech1",
                "evidence": [{"reference": FAMILY, "notes": "Ordinary draft note."}]}],
    )
    path.write_text(yaml.safe_dump(doc, sort_keys=False))
    cfg = promote.FAMILY_SNIPPETS[FAMILY]
    cfg.update(mech={first: "First quote.", second: "Second quote."}, mech_res="Fixture.")
    monkeypatch.setattr(promote.D, "parse_relations", lambda _: ([second, first], []))

    assert "1 draft promoted" in run_family("--apply")
    result = path.read_bytes()
    graph = yaml.safe_load(result)["causal_graphs"][0]
    expected = promote.promoted_graph_dict(doc["identifier"], doc["label"], [second, first], [], {}, cfg)
    edge = next(e for e in expected["edges"] if e["object"] == "mech1")
    edge["evidence"].append(caveat)
    assert graph == expected
    assert ": 1 records written" in run_family("--apply")
    assert path.read_bytes() == result
    _, counts, _ = audit_reproducible.audit({}, {}, tmp_path)
    assert counts["reproduces"] == 1


def test_repromote_edited_alone_is_refused_not_silently_ignored():
    """The flag is only read inside the re-promote guard, so without `--repromote` it did
    nothing and the run exited 0 having written nothing — while the REFUSED line that sends
    a curator here says only "re-run with --repromote-edited". A flag that appears to work
    and does not is worse than one that errors.

    Same silent-bypass shape `--only` and `--traits-root` grew guards for (#418, #435).
    """
    import subprocess
    out = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "promote_family_drafts.py"),
         "--family", "ARO:3000072", "--repromote-edited"],
        capture_output=True, text=True, cwd=REPO)
    assert out.returncode == 2, out.stdout[-400:]
    assert "does nothing without --repromote" in out.stdout, out.stdout[-400:]
