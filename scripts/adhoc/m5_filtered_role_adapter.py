"""PTM M5 #1902 and #1904, 2026-12-26. Offline adapter for the dated frozen yeast prefix.

Use only after relay, from the isolated checkout. Inputs are --work-root (the
parent of the dated folders), canonical private --release JSON and its digest,
plus an independently confirmed --scope-sha256 of serialized(release["scope"]).
A release binds stage, revision, tree, code_sha256, manifest_sha256 and scope.
Control scope contains only control and terminal pairs. Followup additionally
lists leads, role_holds, context_holds, outside_cap, earlier_skip and
later_selection. The last three are individual pairs. Every key is a
[trait CURIE, protein CURIE] pair. The later release must also pin the entire
independently replayed --control via replayed_control_sha256.

A new code seal requires a new reviewed and replayed first control. Only
non-control followup rows may be withheld for an additional full-description
exclusion. Such rows keep their place and hashes in audit.rows, have no
packet or assessment, and count as withheld even when retained as comparisons.

review emits one private canonical JSON receipt on stdout, prompts on stderr.
replay requires --receipt and --receipt-sha256. Both rebuild from frozen inputs.
Optional explicit --human decisions keyed by visit position require their own
--human-sha256 on every use. Otherwise assessments are provisional AI judgments.
No discovery past the terminal pair, projections, writes, or promotion.
"""

import argparse
from collections import Counter
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import re
import sys

import yaml

import m5_filtered_role_audit as driver
import m5_registry_cohort_20261226 as cohort
from m5_filtered_role_review import History, Visit, Withheld, build_packet, check, digest, historical as d, q

COHORT = Path("sequence-round-20261226/registry/.temp/cohort")
CATALOG = Path("registry-continuation-20261213/inputs/fasta-catalog.json")
DAT = Path("pfam-all-taxa-20261220/inputs/uniprot_sprot.dat.gz")
MISSED = "no_affirmative_housekeeping_role"
ROLE_HOLD = "ambiguous_or_indirect_role"


def code_hashes():
    files = (Path(__file__), Path(cohort.__file__), Path(q.__file__))
    return {**driver._code(), **{p.name: d.file_hash(p) for p in files}}


def _scope(release, scope_sha256, control):
    scope = release["scope"]
    check(driver._hash(scope) == scope_sha256, "independent roster mismatch")
    check(release["code_sha256"] == code_hashes(), "adapter or dependency drift")
    fields = {"stage", "revision", "tree", "code_sha256", "manifest_sha256", "scope"}
    check(all(re.fullmatch("[0-9a-f]{40}", release[k]) for k in ("revision", "tree"))
          and re.fullmatch("[0-9a-f]{64}", release["manifest_sha256"]), "missing release pins")
    root, terminal = driver._key(scope["control"]), driver._key(scope["terminal"])
    if release["stage"] == "control":
        check(set(release) == fields and set(scope) == {"control", "terminal"} and control is None,
              "only the single control is authorized")
        return {root}, {}
    check(release["stage"] == "followup" and set(release) == fields | {"replayed_control_sha256"}
          and control is not None and digest(control) == release["replayed_control_sha256"],
          "separate release with replayed control required")
    check(set(scope) == {"control", "terminal", "leads", "role_holds", "context_holds",
                         "outside_cap", "earlier_skip", "later_selection"}, "unexpected roster fields")
    leads = {driver._key(k) for k in scope["leads"]}
    held = {}
    for kind in ("role_holds", "context_holds"):
        check(len(scope[kind]) == 3, "held group drift")
        held.update((driver._key(k), kind) for k in scope[kind])
    for kind in ("outside_cap", "earlier_skip"):
        held[driver._key(scope[kind])] = kind
    later = driver._key(scope["later_selection"])
    check(root in leads and len(leads) == len(scope["leads"]) == 24
          and len({p for _, p in leads}) == 17 and len(held) == 8 and not leads & held.keys()
          and later[0] == scope["earlier_skip"][0] and not {terminal, later} & (leads | held.keys()),
          "duplicate, missing or overlapping scope")
    return leads, held


def _base(release):
    revision = release["revision"]
    check(q.git("rev-parse", "HEAD", "refs/heads/main", "HEAD^{tree}").decode().splitlines()
          == [revision, revision, release["tree"]], "release drift")
    check(q.git("branch", "--show-current").decode().strip() == "m5/yeast-interpro-1902-20261226"
          and not q.git("diff", "--name-only", revision, "--", "scripts", "src", "data"),
          "wrong worktree or tracked drift")
    for path in ("data/grounding", q.REGISTRY):
        old, current = q.git("rev-parse", f"{d.BASE}:{path}", f"{revision}:{path}").decode().splitlines()
        check(old == current, "grounding drift")
    return current


