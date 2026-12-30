"""PTM after #1987, 2026-12-30. Reconcile the archived two-taxon InterPro audit.

Use offline Python -B, --dry-run and the archive --work-root. Private sibling
audit/ receives plan, packet, control and repeat. Author notes.json against the
packet hash. After separate QA, full-packet, full and full-repeat use the same
visit and decision checks with balance.json for the remaining subjects only.
Only historical deferrals get context. No live matcher, inference or writer.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
from types import SimpleNamespace

import yaml

import interpro_manual_1973 as manual
import interpro_source_after_1981 as prior
from m5_registry_batch_qa import ROOT, check, digest, equal_json, serialized

io, pilot, q = prior.io, prior.pilot, prior.q
BASE = "3c17229e591f6ec8beaf43ab8633ade45e6719e7"
TREE = "69597330700ff96808520743bd8a614276017f61"
BRANCH = "m5/interpro-ambiguity-after-1987"
FILES = ("scripts/adhoc/interpro_ambiguity_1987.py", "tests/test_interpro_ambiguity_1987.py")
HISTORY = "bb92a66ea32ad323a9f9d90fa59ce158dbb3a0c6534295a4a6fc70b5ae3f8933"
HISTORY_PLAN = "9b0e12ed629d322a6f8418615f50668c7e689e2cb673f9dab714c2af78baa13e"
PFAM = "184e1d149aa306a3876330c1364f2eb79a4455c9528555af7f135510cef8dda5"
OUT = ROOT.parent / "audit"
DEFER = "ambiguous_defer"
LIMITS = dict(human_decision=False, routing_changes=0, links_added=0, qualifications=0,
              role_claims=0, site_claims=0, promotions=0, backfill=False, writes=0)


def guard():
    manual.task.guard(SimpleNamespace(base=BASE, tree=TREE, branch=BRANCH))
    check(Path(__file__).resolve() == ROOT / FILES[0] and OUT.resolve() == OUT and OUT.is_dir()
          and not OUT.stat().st_mode & 0o077 and io.revision("--show-toplevel") == str(ROOT)
          and set(io.git("ls-files", "--others").decode().splitlines()) == set(FILES),
          "private destination or untracked drift")
    return {p: digest(io.read(ROOT / p)) for p in FILES}


def totals(refs):
    return dict(traits=len({r["rank"] for r in refs}), references=len(refs),
                proteins=len({r["protein_id"] for r in refs}),
                labels=len({r["label_sha256"] for r in refs}))


def later(cdd, pfam):
    """Use archived dispositions and the exact added metadata, never re-evaluate other cohorts."""
    paths, holds, links = {}, set(), {}
    for row in cdd + pfam:
        options = row.get("options", [row])
        if row["disposition"] in ("held", "ambiguous"):
            holds.update(o["protein_id"] for o in options)
            continue
        option, = options
        check(row["disposition"] in ("identity_preview", "source_verified"), "later status")
        path, pid = row["record_path"], option["protein_id"]
        paths[path] = (pid, {k: option[k] for k in q.PIN_FIELDS})
        links.setdefault(pid, []).append(row["trait_id"])
    changed = io.git("diff", "--no-ext-diff", "--no-textconv", "--name-only",
                     prior.legacy.BASE, BASE, "--", "data/traits").decode().splitlines()
    check(len(paths) == len(changed) == 38 and paths.keys() == set(changed), "later paths")
    for path, (pid, pins) in paths.items():
        raw = io.blob(BASE, path)
        prefix, anchor, suffix = raw.partition(("- protein_id: " + pid + "\n").encode())
        parts = suffix.splitlines(keepends=True)
        check(anchor and yaml.safe_load(b"".join(parts[:3])) == pins
              and prefix + anchor + b"".join(parts[3:]) == io.blob(prior.legacy.BASE, path),
              "later link delta")
    return holds, links


def prepare(root, code):
    old = root / "review-after-1973-20261229"
    vocab = old / "vocabulary"
    prev = root / "sequence-next-1969-20261229/interpro"
    archive = root / "reviews-after-1981-20261229"
    source = archive / "interpro/source"
    src = prior.paired(source / "full.json", source / "full-repeat.json", HISTORY)
    provenance = json.loads(io.pinned(source / "plan.json", HISTORY_PLAN))
    plan = json.loads(io.pinned(vocab / "final/plan.json", prior.PLAN))
    frozen = json.loads(io.pinned(root / "registry-priorities-1971-20261229/final/full.json", plan["frozen"]))
    diag = prior.paired(vocab / "final/full.json", vocab / "replay/full.json", prior.DIAGNOSTIC)
    notes = prior.paired(vocab / "assessments/full.json", vocab / "assessments/repeat.json", prior.MANUAL)
    rows = diag["rows"]
    check(diag["plan_sha256"] == prior.PLAN and notes["full"] == prior.DIAGNOSTIC
          and notes["human_decision"] is False and notes["reviewer_kind"] == "AI manual review"
          and [r["slot"] for r in rows] == plan["slots"] == frozen["vocabulary_order"][:60]
          and [r["rank"] for r in rows] == list(range(1, 61))
          and equal_json(notes["counts"], manual.summarize(rows, notes["rows"])), "historical judgments")
    files = io.verify_manifest(prev / "preflight/plan", prior.legacy.batch.PLAN)
    visits = prior.paired(prev / "batch/full.json", prev / "batch/repeat.json", prior.PRIOR)["rows"]
    closed = set(files["excluded-traits.txt"].decode().splitlines())
    avoid = set(files["avoided-carriers.txt"].decode().splitlines())
    check(digest(files["plan.json"]) == plan["preflight"] and len(visits) == 14
          and [q.pair(r) for r in visits] == [q.pair(r) for r in json.loads(files["proposal.json"])]
          and all(set(files[k].decode().splitlines()) <= avoid for k in
                  ("held-carriers.txt", "historical-carriers.txt", "reserved-pfam.txt")), "closure")
    closed.update(r["trait_id"] for r in visits)
    avoid.update(r["protein_id"] for r in visits)
    targets = {r["trait_id"] for r in plan["slots"]}
    check(len(targets) == 60 and not targets & closed and len(closed) == plan["reserved_traits"]
          and len(avoid) == plan["reserved_carriers"] and plan["base"] == prior.legacy.BASE
          and io.revision(f"{BASE}:data/grounding") == io.revision(f"{plan['base']}:data/grounding"),
          "reserved or altered scope")
    index = json.loads(io.pinned(prev / "inventory/full.json", plan["inventory"]))
    gaps = {r["trait_id"]: r for r in index["rows"] if r["trait_id"] in targets}
    check(gaps.keys() == targets and index["registry_sha256"] == plan["registry"] == q.HASHES["registry"]
          and provenance["sources"] == q.HASHES and provenance["manual"] == prior.MANUAL
          and src["plan_sha256"] == HISTORY_PLAN and src["links"] == src["held"] == 0,
          "history pins")
    variants = prior.roster(rows, notes["rows"], gaps, closed, avoid)
    check(variants == provenance["rows"] and len(src["rows"]) == 4 and all(
        s["disposition"] == "source_consistent" and all(s[k] == v for k, v in item.items())
        for s, item in zip(src["rows"], variants, strict=True)), "variant drift")
    first = variants[0]["original_rank"]
    check(sorted(j["reason"] for j in notes["rows"][first - 1]["judgments"])
          == [DEFER, "wording_variant"], "missing mixed control")
    cdd = prior.paired(old / "cdd/pilot-v2/full.json", old / "cdd/full-replay/full.json", prior.CDD)
    pfam = prior.paired(archive / "pfam/full/full.json", archive / "pfam/full-replay/full.json", PFAM)
    holds, links = later(cdd["rows"], pfam["rows"])
    registry = io.blob(BASE, q.REGISTRY)
    check(digest(registry) == plan["registry"], "registry drift")
    refs = [dict(rank=r["rank"], protein_id=j["protein_id"], reason=j["reason"],
                 label_sha256=digest(j["label"].encode())) for r in notes["rows"] for j in r["judgments"]]
    check(all(r["protein_id"] not in avoid for r in refs)
          and totals(refs) == dict(traits=60, references=124, proteins=96, labels=89),
          "reference census drift")
    dry = dict(base=BASE, tree=TREE, branch=BRANCH, code=code, examined=0, first=first,
               original_plan=prior.PLAN, frozen=plan["frozen"], inventory=plan["inventory"],
               preflight=prior.legacy.batch.PLAN, archived_visits=prior.PRIOR, source_plan=HISTORY_PLAN,
               source_review=HISTORY, diagnostic=prior.DIAGNOSTIC, manual=prior.MANUAL,
               cdd=prior.CDD, pfam=PFAM, closed_traits=len(closed), avoided_carriers=len(avoid),
               registry=plan["registry"], dat=q.HASHES["dat"], release=q.RELEASE, baseline=totals(refs),
               by_prior={k: totals([r for r in refs if r["reason"] == k])
                         for k in sorted({r["reason"] for r in refs})}, **LIMITS)
    return SimpleNamespace(plan=serialized(dry), rows=rows, notes=notes["rows"], gaps=gaps, first=first,
                           registry=registry.splitlines(True), holds=holds, links=links, dat=root / pilot.a.DAT)


def context(raw, label, taxon):
    text = raw.decode()
    check(" Reviewed;" in text.splitlines()[0] and re.findall(r"^OX   NCBI_TaxID=(\d+)", text, re.M)
          == [taxon.split(":")[1]] and re.search(r"^DE   RecName: Full=([^;{\n]+)", text, re.M)[1].strip()
          == label, "source metadata drift")
    if pilot.tail.source_blocked(pilot.old, raw, label, label):
        return dict(hold="source_scope")
    spans, reason = pilot.metadata_context(raw)
    if reason:
        return dict(hold=reason)
    lines, fields = raw.splitlines(True), []
    for span in spans:
        block = b"".join(lines[span["start"] - 1:span["end"]])
        check(digest(block) == span["lines_sha256"], "field locator drift")
        fields.append(dict(span, text=block.decode()))
    return dict(label=label, fields=fields, entry_sha256=digest(raw))


def visit(state, ranks):
    refs, wanted, holds = [], {}, {}
    for rank in ranks:
        row, note = state.rows[rank - 1], state.notes[rank - 1]
        trait = note["trait_id"]
        gap = state.gaps[trait]
        path = gap["path"]
        check(gap["blob"] == row["inventory_blob"] == io.revision(f"{BASE}:{path}")
              == io.revision(f"{prior.legacy.BASE}:{path}") and gap["source"] == "InterPro"
              and row["slot"]["taxa"] == 2 and row["slot"]["support"] == len(row["choices"])
              and {c["taxon"] for c in row["choices"]} == set(pilot.d.TAXA), "original slot drift")
        doc = yaml.safe_load(io.blob(BASE, path))
        check(doc["identifier"] == trait and doc["trait_axis"] == "SEQUENCE", "wrong record")
        blocked = (pilot.tail.record_blocked(pilot.old, path, doc)
                   or pilot.tail.restricted(pilot.old, prior.legacy.text_fields(doc)))
        for c, j in zip(row["choices"], note["judgments"], strict=True):
            pid, n, line = c["protein_id"], c["example"], c["registry_line"]
            raw = state.registry[line - 1]
            reg, ex = json.loads(raw), doc["canonical_examples"][n - 1]
            check(line > 0 and n > 0 and ex["protein_id"] == reg["protein_id"] == pid
                  and reg["taxon_id"] == c["taxon"] and reg["protein_label"] == c["label"]
                  and reg["reviewed"] is True and reg["uniprot_release"] == q.RELEASE
                  and ex.get("qualification_status", q.LEGACY) == q.LEGACY and not set(q.PIN_FIELDS) & ex.keys()
                  and c["current_misses"] == list(range(1, 8)) and
                  [m for m in gap["matches"] if m["protein_id"] == pid] ==
                  [dict(number=n, protein_id=pid, stored=True, profile=True)], "reference drift")
            links = state.links.get(pid, [])
            check(trait not in links, "unexpected new link to reviewed pair")
            refs.append(dict(rank=rank, category=row["category"], trait_id=trait, blob=gap["blob"],
                             protein_id=pid, taxon=c["taxon"], example=n, example_sha256=digest(serialized(ex)),
                             registry_line=line, registry_sha256=digest(raw), label_sha256=digest(c["label"].encode()),
                             prior=j["reason"], prior_sha256=digest(serialized(j)), later_links=links,
                             later_hold=pid in state.holds))
            if j["reason"] != DEFER:
                continue
            label = c["label"]
            wanted[pid] = (label, c["taxon"])
            if blocked or pid in state.holds or pilot.tail.restricted(pilot.old, [label]):
                holds[pid] = "prior_or_scope_hold"
            elif pilot.d.UNCERTAIN.search(label) or pilot.UNSUITABLE.search(label) or "fragment" in label.lower():
                holds[pid] = "uncertainty"
    ids = wanted.keys() - holds.keys()
    entries = q.dat_index(state.dat, ids) if ids else {}
    subjects = {pid: dict(hold=holds[pid]) if pid in holds else context(entries[pid], *args)
                for pid, args in wanted.items()}
    return dict(plan_sha256=digest(state.plan), references=refs, subjects=subjects)


def judgments(packet, raw, inherited):
    note = json.loads(raw)
    check(set(note) == {"packet_sha256", "decisions"} and note["packet_sha256"] == digest(serialized(packet)),
          "unbound judgments")
    eligible = {p for p, s in packet["subjects"].items() if "hold" not in s}
    new = note["decisions"]
    check(inherited.keys() <= eligible and new.keys() == eligible - inherited.keys(), "wrong decision set")
    for item in new.values():
        check(set(item) == {"kind", "family", "category", "basis", "counterexample", "recommendation"}
              and item["kind"] in ("same_meaning", "distinct_subject", DEFER)
              and (type(item["family"]) is int and 1 <= item["family"] <= 7
                   if item["kind"] == "same_meaning" else item["family"] is None)
              and all(isinstance(item[k], str) and item[k].strip()
                      for k in ("category", "basis", "counterexample", "recommendation")), "invalid judgment")
    return inherited | new


def receipt(packet, raw, inherited=None):
    decisions = judgments(packet, raw, inherited or {})
    refs = packet["references"]
    groups = {}
    for r in refs:
        if r["prior"] == DEFER:
            item = decisions.get(r["protein_id"])
            key = (item["kind"], item["category"]) if item else ("withheld", packet["subjects"][r["protein_id"]]["hold"])
            groups.setdefault(key, []).append(r)
    return serialized(dict(packet_sha256=digest(serialized(packet)), notes_sha256=digest(raw),
        reviewer_kind="AI manual review", decisions=decisions, counts=totals(refs),
        prior=dict(Counter(r["prior"] for r in refs)), later_overlap=totals([r for r in refs if r["later_links"]]),
        later_holds=totals([r for r in refs if r["later_hold"]]),
        observations=[dict(kind=k, category=c, **totals(v)) for (k, c), v in sorted(groups.items())], **LIMITS))


def extend(first, rest):
    check(first["plan_sha256"] == rest["plan_sha256"]
          and not {r["rank"] for r in first["references"]} & {r["rank"] for r in rest["references"]}
          and all(first["subjects"][p] == rest["subjects"][p]
                  for p in first["subjects"].keys() & rest["subjects"].keys()), "overlap drift")
    return dict(first, subjects=first["subjects"] | rest["subjects"],
                references=sorted(first["references"] + rest["references"], key=lambda r: r["rank"]))


def release(note, plan_pin, control_pin):
    """#1989. Accept only the lead's decision for this plan and control."""
    check(note == f"PASS interpro {plan_pin} {control_pin}\n".encode(), "wrong InterPro lead decision")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("stage", choices=["plan", "packet", "control", "repeat", "full-packet", "full", "full-repeat"])
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true", required=True)
    for name in ("plan", "packet", "notes", "control", "qa", "full-packet", "balance", "full"):
        parser.add_argument("--" + name + "-pin")
    a = parser.parse_args()
    code = guard()
    s = prepare(a.work_root, code)
    stage, full = a.stage, a.stage.startswith("full")

    def read(name):
        return io.pinned(OUT / (name + ".json"), getattr(a, name.replace("-", "_") + "_pin"))

    def save(raw):
        check(guard() == code, "code drift")
        io.save(OUT, stage + ".json", raw, True)

    if stage == "plan":
        check(pilot.d.file_hash(s.dat) == q.HASHES["dat"], "archive drift")
        return save(s.plan)
    check(s.plan == read("plan"), "plan drift")
    if full:
        qa = io.pinned(ROOT.parents[1] / "lead/interpro-control.md", a.qa_pin)
        release(qa, a.plan_pin, a.control_pin)
    rebuild = stage in ("packet", "repeat", "full-packet", "full-repeat")
    first = visit(s, [s.first]) if rebuild else json.loads(read("packet"))
    if stage == "packet":
        return save(serialized(first))
    check(serialized(first) == read("packet"), "control packet changed")
    single = receipt(first, read("notes"))
    if stage == "control":
        return save(single)
    check(single == read("control"), "control changed")
    if stage == "repeat":
        return save(single)
    check(single == io.pinned(OUT / "repeat.json", a.control_pin), "control repeat changed")
    packet = (extend(first, visit(s, [r["rank"] for r in s.rows if r["rank"] != s.first]))
              if rebuild else json.loads(read("full-packet")))
    check([r["rank"] for r in packet["references"]] ==
          [r["rank"] for r in s.rows for _ in r["choices"]], "ordered scope changed")
    if stage == "full-packet":
        return save(serialized(packet))
    check(serialized(packet) == read("full-packet"), "full packet changed")
    result = receipt(packet, read("balance"), json.loads(single)["decisions"])
    if stage == "full-repeat":
        check(result == read("full"), "full readback changed")
    save(result)


if __name__ == "__main__":
    main()
