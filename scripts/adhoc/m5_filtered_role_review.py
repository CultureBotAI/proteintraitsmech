"""PTM M5 #1902 and #1904, 2026-12-26. Review one previously visited yeast description.

A caller supplies one authorized visit from a verified frozen prefix, the
original Git bytes and the historical source tuple (refs, registry locations,
profiles, DAT entries, FASTA entries). build_packet returns the complete name
and FUNCTION context, legacy diagnostics and separate evidence checks. No
archive discovery, record rendering, qualification or selection happens here.

Only a released followup may withhold an additional full-description match.
Its in-memory marker contains provenance and digests only. Historical hard
exclusions and the control remain strict. No identity is inferred for a marker.

Use review PACKET --sha256 DIGEST privately. Read every numbered block and
supply an AI research assessment per block and a cross-block rationale. The receipt
goes to stdout, the prompts to stderr. For replay, rebuild the packet from
the frozen inputs and pass replay PACKET --sha256 DIGEST --receipt RECEIPT
--receipt-sha256 DIGEST. Keep packets, reviews and hashes in private storage.
The caller is responsible for release authorization and source manifest checks.
Only import-human accepts a separately supplied decision and its independent
digest. Supply both again on replay. This records provenance, never approval.
"""

import argparse
from dataclasses import dataclass
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sys

import yaml

import m5_registry_discovery_20261226 as historical
from m5_registry_discovery_20261226 import check, digest, q


@dataclass(frozen=True)
class Visit:
    """A single authorized review key with a one-based historical position."""

    trait_id: str
    protein_id: str
    position: int
    record_path: str
    record_blob: str
    revision: str


@dataclass(frozen=True)
class History:
    """Read-only views supplied by the caller after verifying the frozen ledgers."""

    visits: dict
    authorized_pairs: frozenset
    reservations: frozenset
    selected: frozenset
    skips: dict
    asserted_traits: frozenset
    bound_paths: frozenset
    manifest_sha256: str
    withholdable_pairs: frozenset = frozenset()


@dataclass(frozen=True)
class Withheld:
    """Internal provenance for a full-DE-only hold. Never serialize the source text."""

    visit: Visit
    manifest_sha256: str
    source_sha256: dict
    record_sha256: str
    entry_sha256: str
    description_sha256: str
    prior_proof_sha256: str | None
    old_skip_reason: str | None
    outside_stored_cap: bool = False


def _span(lines, start, end, kind):
    raw = b"".join(lines[start:end])
    return {"field": kind, "start": start + 1, "end": end,
            "lines_sha256": digest(raw), "text": raw.decode("utf-8")}


def _excluded_span(text):
    # Only strip validated field prefixes, using the same lines the reviewer sees.
    lines = text.splitlines()
    name = text.startswith("DE   ")
    continuation = "DE   " if name else "CC       "
    check(lines and lines == text.removesuffix("\n").split("\n")
          and (name or text.startswith("CC   -!- FUNCTION:"))
          and all(line.startswith(continuation) for line in lines[1:]), "invalid field layout")
    # A blank continuation is part of the sealed span, but adds no words.
    parts = [part for line in lines if (part := " ".join(line[5:].split()))]
    joined = " ".join(parts)
    unwrapped = re.sub(r"(?<=\S)-\n", "-", "\n".join(parts)).replace("\n", " ")
    return any(historical.EXCLUDE.search(value) for value in (text, joined, unwrapped))


