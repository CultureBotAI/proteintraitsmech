"""A repair script's finder must be broader than its fixer (#462).

THE SHAPE, which this repo has now produced four times in five PRs
------------------------------------------------------------------
One regex, or one predicate, is used as BOTH the finder and the fixer. When it cannot
parse a case, the record is reported as *"nothing to do"* rather than *"needs fixing,
cannot"* — and the stranded counter that exists to catch exactly that is computed with the
same predicate, so it never fires. Then the acceptance test uses that predicate as its
oracle too, and the gate agrees with the miss.

#461 is the worked example: `\\([^)]*\\)` against `Outer Membrane Porin (Opr)` stopped at
the inner paren, 11 notes across 7 records were skipped, and the tool printed
`records repaired: 0` — a miss indistinguishable from a clean corpus.

WHAT THESE TESTS ARE, AND WHY THEY LOOK ODD
--------------------------------------------
Every one of them **injects damage the fixer cannot handle** and asserts the script says
so. They are not testing the repairs — the repairs have their own tests, and all of these
scripts report 0 to do against the corpus today. They are testing the *reporting of
failure*, which is the only part that was never exercised, because on real data it never
fires.

That is the whole point. A guard nobody has watched fire is a guard nobody knows works, and
in this repo three of them did not.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- repair_misattributed_snippets: a reworded snippet -----------------------------------

SNIPPETS = _load("repair_misattributed_snippets")


def _record(reference: str, snippet: str, subject="determinant", obj="resistance") -> str:
    """A record shaped exactly as `promote_family_drafts._dump` emits one, so the
    re-dump guard passes and the near-match branch is what decides the outcome."""
    block = yaml.safe_dump(
        {"causal_graphs": [{"graph_id": "resistance",
                            "edges": [{"subject": subject, "object": obj,
                                       "evidence": [{"reference": reference,
                                                     "snippet": snippet}]}]}]},
        sort_keys=False, allow_unicode=True, width=100, default_flow_style=False)
    return f"identifier: ARO:1\ncurator: edison-causal-graphs\n{block}license: CC0\n"


def _repair_entry():
    return next(r for r in SNIPPETS.REPAIRS if r["ref_from"] == "Pfam:PF04563")


def test_an_exact_snippet_is_repaired_normally():
    """The control. Without this, a test asserting STRANDED could pass on a script that
    strands everything."""
    rep = _repair_entry()
    out, reason, n, drifted = SNIPPETS.repair_record(_record(rep["ref_from"], rep["old"]))
    assert reason == "repaired" and n == 1 and drifted == {}, reason
    assert SNIPPETS._norm(rep["new"]) in SNIPPETS._norm(out)


def test_a_REWORDED_snippet_is_stranded_not_silently_skipped():
    """The defect. One word changed inside the quote -- which is what #423, #425 and #426
    were each about -- and the old code returned "no matching snippet", filing the record
    with the ones that need nothing."""
    rep = _repair_entry()
    drifted = rep["old"].replace("Prokaryotes contain", "Prokaryotic cells contain")
    assert drifted != rep["old"]
    out, reason, n, stranded = SNIPPETS.repair_record(_record(rep["ref_from"], drifted))
    assert out is None
    assert reason.startswith("STRANDED"), reason
    assert stranded == {"drifted": 1}, "a stranded item must be COUNTED, and by CAUSE"


def test_an_unrelated_snippet_on_the_same_reference_is_left_alone():
    """The false-positive guard. `ref_from` alone is far too broad -- plenty of evidence
    legitimately cites these references with other text -- so the near-matcher must key on
    the TEXT resembling `old`, not on the reference."""
    out, reason, n, stranded = SNIPPETS.repair_record(
        _record("Pfam:PF04563", "An entirely unrelated sentence about zinc coordination."))
    assert (out, n, stranded) == (None, 0, {})
    assert "STRANDED" not in reason, reason


def test_an_ALREADY_REPAIRED_snippet_is_not_reported_every_run():
    """`new` resembles `old` by construction, so a naive similarity test would strand every
    record this script has already fixed -- turning the count into noise."""
    rep = _repair_entry()
    out, reason, n, stranded = SNIPPETS.repair_record(_record(rep["ref_from"], rep["new"]))
    assert (out, n, stranded) == (None, 0, {})
    assert "STRANDED" not in reason, reason


def test_on_edge_still_narrows_the_near_matcher():
    """Two carO entries share a (reference, snippet) pair and differ only by `on_edge`. The
    broad finder must respect that or it will strand the sibling edge."""
    caro = [r for r in SNIPPETS.REPAIRS if r["ref_from"] == "ARO:3003808"]
    assert len(caro) >= 2 and all(r.get("on_edge") for r in caro)
    rep = caro[0]
    drifted = rep["old"].replace("transmembrane", "trans-membrane")
    # on the edge the entry names -> recognised
    edge = {"subject": rep["on_edge"][0], "object": rep["on_edge"][1]}
    assert SNIPPETS._near_match(edge, {"reference": rep["ref_from"], "snippet": drifted})
    # on an edge no entry names -> not this repair's business
    other = {"subject": "determinant", "object": "not-an-edge-any-entry-names"}
    assert SNIPPETS._near_match(other, {"reference": rep["ref_from"],
                                        "snippet": drifted}) is None


def test_caro_keeps_its_own_evidence():
    text = (SNIPPETS.ARO_DIR / "caro-aro3003808.yaml").read_text(encoding="utf-8")
    record = yaml.safe_load(text)
    own = {(edge["subject"], edge["object"])
           for graph in record["causal_graphs"] for edge in graph["edges"]
           for ev in edge["evidence"] if ev["reference"] == record["identifier"]}
    assert {("determinant", "resistance"), ("determinant", "influx")} <= own
    out, _, count, cannot = SNIPPETS.repair_record(text)
    assert (out, count, cannot) == (None, 0, {})


@pytest.mark.parametrize("target", ["resistance", "influx"])
def test_caro_example_only_applies_to_other_records(target):
    rep = next(r for r in SNIPPETS.REPAIRS if r.get("on_edge") == ("determinant", target))
    other = _record(rep["ref_from"], rep["old"], obj=target)
    out, _, count, cannot = SNIPPETS.repair_record(other)
    assert (count, cannot) == (1, {})
    item = yaml.safe_load(out)["causal_graphs"][0]["edges"][0]["evidence"][0]
    assert item["reference"] == rep["ref_to"]
    assert item["snippet"] == rep["new"]

    drift = _record(rep["ref_from"], rep["old"] + " Extra.", obj=target)
    assert SNIPPETS.repair_record(drift)[3] == {"drifted": 1}
    own = drift.replace("identifier: ARO:1", f'identifier: "{rep["ref_from"]}"')
    out, _, count, cannot = SNIPPETS.repair_record(own)
    assert (out, count, cannot) == (None, 0, {})


def test_the_corpus_has_no_stranded_snippets_today():
    """The claim in the module comment, asserted rather than asserted-in-prose. If this
    breaks, a snippet drifted and the repair table no longer covers it."""
    aro = REPO / "data" / "traits" / "function" / "resistance" / "aro"
    if not aro.is_dir():
        pytest.skip("ARO records absent")
    # Prefiltered on the table's own `ref_from` literals -- EXACTLY `_near_match`'s first
    # filter, so this narrows nothing it would have found. Without it the test re-dumps
    # 7,211 records to answer a question about three strings, and was the slowest test in
    # the repo at 139s.
    refs = {r["ref_from"] for r in SNIPPETS.REPAIRS}
    stranded, proposed, examined = [], [], 0
    for path in sorted(aro.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        if not any(ref in text for ref in refs):
            continue
        examined += 1
        out, reason, count, cannot = SNIPPETS.repair_record(text)
        if out is not None or count:
            proposed.append((path.name, count))
        if cannot:
            stranded.append((path.name, reason))
    # #418/#469: a sweep that examined nothing must not certify a clean corpus.
    assert examined, f"no record under {aro} cites any of {sorted(refs)}"
    assert not stranded, stranded[:5]
    assert not proposed, proposed[:5]


# --- repair_pfam_interpro_xrefs: an xref shape the rewrite cannot parse -------------------

XREFS = _load("repair_pfam_interpro_xrefs")

_PFAM = """identifier: Pfam:PF00001
mapped_xrefs:
- object: InterPro:IPR000001
  mapping_source: pfam2interpro
