"""PTM M5 #1904, 2026-12-26. Synthetic full-description holds and sealed replay.

Invented archives, a memory Git double and synthetic release pins exercise the
#1902 adapter and driver. No live inputs, records or private examples are used.
"""

from collections import Counter
from copy import deepcopy
from dataclasses import replace
import io
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_m5_filtered_role_adapter as layout  # noqa: E402
from test_m5_filtered_role_audit import MATCH, SORT, answers, forbidden, make_case  # noqa: E402
from test_m5_filtered_role_adapter import adapter, cohort, d, digest, driver, pid, q  # noqa: E402

review = driver.review
ALIAS = b"Host-bound synthetic alias"
HIDDEN = b"PrivateSyntheticComment"
WITHHELD = {pid(i) for i in (10, 20, 101, 130, 133)}


def extra_description(case):
    key = case["visit"].protein_id
    raw = case["sources"][3][key]
    assert b"Amber test unit" in raw
    raw = raw.replace(b"Amber test unit", ALIAS)
    raw = raw.replace(b".\nDR   ", b" " + HIDDEN + b".\nDR   ", 1)
    assert HIDDEN in raw
    case["sources"][3][key] = raw
    return case


def eligible(*functions, **kwargs):
    case = extra_description(make_case(*functions, **kwargs))
    old = case["history"]
    case["history"] = replace(old, withholdable_pairs=old.authorized_pairs)
    return case


def test_full_description_only_has_no_identity_snapshot_or_display(monkeypatch):
    case = eligible(SORT)
    monkeypatch.setattr(q, "identity", forbidden)
    monkeypatch.setattr(review, "_snapshot", forbidden)
    monkeypatch.setattr(d, "coverage", forbidden)
    marker = review.build_packet(**case)
    assert isinstance(marker, review.Withheld)
    assert marker.entry_sha256 == digest(case["sources"][3][case["visit"].protein_id])
    assert marker.prior_proof_sha256 is None and marker.old_skip_reason is None
    shown = io.StringIO()
    with pytest.raises(ValueError, match="cannot be assessed"):
        review.review(marker, forbidden, shown)
    assert not shown.getvalue()
    # The same additional match must still stop the first control.
    case["history"] = replace(case["history"], withholdable_pairs=frozenset())
    with pytest.raises(ValueError, match="subject excluded"):
        review.build_packet(**case)


@pytest.mark.parametrize("change, message", [
    ("fragment", "historical subject excluded"), ("function", "historical subject excluded"),
    ("recname", "historical subject excluded"), ("missing", "missing FUNCTION"),
    ("scope", "not authorized"), ("skip", "inconsistent"), ("prior", "unaccounted"),
    ("manifest", "missing provenance"), ("source", "source hashes"), ("blob", "blob drift"),
    ("taxon", "out of scope"), ("selected", "outside review"), ("reserved", "reserved trait"),
])
def test_other_failures_remain_strict_even_with_additional_match(change, message):
    text = {"function": "A host-bound item.", "prior": MATCH}.get(change, SORT)
    case = eligible(text, flags="Fragment" if change == "fragment" else "")
    visit, history = case["visit"], case["history"]
    pair = visit.trait_id, visit.protein_id
    dat = case["sources"][3]
    if change == "recname":
        dat[pair[1]] = dat[pair[1]].replace(b"RecName: Full=", b"RecName: Full=Host-bound ")
    elif change == "missing":
        dat[pair[1]] = dat[pair[1]].replace(b"CC   -!- FUNCTION:", b"CC   -!- SUBUNIT:")
    elif change == "scope":
        case["history"] = replace(history, authorized_pairs=frozenset())
    elif change == "skip":
        case["history"] = replace(history, skips={pair: "ambiguous_or_indirect_role"})
    elif change == "manifest":
        case["history"] = replace(history, manifest_sha256="invalid")
    elif change == "source":
        case["source_sha256"]["dat"] = "invalid"
    elif change == "blob":
        case["record_bytes"] += b"\n"
    elif change == "taxon":
        case["sources"][2][pair[1]][0]["taxon"] = "NCBITaxon:0"
    elif change == "selected":
        case["history"] = replace(history, selected=frozenset({pair}))
    elif change == "reserved":
        case["history"] = replace(history, reservations=frozenset({pair}))
    with pytest.raises(ValueError, match=message):
        review.build_packet(**case)