def _context(raw, trait, *, skip=None, withholding=None):
    """Capture all description lines and all FUNCTION segments, including later caveats."""
    lines = raw.splitlines(keepends=True)
    check(lines and lines[0].startswith(b"ID   ") and lines[-1].strip() == b"//"
          and sum(x.startswith(b"ID   ") for x in lines) == 1
          and sum(x.strip() == b"//" for x in lines) == 1, "expected one complete entry")
    descriptions = [i for i, line in enumerate(lines) if line.startswith(b"DE   ")]
    check(descriptions and descriptions == list(range(descriptions[0], descriptions[-1] + 1))
          and sum(x.startswith(b"DE   RecName: Full=") for x in lines) == 1, "invalid description")
    name = _span(lines, descriptions[0], descriptions[-1] + 1, "DE")
    blocks = []
    diagnostics = []
    for start, line in enumerate(lines):
        if not line.startswith(b"CC   -!- FUNCTION:"):
            continue
        end = start + 1
        while end < len(lines) and lines[end].startswith(b"CC       "):
            end += 1
        block = _span(lines, start, end, "CC FUNCTION")
        blocks.append(block)
        # Reproduce the legacy predicates for explanation only. None gates review.
        text = " ".join(" ".join(x[5:].decode().strip() for x in lines[start:end]).split())
        text = text.split("FUNCTION: ", 1)[-1]
        for n, sentence in enumerate(re.split(r"(?<=[.!?])\s+", re.sub(r"\{[^{}]*\}", "", text).strip()), 1):
            diagnostics.append({"block": len(blocks), "sentence": n,
                                "action": bool(historical.ACTION.search(sentence)),
                                "traffic": bool(historical.TRAFFIC.search(sentence)),
                                "uncertainty": bool(historical.UNCERTAIN.search(sentence))})
    check(blocks and all(block["text"].partition("FUNCTION:")[2].strip() for block in blocks),
          "missing FUNCTION context, retain hold")
    proof, reason = historical.role(raw)
    check(reason not in ("fragment", "excluded_subject"), "historical subject excluded")
    if skip is None:
        check(proof is None and reason == "no_affirmative_housekeeping_role",
              "unaccounted historical match")
    else:
        check(proof is not None, "skip inconsistent with historical role filter")
    # The archived checks above remain mandatory. Only this extra predicate
    # may return a hold, without exporting any DE, FUNCTION or prior excerpt.
    if _excluded_span(name["text"]):
        check(withholding is not None, "subject excluded")
        return Withheld(**withholding, entry_sha256=digest(raw), description_sha256=name["lines_sha256"],
                        prior_proof_sha256=digest(q.serialized(proof)) if proof is not None else None,
                        old_skip_reason=skip)
    namespace, identifier = trait.split(":")
    prefix = f"DR   {namespace}; {identifier};".encode()
    dr = [_span(lines, i, i + 1, "DR") for i, line in enumerate(lines) if line.startswith(prefix)]
    return {"description": name, "functions": blocks, "cross_references": dr,
            "historical": {"proof": proof, "reason": reason, "predicates": diagnostics}}


def validate_skip(reason):
    """Match the reason groups emitted by the dated selector and its evidence check."""
    if reason in ("no_unique_existing_example", "ambiguous_or_indirect_role"):
        return
    groups = (
        ("already_strict", "qualified_or_bound", "not_accession_only_profile"),
        ("missing_or_ambiguous_DAT_membership", "profile_membership", "stored_classification",
         "historical_date", "snapshot_sequence_length", "snapshot_reviewed", "snapshot_taxon_id",
         "snapshot_protein_label", "snapshot_taxon_label"),
    )
    check(isinstance(reason, str) and reason and any(
        reason == ",".join(k for k in group if k in reason.split(",")) for group in groups),
        "unknown historical skip")


def _validate_visit(visit, history, raw):
    pair = visit.trait_id, visit.protein_id
    check(re.fullmatch(r"(?:CDD:cd[0-9]+|InterPro:IPR[0-9]+)", visit.trait_id)
          and re.fullmatch(r"UniProtKB:[A-Z0-9]+", visit.protein_id), "invalid review key")
    check(pair in history.authorized_pairs, "pair not authorized for review")
    check(type(visit.position) is int and visit.position > 0
          and q.equal_json(history.visits.get(pair), visit.position), "outside the frozen visit order")
    check(re.fullmatch(r"[0-9a-f]{40}", visit.revision)
          and re.fullmatch(r"[0-9a-f]{64}", history.manifest_sha256), "missing provenance")
    check(visit.trait_id not in {trait for trait, _ in history.reservations}, "reserved trait")
    namespace, local = visit.trait_id.lower().split(":")
    check(visit.record_path.startswith("data/traits/sequence/") and ".." not in Path(visit.record_path).parts
          and Path(visit.record_path).as_posix() == visit.record_path
          and Path(visit.record_path).parent.name == namespace
          and visit.record_path.endswith(f"-{local}.yaml"), "invalid record path")
    check(pair not in history.selected, "accepted pair is outside review")
    for accepted in history.selected:
        if accepted[0] == visit.trait_id:
            check(visit.position < history.visits[accepted], "review after same-trait early stop")
    if pair in history.skips:
        validate_skip(history.skips[pair])
    oid = hashlib.sha1(b"blob %d\0" % len(raw) + raw, usedforsecurity=False).hexdigest()
    check(oid == visit.record_blob, "record blob drift")
    return history.skips.get(pair)


