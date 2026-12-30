"""PTM M5 #1986, 2026-12-29. Offline fixture tests for the Pfam identity writer.

Run focused pytest with Python -B. Git objects, profile rows and receipt trees
are invented. The registered editor runs only below pytest's tmp_path.
"""

from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts/adhoc"), str(ROOT / "tests")]
import m5_pfam_writer_1986 as task  # noqa: E402
from test_m5_filtered_role_review import make_case  # noqa: E402
from test_m5_cdd_writer_1974 import save  # noqa: E402

io, q, digest, encode = task.io, task.q, task.digest, task.serialized
BASE, TREE = "b" * 40, task.EXPECTED_TREE


def seal(folder, files):
    text = "".join(f"{save(folder / k, v)}  {k}\n" for k, v in files.items())
    return save(folder / "SHA256SUMS", text.encode())


@pytest.fixture
def case(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "pfam/work"
    review = tmp_path.resolve() / "audit/pfam"
    for module in (task, task.prior, io):
        monkeypatch.setattr(module, "ROOT", root)
    monkeypatch.setattr(task, "workspace", lambda a: task.target(a.released_base, a.released_tree))
    state = SimpleNamespace(extra=b"", branch=task.BRANCH, facts=set(), bound=set(), calls=[], seen=[])
    monkeypatch.setattr(io.discovery, "qualification", lambda: (state.facts, state.bound, {}))

    def forbidden(*args, **kwargs):
        pytest.fail("source discovery or role inference")

    for module, key in ((q, "dat_index"), (q, "fasta_index"), (q, "identity"), (io.discovery, "role")):
        monkeypatch.setattr(module, key, forbidden)
    # Synthetic hold and repeated-carrier positions differ from the historical data.
    held = {5, 11, 24, 32}
    ranks = [r for r in range(2, 36) if r not in held]
    assignments = {r: [i % 26] for i, r in enumerate(ranks)}
    assignments.update({r: [i + 26] for i, r in enumerate(sorted(held))})
    assignments[1] = [30, 31]
    traits = {r: f"Pfam:PF99{r:03d}" for r in assignments}
    blobs, paths, registry, profiles, options, rows, slots = {}, {}, {}, {}, {}, [], []
    for i in range(32):
        pid = f"UniProtKB:Q9ZZ{i:02d}"
        classes = sorted(traits[r] for r, indices in assignments.items() if i in indices)
        fake = make_case("Only a fixture.", trait=classes[0], pid=pid)
        ref = fake["sources"][0][pid]
        profile = dict(fake["sources"][2][pid][0], traits=classes, axes=dict.fromkeys(classes, "SEQUENCE"))
        registry[i], profiles[i] = (json.dumps(x).encode() + b"\n" for x in (ref, profile))
        options[i] = dict(protein_id=pid, taxon_id=ref["taxon_id"], registry_line=i + 1,
                          registry_row_sha256=digest(registry[i]))
    for n in range(1, 36):
        trait = traits[n]
        name = f"data/traits/sequence/domain/pfam/synthetic-{trait.split(':')[1].lower()}.yaml"
        examples = [dict(protein_id=f"UniProtKB:Q8YYY{j}", protein_label="Sibling") for j in range(3)]
        original, complete = [], []
        for j, i in enumerate(assignments[n], 1):
            pid = options[i]["protein_id"]
            ref, profile = json.loads(registry[i]), json.loads(profiles[i])
            ex = json.loads(make_case("Fixture.", trait=trait, pid=pid)["record_bytes"])["canonical_examples"][0]
            ex["family_classifications"] = profile["traits"]
            examples.append(dict(protein_id=pid, **{k: v for k, v in ex.items() if k != "protein_id"}))
            slot = dict(options[i], alternative=j, example_number=len(examples))
            original.append(slot)
            if n in held:
                complete.append(dict(slot, disposition="held", reasons=["missing_function_context"]))
                continue
            idx = profile["traits"].index(trait)
            snap = dict(matches=1, example_number=len(examples), fetched_at=ex["fetched_at"], issues=[],
                        classification_count=len(profile["traits"]), classification_rank=idx + 1,
                        example_count=3 + len(assignments[n]), cap=q._MAX_CLASSIFICATIONS)
            complete.append(dict(slot, disposition="source_verified", snapshot=snap, reasons=[], reviewed=True,
                                 residues_equal=True, nonfragment=True, dat_dr_line=9, version_date="2001-01-04",
                                 profile_membership_index=idx, profile_line=i + 1, profile_row_sha256=digest(profiles[i]),
                                 sequence_length=ref["sequence_length"], schema_and_semantics="pass",
                                 source_spans=[{"field": "DE"}, {"field": "CC FUNCTION"}], **io.identity_pins(ref)))
        doc = dict(identifier=trait, label="Synthetic unit", definition="Synthetic fixture.", definition_source="Pfam",
                   trait_axis="SEQUENCE", trait_category="SEQ_DOMAIN", term_kind="CLASS", mapping_status="SEEDED",
                   canonical_examples=examples)
        raw = yaml.safe_dump(doc, sort_keys=False).encode()
        paths[n] = root / name
        blobs[name] = raw
        slot = dict(rank=n, trait_id=trait, record_path=name, blob=digest(raw)[:40], options=original)
        slots.append(slot)
        rows.append(dict(slot, options=complete, record_sha256=save(paths[n], raw),
                         disposition="ambiguous" if n == 1 else complete[0]["disposition"]))
    blobs[q.REGISTRY] = b"".join(registry.values())
    source = root.parent / "profiles.jsonl"
    monkeypatch.setattr(q, "HASHES", {"registry": save(root / q.REGISTRY, blobs[q.REGISTRY]),
                                      "profiles": save(source, b"".join(profiles.values()))})
    code = {}
    for name in ("scripts/adhoc/m5_pfam_review_1981.py", "tests/test_m5_pfam_review_1981.py"):
        blobs[name] = name.encode()
        code[name] = digest(blobs[name])
    plan = dict(base=task.REVIEW, tree="d" * 40, control_rank=2, code=code, stored_cap=q._MAX_CLASSIFICATIONS,
                sources=q.HASHES, release=q.RELEASE, rows=slots)
    control = dict(rows=rows[1:2])
    full = dict(stage="full", base=task.REVIEW, sources=q.HASHES, rows=rows, source_only=True,
                dispositions=dict(source_verified=30, ambiguous=1, held=4), visits=35, options=36, pending=0,
                writes=0, role_claims=0, site_claims=0, qualifications=0, promotions=0, links=0, backfill=False,
                substitutions=False, plan_sha256=digest(encode(plan)), control_sha256=digest(encode(control)))
    files = {"plan.json": encode(plan), "control.json": encode(control), "repeat.json": encode(control)}
    monkeypatch.setattr(task, "CONTROL", seal(review / "control", files))
    files["full.json"] = encode(full)
    monkeypatch.setattr(task, "BATCH", seal(review / "full", files))
    seal(review / "full-replay", files)
    monkeypatch.setattr(task, "FULL", digest(files["full.json"]))
    monkeypatch.setattr(task, "ARCHIVE", save(review / "full-checks/SHA256SUMS", b"fixture"))
    lead = review.parent / "lead"
    monkeypatch.setattr(task, "FIRST_QA", save(lead / "pfam-control.md", b"control"))
    qa = f"{task.ARCHIVE} {task.FULL}".encode()
    monkeypatch.setattr(task, "FINAL_QA", save(lead / "pfam-qa.md", qa))
    pins = (task.FIRST_QA, task.FINAL_QA, full["plan_sha256"], full["control_sha256"])
    monkeypatch.setattr(task, "PREFLIGHT", save(lead / "preflight.md", qa + b" " + " ".join(pins).encode()))

    state.refs = {"HEAD": BASE, "HEAD^{tree}": TREE, BASE + ":data/traits": task.TRAITS_TREE,
                  task.REVIEW + "^{tree}": plan["tree"]}

    def git(*args):
        if args[0] == "branch":
            return state.branch.encode()
        if args[0] == "rev-parse":
            if args[1] in state.refs:
                return state.refs[args[1]].encode()
            if args[1].endswith(":data/grounding"):
                return b"same"
        if args[0] in ("cat-file", "rev-parse"):
            base, key = args[-1].split(":", 1)
            assert base == BASE
            return blobs[key] if args[0] == "cat-file" else digest(blobs[key])[:40].encode()
        if args[0] == "ls-files":
            return "".join(f"H {name}\n" for name in sorted(args[3:])).encode()
        assert "diff" in args and BASE in args and task.REVIEW not in args
        if "--summary" in args or "--check" in args:
            return b""
        return state.extra + "".join(f"3\t0\t{key}\n" for key in sorted(blobs) if key.startswith("data/traits/")
                                     and (root / key).read_bytes() != blobs[key]).encode()

    monkeypatch.setattr(io, "git", git)
    real, project = io.writer.apply_eligible, task.projection

    def writer(requests, directory):
        assert directory == root and all(directory / r["record_path"] == paths[r["rank"]] for r in requests)
        state.calls.append([(r["rank"], r["status"]) for r in requests])
        return real(requests, directory)

    def trace(row, *args):
        state.seen.append(row["rank"])
        return project(row, *args)

    monkeypatch.setattr(io.writer, "apply_eligible", writer)
    monkeypatch.setattr(task, "projection", trace)
    saved = {}

    def run(stage="plan", scope="one", **options):
        args = dict(scope=scope, stage=stage, review=review, profiles=source, released_base=BASE, released_tree=TREE,
                    code_sha256=digest(b"fixture"), write_scope=None if stage == "plan" else scope,
                    plan_sha256=saved.get((scope, "plan")) if stage != "plan" else None,
                    apply_sha256=saved.get((scope, "apply")) if stage == "repeat" else None,
                    first_sha256=saved.get(("one", "apply")) if scope == "rest" else None,
                    first_repeat_sha256=saved.get(("one", "repeat")) if scope == "rest" else None)
        raw = task.execute(SimpleNamespace(**{**args, **options}))
        saved[scope, stage] = save(root.parent / f"writer-{scope}" / (stage + ".json"), raw)
        return json.loads(raw)

    state.paths, state.run, state.ranks, state.review = paths, run, ranks, review
    state.plan, state.control, state.full, state.profiles = plan, control, full, source
    return state


@pytest.mark.parametrize(("ref", "caller_tree"), [
    ("HEAD", TREE),
    ("HEAD^{tree}", TREE),
    ("HEAD^{tree}", "e" * 40),  # Caller and checkout agree on the wrong union.
    (BASE + ":data/traits", TREE),
])
def test_reject_target_drift_before_projection(case, ref, caller_tree):
    case.refs[ref] = "e" * 40
    with pytest.raises(ValueError, match="merged target"):
        case.run(released_tree=caller_tree)
    assert case.seen == case.calls == []


def test_attested_log_index(case):
    logs = case.review / "full-checks"
    logs.rename(case.review / "external-logs")
    plan = case.run()
    assert plan["attested_log_index"] == task.ARCHIVE
    assert plan["preflight_sha256"] == task.PREFLIGHT
    assert not case.calls


def test_registered_one_then_rest(case):
    def snapshot():
        return {r: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns) for r, p in case.paths.items()}

    start = snapshot()
    plan = case.run()
    assert case.seen == [2] and not case.calls and start == snapshot()
    assert plan["writes"] == 0 and [r["rank"] for r in plan["rows"]] == [2]
    first = case.run("apply")
    installed = snapshot()
    assert first["writes"] == first["readback"]["strict_gains"] == first["readback"]["reversals"] == 1
    assert [n for n in start if start[n] != installed[n]] == [2]
    with pytest.raises(ValueError):
        case.run(scope="rest")
    again = case.run("repeat")
    assert again["writes"] == 0 and again["readback"] == first["readback"] and snapshot() == installed
    assert case.calls == [[(2, "eligible")], [(2, "already_linked")]]
    remaining = case.ranks[1:]
    assert len(remaining) == 29
    rest = case.run(scope="rest")
    assert [r["rank"] for r in rest["rows"]] == remaining and snapshot() == installed
    applied = case.run("apply", "rest")
    final = snapshot()
    assert [n for n in installed if installed[n] != final[n]] == remaining
    assert applied["writes"] == 29 and applied["readback"]["strict_gains"] == applied["readback"]["reversals"] == 30
    assert applied["readback"]["unchanged_siblings"] == 90
    assert applied["readback"]["qualification_changes"] == applied["readback"]["coordinate_changes"] == 0
    repeat = case.run("repeat", "rest")
    assert len(case.calls) == 4 and case.calls[-2:] == [[(n, status) for n in remaining]
                                                      for status in ("eligible", "already_linked")]
    assert repeat["writes"] == 0 and repeat["readback"] == applied["readback"] and snapshot() == final
    assert set(case.seen) == set(case.ranks)