@pytest.fixture(scope="module")
def mixed(tmp_path_factory):
    """Withhold two leads plus two prior role holds, a context hold, the earlier skip and the cap control."""
    work = tmp_path_factory.mktemp("mixed")
    git = layout.MemoryGit(work)

    def synthetic_case(*args, **kwargs):
        case = make_case(*args, **kwargs)
        return extra_description(case) if kwargs["pid"] in WITHHELD else case

    with pytest.MonkeyPatch.context() as patch:
        for module in (q, d, cohort):
            patch.setattr(module, "git", git)
        patch.setattr(d, "BASE", "d" * 40)
        patch.setattr(cohort, "DECISION", digest(b"synthetic historical decision"))
        patch.setattr(layout, "make_case", synthetic_case)
        links, selected, skips, scope = layout.make_join()
        data = layout.archives(work, git, patch, links, selected, skips)
        layout.reserve(work, git, patch, data[2])
        manifest = layout.freeze(work, git, patch, selected, skips, scope, *data)
        single = dict(revision=git.revision, tree=git.tree, code_sha256=adapter.code_hashes(),
                      manifest_sha256=manifest, stage="control",
                      scope={k: scope[k] for k in ("control", "terminal")})
        fixture = work, git, single, scope
        original = q.identity

        def guarded(key, sources):
            assert key not in WITHHELD, "unexpected identity inference"
            return original(key, sources)

        patch.setattr(q, "identity", guarded)
        first = layout.run(fixture, single, responses=answers("direct"))
        assert layout.run(fixture, single, saved=first) == first
        followup = layout.followup(fixture, first)
        shown = io.StringIO()
        replies = iter(answers("unclear") * 24)
        saved = adapter.execute(work, followup, driver._hash(scope), control=first,
                                reader=lambda: next(replies), display=shown)
        assert next(replies, None) is None
        yield fixture, first, followup, saved, shown.getvalue()


def replay(mixed, *, saved=None, human=None):
    (work, _, _, scope), first, release, raw, _ = mixed
    output = io.StringIO()
    result = adapter.execute(work, release, driver._hash(scope), control=first, human=human,
                             saved=raw if saved is None else saved, reader=forbidden, display=output)
    assert output.getvalue() == ""
    return result