def _snapshot(visit, doc, refs, profile, changed, classes):
    """Retain mismatches and cap failures without making a protein-role inference."""
    trait, pid = visit.trait_id, visit.protein_id
    examples = doc.get("canonical_examples") or []
    indices = [i for i, ex in enumerate(examples) if ex["protein_id"] == pid]
    rank = classes.index(trait) + 1 if trait in classes else None
    cap = q._MAX_CLASSIFICATIONS
    result = {"classification_rank": rank, "classification_count": len(classes),
              "cap": cap, "example_count": len(examples), "matches": len(indices)}
    if len(indices) != 1:
        return {**result, "issues": ["no_unique_existing_example"]}
    i, = indices
    ex = examples[i]
    issues = []
    if ex.get("family_classifications") != classes[:cap]:
        issues.append("classification_snapshot_mismatch")
    if rank is None or rank > cap or trait not in (ex.get("family_classifications") or []):
        issues.append("outside_stored_cap" if rank and rank > cap else "missing_stored_trait")
    if (ex.get("source") != "SWISSPROT_PROFILE"
            or ex.get("qualification_status", q.LEGACY) != q.LEGACY
            or set((*q.PIN_FIELDS, "sequence", "features", "trait_occurrences")) & ex.keys()):
        issues.append("not_accession_only_profile")
    try:
        dated = changed <= date.fromisoformat(ex["fetched_at"]) <= q.RELEASE_DATE
    except (ValueError, KeyError, TypeError):
        dated = False
    if not dated:
        issues.append("unverified_date")
    for key, other in (("sequence_length", "length"), ("reviewed", "reviewed"),
                       ("taxon_id", "taxon"), ("taxon_label", "taxon_label"), ("protein_label", "name")):
        if (not q.equal_json(ex.get(key), refs[pid][key])
                or not q.equal_json(ex.get(key), profile.get(other))):
            issues.append("snapshot_" + key)
    return {**result, "example_number": i + 1, "fetched_at": ex.get("fetched_at"), "issues": issues}


def build_packet(visit, history, record_bytes, sources, source_sha256):
    """Prepare one review, retaining original exclusions even for a later positive assessment."""
    skip = _validate_visit(visit, history, record_bytes)
    trait, pid = visit.trait_id, visit.protein_id
    check(set(source_sha256) == {"dat", "fasta", "registry", "profiles"}
          and all(re.fullmatch(r"[0-9a-f]{64}", value) for value in source_sha256.values()),
          "missing source hashes")
    refs, _, profiles, dat, _ = sources
    doc = yaml.safe_load(record_bytes)
    check(doc["identifier"] == trait and doc["trait_axis"] == "SEQUENCE"
          and not historical.EXCLUDE.search(doc["label"])
          and not historical.EXCLUDE.search(visit.record_path), "record out of scope")
    ref, profile = refs[pid], profiles[pid][0]
    check(ref["taxon_id"] == profile["taxon"] == historical.TAXA[0]
          and ref["reviewed"] is True and profile["reviewed"] is True
          and not historical.EXCLUDE.search(ref["protein_label"])
          and not historical.EXCLUDE.search(profile["name"]),
          "carrier out of scope")
    withholding = None
    if (trait, pid) in history.withholdable_pairs:
        withholding = {"visit": visit, "manifest_sha256": history.manifest_sha256,
                       "source_sha256": dict(source_sha256), "record_sha256": digest(record_bytes)}
    context = _context(dat[pid], trait, skip=skip, withholding=withholding)
    if isinstance(context, Withheld):
        return context
    info, changed, _, classes = q.identity(pid, sources)
    coverage = historical.coverage(doc, visit.record_path, refs) if doc.get("canonical_examples") else None
    snapshot = _snapshot(visit, doc, refs, profile, changed, classes)
    exclusions = {"old_skip_reason": skip, "reserved_pair": (trait, pid) in history.reservations,
                  "same_trait_selected_elsewhere": any(t == trait for t, _ in history.selected),
                  "shared_reserved_protein": any(p == pid for _, p in history.reservations),
                  "assertion": trait in history.asserted_traits, "binding": visit.record_path in history.bound_paths,
                  "prior_coverage": coverage}
    return {**vars(visit), "status": "provisional", "promotions": 0,
            "manifest_sha256": history.manifest_sha256, "source_sha256": dict(source_sha256),
            "record_sha256": digest(record_bytes), "identity": info,
            "entry_name": dat[pid].splitlines()[0].split()[1].decode(),
            "membership": {"unique_dr": len(context["cross_references"]) == 1,
                           "in_sequence_profile": trait in profile["traits"] and profile["axes"].get(trait) == "SEQUENCE"},
            "snapshot": snapshot, "exclusions": exclusions, "context": context}