@pytest.mark.parametrize("change", ["wrong_control", "hold", "ambiguous", "duplicate", "alternative", "slot",
                                   "historical", "carrier", "role", "link"])
def test_preserve_scope(case, change):
    plan, full, control = deepcopy(case.plan), deepcopy(case.full), deepcopy(case.control)
    rows = full["rows"]
    if change == "wrong_control":
        control["rows"] = rows[2:3]
    elif change == "hold":
        rows[4]["disposition"] = "source_verified"
    elif change == "ambiguous":
        rows[0]["disposition"] = "source_verified"
    elif change == "duplicate":
        rows[-1]["record_path"] = rows[2]["record_path"]
    elif change == "alternative":
        rows[0]["options"].pop()
    elif change == "slot":
        rows[2]["options"][0]["example_number"] += 1
    elif change == "historical":
        rows[2]["options"][0]["snapshot"]["issues"] = ["test"]
    elif change == "carrier":
        for data in (rows, plan["rows"]):
            data[4]["options"][0]["protein_id"] = rows[2]["options"][0]["protein_id"]
    else:
        full["role_claims" if change == "role" else "links"] = 1
    with pytest.raises(ValueError):
        task.approved(plan, full, control)


@pytest.mark.parametrize("change", ["base", "tree", "branch", "partial", "held", "dual", "alias", "extra",
                                   "binding", "evidence", "archive", "qa", "replay", "profile", "existing",
                                   "stale_snapshot", "reversal", "preflight", "attestation", "symlink"])