def test_mixed_order_holds_history_and_byte_replay(mixed):
    (work, _, _, scope), first, _, raw, shown = mixed
    result, control = json.loads(raw), json.loads(first)
    assert replay(mixed) == raw
    audit = result["audit"]
    assert audit["pairs"] == 32 and audit["withheld"] == 7 and audit["assessed"] == 25
    assert audit["reviewer_kinds"] == {"ai": 25} and result["human_sha256"] is None
    assert result["status"] == audit["status"] == "provisional"
    assert result["promotions"] == audit["promotions"] == 0 and audit["cohort_action"] == "none"
    assert result["bindings"] == control["bindings"] and audit["historical_counts"] == control["audit"]["historical_counts"]
    assert control["audit"]["withheld"] == 0 and control["audit"]["assessed"] == 1
    assert shown.count("Provisional AI research assessment") == 24
    for token in (ALIAS, HIDDEN, *(key.encode() for key in WITHHELD)):
        assert token not in shown.encode()
    assert ALIAS not in raw and HIDDEN not in raw
    rows = audit["rows"]
    negatives = scope["role_holds"] + scope["context_holds"] + [scope["earlier_skip"], scope["outside_cap"]]
    assert [list(q.pair(row["original"])) for row in rows] == sorted(scope["leads"] + negatives)
    positions = [r["original"]["position"] for r in rows]
    assert positions == sorted(set(positions))
    by_key = {q.pair(row["original"]): row for row in rows}
    retained = result["retained_controls"]
    assert len(retained) == 8
    for key in negatives:
        row = by_key[tuple(key)]
        summary = next(h for h in retained if h["position"] == row["original"]["position"])
        assert summary["status"] == ("held" if "assessment" in row else "withheld")
        assert row["holds"]
    assert {h["position"] for h in retained} == {by_key[tuple(k)]["original"]["position"] for k in negatives}
    assert Counter(h["category"] for h in retained) == {
        "role_holds": 3, "context_holds": 3, "outside_cap": 1, "earlier_skip": 1}
    assert by_key[tuple(scope["control"])] == control["audit"]["rows"][0]
    cap = by_key[tuple(scope["outside_cap"])]
    assert cap["status"] == "withheld" and "assessment" not in cap
    assert "outside_stored_cap" in cap["holds"]
    assert {"position": cap["original"]["position"], "category": "outside_cap", "status": "withheld"} in retained
    skipped = by_key[tuple(scope["earlier_skip"])]
    assert skipped["original"]["disposition"] == "skipped"
    assert {"same_trait_selected_elsewhere", "no_unique_existing_example"} <= set(skipped["holds"])
    assert tuple(scope["later_selection"]) not in by_key and tuple(scope["terminal"]) not in by_key
    prior = json.loads((work / adapter.COHORT / "role-review.json").read_bytes())
    synthetic = extra_description(make_case(SORT))
    entry = synthetic["sources"][3][synthetic["visit"].protein_id]
    description = b"".join(line for line in entry.splitlines(keepends=True) if line.startswith(b"DE   "))
    for row in rows:
        old = row["original"]
        pos = str(old["position"])
        if old["protein_id"] not in WITHHELD:
            assert pos in result["packets"] and row["assessment"]["reviewer_kind"] == "ai"
            continue
        assert row["status"] == "withheld" and row["holds"][0] == driver.DESCRIPTION_HOLD
        assert "assessment" not in row and pos not in result["packets"] and "packet_sha256" not in row
        assert row["promotions"] == 0 and row["cohort_action"] == "none"
        assert not {"identity", "snapshot", "context", "membership", "reviewer_kind"} & row.keys()
        proof = row["provenance"]
        assert proof["description_sha256"] == digest(description)
        assert proof["manifest_sha256"] == result["bindings"]["manifest_sha256"]
        assert proof["source_sha256"] == result["bindings"]["source_sha256"]
        if old["protein_id"] in prior:
            decision = prior[old["protein_id"]]
            assert old["prior_decision"] == {"decision": "hold", "decision_sha256": driver._hash(decision)}
            assert proof["historical_proof_sha256"] == driver._hash(decision["proof"])
            assert proof["entry_sha256"] == decision["dat_row_sha256"]
            assert proof["original_sha256"] == driver._hash(dict(old, prior_decision=decision))
            assert adapter.ROLE_HOLD in row["holds"]


@pytest.mark.parametrize("change", ["omit", "swap", "duplicate", "proof", "hold", "source", "row",
                                    "assessment", "counts", "extra_packet", "negative", "code"])
def test_withheld_receipt_cannot_be_rewritten(mixed, change):
    doc = json.loads(mixed[3])
    audit = doc["audit"]
    rows = audit["rows"]
    i = next(i for i, row in enumerate(rows) if row.get("status") == "withheld")
    row = rows[i]
    if change == "omit":
        rows.pop(i)
    elif change == "swap":
        rows[i], rows[i + 1] = rows[i + 1], rows[i]
    elif change == "duplicate":
        rows[i + 1] = row
    elif change == "proof":
        assert len(row["provenance"]["description_sha256"]) == 64
        assert row["provenance"]["description_sha256"] != "0" * 64
        row["provenance"]["description_sha256"] = "0" * 64
    elif change == "hold":
        row["holds"].clear()
    elif change == "source":
        row["provenance"]["source_sha256"]["dat"] = "0" * 64
    elif change == "row":
        row["original"]["reason"] = "changed"
    elif change == "assessment":
        row["assessment"] = {"reviewer_kind": "ai"}
    elif change == "counts":
        audit["withheld"] -= 1
    elif change == "extra_packet":
        doc["packets"][str(row["original"]["position"])] = {}
    elif change == "negative":
        doc["retained_controls"].pop()
    elif change == "code":
        audit["code_sha256"].clear()
    with pytest.raises(ValueError, match="drift|differs"):
        replay(mixed, saved=q.serialized(doc))