ASSESSMENTS = ("direct", "indirect", "tentative", "cargo", "joint_requirement", "negative", "unclear", "other")


def _reason(text):
    check(isinstance(text, str) and text.strip(), "supply an evidence rationale")
    return text.strip()


def _spans(packet):
    check(not isinstance(packet, Withheld), "withheld records cannot be assessed")
    context = packet["context"]
    check(context["historical"]["reason"] not in ("fragment", "excluded_subject")
          and not any(historical.EXCLUDE.search(packet[k]) for k in ("trait_id", "protein_id", "entry_name")),
          "subject excluded")
    check(context["functions"], "missing FUNCTION context")
    spans = [context["description"], *context["functions"]]
    last = 0
    for index, span in enumerate(spans):
        expected = "CC FUNCTION" if index else "DE"
        prefix = "CC   -!- FUNCTION:" if index else "DE   "
        check(span["field"] == expected and span["text"].startswith(prefix)
              and digest(span["text"].encode()) == span["lines_sha256"]
              and span["start"] > last
              and span["end"] - span["start"] + 1 == len(span["text"].splitlines()),
              "evidence span mismatch")
        check(not _excluded_span(span["text"]), "subject excluded")
        last = span["end"]
    return spans


def adjudicate(packet, response, *, human_decision=None, human_sha256=None):
    """Validate all blocks and bind the declared reviewer to the source of the assessment."""
    spans = _spans(packet)
    check(packet.get("status") == "provisional" and q.equal_json(packet.get("promotions"), 0),
          "review requires a provisional packet")
    kind = "ai"
    if human_decision is not None or human_sha256 is not None:
        check(isinstance(human_decision, bytes) and digest(human_decision) == human_sha256,
              "explicit human decision and independent digest required")
        check(human_decision == q.serialized({"kind": "explicit_human_decision", "review": response}),
              "supplied human decision differs")
        kind = "human"
    check(response.get("reviewer_kind") == kind, "reviewer kind differs from supplied provenance")
    check(set(response) == {"reviewer_kind", "packet_sha256", "blocks", "judgment", "rationale"}
          and response["packet_sha256"] == digest(q.serialized(packet)), "review binding mismatch")
    answers = response["blocks"]
    check(isinstance(answers, list) and len(answers) == len(spans), "review all description blocks")
    assessments = []
    for block, answer in zip(spans, answers, strict=True):
        check(set(answer) == {"start", "end", "lines_sha256", "assessment", "reason"}
              and all(q.equal_json(answer[k], block[k]) for k in ("start", "end", "lines_sha256")),
              "reviewed span differs")
        check(answer["assessment"] in ASSESSMENTS, "unrecognized assessment")
        _reason(answer["reason"])
        assessments.append(answer["assessment"])
    judgment = response["judgment"]
    check(judgment in ("direct", "hold"), "explicit direct or hold judgment required")
    _reason(response["rationale"])
    if judgment == "direct":
        check("direct" in assessments[1:] and set(assessments) <= {"direct", "other"},
              "direct FUNCTION evidence required, retain unresolved or conflicting evidence on hold")
    # A role annotation is never itself a selection decision. Preserve the original state.
    return {"status": "provisional", "promotions": 0, "reviewer_kind": kind,
            "human_decision_sha256": human_sha256,
            "provenance": "supplied_human_decision" if kind == "human" else "ai_research_assessment",
            "review": response, "trait_id": packet["trait_id"], "protein_id": packet["protein_id"],
            "historical": packet["context"]["historical"], "exclusions": packet["exclusions"],
            "snapshot": packet["snapshot"], "membership": packet["membership"],
            "role_assessment": judgment, "cohort_action": "none"}