license: CC0
"""


def test_a_parseable_xref_is_repointed_normally():
    """The control again."""
    out, reason = XREFS.repair_text(_PFAM, "IPR999999")
    assert reason == "repaired" and "InterPro:IPR999999" in out


def test_an_xref_the_rewrite_cannot_parse_is_stranded():
    """The keys REORDERED -- `mapping_source` before `object` -- which is schema-legal, is
    not the shape any seeder emits today, and which `XREF` cannot match. The old code
    returned "no pfam2interpro InterPro xref": the same answer as a record that has none."""
    reordered = """identifier: Pfam:PF00001
mapped_xrefs:
- mapping_source: pfam2interpro
  object: InterPro:IPR000001
license: CC0
"""
    out, reason = XREFS.repair_text(reordered, "IPR999999")
    assert out is None
    assert reason.startswith("STRANDED"), reason


def test_a_record_with_genuinely_no_pfam2interpro_xref_is_not_stranded():
    """The distinction the whole change is about: 'none' and 'unreadable' must not give the
    same answer, and 'none' must stay quiet."""
    clean = """identifier: Pfam:PF00001
mapped_xrefs:
- object: GO:0005515
  mapping_source: pfam2go
license: CC0
"""
    out, reason = XREFS.repair_text(clean, "IPR999999")
    assert out is None and "STRANDED" not in reason, reason


def test_the_corpus_has_no_stranded_xrefs_today():
    traits = REPO / "data" / "traits"
    if not traits.is_dir():
        pytest.skip("records absent")
    bad = []
    for path in traits.rglob("*.yaml"):
        if "/pfam/" not in str(path):
            continue
        text = path.read_text(encoding="utf-8")
        if "pfam2interpro" not in text:
            continue
        if len(XREFS.LOOSE.findall(text)) > len(list(XREFS.XREF.finditer(text))):
            bad.append(path.name)
    assert not bad, bad[:5]


# --- repair_interpro_abstracts: a definition that wraps across lines ----------------------

ABSTRACTS = _load("repair_interpro_abstracts")


def test_the_multiline_detector_sees_a_wrapped_definition():
    """`_DEF` captures the first line of a folded scalar, so every comparison downstream is
    against a fragment and the record is skipped as "unchanged" -- a miss shaped exactly
    like nothing to do."""
    wrapped = ("identifier: InterPro:IPR000001\ndefinition: >-\n"
               "  first line of the abstract\n  second line of it\n"
               "definition_source: InterPro\nlicense: CC0\n")
    assert ABSTRACTS._DEF_MULTILINE.search(wrapped)
    # and the fragment `_DEF` would have compared with, which is the actual defect
    assert ABSTRACTS._DEF.search(wrapped).group(1) == "first line of the abstract"


def test_the_multiline_detector_leaves_a_one_line_definition_alone():
    """A flat definition should reach the single-line comparison."""
    flat = ("identifier: InterPro:IPR000001\ndefinition: >-\n"
            "  the whole abstract on one line\n"
            "definition_source: InterPro\nlicense: CC0\n")
    assert ABSTRACTS._DEF_MULTILINE.search(flat) is None


def test_no_targeted_record_wraps_today():
    """Check the current emitter layout for records citing InterPro."""
    traits = REPO / "data" / "traits"
    if not traits.is_dir():
        pytest.skip("records absent")
    bad, examined = [], 0
    for path in traits.rglob("*.yaml"):
        text = path.read_text(encoding="utf-8")
        # cheap substring before the two regexes; 101s -> seconds
        if "InterPro" not in text:
            continue
        sm = ABSTRACTS._SRC.search(text)
        if not sm or "InterPro" not in sm.group(1):
            continue
        examined += 1
        if ABSTRACTS._DEF_MULTILINE.search(text):
            bad.append(path.name)
    assert examined > 1_000, f"expected more than 1,000 InterPro-sourced records, saw {examined}"
    assert not bad, bad[:5]


# --- the CLI, which is where the first version of this PR threw the answer away ----------

def _two_edge_record(snippets: list[tuple[str, str]]) -> str:
    """One record, one graph, one evidence item per (reference, snippet)."""
    edges = [{"subject": "determinant", "object": "resistance",
              "evidence": [{"reference": ref, "snippet": snip}]} for ref, snip in snippets]
    block = yaml.safe_dump({"causal_graphs": [{"graph_id": "resistance", "edges": edges}]},
                           sort_keys=False, allow_unicode=True, width=100,
                           default_flow_style=False)
    return f"identifier: ARO:1\ncurator: edison-causal-graphs\n{block}license: CC0\n"


def test_a_record_with_BOTH_an_exact_and_a_drifted_snippet_is_still_repaired():
    """The regression the first version of this PR introduced: the strand branch returned
    before the repair loop, so one drifted snippet suppressed a repair that worked on main.
    A fix for silent misses that created a silent miss."""
    rep = _repair_entry()
    drifted = rep["old"].replace("Prokaryotes contain", "Prokaryotic cells contain")
    text = _two_edge_record([(rep["ref_from"], rep["old"]), (rep["ref_from"], drifted)])
    out, reason, n, stranded = SNIPPETS.repair_record(text)
    assert out is not None, "the exactly-repairable snippet was lost"
    assert n == 1 and stranded == {"drifted": 1}, (n, stranded)
    assert SNIPPETS._norm(rep["new"]) in SNIPPETS._norm(out)


def _run_main(path, monkeypatch) -> int:
    """Drive `main()` with the verbatim pre-flight stubbed out.

    STUBBED, NOT SKIPPED. `check_repairs` resolves every replacement against
    `data/raw/aro/aro.obo`, which is gitignored, so a `skipif` would make these two the
    only tests of `main()` -- the layer the review found broken -- and they would run
    nowhere but a developer machine. That is #469 exactly, and it is what let this defect
    reach a PR in the first place.

    The pre-flight has its own coverage in `test_promoter_extra_edges.py`; what is under
    test here is whether a stranded record survives the trip to stdout and the exit code.
    """
    monkeypatch.setattr(SNIPPETS, "check_repairs", lambda *a, **k: [])
    monkeypatch.setattr(SNIPPETS, "_resolve_sources", lambda *a, **k: ({}, {}))
    monkeypatch.setattr(sys, "argv",
                        ["repair_misattributed_snippets.py", "--path", str(path)])
    return SNIPPETS.main()


def test_the_CLI_actually_reports_a_stranded_record(tmp_path, capsys, monkeypatch):
    """`main()` decided control flow with `reason.startswith(...)`, so the STRANDED reason
    -- added in this very PR -- was computed, formatted, and dropped on the floor. The unit
    test above passed; the tool printed nothing and exited 0.

    This drives `main()`, because that is the layer that was wrong."""
    rep = _repair_entry()
    drifted = rep["old"].replace("Prokaryotes contain", "Prokaryotic cells contain")
    (tmp_path / "drifted.yaml").write_text(_record(rep["ref_from"], drifted),
                                           encoding="utf-8")
    rc = _run_main(tmp_path, monkeypatch)
    out = capsys.readouterr().out
    assert "STRANDED" in out, out
    assert rc == 1, f"a stranded record must not exit 0\n{out}"


def test_the_CLI_exits_0_and_says_nothing_when_there_is_nothing_to_do(
        tmp_path, capsys, monkeypatch):
    """The control: a guard that fires on everything is not a guard."""
    (tmp_path / "clean.yaml").write_text(
        _record("Pfam:PF04563", "An unrelated sentence about zinc."), encoding="utf-8")
    rc = _run_main(tmp_path, monkeypatch)
    out = capsys.readouterr().out
    assert rc == 0 and "STRANDED" not in out, out


# --- the gate, not just the repair (the review's finding 3) ------------------------------

AUDIT = _load("audit_pfam_interpro")


def test_the_gate_and_the_repair_share_one_detector():
    """`repair-pfam-interpro` runs only after this audit FAILS. Giving the repair a broad
    detector and leaving the gate narrow fixes the half nobody runs."""
    assert AUDIT.LOOSE.pattern == XREFS.LOOSE.pattern


@pytest.mark.parametrize("shape", [
    "  mapping_source: pfam2interpro\n",
    '  mapping_source: "pfam2interpro"\n',
    "  mapping_source: 'pfam2interpro'\n",
    "- mapping_source: pfam2interpro\n",
    "- {object: InterPro:IPR1, mapping_source: pfam2interpro}\n",
    "  mapping_source: pfam2interpro\r\n",
])
def test_the_loose_detector_sees_every_layout_a_dumper_can_emit(shape):
    """It has been too narrow twice. Quoted values, flow mappings and CRLF are all things a
    routine dumper setting produces."""
    assert XREFS.LOOSE.search(shape), shape


def test_the_loose_detector_does_not_fire_on_PROSE_mentioning_pfam2interpro():
    """29,053 records say 'via pfam2interpro' inside definition_source. A detector matching
    the bare token strands the entire corpus -- which the first widening of it did."""
    prose = ('definition_source: "InterPro:IPR009361 abstract (Pfam PF06248 maps to this '
             'entry via pfam2interpro)"\n')
    assert not XREFS.LOOSE.search(prose)


def test_an_UNPARSEABLE_block_is_stranded_not_skipped():
    """The strongest possible "I cannot read this", and it was the one reason still routed
    to silence -- in the function rewritten to stop doing that. Its `# pragma: no cover` is
    why nobody looked."""
    broken = ("identifier: ARO:1\ncurator: edison-causal-graphs\n"
              'causal_graphs:\n- graph_id: "unbalanced\n  edges: []\nlicense: CC0\n')
    out, reason, n, cannot = SNIPPETS.repair_record(broken)
    assert out is None and cannot == {"unreadable": 1}, (reason, cannot)


def test_a_record_that_is_BOTH_handformatted_and_drifted_is_counted_once_per_cause():
    """It was appended to the report twice, as two identical-looking `1 snippet(s)` lines
    that meant different things."""
    rep = _repair_entry()
    drifted = rep["old"].replace("Prokaryotes contain", "Prokaryotic cells contain")
    text = _two_edge_record([(rep["ref_from"], rep["old"]), (rep["ref_from"], drifted)])
    text = text.replace("  edges:\n", "  edges:  # note\n")   # defeats the re-dump guard
    out, reason, n, cannot = SNIPPETS.repair_record(text)
    assert out is None
    assert cannot == {"unwrappable": 1, "drifted": 1}, cannot


def test_the_FAIL_summary_names_each_records_own_cause(tmp_path, capsys, monkeypatch):
    """Every entry used to be explained as "re-dumping their block would change more than
    line wrapping" -- false for a drift-stranded record, whose block re-dumps perfectly and
    whose QUOTE moved. The curator was sent to look for a problem that does not exist."""
    rep = _repair_entry()
    drifted = rep["old"].replace("Prokaryotes contain", "Prokaryotic cells contain")
    (tmp_path / "drift.yaml").write_text(_record(rep["ref_from"], drifted), encoding="utf-8")
    rc = _run_main(tmp_path, monkeypatch)
    out = capsys.readouterr().out
    assert rc == 1
    assert "drift.yaml: 1 drifted" in out, out
    assert "re-dumping their block" not in out, "still blames the wrong cause"


def test_the_CLI_reports_an_unreadable_record_too(tmp_path, capsys, monkeypatch):
    """main() must not enumerate the causes it knows about. Keying on `cannot["drifted"]`
    instead of on the map put `unreadable` straight back into silence -- and the
    repair_record-level test still passed, because the defect is in the reporting layer.
    That is this PR's headline shape for the third time; it needs a CLI test, not a
    stronger unit test."""
    (tmp_path / "broken.yaml").write_text(
        "identifier: ARO:1\ncurator: edison-causal-graphs\n"
        'causal_graphs:\n- graph_id: "unbalanced\n  edges: []\nlicense: CC0\n',
        encoding="utf-8")
    rc = _run_main(tmp_path, monkeypatch)
    out = capsys.readouterr().out
    assert rc == 1, out
    assert "broken.yaml: 1 unreadable" in out, out


def test_the_CLI_lists_a_two_cause_record_exactly_once(tmp_path, capsys, monkeypatch):
    """It was appended twice -- once per cause -- as two identical `1 snippet(s)` lines
    meaning different things, inflating the count in a tool whose thesis is the count."""
    rep = _repair_entry()
    drifted = rep["old"].replace("Prokaryotes contain", "Prokaryotic cells contain")
    text = _two_edge_record([(rep["ref_from"], rep["old"]), (rep["ref_from"], drifted)])
    (tmp_path / "both.yaml").write_text(text.replace("  edges:\n", "  edges:  # note\n"),
                                        encoding="utf-8")
    rc = _run_main(tmp_path, monkeypatch)
    out = capsys.readouterr().out
    assert rc == 1
    # counted on the SUMMARY lines only -- the running "  STRANDED both.yaml: ..." log
    # line is a different thing and legitimately also mentions the file
    summary = [ln for ln in out.splitlines() if ln.strip().startswith("both.yaml:")]
    assert len(summary) == 1, out
    assert "FAIL: 1 record(s)" in out, out
    # and that one line names BOTH causes rather than picking one
    assert summary[0].strip() == "both.yaml: 1 drifted, 1 unwrappable", summary


_RAW_ABSTRACT = 'Alpha <db_xref db="PFAM" dbkey="PF12345"/> beta.'


def _abstract_record(body, style=">-", source="InterPro", identifier="InterPro:IPR000001"):
    lines = "\n".join("  " + line for line in body.splitlines())
    return (f"identifier: {identifier}\ndefinition: {style}\n{lines}\n"
            f"definition_source: {source}\nlicense: CC0\n")


def _abstract_sweep(path, monkeypatch, capsys, *options):
    monkeypatch.setattr(ABSTRACTS, "interpro_abstracts", lambda: {"IPR000001": _RAW_ABSTRACT})
    monkeypatch.setattr(sys, "argv", ["repair_interpro_abstracts.py", str(path), *options])
    before = {p: p.read_bytes() for p in path.glob("*.yaml")}
    rc = ABSTRACTS.main()
    assert {p: p.read_bytes() for p in path.glob("*.yaml")} == before
    return rc, capsys.readouterr().out


def test_abstract_limit_distinguishes_partial_stranded_and_complete(tmp_path, monkeypatch, capsys):
    first, last = tmp_path / "a.yaml", tmp_path / "b.yaml"
    first.write_text(_abstract_record("Alpha beta."))
    last.write_text(_abstract_record("Alpha\nbeta."))
    rc, report = _abstract_sweep(tmp_path, monkeypatch, capsys, "--limit", "1")
    assert rc == 2 and "PARTIAL" in report and "unscanned" in report
    assert "STRANDED" not in report
    rc, report = _abstract_sweep(tmp_path, monkeypatch, capsys)
    assert rc == 1 and "STRANDED b.yaml" in report and "PARTIAL" not in report
    first.write_text(_abstract_record(ABSTRACTS.clean_abstract(_RAW_ABSTRACT)))
    last.write_text(_abstract_record("Alpha beta."))
    for options in ((), ("--limit", "1")):
        rc, report = _abstract_sweep(tmp_path, monkeypatch, capsys, *options)
        assert rc == 0 and "PARTIAL" not in report and "would repair: 1" in report


def test_only_eligible_wrapped_abstracts_are_stranded(tmp_path, monkeypatch, capsys):
    examples = {
        "curator": _abstract_record("Alpha\nbeta.", source="Curator"),
        "edited": _abstract_record("Alpha\ncurator edit."),
        "unmatched": _abstract_record("Alpha\nbeta.", identifier="InterPro:IPR000002"),
        "current": _abstract_record("Alpha Pfam:PF12345\nbeta."),
        "eligible": _abstract_record("Alpha\nbeta.", source="InterPro:IPR000001 abstract",
                                     identifier="Pfam:PF12345"),
    }
    for name, text in examples.items():
        (tmp_path / f"{name}.yaml").write_text(text)
    rc, report = _abstract_sweep(tmp_path, monkeypatch, capsys, "--apply")
    assert rc == 1
    lines = [line for line in report.splitlines() if "STRANDED" in line]
    assert len(lines) == 1 and "eligible.yaml" in lines[0], report
    (tmp_path / "eligible.yaml").write_text(_abstract_record("Different\nrelease."))
    rc, report = _abstract_sweep(tmp_path, monkeypatch, capsys, "--apply")
    assert rc == 0 and "STRANDED" not in report


@pytest.mark.parametrize("style", [">", ">-", ">+", "|", "|-", "|+"])
@pytest.mark.parametrize("eof", ["", "\n"])
def test_wrapped_block_styles_are_reported_without_writing(tmp_path, monkeypatch, capsys, style, eof):
    record = tmp_path / "wrapped.yaml"
    header = f"identifier: InterPro:IPR000001\ndefinition_source: InterPro\ndefinition: {style}\n"
    record.write_text(header + "  Alpha\n  beta." + eof)
    rc, report = _abstract_sweep(tmp_path, monkeypatch, capsys, "--apply")
    assert rc == 1 and "STRANDED wrapped.yaml" in report

    record.write_text(header + "  Alpha\n  hand-edited." + eof)
    rc, report = _abstract_sweep(tmp_path, monkeypatch, capsys, "--apply")
    assert rc == 0 and "STRANDED" not in report
    assert not ABSTRACTS._DEF_MULTILINE.search(header + "  Alpha beta." + eof)


@pytest.mark.parametrize("shape", ["prefix", "middle"])
def test_one_long_omission_is_reported_on_its_own_edge(monkeypatch, shape):
    if shape == "prefix":
        old = " ".join(f"word{i:02}" for i in range(16))[:101]
        excerpt = old[:60]
        assert (len(excerpt), len(old)) == (60, 101)
    else:
        first = "The violet counter stopped at eleven."
        middle = " ".join(f"marker{i}" for i in range(25)) + "."
        last = "The amber counter moved two positions."
        old = f"{first} {middle} {last}"
        excerpt = f"{first} {last}"
    assert SNIPPETS.difflib.SequenceMatcher(None, excerpt, old).ratio() < SNIPPETS._NEAR
    rep = {"ref_from": "TEST:1", "ref_to": "TEST:2", "old": old,
           "new": "The second tally was accepted.", "on_edge": ("determinant", "resistance")}
    monkeypatch.setattr(SNIPPETS, "REPAIRS", [rep])
    text = _record("TEST:1", excerpt.replace(" ", "  "))
    out, _, n, stranded = SNIPPETS.repair_record(text)
    assert (out, n, stranded) == (None, 0, {"drifted": 1})
    for control in (_record("TEST:2", excerpt), _record("TEST:1", excerpt, obj="other"),
                    _record("TEST:1", rep["new"]), _record("TEST:1", "Unrelated ledger entry."),
                    _record("TEST:1", old[:8])):
        assert SNIPPETS.repair_record(control)[3] == {}
    # The same excerpt can legitimately occur in the corrected text on the same source.
    rep.update(ref_to="TEST:1", new=f"The accepted tally reads: {excerpt}")
    assert SNIPPETS.repair_record(text)[3] == {}


@pytest.mark.parametrize("problems", [["synthetic quote missing from source"], []], ids=["refuse", "allow"])
def test_verbatim_preflight_controls_writes(tmp_path, monkeypatch, capsys, problems):
    from unittest.mock import Mock

    rep = {"ref_from": "TEST:from", "ref_to": "TEST:to", "old": "First tally.", "new": "Final tally."}
    record = tmp_path / "tally.yaml"
    original = _record(rep["ref_from"], rep["old"])
    record.write_text(original, encoding="utf-8")
    sources = ({"TEST:from": "first"}, {"TEST:to": "last"})
    check = Mock(return_value=problems)
    repair = Mock(wraps=SNIPPETS.repair_record)
    monkeypatch.setattr(SNIPPETS, "REPAIRS", [rep])
    monkeypatch.setattr(SNIPPETS, "_resolve_sources", lambda: sources)
    monkeypatch.setattr(SNIPPETS, "check_repairs", check)
    monkeypatch.setattr(SNIPPETS, "repair_record", repair)
    monkeypatch.setattr(sys, "argv", ["repair", "--apply", "--path", str(tmp_path)])

    rc = SNIPPETS.main()
    check.assert_called_once_with(*sources)
    output = capsys.readouterr().out
    if problems:
        assert rc == 1 and "REFUSING" in output and problems[0] in output
        repair.assert_not_called()
        assert record.read_bytes() == original.encode("utf-8")
    else:
        assert rc == 0 and "REFUSING" not in output
        repair.assert_called_once_with(original)
        assert record.read_text(encoding="utf-8") == _record(rep["ref_to"], rep["new"])


def test_repair_notes_do_not_repeat_the_two_unverified_population_claims():
    assert "12,581 evidence items" not in SNIPPETS._near_match.__doc__
    comments = " ".join(line.lstrip("# ") for line in
                        pathlib.Path(ABSTRACTS.__file__).read_text().splitlines()
                        if line.lstrip().startswith("#"))
    assert "every wrapped definition in the corpus" not in comments


def test_abstract_repair_refuses_ambiguous_scalar(tmp_path, monkeypatch, capsys):
    path = tmp_path / "duplicated.yaml"
    path.write_text(_abstract_record("Alpha beta.") + '"definition": Reviewer edit.\n')
    for flags in ([], ["--apply"]):
        rc, report = _abstract_sweep(tmp_path, monkeypatch, capsys, *flags)
        assert rc == 1 and "STRANDED duplicated.yaml" in report


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_abstract_repair_changes_only_the_definition(tmp_path, monkeypatch, newline):
    path = tmp_path / "record.yaml"
    text = _abstract_record("Alpha beta.") + 'label: "Alpha beta."\n'
    path.write_bytes(text.replace("\n", newline).encode())
    monkeypatch.setattr(ABSTRACTS, "interpro_abstracts", lambda: {"IPR000001": _RAW_ABSTRACT})
    monkeypatch.setattr(sys, "argv", ["repair_interpro_abstracts.py", str(tmp_path), "--apply"])
    assert ABSTRACTS.main() == 0
    expected = text.replace("Alpha beta.", ABSTRACTS.clean_abstract(_RAW_ABSTRACT), 1)
    assert path.read_bytes() == expected.replace("\n", newline).encode()


@pytest.mark.parametrize("style", [">", ">+", "|", "|-", "|+", ">- # folded", "|2-"])
def test_eligible_single_line_outside_writer_layout_is_reported(tmp_path, monkeypatch, capsys, style):
    path = tmp_path / "other.yaml"
    path.write_text(_abstract_record("Alpha beta.", style))
    rc, report = _abstract_sweep(tmp_path, monkeypatch, capsys, "--apply")
    assert rc == 1 and "STRANDED other.yaml" in report
    path.write_text(_abstract_record("Curator text.", style))
    rc, report = _abstract_sweep(tmp_path, monkeypatch, capsys)
    assert rc == 0 and "STRANDED" not in report
