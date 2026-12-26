"""PTM M5 #1902 and #1904, 2026-12-26. Ordered, read-only review of frozen yeast exclusions.

The caller verifies the prefix and release with the coordinator. The prefix
contains ordered visit metadata, prior decisions, reservations and source
digests, never sequence data. route() partitions it without inspecting text.
audit() asks the packet loader for authorized visits only. The loader can
call m5_filtered_role_review.build_packet on verified in-memory sources.

The adapter alone rebuilds withheld rows from full descriptions. They have
separate holds, no prompt, assessment or identity result, and remain in order.
The standalone packet CLI cannot introduce a withholding marker via JSON.

For the CLI, supply sealed canonical JSON via --prefix, --release and --packets
and their respective --*-sha256 arguments. Packets are keyed by decimal visit
position. The release binds the prefix digest, stage and exact control pair.
Only a separately released followup can include leads and explicit negatives.
It requires the independently replayed control receipt. The optional --human
input maps visit positions to independently supplied explicit decision objects.
Review writes provisional JSON to stdout. Replay requires the original receipt
and digest and rechecks every decision without prompting. Store files privately.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

import m5_filtered_role_review as review
from m5_filtered_role_review import check, digest, q


def _pair(row):
    return row["trait_id"], row["protein_id"]


def _key(value):
    check(isinstance(value, list) and len(value) == 2
          and all(isinstance(x, str) and x for x in value), "invalid scope key")
    return tuple(value)


def _hash(obj):
    return digest(q.serialized(obj))


def _code():
    return {p.name: digest(p.read_bytes()) for p in
            (Path(__file__), Path(review.__file__), Path(review.historical.__file__))}


def from_history(history, revision, source_sha256, excluded, prior_decisions):
    """Reconstruct metadata without reselecting a carrier or querying an unapproved entry.

    Pass the verified historical visits and hard exclusions keyed by pair,
    and the existing decision ledger keyed by protein. Residual visits are
    role misses. Confirm this against the archived predicates at review time.
    """
    selected, skips, hard = history.selected, set(history.skips), set(excluded)
    check(not (selected & skips or selected & hard or skips & hard)
          and (selected | skips | hard) <= history.visits.keys(), "inconsistent prior decisions")
    rows = []
    for (trait, pid), position in sorted(history.visits.items(), key=lambda item: item[1]):
        key = trait, pid
        if key in selected:
            state, reason = "selected", ""
        elif key in skips:
            state, reason = "skipped", history.skips[key]
        elif key in hard:
            state, reason = "excluded", excluded[key]
        else:
            state, reason = "filtered", "no_affirmative_housekeeping_role"
        rows.append({"position": position, "trait_id": trait, "protein_id": pid,
                     "disposition": state, "reason": reason, "prior_decision": prior_decisions.get(pid)})
    prefix = {"rows": rows, "reservations": [list(p) for p in sorted(history.reservations)],
              "manifest_sha256": history.manifest_sha256, "source_sha256": dict(source_sha256),
              "revision": revision, "counts": dict(Counter(r["disposition"] for r in rows))}
    route(prefix)
    return prefix


def route(prefix):
    """Walk the archived visits once. Keep holds and early stops, independent of wording."""
    reserved = {_key(pair) for pair in prefix["reservations"]}
    traits = {trait for trait, _ in reserved}
    check(len(traits) == len(reserved) == len(prefix["reservations"]), "duplicate reservation")
    seen, completed, queue = set(), set(), []
    counts = Counter()
    last = None
    for index, row in enumerate(prefix["rows"], 1):
        key = _pair(row)
        trait, _ = key
        check(q.equal_json(row["position"], index) and (last is None or last < key)
              and key not in seen, "prefix order or duplicate drift")
        check(trait not in traits and trait not in completed, "reserved trait or past early stop")
        seen.add(key)
        last = key
        state = row["disposition"]
        check(state in {"selected", "skipped", "filtered", "excluded"}, "unknown disposition")
        check("prior_decision" in row and (state == "selected" or row["reason"].strip()),
              "missing prior decision field or reason")
        counts[state] += 1
        if state == "selected":
            completed.add(trait)
        elif state == "skipped":
            review.validate_skip(row["reason"])
        elif state == "filtered":
            check(row["reason"] == "no_affirmative_housekeeping_role", "unexpected filter reason")
            # The historical miss is evidence about the filter, never a reason to suppress review.
            queue.append(row)
    check(seen and q.equal_json(dict(counts), prefix["counts"]), "prefix accounting drift")
    return queue


def _scope(prefix, release, control):
    queue = route(prefix)
    check(release["prefix_sha256"] == _hash(prefix), "release does not bind this prefix")
    root = _key(release["control"])
    common = {"prefix_sha256", "stage", "control"}
    if release["stage"] == "control":
        check(set(release) == common and control is None, "control must be singular")
        leads, negatives = {root}, set()
    else:
        check(release["stage"] == "followup"
              and set(release) == common | {"leads", "negatives", "replayed_control_sha256"},
              "separate followup release required")
        check(control is not None and digest(control) == release["replayed_control_sha256"],
              "missing or changed control receipt")
        leads = {_key(k) for k in release["leads"]}
        negatives = {_key(k) for k in release["negatives"]}
        check(root in leads and not leads & negatives and len(leads) == len(release["leads"]) == 24
              and len({pid for _, pid in leads}) == 17
              and len(negatives) == len(release["negatives"]) == 8, "followup scope drift")
    filtered = {_pair(row) for row in queue}
    skips = {_pair(row) for row in prefix["rows"] if row["disposition"] == "skipped"}
    check(leads <= filtered and negatives <= (filtered | skips), "outside reviewable exclusions")
    # Only the release narrows the queue. Its order or grouping cannot determine a judgment.
    rows = [row for row in prefix["rows"] if _pair(row) in leads | negatives]
    return rows


def _validate_packet(prefix, row, packet, selected, reserved):
    key = _pair(row)
    check(_pair(packet) == key and packet["position"] == row["position"]
          and packet["revision"] == prefix["revision"]
          and packet["manifest_sha256"] == prefix["manifest_sha256"]
          and packet["source_sha256"] == prefix["source_sha256"], "packet provenance mismatch")
    check(packet["status"] == "provisional" and q.equal_json(packet["promotions"], 0),
          "non-provisional packet")
    old, exclusions = packet["context"]["historical"], packet["exclusions"]
    check(not exclusions["reserved_pair"]
          and exclusions["shared_reserved_protein"] == any(pid == key[1] for _, pid in reserved)
          and exclusions["same_trait_selected_elsewhere"] == any(t == key[0] for t, _ in selected),
          "reservation or prior selection drift")
    if row["disposition"] == "filtered":
        check(old["proof"] is None and old["reason"] == row["reason"] == "no_affirmative_housekeeping_role"
              and exclusions["old_skip_reason"] is None, "historical exclusion drift")
    else:
        check(old["proof"] is not None and exclusions["old_skip_reason"] == row["reason"],
              "prior skip drift")
    review._spans(packet)


DESCRIPTION_HOLD = "full_description_subject_exclusion"


def _withheld_row(prefix, row, item, selected):
    """Keep the old disposition and cryptographic links without copying a prior excerpt."""
    visit = item.visit
    check((visit.trait_id, visit.protein_id) == _pair(row)
          and q.equal_json(visit.position, row["position"]) and visit.revision == prefix["revision"]
          and item.manifest_sha256 == prefix["manifest_sha256"]
          and item.source_sha256 == prefix["source_sha256"], "withheld provenance mismatch")
    check(re.fullmatch("[0-9a-f]{40}", visit.record_blob)
          and all(re.fullmatch("[0-9a-f]{64}", sha) for sha in
                  (item.record_sha256, item.entry_sha256, item.description_sha256)),
          "invalid withheld evidence digest")
    prior = row["prior_decision"]
    if row["disposition"] == "filtered":
        check(item.old_skip_reason is None and item.prior_proof_sha256 is None,
              "withheld filter history drift")
    else:
        check(row["disposition"] == "skipped" and item.old_skip_reason == row["reason"]
              and item.prior_proof_sha256 and re.fullmatch("[0-9a-f]{64}", item.prior_proof_sha256),
              "withheld skip history drift")
    if prior is not None:
        check(prior["decision"] in ("direct", "hold") and prior["dat_row_sha256"] == item.entry_sha256
              and _hash(prior["proof"]) == item.prior_proof_sha256, "withheld decision evidence drift")
        prior = {"decision": prior["decision"], "decision_sha256": _hash(prior)}
    original = {k: row[k] for k in ("trait_id", "protein_id", "position", "disposition", "reason")}
    original["prior_decision"] = prior
    holds = [DESCRIPTION_HOLD]
    if item.outside_stored_cap:
        holds.append("outside_stored_cap")
    if item.old_skip_reason:
        holds.append(item.old_skip_reason)
    if any(t == visit.trait_id for t, _ in selected):
        holds.append("same_trait_selected_elsewhere")
    proof = {"original_sha256": _hash(row), "historical_proof_sha256": item.prior_proof_sha256,
             "revision": visit.revision, "record_blob": visit.record_blob, "record_sha256": item.record_sha256,
             "entry_sha256": item.entry_sha256, "description_sha256": item.description_sha256,
             "manifest_sha256": item.manifest_sha256, "source_sha256": item.source_sha256}
    return {"original": original, "status": "withheld", "holds": holds, "provenance": proof,
            "cohort_action": "none", "promotions": 0}


def _holds(packet, result):
    """Keep evidence failures separate from the provisional protein-level assessment."""
    issues = list(packet["snapshot"]["issues"])
    issues.extend(k for k, matched in packet["membership"].items() if not matched)
    prior = packet["exclusions"]
    if prior["old_skip_reason"]:
        issues.append(prior["old_skip_reason"])
    issues.extend(k for k in ("assertion", "binding", "same_trait_selected_elsewhere") if prior[k])
    coverage = prior["prior_coverage"] or {}
    issues.extend("prior_" + k for k in ("strict", "qualified") if coverage.get(k))
    if result["role_assessment"] == "hold":
        issues.append("role_held")
    return list(dict.fromkeys(issues))


def _decision(packet, human, saved, reader, display):
    extra = {}
    if human is not None:
        raw = q.serialized(human)
        extra = {"human_decision": raw, "human_sha256": digest(raw)}
    if saved is not None:
        return json.loads(review.replay(packet, q.serialized(saved), **extra))
    if human is not None:
        return review.import_human(packet, **extra)
    return review.review(packet, reader, display)


def decision_bundle(value):
    """A supplied artifact cannot silently request the default AI path."""
    check(isinstance(value, dict) and value and all(
        isinstance(pos, str) and re.fullmatch(r"[1-9][0-9]*", pos)
        and isinstance(item, dict) and set(item) == {"kind", "review"}
        and item["kind"] == "explicit_human_decision" and isinstance(item["review"], dict)
        for pos, item in value.items()), "invalid explicit decision bundle")
    return value


def audit(prefix, release, load_packet, *, reader, display, control=None, human=None, saved=None):
    """Review only the authorized slice. Do not mutate or reselect the historical cohort."""
    rows = _scope(prefix, release, control)
    root = _key(release["control"])
    code = _code()
    prior = json.loads(saved) if saved is not None else None
    if saved is not None:
        check(isinstance(prior, dict) and prior["release_sha256"] == _hash(release)
              and prior["code_sha256"] == code
              and len(prior["rows"]) == len(rows), "receipt scope or code drift")
    explicit = {} if human is None else decision_bundle(human)
    comparisons = {_key(k) for k in release.get("negatives", ())}
    check(set(explicit) <= {str(row["position"]) for row in rows}, "unused human decision")
    reserved = {_key(k) for k in prefix["reservations"]}
    selected = {_pair(r) for r in prefix["rows"] if r["disposition"] == "selected"}
    # Verify the first result under the same code before opening other descriptions.
    first_packet = None
    if control is not None:
        first = next(row for row in rows if _pair(row) == root)
        checkpoint = {"stage": "control", "control": release["control"],
                      "prefix_sha256": release["prefix_sha256"]}
        pos = str(first["position"])
        first_packet = load_packet(first)
        audit(prefix, checkpoint, lambda _: first_packet, reader=reader, display=display,
              human={pos: explicit[pos]} if pos in explicit else None, saved=control)
    packets, withheld = [], {}
    for i, row in enumerate(rows):
        packet = first_packet if control is not None and _pair(row) == root else load_packet(row)
        if isinstance(packet, review.Withheld):
            check(control is not None and _pair(row) != root, "control cannot be withheld")
            check(str(row["position"]) not in explicit, "decision supplied for withheld row")
            withheld[i] = _withheld_row(prefix, row, packet, selected)
            check(prior is None or q.equal_json(prior["rows"][i], withheld[i]), "withheld row drift")
        else:
            _validate_packet(prefix, row, packet, selected, reserved)
            check(prior is None or "assessment" in prior["rows"][i], "missing prior assessment")
        packets.append(packet)

    # Reject unbound explicit decisions before prompting for any remaining rows.
    supplied = {}
    for i, row in enumerate(rows):
        pos = str(row["position"])
        if pos in explicit:
            supplied[i] = _decision(packets[i], explicit[pos], None, reader, display)

    results = []
    for i, (row, packet) in enumerate(zip(rows, packets, strict=True)):
        if i in withheld:
            results.append(withheld[i])
            continue
        previous = prior["rows"][i]["assessment"] if prior is not None else None
        if control is not None and _pair(row) == root:
            previous = json.loads(control)["rows"][0]["assessment"]
        if saved is not None or (control is not None and _pair(row) == root):
            check(isinstance(previous, dict), "missing prior assessment")
        if i in supplied:
            assessment = supplied[i]
            check(previous is None or q.equal_json(assessment, previous), "explicit replay differs")
        else:
            assessment = _decision(packet, None, previous, reader, display)
        holds = _holds(packet, assessment)
        if _pair(row) in comparisons:
            holds.append("comparison_control")
        results.append({"original": row, "assessment": assessment, "holds": holds,
                        "packet_sha256": _hash(packet)})
    data = q.serialized({
        "stage": release["stage"], "status": "provisional", "promotions": 0, "cohort_action": "none",
        "prefix_sha256": _hash(prefix), "release_sha256": _hash(release), "code_sha256": code,
        "historical_counts": prefix["counts"], "reviewer_kinds": dict(Counter(
            row["assessment"]["reviewer_kind"] for row in results if "assessment" in row)),
        "assessed": len(results) - len(withheld), "withheld": len(withheld),
        "pairs": len(results), "traits": len({r["trait_id"] for r in rows}),
        "proteins": len({r["protein_id"] for r in rows}), "rows": results,
    })
    check(saved is None or saved == data, "audit replay differs")
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("review", "replay"))
    for name in ("prefix", "release", "packets", "control", "human", "receipt"):
        parser.add_argument("--" + name, type=Path)
        parser.add_argument("--" + name + "-sha256")
    args = parser.parse_args(argv)

    def pinned(name, required=False):
        path, sha = getattr(args, name), getattr(args, name + "_sha256")
        if path is None and sha is None and not required:
            return None
        check(path and sha and re.fullmatch("[0-9a-f]{64}", sha), "missing pinned input: " + name)
        raw = review._pinned(path, sha)
        check(raw == q.serialized(json.loads(raw)), "expected canonical JSON")
        return raw

    prefix = json.loads(pinned("prefix", True))
    release = json.loads(pinned("release", True))
    control = pinned("control")
    rows = _scope(prefix, release, control)
    packets = json.loads(pinned("packets", True))
    check(set(packets) == {str(r["position"]) for r in rows}, "missing or extra packets")
    human = pinned("human")
    saved = pinned("receipt", args.action == "replay")
    check((saved is None) == (args.action == "review"), "unexpected saved receipt")
    return audit(prefix, release, lambda row: packets[str(row["position"])],
                 reader=input, display=sys.stderr, control=control,
                 human=decision_bundle(json.loads(human)) if human is not None else None, saved=saved)


if __name__ == "__main__":
    sys.stdout.buffer.write(main())
