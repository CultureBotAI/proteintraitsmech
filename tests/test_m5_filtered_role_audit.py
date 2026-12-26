"""PTM #1902, 2026-12-26. Synthetic prefix routing, scope and decision replay."""

from copy import deepcopy
from dataclasses import replace
import io
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_m5_filtered_role_review import MATCH, make_case  # noqa: E402
import m5_filtered_role_audit as driver  # noqa: E402
from m5_filtered_role_review import build_packet, digest, q  # noqa: E402

SORT = "The amber adaptor sorts labelled cargo. It packs the parcels into vesicular buds."
FUSE = "SNARE required to join the two model vesicle membranes during fusion."
COAT = "A curved scaffold builds the outer coat. This machinery pinches off coated carriers."
CARGO = "The labelled cargo rides inside a carrier. It is delivered to the blue chamber."
INDIRECT = "A change in acidity indirectly impairs vesicle fusion."
TENTATIVE = "The module might assist vesicular sorting. The evidence remains tentative."
NEGATIVE = "The module does not assemble the outer coat."
JOINT = "Two units are jointly necessary. The assay does not assign a step to either one."


def key(n):
    return f"CDD:cd{98000000+n}", f"UniProtKB:SYN{n:03d}"


def frozen(keys, *, skips=None, selected=(), excluded=None, previous=None):
    """Supply a deliberately shuffled mapping with the historical positions retained."""
    case = make_case(SORT)
    history = replace(case["history"], visits=dict(reversed(list(zip(keys, range(1, len(keys)+1))))),
                      authorized_pairs=frozenset(keys), selected=frozenset(selected), skips=skips or {})
    prefix = driver.from_history(history, case["visit"].revision, case["source_sha256"],
                                 excluded or {}, previous or {})
    return history, prefix


def control(prefix, pair):
    return {"prefix_sha256": digest(q.serialized(prefix)), "stage": "control", "control": list(pair)}


def loader(history, descriptions, opened, *, cap=()):
    def get(row):
        pair = row["trait_id"], row["protein_id"]
        opened.append(pair)
        case = make_case(*descriptions[pair], trait=pair[0], pid=pair[1],
                         preceding=q._MAX_CLASSIFICATIONS if pair in cap else 0)
        case["visit"] = replace(case["visit"], position=row["position"])
        return build_packet(**{**case, "history": history})
    return get


def answers(*stances):
    """Explicit test responses, independent of the IDs and the wording detector."""
    verdict = "direct" if set(stances) == {"direct"} else "hold"
    return ["other Only a label is given",
            *(stance + " Assessment of this synthetic block" for stance in stances),
            verdict + " Considered later qualifications and the subject of the action"]


def forbidden(*_):
    pytest.fail("unexpected prompt or data access")


@pytest.mark.parametrize("description,stance,cap", [
    (SORT, "direct", False), (FUSE, "direct", False), (COAT, "direct", False),
    (CARGO, "cargo", False), (INDIRECT, "indirect", False), (TENTATIVE, "tentative", False),
    (NEGATIVE, "negative", False), (JOINT, "joint_requirement", False), (COAT, "direct", True),
])
def test_unknown_keys_receive_full_review_without_wording_match(description, stance, cap):
    before, target, after, denied, accepted = [key(n) for n in range(5)]
    prior = {target[1]: {"decision": "hold", "reason": "Earlier review on another association"}}
    history, prefix = frozen([before, target, after, denied, accepted],
                             selected=[accepted], excluded={denied: "excluded_subject"}, previous=prior)
    original = deepcopy(prefix)
    # All unadjudicated misses enter the queue. Only the authorized target may be loaded.
    assert [row["position"] for row in driver.route(prefix)] == [1, 2, 3]
    opened, shown = [], io.StringIO()
    scope = control(prefix, target)
    load = loader(history, {target: (description,)}, opened, cap=[target] if cap else [])
    replies = iter(answers(stance))
    saved = driver.audit(prefix, scope, load, reader=lambda: next(replies), display=shown)
    assert opened == [target] and description in shown.getvalue()
    result = json.loads(saved)
    assert result["reviewer_kinds"] == {"ai": 1} and result["status"] == "provisional"
    assert result["promotions"] == 0 and result["cohort_action"] == "none"
    row, = result["rows"]
    assessment = row["assessment"]
    assert row["original"]["prior_decision"] == prior[target[1]]
    assert assessment["role_assessment"] == ("direct" if stance == "direct" else "hold")
    assert assessment["historical"]["proof"] is None and assessment["reviewer_kind"] == "ai"
    assert ("outside_stored_cap" in row["holds"]) == cap
    assert ("role_held" in row["holds"]) == (stance != "direct")
    assert driver.audit(prefix, scope, load, reader=forbidden, display=shown, saved=saved) == saved
    assert prefix == original