def _archive(work, release, registry_oid):
    """Close both directories before using any historical decision or path."""
    folder = work / COHORT
    files = {"plan.json", "dry-run.json", "candidates.tsv", "holds.tsv", "role-review.json",
             "verified.json", "SHA256SUMS"}
    for location, extra in ((folder, {"qa.md", "one"}), (folder / "one", {"control.json"})):
        check(not location.is_symlink() and {p.name for p in location.iterdir()} == files | extra
              and all(not p.is_symlink() and (p.is_dir() if p.name == "one" else
                      p.is_file() and p.stat().st_size) for p in location.iterdir()), "archive contents drift")
    manifest = driver.review._pinned(folder / "SHA256SUMS", release["manifest_sha256"])
    check(manifest == cohort.manifest(folder, True) and len(manifest.splitlines()) == 15,
          "cohort manifest mismatch")
    plan_bytes = (folder / "plan.json").read_bytes()
    plan = json.loads(plan_bytes)
    required = {"base": d.BASE, "dry_run": True, "limit": 25, "one_carrier_per_trait": True,
                "work_root": str(work), "registry": q.REGISTRY, "registry_blob": registry_oid,
                "reservation_sha256": d.RESERVATIONS, "source_sha256": q.HASHES, "catalog_sha256": d.CATALOG,
                "launcher_sha256": d.file_hash(Path(cohort.__file__)),
                "role_helper_sha256": d.file_hash(Path(d.__file__)),
                "evidence_helper_sha256": d.file_hash(Path(q.__file__)),
                "decision_sha256": cohort.DECISION, "original_sha256": cohort.ORIGINALS}
    check(all(q.equal_json(plan[k], v) for k, v in required.items())
          and q._MAX_CLASSIFICATIONS == 12, "historical plan or helper drift")
    one = folder / "one"
    single = {k: v for k, v in plan.items() if k != "verified_control_sha256"}
    single["limit"] = 1
    check((one / "plan.json").read_bytes() == q.serialized(single)
          and plan["verified_control_sha256"] == d.file_hash(one / "verified.json"), "historical anchor drift")
    cohort.verify_gate(one, q.serialized(single))
    dry = json.loads((folder / "dry-run.json").read_bytes())
    verified = json.loads((folder / "verified.json").read_bytes())
    hashes = {k: d.file_hash(folder / k) for k in
              ("candidates.tsv", "holds.tsv", "role-review.json", "dry-run.json")}
    check(dry["dry_run"] is True and dry["plan_sha256"] == verified["plan_sha256"] == digest(plan_bytes)
          and verified["artifacts"] == hashes and verified["launcher_sha256"] == plan["launcher_sha256"]
          and verified["original_control_sha256"] == d.file_hash(one / "control.json")
          and verified["persisted_readback"] is True and verified["replay"] == "byte-identical"
          and q.equal_json(dry["prefix"], verified["prefix"]), "archived verification drift")
    reviews = cohort.Reviews(folder / "role-review.json")
    check(isinstance(reviews.saved, dict), "expected a historical role ledger")
    holds = q.read_table(folder / "holds.tsv")
    skips = [[h[k] for k in cohort.HOLD_KEYS] for h in holds]
    totals = cohort.summarize(dry["rows"], skips)
    check(q.equal_json(totals, dry["totals"]) and q.equal_json(totals, verified["totals"])
          and len(dry["rows"]) == totals["pairs"] == totals["traits"] == 25
          and totals["proteins"] == 20 and totals["namespaces"] == {"CDD": 18, "InterPro": 7}
          and totals["examples"] == 125 and totals["siblings"] == 100
          and totals["skips"] == 131,
          "cohort or skip totals drift")
    check(cohort.table(cohort.HOLD_KEYS, skips) == (folder / "holds.tsv").read_bytes()
          and all((folder / k).read_bytes().startswith((one / k).read_bytes())
                  for k in ("candidates.tsv", "holds.tsv")), "historical control prefix drift")
    return plan, dry, holds, reviews, hashes