def test_refuse_before_write(case, change, monkeypatch):
    options = {}
    if change == "base":
        options["released_base"] = task.REVIEW
    elif change == "tree":
        options["released_tree"] = "0" * 40
    elif change == "branch":
        case.branch = "other"
    elif change in ("partial", "held", "dual"):
        case.paths[{"partial": 3, "held": 5, "dual": 1}[change]].write_bytes(b"drift")
    elif change == "alias":
        case.paths[2].with_suffix(".alias").hardlink_to(case.paths[2])
    elif change == "extra":
        case.extra = b"1\t0\tother\n"
    elif change == "binding":
        case.bound.add(case.control["rows"][0]["record_path"])
    elif change == "evidence":
        case.facts.add(case.control["rows"][0]["trait_id"])
    elif change == "symlink":
        logs = case.review / "full-checks"
        logs.symlink_to(logs.rename(case.review / "external-logs"))
    elif change in ("preflight", "attestation"):
        note = case.review.parent / "lead/preflight.md"
        note.write_bytes(b"incomplete")
        if change == "attestation":
            monkeypatch.setattr(task, "PREFLIGHT", digest(note.read_bytes()))
    elif change in ("archive", "qa", "replay", "profile"):
        path = {"archive": case.review / "full-checks/SHA256SUMS", "qa": case.review.parent / "lead/pfam-qa.md",
                "replay": case.review / "full-replay/full.json", "profile": case.profiles}[change]
        path.write_bytes(b"{}\n")
    elif change == "existing":
        coverage = io.discovery.coverage
        monkeypatch.setattr(io.discovery, "coverage", lambda *a: dict(coverage(*a), linked=1))
    elif change == "stale_snapshot":
        snapshot = task.historical._snapshot
        monkeypatch.setattr(task.historical, "_snapshot", lambda *a: dict(snapshot(*a), fetched_at="2000-01-01"))
    elif change == "reversal":
        monkeypatch.setattr(q, "project", lambda *a: digest(b"incorrect projected bytes"))
    with pytest.raises((ValueError, KeyError)):
        case.run(**options)
    assert case.calls == []


def test_wrong_phase_or_saved_receipt(case):
    with pytest.raises(ValueError):
        case.run("apply")
    case.run()
    with pytest.raises(ValueError):
        case.run("apply", write_scope=None)
    with pytest.raises(ValueError):
        case.run("apply", write_scope="rest")
    with pytest.raises(ValueError):
        case.run("apply", plan_sha256=digest(b"wrong"))
    case.run("apply")
    with pytest.raises(ValueError):
        case.run("repeat", apply_sha256=digest(b"wrong"))
    case.run("repeat")
    with pytest.raises(ValueError):
        case.run(scope="rest", first_repeat_sha256=digest(b"wrong"))
    assert case.calls == [[(2, "eligible")], [(2, "already_linked")]]