def review(packet, reader, display):
    """Collect a provisional AI assessment after displaying every line."""
    spans = _spans(packet)
    print(packet["trait_id"], packet["protein_id"], packet["entry_name"], file=display)
    for block in spans:
        for n, line in enumerate(block["text"].splitlines(), block["start"]):
            print(f"{n:>5}  {line}", file=display)

    def ask(prompt):
        print(prompt, file=display, flush=True)
        return reader().strip()

    print("Provisional AI research assessment. Assess the protein itself. Consider later caveats, joint requirements, indirect effects, "
          "cargo and uncertainty. Mark unrelated context other. Keep unresolved evidence on hold.",
          file=display)
    blocks = []
    for block in spans:
        answer = ask(f"Lines {block['start']}–{block['end']}  {' / '.join(ASSESSMENTS)} and reason")
        status, _, reason = answer.partition(" ")
        blocks.append({"start": block["start"], "end": block["end"],
                       "lines_sha256": block["lines_sha256"], "assessment": status,
                       "reason": _reason(reason)})
    status, _, why = ask("Across all blocks, enter direct or hold and explain the evidence.").partition(" ")
    return adjudicate(packet, {"reviewer_kind": "ai", "packet_sha256": digest(q.serialized(packet)), "blocks": blocks,
                               "judgment": status, "rationale": _reason(why)})


def import_human(packet, human_decision, human_sha256):
    """Import a packet-bound explicit decision. Never infer a person's identity from input()."""
    check(digest(human_decision) == human_sha256, "supplied decision digest mismatch")
    return adjudicate(packet, json.loads(human_decision)["review"],
                      human_decision=human_decision, human_sha256=human_sha256)


def replay(packet, receipt, *, human_decision=None, human_sha256=None):
    """Recheck provenance, scope, evidence and the outcome on a reconstructed packet."""
    saved = json.loads(receipt)
    regenerated = q.serialized(adjudicate(packet, saved["review"], human_decision=human_decision,
                                          human_sha256=human_sha256))
    check(regenerated == receipt, "receipt differs from replay")
    return regenerated


def _pinned(path, expected):
    check(path.is_file() and not path.is_symlink(), "expected a regular private input")
    raw = path.read_bytes()
    check(digest(raw) == expected, "input digest mismatch")
    return raw


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("review", "import-human", "replay"))
    parser.add_argument("packet", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--receipt-sha256")
    parser.add_argument("--human-decision", type=Path)
    parser.add_argument("--human-sha256")
    args = parser.parse_args(argv)
    raw = _pinned(args.packet, args.sha256)
    packet = json.loads(raw)
    check(raw == q.serialized(packet), "expected canonical packet bytes")
    if args.action != "replay":
        check(args.receipt is None and args.receipt_sha256 is None, "unexpected review input")
    check(bool(args.human_decision) == bool(args.human_sha256), "supply both decision and digest")
    if args.action == "review":
        check(args.human_decision is None, "AI assessment cannot import a human decision")
        return q.serialized(review(packet, input, sys.stderr))
    human = _pinned(args.human_decision, args.human_sha256) if args.human_decision else None
    if args.action == "import-human":
        check(human, "supply an explicit human decision")
        return q.serialized(import_human(packet, human, args.human_sha256))
    check(args.receipt and args.receipt_sha256, "replay requires the sealed receipt")
    return replay(packet, _pinned(args.receipt, args.receipt_sha256),
                  human_decision=human, human_sha256=args.human_sha256)


if __name__ == "__main__":
    sys.stdout.buffer.write(main())