def _reservations(work, revision, rows):
    traits, pairs = d.reservations(work)
    reserved = []
    for name, sha in d.RESERVATIONS.items():
        path = work / name
        if name.endswith(".json"):
            items = json.loads(driver.review._pinned(path, sha))["rows"]
        else:
            items = q.read_table(path)
            check(d.file_hash(path) == sha, "reservation digest drift")
        if path.name == "proposed-ten.tsv":
            for item in items:
                raw = q.git("cat-file", "blob", f"{revision}:{item['record_path']}")
                check(digest(raw) == item["projected_record_sha256"], "installed reservation drift")
        else:
            reserved.extend(items)
    all_rows = reserved + rows
    paths = {r.get("record_path") or r.get("path") for r in all_rows}
    check(len(reserved) == len(pairs) == len(traits) == 337 and {q.pair(r) for r in reserved} == pairs
          and len(paths) == len({q.pair(r) for r in all_rows}) == len({r["trait_id"] for r in all_rows}) == 362
          and all(paths), "reservation, pair or path overlap")
    return pairs, reserved


def _visits(links, pairs, selected, skipped, terminal):
    """Only saved selections stop a trait. Never query a later tier or select anew."""
    closed = {t for t, _ in pairs}
    chosen, holds = set(selected), set(skipped)
    check(len(chosen) == len(selected) == 25 and len(holds) == len(skipped) == 131
          and not chosen & holds and selected[-1] == terminal, "ledger membership or terminal drift")
    visits = {}
    for tier, trait in sorted(links):
        if tier or trait in closed:
            continue
        for pid in sorted(links[tier, trait]):
            pair = trait, pid
            check(pair <= terminal and pair not in visits and len(visits) < 2805, "past prefix or duplicate")
            visits[pair] = len(visits) + 1
            if pair in chosen:
                break
        if terminal in visits:
            break
    check(len(visits) == 2805 and len({t for t, _ in visits}) == 1763
          and [k for k in visits if k in chosen] == selected and [k for k in visits if k in holds] == skipped,
          "ordered selections, skips or prefix drift")
    return visits


def _sources(work, plan, revision):
    catalog = json.loads(driver.review._pinned(work / CATALOG, d.CATALOG))
    # The verified plan names the archive. The isolated replay clone can live elsewhere.
    # read_profiles independently verifies the entire stream against q.HASHES.
    raw_path = plan["inputs"]["profiles"]
    check(isinstance(raw_path, str), "invalid profile archive path")
    profiles = Path(raw_path)
    check(profiles.is_absolute() and profiles.parts[-3:] == ("data", "profiles", "profiles.jsonl")
          and ".." not in profiles.parts and profiles.as_posix() == raw_path, "invalid profile archive path")
    paths = {"dat": work / DAT, "fasta": Path(catalog["local_path"]),
             "profiles": profiles}
    check(plan["inputs"] == {k: str(v) for k, v in paths.items()}
          and catalog["object_sha256"] == q.HASHES["fasta"]
          and catalog["size_bytes"] == paths["fasta"].stat().st_size, "archive layout or catalog drift")
    raw = q.git("cat-file", "blob", f"{revision}:{q.REGISTRY}")
    check(digest(raw) == q.HASHES["registry"], "registry digest drift")
    refs, lines = {}, {}
    for n, line in enumerate(io.BytesIO(raw), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in refs and not q.validate_protein_reference(ref, path=Path(q.REGISTRY), line=n),
              "invalid or duplicate reference")
        refs[pid], lines[pid] = ref, (n, digest(line))
    profiles, links = d.read_profiles(paths["profiles"], refs)
    return paths, links, (refs, lines, profiles)


def _shared_pins(reserved, sources):
    refs, lines, profiles, dat, fasta = sources
    shared = set()
    for row in reserved:
        pid = row["protein_id"]
        if pid not in dat:
            continue
        shared.add(pid)
        pins = {k: refs[pid][k] for k in (*q.PIN_FIELDS, "sequence_length", "taxon_id")}
        pins.update(registry_row_sha256=lines[pid][1], profile_row_sha256=profiles[pid][2],
                    dat_row_sha256=digest(dat[pid]), fasta_row_sha256=digest(b"".join(fasta[pid])))
        check(all(str(row[k]) == str(v) for k, v in pins.items() if row.get(k) not in ("", None)),
              "shared reservation pin drift")
    return len(shared)