@pytest.mark.parametrize("target", ["withheld", "control"])
@pytest.mark.parametrize("saved", [False, True])
def test_no_explicit_assessment_can_be_added_to_withheld_item(mixed, target, saved):
    (work, _, _, scope), first, release, raw, _ = mixed
    row, = json.loads(first)["audit"]["rows"]
    decision = dict(row["assessment"]["review"], reviewer_kind="human")
    if target == "withheld":
        row = next(r for r in json.loads(raw)["audit"]["rows"] if r.get("status") == "withheld")
    human = {str(row["original"]["position"]): {"kind": "explicit_human_decision", "review": decision}}
    with pytest.raises(ValueError, match="decision supplied for withheld" if target == "withheld" else "replay differs"):
        adapter.execute(work, release, driver._hash(scope), control=first, human=human,
                        reader=forbidden, display=io.StringIO(), saved=raw if saved else None)


@pytest.mark.parametrize("change", ["missing", "different", "code", "control", "scope"])
def test_resealed_first_control_is_mandatory(mixed, change, monkeypatch):
    (work, _, _, _), first, approved, _, _ = mixed
    release = deepcopy(approved)
    scope_hash = driver._hash(release["scope"])
    if change == "missing":
        first = None
    elif change == "different":
        first += b" "
    elif change == "code":
        original = json.loads(first)
        original["code_sha256"].clear()
        first = q.serialized(original)
        release["replayed_control_sha256"] = digest(first)
    elif change == "control":
        release["scope"]["control"] = release["scope"]["leads"][1]
        scope_hash = driver._hash(release["scope"])
    elif change == "scope":
        release["scope"]["context_holds"][0] = layout.pair(129, 180)
    if change not in ("code", "control"):
        monkeypatch.setattr(adapter, "reconstruct", forbidden)
    errors = {"control": "saved input drift", "code": "adapter replay differs", "scope": "independent roster"}
    with pytest.raises(ValueError, match=errors.get(change, "separate release")):
        adapter.execute(work, release, scope_hash, control=first, reader=forbidden, display=io.StringIO())


def test_wrapper_refuses_withheld_control_and_tampered_marker(mixed, monkeypatch):
    (work, _, single, _), _, _, _, _ = mixed
    marker = review.build_packet(**eligible(SORT))
    original = adapter.build_packet
    monkeypatch.setattr(adapter, "build_packet", lambda *_: marker)
    with pytest.raises(ValueError, match="control cannot be withheld"):
        adapter.execute(work, single, driver._hash(single["scope"]), reader=forbidden, display=io.StringIO())

    def drift(*args):
        item = original(*args)
        if isinstance(item, review.Withheld):
            return replace(item, manifest_sha256="0" * 64)
        return item

    monkeypatch.setattr(adapter, "build_packet", drift)
    with pytest.raises(ValueError, match="withheld provenance"):
        replay(mixed)


@pytest.mark.parametrize("field", ["description", "later", "wrapped", "entry_name", "trait_id", "protein_id"])
def test_sealed_packet_cannot_smuggle_excluded_text_to_prompt(field):
    packet = review.build_packet(**make_case(SORT, SORT))
    if field == "description":
        span = packet["context"]["description"]
        span["text"] = span["text"].replace("Amber test unit", ALIAS.decode())
        span["lines_sha256"] = digest(span["text"].encode())
    elif field in {"later", "wrapped"}:
        span = packet["context"]["functions"][-1]
        alias = ALIAS.decode() if field == "later" else "Host\nCC       bound synthetic alias"
        span["text"] = f"CC   -!- FUNCTION: {alias}.\n"
        span["end"] = span["start"] + len(span["text"].splitlines()) - 1
        span["lines_sha256"] = digest(span["text"].encode())
    else:
        packet[field] = ALIAS.decode()
    display = io.StringIO()
    with pytest.raises(ValueError, match="subject excluded"):
        review.review(packet, forbidden, display)
    assert display.getvalue() == ""