def test_later_function_caveat_blocks_a_direct_assessment():
    target = key(7)
    history, prefix = frozen([target])
    output = io.StringIO()
    replies = iter([*answers("direct", "indirect")[:-1], "direct First sentence alone"])
    with pytest.raises(ValueError, match="conflicting"):
        driver.audit(prefix, control(prefix, target), loader(history, {target: (SORT, INDIRECT)}, []),
                     reader=lambda: next(replies), display=output)
    assert SORT in output.getvalue() and INDIRECT in output.getvalue()


def test_early_stop_holds_and_unapproved_expansion_fail_before_loading():
    first, second, third = key(2), key(3), key(4)
    earlier = (second[0], "UniProtKB:AAA")
    _, prefix = frozen([first, earlier, second, third], skips={earlier: "already_strict"}, selected=[second])
    release = control(prefix, first)
    assert [r["position"] for r in driver.route(prefix)] == [1, 4]
    _, rejected = frozen([first], excluded={first: "fragment"})
    with pytest.raises(ValueError, match="outside reviewable exclusions"):
        driver.audit(rejected, control(rejected, first), forbidden, reader=forbidden, display=io.StringIO())
    for bad in (control(prefix, second), control(prefix, earlier), control(prefix, key(5)),
                {**release, "leads": [list(third)]}, {**release, "stage": "followup"},
                {**release, "prefix_sha256": "0"*64}):
        with pytest.raises(ValueError):
            driver.audit(prefix, bad, forbidden, reader=forbidden, display=io.StringIO())
    with pytest.raises(ValueError, match="early stop"):
        frozen([earlier, second], selected=[earlier])
    with pytest.raises(ValueError, match="order"):
        frozen([second, first])
    with pytest.raises(ValueError, match="inconsistent"):
        frozen([first], selected=[first], skips={first: "held"})
    prefix["rows"][1]["reason"] = "qualified_or_bound"
    with pytest.raises(ValueError, match="bind"):
        driver.audit(prefix, release, forbidden, reader=forbidden, display=io.StringIO())


def test_released_followup_replays_control_keeps_prior_skip_and_renders_in_original_order():
    # Fictitious shape of the permitted gate. Neither the driver nor the release gives role verdicts.
    leads = [(key(i)[0], key(i % 17)[1]) for i in range(24)]
    negatives = [key(i) for i in range(24, 32)]
    skipped = negatives[-1]
    later = (skipped[0], "UniProtKB:ZZZ")
    target = leads[4]
    reason = "ambiguous_or_indirect_role"
    prior = {skipped[1]: {"decision": "hold", "reason": "Two modules were jointly required"}}
    history, prefix = frozen([*leads, *negatives, later], skips={skipped: reason},
                             selected=[later], previous=prior)
    desc = {pair: (SORT,) for pair in leads}
    desc.update({pair: (CARGO,) for pair in negatives})
    desc[negatives[0]] = (SORT,)
    desc[skipped] = (MATCH, JOINT)
    shown, opened = io.StringIO(), []
    load = loader(history, desc, opened)
    scope = control(prefix, target)
    replies = iter(answers("direct"))
    first = driver.audit(prefix, scope, load, reader=lambda: next(replies), display=shown)
    assert opened == [target]
    assert driver.audit(prefix, scope, load, reader=forbidden, display=shown, saved=first) == first
    release = {**scope, "stage": "followup", "replayed_control_sha256": digest(first),
               "leads": list(map(list, reversed(leads))), "negatives": list(map(list, reversed(negatives)))}
    for bad in (first + b" ", None):
        with pytest.raises(ValueError, match="control receipt"):
            driver.audit(prefix, release, forbidden, reader=forbidden, display=shown, control=bad)
    for field in ("leads", "negatives"):
        with pytest.raises(ValueError, match="scope drift"):
            driver.audit(prefix, {**release, field: release[field][1:]}, forbidden,
                         reader=forbidden, display=shown, control=first)
        duplicate = [release[field][1], *release[field][1:]]
        with pytest.raises(ValueError, match="scope drift"):
            driver.audit(prefix, {**release, field: duplicate}, forbidden,
                         reader=forbidden, display=shown, control=first)
    swapped = [list(later), *release["negatives"][1:]]
    with pytest.raises(ValueError, match="outside reviewable exclusions"):
        driver.audit(prefix, {**release, "negatives": swapped}, forbidden,
                     reader=forbidden, display=shown, control=first)
    missing = [list((key(40)[0], target[1])) if tuple(k) == target else k for k in release["leads"]]
    with pytest.raises(ValueError, match="scope drift"):
        driver.audit(prefix, {**release, "leads": missing}, forbidden,
                     reader=forbidden, display=shown, control=first)
    tampered = q.serialized(dict(json.loads(first), promotions=1))
    opened.clear()
    with pytest.raises(ValueError, match="audit replay differs"):
        driver.audit(prefix, {**release, "replayed_control_sha256": digest(tampered)}, load,
                     reader=forbidden, display=shown, control=tampered)
    assert opened == [target]
    opened.clear()
    # A changed role response is permitted only for newly reviewed rows, never for the control.
    replies = iter(answers("direct")*24 + answers("cargo")*6 + answers("direct", "joint_requirement"))
    data = driver.audit(prefix, release, load, reader=lambda: next(replies), display=shown, control=first)
    assert next(replies, None) is None and len(opened) == 32 and opened[0] == target
    results = json.loads(data)
    assert results["pairs"] == 32 and results["promotions"] == 0
    assert [row["original"]["position"] for row in results["rows"]] == list(range(1, 33))
    assert results["rows"][4] == json.loads(first)["rows"][0]
    comparison = results["rows"][24]
    assert comparison["assessment"]["role_assessment"] == "direct"
    assert "comparison_control" in comparison["holds"]
    last = results["rows"][-1]
    assert last["original"]["prior_decision"] == prior[skipped[1]]
    assert {reason, "same_trait_selected_elsewhere", "role_held"} <= set(last["holds"])
    assert results["historical_counts"] == {"filtered": 31, "skipped": 1, "selected": 1}
    assert driver.audit(prefix, release, load, reader=forbidden, display=shown,
                        control=first, saved=data) == data
    # A decision for a later comparison must be checked before the first new prompt.
    decision = deepcopy(comparison["assessment"]["review"])
    decision.update(reviewer_kind="human")
    explicit = {"25": {"kind": "explicit_human_decision", "review": decision}}
    responses = iter(answers("direct")*23 + answers("cargo")*6 + answers("direct", "joint_requirement"))
    mixed = driver.audit(prefix, release, load, reader=lambda: next(responses), display=shown,
                         control=first, human=explicit)
    assert json.loads(mixed)["reviewer_kinds"] == {"ai": 31, "human": 1}
    assert driver.audit(prefix, release, load, reader=forbidden, display=shown,
                        control=first, human=explicit, saved=mixed) == mixed
    decision["packet_sha256"] = "0"*64
    with pytest.raises(ValueError, match="review binding mismatch"):
        driver.audit(prefix, release, load, reader=forbidden, display=shown, control=first, human=explicit)