def _records(revision):
    lookup = d.locations()
    cache = {}

    def get(trait):
        if trait not in cache:
            options = lookup[tuple(trait.lower().split(":"))]
            check(len(options) == 1, "missing or ambiguous trait path")
            path, = options
            old, current = q.git("rev-parse", f"{d.BASE}:{path}", f"{revision}:{path}").decode().splitlines()
            check(current == old, "historical trait blob drift")
            raw = q.git("cat-file", "blob", f"{revision}:{path}")
            doc = yaml.safe_load(raw)
            check(isinstance(doc, dict) and doc.get("identifier") == trait
                  and doc.get("trait_axis") == "SEQUENCE", "trait drift")
            cache[trait] = path, current, raw, doc
        return cache[trait]
    return get


def _history(history, links, sources, records, reviews, dry, holds, manifests):
    """Replay old predicates and saved decisions only. Never invoke historical selection or rendering."""
    roles, hard, opened = {}, {}, set()
    counts = Counter()
    selected = {q.pair(r): r for r in dry["rows"]}
    logged = {q.pair(r): r for r in holds}
    dat = sources[3]
    for key, pos in history.visits.items():
        trait, pid = key
        if pid not in roles:
            roles[pid] = d.role(dat[pid])
        proof, reason = roles[pid]
        if not proof:
            check(reason in (MISSED, "excluded_subject", "fragment")
                  and key not in selected and key not in logged, "historical wording or exclusion drift")
            counts[reason] += 1
            if reason != MISSED:
                hard[key] = reason
            continue
        path, oid, raw, doc = records(trait)
        opened.add(trait)
        if d.EXCLUDE.search(doc["label"]) or d.EXCLUDE.search(path):
            check(key not in selected and key not in logged, "excluded record in ledger")
            hard[key] = "excluded_record_subject"
            counts[hard[key]] += 1
            continue
        row = selected.get(key) or logged.get(key)
        check(row and row["record_path"] == path and row["record_sha256"] == digest(raw)
              and row["taxon_id"] == d.TAXA[0], "missing or inconsistent historical disposition")
        reason = history.skips.get(key, "")
        if reason:
            counts[reason] += 1
        examples = [e for e in doc.get("canonical_examples") or [] if e["protein_id"] == pid]
        check((len(examples) != 1) == (reason == "no_unique_existing_example"), "example or hold drift")
        if len(examples) != 1:
            continue
        ex, = examples
        # These three checks preceded role inspection in the frozen launcher.
        if set(reason.split(",")) & {"already_strict", "qualified_or_bound", "not_accession_only_profile"}:
            continue
        name = proof["excerpt"] if proof["field"] == "DE RecName" else ex["protein_label"]
        accepted = reviews.inspect(pid, proof, dat[pid], name)
        check(accepted == (reason != ROLE_HOLD), "historical decision drift")
        if key in selected:
            info = q.identity(pid, sources)[0]
            check(row["blob"] == oid and q.equal_json(row["function_evidence"], proof)
                  and all(q.equal_json(row[k], v) for k, v in info.items()), "accepted evidence drift")
            if key == q.pair(dry["rows"][0]):
                check(dry["prefix"] == {"pairs": pos, "skips": sum(v < pos for k, v in history.visits.items()
                                                                  if k in logged),
                                        "traits": len({t for (t, _), v in history.visits.items() if v <= pos})},
                      "original early stop drift")
    reviews.finish()
    counts["ordered_traits_opened"] = len(opened)
    reserved_traits = {t for t, _ in history.reservations}
    stats = {"ordering": ["S288C", "Arabidopsis", "trait_id", "primary_accession"], "tier": d.TAXA[0],
             "ordered_unreserved_pairs_visited": len(history.visits), "prior_skips": len(logged),
             "prefix_counts": dict(counts), "manifests": manifests, "selected_overlap": 0,
             "reserved_traits_in_join": len({t for _, t in links} & reserved_traits),
             "reserved_pairs_in_join": len({(t, p) for (_, t), ids in links.items() for p in ids
                                            if (t, p) in history.reservations}),
             "visits_by_taxon": {d.TAXA[0]: len(history.visits)},
             "distinct_traits_visited": len({t for t, _ in history.visits})}
    check(q.equal_json(stats, dry["selection"]), "archived prefix accounting drift")
    return hard