@pytest.mark.parametrize("field, text", [
    ("description", "DE   First\nDE  short\n"),
    ("functions", "CC   -!- FUNCTION: First\nCC  short\n"),
    ("functions", "CC   -!- FUNCTION: First\rCC       second\n"),
    ("functions", "CC   -!- FUNCTION: First\u2028CC       second\n"),
])
def test_no_unchecked_continuation_reaches_display(field, text):
    packet = review.build_packet(**make_case(SORT))
    span = packet["context"][field]
    if field == "functions":
        span = span[0]
    span.update(text=text, end=span["start"] + 1, lines_sha256=digest(text.encode()))
    display = io.StringIO()
    with pytest.raises(ValueError, match="field layout"):
        review.review(packet, forbidden, display)
    assert display.getvalue() == ""


def test_wrapped_hyphenated_marker(monkeypatch):
    import re

    monkeypatch.setattr(d, "EXCLUDE", re.compile("synthetic-marker"))
    assert review._excluded_span("DE   synthetic-\nDE      marker\n")
    assert review._excluded_span("CC   -!- FUNCTION: synthetic-\nCC       marker\n")


@pytest.mark.parametrize("field", ["description", "functions"])
@pytest.mark.parametrize("boundary", ["-", " "])
def test_blank_continuation_cannot_hide_a_wrapped_marker(monkeypatch, field, boundary):
    import re

    packet = review.build_packet(**make_case(SORT))
    monkeypatch.setattr(d, "EXCLUDE", re.compile("synthetic" + boundary + "marker"))
    span = packet["context"][field]
    initial, continuation = "DE   ", "DE   "
    if field == "functions":
        span = span[0]
        initial, continuation = "CC   -!- FUNCTION: ", "CC       "
    text = f"{initial}synthetic{boundary}\n{continuation} \n{continuation}marker\n"
    span.update(text=text, end=span["start"] + 2, lines_sha256=digest(text.encode()))
    display = io.StringIO()
    with pytest.raises(ValueError, match="subject excluded"):
        review.review(packet, forbidden, display)
    assert display.getvalue() == ""


def test_withheld_cap_control_still_requires_frozen_profile_evidence(mixed, monkeypatch):
    original = d.read_profiles

    def drift(*args):
        profiles, links = original(*args)
        profile = profiles[pid(133)][0]
        profile["traits"].pop()
        return profiles, links

    monkeypatch.setattr(d, "read_profiles", drift)
    with pytest.raises(ValueError, match="withheld historical cap evidence drift"):
        replay(mixed)


def test_mixed_cli_reads_only_sealed_inputs_and_replays_without_prompts(mixed, tmp_path, monkeypatch, capsys):
    (work, _, _, scope), first, release, saved, _ = mixed
    control_path = tmp_path / "first.json"
    release_path = tmp_path / "release.json"
    saved_path = tmp_path / "receipt.json"
    control_path.write_bytes(first)
    release_path.write_bytes(q.serialized(release))
    saved_path.write_bytes(saved)
    common = ["--work-root", str(work), "--control", str(control_path),
              "--release", str(release_path), "--release-sha256", driver._hash(release),
              "--scope-sha256", driver._hash(scope)]
    replies = iter(answers("unclear") * 24)
    monkeypatch.setattr("builtins.input", lambda: next(replies))
    assert adapter.main(["review", *common]) == saved
    shown = capsys.readouterr().err
    assert shown.count("Provisional AI research assessment") == 24 and next(replies, None) is None
    assert all(key not in shown for key in WITHHELD) and ALIAS.decode() not in shown and HIDDEN.decode() not in shown
    monkeypatch.setattr("builtins.input", forbidden)
    args = ["replay", *common, "--receipt", str(saved_path), "--receipt-sha256", digest(saved)]
    assert adapter.main(args) == saved and not capsys.readouterr().err
    with pytest.raises(ValueError, match="input digest"):
        adapter.main([*args[:-1], "0" * 64])
    with pytest.raises(ValueError, match="roster mismatch"):
        adapter.main(["review", *common[:-1], "0" * 64])