def test_driver_cli_binds_provenance_and_refuses_extra_packets(tmp_path, monkeypatch):
    target = key(11)
    history, prefix = frozen([target, key(12)])
    scope = control(prefix, target)
    packet = loader(history, {target: (FUSE,)}, [])(prefix["rows"][0])

    def flags(name, obj):
        raw = q.serialized(obj)
        path = tmp_path / digest(raw)
        if not path.exists():
            path.write_bytes(raw)
        return ["--" + name, str(path), "--" + name + "-sha256", digest(raw)]

    base = flags("prefix", prefix) + flags("release", scope)
    args = base + flags("packets", {"1": packet})
    replies = iter(answers("direct"))
    monkeypatch.setattr("builtins.input", lambda: next(replies))
    ai = json.loads(driver.main(["review", *args]))
    monkeypatch.setattr("builtins.input", forbidden)
    assert driver.main(["replay", *args, *flags("receipt", ai)]) == q.serialized(ai)
    for bad in (None, [], {}, {"1": None}, {"1": False}, {"1": "invalid"}):
        with pytest.raises(ValueError, match="invalid explicit decision bundle"):
            driver.main(["review", *args, *flags("human", bad)])
        with pytest.raises(ValueError, match="invalid explicit decision bundle"):
            driver.main(["replay", *args, *flags("receipt", ai), *flags("human", bad)])
    with pytest.raises(ValueError, match="extra packets"):
        driver.main(["review", *base, *flags("packets", {"1": packet, "2": packet})])
    with pytest.raises(ValueError, match="provenance"):
        driver.main(["review", *base, *flags("packets", {"1": {**packet, "position": 2}})])
    # Supply a separate invented decision artifact, never an approval flag on the AI receipt.
    explicit = deepcopy(ai["rows"][0]["assessment"]["review"])
    explicit.update(reviewer_kind="human", judgment="hold", rationale="Additional evidence needed")
    human = flags("human", {"1": {"kind": "explicit_human_decision", "review": explicit}})
    imported = json.loads(driver.main(["review", *args, *human]))
    assert imported["reviewer_kinds"] == {"human": 1} and imported["promotions"] == 0
    assert imported["rows"][0]["assessment"]["role_assessment"] == "hold"
    replay = ["replay", *args, *flags("receipt", imported)]
    assert driver.main([*replay, *human]) == q.serialized(imported)
    with pytest.raises(ValueError, match="reviewer kind"):
        driver.main(replay)
    with pytest.raises(ValueError, match="replay differs"):
        driver.main(["replay", *args, *flags("receipt", {**ai, "promotions": 1})])