def reconstruct(work, release, authorized):
    """Bind the historical inputs and return an ordered prefix plus a restricted packet loader."""
    revision = release["revision"]
    oid = _base(release)
    plan, dry, holds, reviews, hashes = _archive(work, release, oid)
    pairs, reserved = _reservations(work, revision, dry["rows"])
    paths, links, indexes = _sources(work, plan, revision)
    selected, skipped = [q.pair(r) for r in dry["rows"]], [q.pair(r) for r in holds]
    visits = _visits(links, pairs, selected, skipped, driver._key(release["scope"]["terminal"]))
    check(authorized <= visits.keys() and not authorized.intersection(selected), "unauthorized visit")
    ids = {pid for _, pid in visits}
    sources = (*indexes, q.dat_index(paths["dat"], ids), q.fasta_index(paths["fasta"], ids))
    shared = _shared_pins(reserved, sources)
    facts, bound, manifests = d.qualification()
    records = _records(revision)
    withholdable = frozenset()
    if release["stage"] == "followup":
        withholdable = frozenset(authorized) - {driver._key(release["scope"]["control"])}
    history = History(visits, frozenset(authorized), frozenset(pairs), frozenset(selected),
                      {q.pair(r): r["reason"] for r in holds}, frozenset(facts), frozenset(bound),
                      release["manifest_sha256"], withholdable)
    hard = _history(history, links, sources, records, reviews, dry, holds, manifests)
    flat = [cohort.flatten(row, i, reviews) for i, row in enumerate(dry["rows"], 1)]
    check(q.read_table(work / COHORT / "candidates.tsv") == [{k: str(v) for k, v in row.items()}
                                                           for row in flat], "candidate table drift")
    prefix = driver.from_history(history, revision, q.HASHES, hard, reviews.used)
    counts = dry["selection"]["prefix_counts"]
    check(prefix["counts"] == {"selected": len(selected), "skipped": len(skipped), "filtered": counts[MISSED],
                               "excluded": sum(counts.get(k, 0) for k in
                                               ("fragment", "excluded_subject", "excluded_record_subject"))},
          "historical disposition totals drift")
    bindings = {"artifacts": hashes, "plan_sha256": dry["plan_sha256"], "source_sha256": q.HASHES,
                "manifest_sha256": history.manifest_sha256, "reservation_sha256": d.RESERVATIONS,
                "reserved": len(pairs), "combined": len(pairs) + len(selected),
                "shared_reserved_proteins_in_prefix": shared, "selection": dry["selection"],
                "totals": dry["totals"], "historical_reviewer_kind": "unspecified",
                "prior_decisions": len(reviews.used), "selected_sha256": driver._hash(selected),
                "ordered_skips_sha256": driver._hash(holds), "prefix_sha256": driver._hash(prefix)}

    packets = {}

    def load(row):
        key = q.pair(row)
        check(key in history.authorized_pairs and history.visits[key] == row["position"], "unreleased packet")
        if key not in packets:
            path, blob, raw, _ = records(key[0])
            visit = Visit(*key, row["position"], path, blob, revision)
            item = build_packet(visit, history, raw, sources, q.HASHES)
            if isinstance(item, Withheld) and key in withholdable and list(key) == release["scope"]["outside_cap"]:
                # Check the pre-existing cap hold on the pinned profile alone.
                # Do not resolve an identity or create a candidate snapshot.
                profile = sources[2][key[1]][0]
                classes = sorted(t for t in set(profile["traits"])
                                 if t.partition(":")[0] in q._CLASSIFICATION_PREFIXES)
                check(len(classes) == 40 and classes[15] == key[0] and q._MAX_CLASSIFICATIONS == 12,
                      "withheld historical cap evidence drift")
                item = replace(item, outside_stored_cap=True)
            packets[key] = item
        return packets[key]

    return prefix, bindings, load


