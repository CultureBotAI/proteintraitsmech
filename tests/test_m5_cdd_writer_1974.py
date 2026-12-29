"""PTM M5 #1974, 2026-12-29. Offline CDD writer tests with invented examples.

Run focused pytest with -B. All files are synthetic under tmp_path. Git objects,
closure and receipts are simulated. No Git commands or production inputs.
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
import m5_cdd_writer_1974 as task  # noqa: E402
from test_m5_filtered_role_review import make_case  # noqa: E402

io, q, digest, encode = task.io, task.q, task.digest, task.serialized


def save(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return digest(raw)


@pytest.fixture
def case(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "cdd/work"
    review = tmp_path.resolve() / "review/cdd"
    for module in (task, task.prior, io):
        monkeypatch.setattr(module, "ROOT", root)
    monkeypatch.setattr(task, "workspace", lambda args: None)
    monkeypatch.setattr(io.discovery, "role", lambda *_: pytest.fail("role classifier called"))
    state = SimpleNamespace(extra=b"", facts=set(), bound=set(), calls=[])
    monkeypatch.setattr(io.discovery, "qualification", lambda: (state.facts, state.bound, {}))
    slots, rows, paths, registry, blobs = [], [], [], {}, {}
    # Synthetic holds at different positions from any required control.
    for n, carrier in enumerate((1, 2, 3, 4, 5, 6, 1, 7, 2, 4), 1):
        pid, trait = f"UniProtKB:Q9ZZZ{carrier}", f"CDD:cd99{n:06d}"
        fake = make_case("Test only.", trait=trait, pid=pid)
        name, ref = fake["visit"].record_path, fake["sources"][0][pid]
        line = json.dumps(ref).encode() + b"\n"
        registry[pid] = line
        doc = json.loads(fake["record_bytes"])
        doc.update(definition="Synthetic fixture.", definition_source="CDD",
                   trait_category="SEQ_DOMAIN", term_kind="CLASS", mapping_status="SEEDED")
        target = dict(protein_id=pid, **{k: v for k, v in doc["canonical_examples"][0].items()
                                        if k != "protein_id"})
        siblings = [dict(protein_id=f"UniProtKB:Q8YYY{j}", protein_label="Sibling") for j in range(4 + (n == 1))]
        doc["canonical_examples"] = siblings + [target]
        raw = yaml.safe_dump(doc, sort_keys=False).encode()
        path = root / name
        paths.append(path)
        blobs[name] = raw
        slot = dict(rank=n, record_path=name, trait_id=trait, protein_id=pid, example_number=len(siblings) + 1,
                    registry_line=carrier, registry_row_sha256=digest(line), taxon_id=ref["taxon_id"],
                    blob=digest(raw)[:40])
        slots.append(slot)
        row = dict(slot, record_sha256=save(path, raw))
        if carrier in (3, 7):
            row.update(disposition="held", reason="test hold")
        else:
            pins = io.identity_pins(ref)
            after = io.writer.render_link(raw, trait, pid, pins).encode()
            before = dict(examples=len(siblings) + 1, siblings_checked=len(siblings), linked=0, strict=0, qualified=0)
            row.update(disposition="identity_preview", qualification=q.LEGACY, source=target["source"],
                       role_assigned=False, function_evidence=None, coordinate_claims=0, assertion_hits=0,
                       binding_hits=0, full_byte_reversal=True, schema_and_semantics_before_after="pass",
                       review_scope="identity_only", historical_snapshot_exact=True, nonfragment=True,
                       residues_equal=True, reviewed=True, stored_classifications=[trait], classification_rank=1,
                       classification_cap=q._MAX_CLASSIFICATIONS, classification_count=1, fetched_at=target["fetched_at"],
                       reversed_sha256=digest(raw), projected_sha256=digest(after), unchanged_siblings=len(siblings),
                       prior=before, projected=dict(before, strict=1, linked=1), added_fields=pins, **pins)
        rows.append(row)
    blobs[q.REGISTRY] = b"".join(registry.values())
    monkeypatch.setattr(q, "HASHES", {"registry": save(root / q.REGISTRY, blobs[q.REGISTRY])})
    code = {}
    for name in (task.review.SCRIPT, task.review.TEST):
        blobs[name] = name.encode()
        code[name] = digest(blobs[name])
    plan = dict(base=task.review.BASE, tree=task.review.TREE, priority_sha256=task.review.PRIORITY,
                sources=q.HASHES, release=q.RELEASE, cap=q._MAX_CLASSIFICATIONS,
                scope="CDD/name_review", rows=slots, code=code)
    control = dict(rows=rows[:1])
    full = dict(stage="full", base=task.review.BASE, sources=q.HASHES, rows=rows, held=2, projected=8,
                examined=10, writes=0, pending=0, role_claims=0, site_claims=0, approvals=0, promotions=0,
                qualification_changes=0, backfill=False, substitutions=False,
                plan_sha256=digest(encode(plan)), control_sha256=digest(encode(control)))
    for folder in ("pilot-v2", "full-replay"):
        for name, obj in dict(plan=plan, control=control, repeat=control, full=full).items():
            save(review / folder / (name + ".json"), encode(obj))
    monkeypatch.setattr(task, "FULL", digest(encode(full)))
    monkeypatch.setattr(task, "MANIFEST", save(review / "full-checks/SHA256SUMS", b"synthetic"))
    qa = encode([task.FULL, task.MANIFEST, full["plan_sha256"], full["control_sha256"]])
    monkeypatch.setattr(task, "QA", save(review.parent / "lead/cdd-qa.md", qa))

    def git(*args):
        if args[0] in ("rev-parse", "cat-file"):
            prefix, name = args[-1].split(":", 1)
            assert prefix == task.BASE
            return blobs[name] if args[0] == "cat-file" else digest(blobs[name])[:40].encode()
        if args[0] == "ls-files":
            return "".join(f"H {p}\n" for p in sorted(args[3:])).encode()
        assert "diff" in args and task.BASE in args and task.prior.BASE not in args
        if "--summary" in args or "--check" in args:
            return b""
        return state.extra + "".join(f"3\t0\t{p}\n" for p in sorted(blobs) if p.startswith("data/traits/")
                                     and (root / p).read_bytes() != blobs[p]).encode()

    monkeypatch.setattr(io, "git", git)
    writer = io.writer.apply_eligible

    def trace(requests, directory):
        assert directory == root and all(root / r["record_path"] in paths for r in requests)
        state.calls.append([(r["rank"], r["status"]) for r in requests])
        return writer(requests, directory)

    monkeypatch.setattr(io.writer, "apply_eligible", trace)
    saved = {}

    def run(stage="plan", scope="one", **options):
        args = dict(scope=scope, stage=stage, review=review, code_sha256=digest(b"fake"),
                    plan_sha256=saved.get((scope, "plan")) if stage != "plan" else None,
                    apply_sha256=saved.get((scope, "apply")) if stage == "repeat" else None,
                    first_sha256=saved.get(("one", "apply")) if scope == "rest" else None,
                    first_repeat_sha256=saved.get(("one", "repeat")) if scope == "rest" else None)
        raw = task.execute(SimpleNamespace(**{**args, **options}))
        saved[scope, stage] = save(root.parent / f"writer-{scope}" / (stage + ".json"), raw)
        return json.loads(raw)

    state.run, state.files, state.review = run, paths, review
    state.plan, state.full, state.control = plan, full, control
    return state


def test_one_real_editor_and_noop(case):
    before = [p.read_bytes() for p in case.files]
    plan = case.run()
    assert plan["writes"] == 0 and [r["rank"] for r in plan["rows"]] == [1] and not case.calls
    applied = case.run("apply")
    after = [p.read_bytes() for p in case.files]
    assert after[1:] == before[1:] and after[0] != before[0]
    assert applied["writes"] == applied["readback"]["strict_gains"] == applied["readback"]["reversals"] == 1
    assert applied["readback"]["unchanged_siblings"] == 5
    with pytest.raises(ValueError):
        case.run(scope="rest")
    again = case.run("repeat")
    assert again["writes"] == 0 and again["readback"] == applied["readback"]
    assert case.calls == [[(1, "eligible")], [(1, "already_linked")]]
    assert after == [p.read_bytes() for p in case.files]


@pytest.mark.parametrize("change", ["overlap", "order", "control", "role", "promote", "hold", "sibling"])
def test_scope(case, change):
    plan, full, control = deepcopy(case.plan), deepcopy(case.full), deepcopy(case.control)
    if change == "overlap":
        plan["rows"][2]["protein_id"] = full["rows"][2]["protein_id"] = full["rows"][0]["protein_id"]
    elif change == "order":
        full["rows"].reverse()
    elif change == "control":
        control["rows"] = full["rows"][1:2]
    elif change == "role":
        full["rows"][1]["role_assigned"] = True
    elif change == "promote":
        full["promotions"] = 1
    elif change == "hold":
        full["rows"][2]["added_fields"] = {}
    else:
        full["rows"][1]["unchanged_siblings"] += 1
    with pytest.raises(ValueError):
        task.approved(plan, full, control)


@pytest.mark.parametrize("change", ["alias", "unrelated", "other", "held", "replay", "assertion", "binding",
                                    "registry", "projection", "cap", "example"])
def test_fail_closed(case, change):
    row = case.full["rows"][1]
    if change == "alias":
        case.files[0].with_suffix(".alias").hardlink_to(case.files[0])
    elif change == "unrelated":
        case.extra = b"1\t0\tunexpected\n"
    elif change in ("held", "other"):
        case.files[2 if change == "held" else 1].write_bytes(b"changed")
    elif change == "replay":
        (case.review / "full-replay/control.json").write_bytes(b"{}")
    elif change == "assertion":
        case.facts.add(row["trait_id"])
    elif change == "binding":
        case.bound.add(row["record_path"])
    else:
        key = dict(registry="registry_line", projection="projected_sha256",
                   cap="classification_cap", example="example_number")[change]
        row[key] = 0
        with pytest.raises(ValueError):
            task.verify([row], [])
        return
    with pytest.raises(ValueError):
        case.run()
    assert not case.calls


def test_tampered_receipts_and_phase(case):
    with pytest.raises(ValueError):
        case.run("apply")
    case.run()
    with pytest.raises(ValueError):
        case.run("apply", plan_sha256=digest(b"wrong"))
    case.run("apply")
    with pytest.raises(ValueError):
        case.run("repeat", apply_sha256=digest(b"wrong"))
    with pytest.raises(ValueError):
        case.run("apply")
    assert case.calls == [[(1, "eligible")]]


def test_separate_synthetic_rest_and_noop(case):
    def snapshot():
        return {rank: (file.read_bytes(), file.stat().st_ino, file.stat().st_mtime_ns)
                for rank, file in enumerate(case.files, 1)}

    case.run()
    case.run("apply")
    case.run("repeat")
    first = snapshot()
    ranks = [r["rank"] for r in case.full["rows"] if r["rank"] != 1 and r["disposition"] == "identity_preview"]
    held = [r["rank"] for r in case.full["rows"] if r["disposition"] == "held"]
    assert len(ranks) == 7 and len(held) == 2
    plan = case.run(scope="rest")
    assert plan["writes"] == 0 and [r["rank"] for r in plan["rows"]] == ranks
    assert snapshot() == first and len(case.calls) == 2
    applied = case.run("apply", "rest")
    changed = snapshot()
    assert applied["writes"] == 7 and case.calls[-1] == [(r, "eligible") for r in ranks]
    assert all(first[r] == changed[r] for r in [1, *held])
    assert all(digest(changed[r][0]) == case.full["rows"][r - 1]["projected_sha256"] for r in ranks)
    again = case.run("repeat", "rest")
    assert len(case.calls) == 4 and case.calls[-1] == [(r, "already_linked") for r in ranks]
    assert again["writes"] == 0 and again["installed"] == [] and snapshot() == changed
    assert again["readback"] == applied["readback"]
    assert again["readback"]["strict_gains"] == again["readback"]["reversals"] == 8
    assert again["readback"]["unchanged_siblings"] == 33