def _render(release, prefix, bindings, load, *, held, human, saved, control, reader, display):
    scope = release["scope"]
    request = {"stage": release["stage"], "prefix_sha256": bindings["prefix_sha256"],
               "control": scope["control"]}
    if control is not None:
        later = driver._key(scope["later_selection"])
        positions = {q.pair(r): r["position"] for r in prefix["rows"] if r["disposition"] == "selected"}
        check(later in positions, "later selection drift")
        request.update(leads=scope["leads"], negatives=[list(k) for k in held],
                       replayed_control_sha256=digest(control))
    packets = {}

    def packet(row):
        key = q.pair(row)
        kind = held.get(key)
        if kind == "role_holds":
            check(row["reason"] == ROLE_HOLD and (row["prior_decision"] or {}).get("decision") == "hold",
                  "missing historical role hold")
        if kind == "earlier_skip":
            check(row["disposition"] == "skipped" and row["position"] < positions[later],
                  "earlier skip drift")
        item = load(row)
        if isinstance(item, Withheld):
            check(control is not None and key != driver._key(scope["control"]), "control cannot be withheld")
            return item
        if kind == "outside_cap":
            snapshot = item["snapshot"]
            check("outside_stored_cap" in snapshot["issues"]
                  and (snapshot["classification_rank"], snapshot["classification_count"]) == (16, 40),
                  "historical classification control drift")
        packets[str(row["position"])] = item
        return item

    previous = None
    if saved is not None:
        prior = json.loads(saved)
        check(prior["release_sha256"] == driver._hash(release) and prior["bindings"] == bindings
              and isinstance(prior["audit"], dict), "saved input drift")
        previous = q.serialized(prior["audit"])
    result = driver.audit(prefix, request, packet, reader=reader, display=display, control=control,
                          human=human, saved=previous)
    audit = json.loads(result)
    retained = []
    for row in audit["rows"]:
        original = row["original"]
        kind = held.get(q.pair(original))
        if kind:
            status = "held" if "assessment" in row else row["status"]
            check(status in ("held", "withheld") and row["holds"], "unresolved comparison disposition")
            retained.append({"position": original["position"], "category": kind, "status": status})
    check(len(retained) == len(held), "incomplete held controls")
    check(len(packets) == audit["assessed"] and len(packets) + audit["withheld"] == audit["pairs"],
          "incomplete assessment or withholding counts")
    raw = q.serialized({"release_sha256": driver._hash(release), "scope_sha256": driver._hash(scope),
                        "code_sha256": release["code_sha256"], "bindings": bindings, "packets": packets,
                        "retained_controls": retained, "audit": audit,
                        "human_sha256": driver._hash(human) if human else None,
                        "status": "provisional", "promotions": 0})
    check(saved is None or raw == saved, "adapter replay differs")
    return raw


def execute(work, release, scope_sha256, *, reader, display, control=None, human=None, saved=None):
    leads, held = _scope(release, scope_sha256, control)
    if human is not None:
        driver.decision_bundle(human)
    prefix, bindings, load = reconstruct(work, release, leads | held.keys())
    inner = None
    if control is not None:
        # Rebuild the entire first receipt, including its packet, before any other packet.
        scope = {k: release["scope"][k] for k in ("control", "terminal")}
        single = {k: v for k, v in release.items() if k != "replayed_control_sha256"}
        single.update(stage="control", scope=scope)
        root = driver._key(scope["control"])
        pos = str(next(r["position"] for r in prefix["rows"] if q.pair(r) == root))
        explicit = {pos: human[pos]} if human and pos in human else None
        original = _render(single, prefix, bindings, load, held={}, human=explicit, saved=control,
                           control=None, reader=reader, display=display)
        inner = q.serialized(json.loads(original)["audit"])
    receipt = _render(release, prefix, bindings, load, held=held, human=human, saved=saved,
                      control=inner, reader=reader, display=display)
    check(code_hashes() == release["code_sha256"], "code changed during review")
    folder = work / COHORT
    check(driver.review._pinned(folder / "SHA256SUMS", release["manifest_sha256"])
          == cohort.manifest(folder, True), "historical files changed during review")
    _base(release)
    return receipt


def main(argv=None):
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    os.environ["GIT_OPTIONAL_LOCKS"] = "0"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("review", "replay"))
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--scope-sha256", required=True)
    parser.add_argument("--control", type=Path)
    for name in ("release", "receipt", "human"):
        parser.add_argument("--" + name, type=Path)
        parser.add_argument("--" + name + "-sha256")
    args = parser.parse_args(argv)

    def pinned(name, required):
        path, sha = getattr(args, name), getattr(args, name + "_sha256")
        if path is None and sha is None and not required:
            return None
        check(path and sha, "missing pinned " + name)
        raw = driver.review._pinned(path, sha)
        check(raw == q.serialized(json.loads(raw)), "expected canonical JSON")
        return raw

    release = json.loads(pinned("release", True))
    saved = pinned("receipt", args.action == "replay")
    check((saved is None) == (args.action == "review"), "unexpected receipt")
    human = pinned("human", False)
    if human is not None:
        human = driver.decision_bundle(json.loads(human))
    control = None
    if args.control:
        check(release["stage"] == "followup", "unexpected control")
        control = driver.review._pinned(args.control, release["replayed_control_sha256"])
    return execute(args.work_root.resolve(), release, args.scope_sha256, reader=input, display=sys.stderr,
                   control=control, human=human, saved=saved)


if __name__ == "__main__":
    sys.stdout.buffer.write(main())
