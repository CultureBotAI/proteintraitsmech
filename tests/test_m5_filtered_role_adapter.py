"""PTM M5 #1902, 2026-12-26. Synthetic dated inputs, prefix, packets and replay.

All data and Git responses are invented in the pytest fixture directory or in
memory. Exercise the real archive readers and both authorized shapes offline.
"""

from collections import Counter, defaultdict
from copy import deepcopy
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_m5_filtered_role_audit import (  # noqa: E402
    CARGO, COAT, FUSE, INDIRECT, MATCH, SORT, TENTATIVE, answers, forbidden, make_case,
)
import m5_filtered_role_adapter as adapter  # noqa: E402
from m5_filtered_role_adapter import cohort, d, digest, driver, q  # noqa: E402


def trait(n):
    return f"CDD:cd{90000000+n}" if n <= 1756 else f"InterPro:IPR{90000000+n}"


def pid(n):
    return f"UniProtKB:Z9X{n:03d}"


def pair(i, j):
    return [trait(i), pid(j)]


def put(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return digest(raw)


def oid(raw):
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw, usedforsecurity=False).hexdigest()


class MemoryGit:
    """Only respond to exact read-only commands on the fixture objects."""

    def __init__(self, root):
        self.root = root
        self.revision = "b" * 40
        self.tree = "c" * 40
        self.objects = {}
        self.manifest = d.build_manifest_text({}).encode()

    def __call__(self, command, *args, data=None):
        if command == "branch":
            return b"m5/yeast-interpro-1902-20261226\n"
        if command == "diff":
            return b""
        if command == "rev-parse":
            if args == ("HEAD", "refs/heads/main", "HEAD^{tree}"):
                return f"{self.revision}\n{self.revision}\n{self.tree}\n".encode()
            if args == ("--path-format=absolute", "--git-common-dir"):
                return str(self.root / ".git").encode()
            path = args[0].split(":", 1)[1]
            assert args == (f"{d.BASE}:{path}", f"{self.revision}:{path}")
            name = self.tree if path == "data/grounding" else oid(self.objects[path])
            return f"{name}\n{name}\n".encode()
        if command == "ls-tree":
            if args[-1] == "data/traits/sequence":
                return "".join(f"{p}\n" for p in self.objects if p.endswith(".yaml")).encode()
            assert args[-1].startswith("data/grounding/")
            return f"{args[-1]}/manifest.json\n".encode()
        if command == "cat-file" and args == ("--batch",):
            assert data.endswith(b"/manifest.json\n")
            return f"{oid(self.manifest)} blob {len(self.manifest)}\n".encode() + self.manifest + b"\n"
        assert command == "cat-file" and args[0] == "blob" and args[1].startswith(self.revision + ":")
        return self.objects[args[1].split(":", 1)[1]]


def table(rows):
    return cohort.table(list(rows[0]), [r.values() for r in rows])


def reserve(work, git, patch, sources):
    rows = [{"trait_id": trait(3000 + n), "protein_id": pid(500 + n),
             "record_path": f"data/traits/sequence/mock/reserved-{n}.yaml"} for n in range(337)]
    refs, lines, profiles, dat, fasta = sources
    shared = pid(100)
    rows[0].update(protein_id=shared, sequence_version=refs[shared]["sequence_version"],
                   sequence_sha256=refs[shared]["sequence_sha256"], registry_row_sha256=lines[shared][1],
                   profile_row_sha256=profiles[shared][2], dat_row_sha256=digest(dat[shared]),
                   fasta_row_sha256=digest(b"".join(fasta[shared])))
    old = [dict(r, path=r["record_path"], status="verified_identity" if i < 257 else "held")
           for i, r in enumerate(rows[:310])]
    for row in old:
        del row["record_path"]
    proposals = []
    for n, row in enumerate(rows[310:332]):
        raw = q.serialized(row)
        git.objects[row["record_path"]] = raw
        proposals.append(dict(row, proposal="first_ten" if n < 10 else "reserve" if n < 18 else "hold",
                              projected_record_sha256=digest(raw)))
    files = [q.serialized({**q.SOURCE_HASHES, "rows": old}), table(proposals), table(proposals[:10]),
             table(rows[332:334]), table(rows[334:])]
    patch.setattr(d, "RESERVATIONS", {name: put(work / name, data)
                                     for name, data in zip(d.RESERVATIONS, files, strict=True)})


def make_join():
    """First historical stop at 420, then 24 additional stops including the terminal."""
    selected = [pair(n, 300 + i % 20) for i, n in enumerate([357, *range(1740, 1764)])]
    roles = [pair(1, 10), pair(2, 10), pair(3, 11)]
    earlier = pair(357, 20)
    skips = roles + [pair(n, 20 + n % 51) for n in (*range(4, 33), *range(358, 424))]
    skips += [earlier] + [pair(n, 20 + (n + 1) % 51) for n in range(358, 390)]
    leads = [pair(101 + n, 100 + n % 17) for n in range(24)]
    context = [pair(125 + n, 130 + n) for n in range(3)]
    cap = pair(128, 133)
    special = {t: p for t, p in leads + context + [cap]}
    links = defaultdict(set)
    for n in (*range(1, 357), *range(358, 1740)):
        links[special.get(trait(n), pid(180))].add(trait(n))
    for n in range(358, 1171):
        links[pid(181)].add(trait(n))
    for n in (*range(1, 31), *range(358, 426)):
        links[pid(190)].add(trait(n))
    for t, p in selected + skips:
        links[p].add(t)
    # No archive entry for the later same-trait carrier or unvisited suffix is needed.
    links[pid(999)].update([trait(357), trait(1764), trait(3000)])
    scope = dict(control=leads[0], terminal=selected[-1], leads=leads, role_holds=roles,
                 context_holds=context, earlier_skip=earlier, outside_cap=cap, later_selection=selected[0])
    return links, selected, sorted(skips), scope


def archives(work, git, patch, links, selected, skips):
    refs, lines, profiles, dat, fasta, examples, paths = {}, {}, {}, {}, {}, {}, {}
    matches = {p for _, p in selected + skips}
    labels = {pid(101): FUSE, pid(102): COAT, pid(130): CARGO, pid(131): INDIRECT, pid(132): TENTATIVE}
    registry, original = [], []
    for i, (p, traits) in enumerate(sorted(links.items()), 1):
        text = MATCH if p in matches else labels.get(p, SORT)
        dr = [f"DR   {t.replace(':', '; ')}; Dummy." for t in sorted(traits)]
        case = make_case(text, trait=min(traits), pid=p, dr=dr, flags="Fragment" if p == pid(190) else "")
        ref, _, index, entries, headers = case["sources"]
        refs.update(ref)
        if p != pid(999):
            dat.update(entries)
            fasta.update(headers)
        profile = index[p][0]
        classes = sorted(traits)
        if p == pid(133):
            classes = [f"CDD:cd{n:08d}" for n in range(15)] + classes + [trait(n) for n in range(2000, 2024)]
        profile.update(traits=classes, axes={t: "SEQUENCE" for t in traits})
        registry.append((json.dumps(ref[p]) + "\n").encode())
        original.append((json.dumps(profile) + "\n").encode())
        lines[p] = (i, digest(registry[-1]))
        profiles[p] = (profile, i, digest(original[-1]))
        if p in (pid(180), pid(181), pid(190), pid(999)) or 20 <= int(p[-3:]) <= 70:
            continue
        ex = json.loads(case["record_bytes"])["canonical_examples"][0]
        ex["family_classifications"] = classes[:12]
        for t in traits:
            examples.setdefault(t, []).append(ex)
    for t in {t for t, _ in selected + skips} | examples.keys():
        db, local = t.lower().split(":")
        paths[t] = f"data/traits/sequence/domain/{db}/fixture-{local}.yaml"
        git.objects[paths[t]] = q.serialized({"identifier": t, "label": "Amber", "trait_axis": "SEQUENCE",
                                             "canonical_examples": examples.get(t, [])})
    git.objects[q.REGISTRY] = b"".join(registry)
    files = {"dat": work / adapter.DAT, "fasta": work / "archives/mock.gz",
             "profiles": work / "data/profiles/profiles.jsonl"}
    hashes = {"registry": digest(git.objects[q.REGISTRY]), "profiles": put(files["profiles"], b"".join(original)),
              "dat": put(files["dat"], gzip.compress(b"".join(dat.values()), mtime=0)),
              "fasta": put(files["fasta"], gzip.compress(b"".join(sum(fasta.values(), [])), mtime=0))}
    patch.setattr(q, "HASHES", hashes)
    patch.setattr(q, "SOURCE_HASHES", {k + "_sha256": v for k, v in hashes.items()})
    catalog = {"local_path": str(files["fasta"]), "object_sha256": hashes["fasta"],
               "size_bytes": files["fasta"].stat().st_size}
    patch.setattr(d, "CATALOG", put(work / adapter.CATALOG, q.serialized(catalog)))
    return paths, {k: str(v) for k, v in files.items()}, (refs, lines, profiles, dat, fasta)


def freeze(work, git, patch, selected, skips, scope, paths, files, sources):
    folder = work / adapter.COHORT
    one = folder / "one"
    rows, holds, reviews = [], [], cohort.Reviews()
    for t, p in selected + skips:
        raw = git.objects[paths[t]]
        entry = sources[3][p]
        proof = d.role(entry)[0]
        held = [t, p] in scope["role_holds"]
        if held or [t, p] in selected:
            reviews.used[p] = dict(name=sources[0][p]["protein_label"], dat_row_sha256=digest(entry),
                                   proof=proof, decision="hold" if held else "direct",
                                   reason="An invented archived rationale.")
        if [t, p] in selected:
            rows.append(dict(q.identity(p, sources)[0], trait_id=t, protein_id=p, record_path=paths[t],
                             record_sha256=digest(raw), blob=oid(raw), function_evidence=proof,
                             prior={"strict": 0, "examples": 5}, projected={"strict": 1},
                             unchanged_siblings=4, protein_used_on_other_reserved_trait=False))
        else:
            reason = adapter.ROLE_HOLD if held else "no_unique_existing_example"
            holds.append([d.TAXA[0], t, p, reason, paths[t], digest(raw)])
    flat = [cohort.flatten(row, i, reviews) for i, row in enumerate(rows, 1)]
    control = q.serialized({"rows": rows[:1]})
    initial = cohort.table(cohort.HOLD_KEYS, holds[:33])
    patch.setattr(cohort, "ORIGINALS", {"control.json": digest(control), "holds.tsv": digest(initial)})
    plan = dict(base=d.BASE, dry_run=True, limit=1, one_carrier_per_trait=True, work_root=str(work),
                inputs=files, registry=q.REGISTRY, registry_blob=oid(git.objects[q.REGISTRY]),
                reservation_sha256=d.RESERVATIONS, source_sha256=q.HASHES, catalog_sha256=d.CATALOG,
                launcher_sha256=d.file_hash(Path(cohort.__file__)), role_helper_sha256=d.file_hash(Path(d.__file__)),
                evidence_helper_sha256=d.file_hash(Path(q.__file__)), decision_sha256=cohort.DECISION,
                original_sha256=cohort.ORIGINALS)
    prefix = dict(pairs=420, traits=357, skips=33)
    stats = dict(ordering=["S288C", "Arabidopsis", "trait_id", "primary_accession"], tier=d.TAXA[0],
                 ordered_unreserved_pairs_visited=2805, prior_skips=131, reserved_traits_in_join=1,
                 reserved_pairs_in_join=0, selected_overlap=0, manifests=d.qualification()[2],
                 distinct_traits_visited=1763, visits_by_taxon={d.TAXA[0]: 2805},
                 prefix_counts={adapter.MISSED: 2551, "fragment": 98, "ordered_traits_opened": 123,
                                adapter.ROLE_HOLD: 3, "no_unique_existing_example": 128})
    for dest, count, stop in ((one, 1, 33), (folder, 25, 131)):
        if count == 25:
            plan.update(limit=25, verified_control_sha256=d.file_hash(one / "verified.json"))
            put(folder / "qa.md", b"Invented archive\n")
        plan_sha = put(dest / "plan.json", q.serialized(plan))
        totals = cohort.summarize(rows[:count], holds[:stop])
        dry = dict(rows=rows[:count], selection=stats, prefix=prefix, dry_run=True, totals=totals,
                   plan_sha256=plan_sha)
        artifacts = {"candidates.tsv": table(flat[:count]), "holds.tsv": cohort.table(cohort.HOLD_KEYS, holds[:stop]),
                     "role-review.json": reviews.finish(), "dry-run.json": q.serialized(dry)}
        if count == 1:
            artifacts["control.json"] = control
        hashes = {name: put(dest / name, raw) for name, raw in artifacts.items()}
        verified = dict(plan_sha256=plan_sha, totals=totals, prefix=prefix, artifacts=hashes,
                        replay="byte-identical", persisted_readback=True, launcher_sha256=plan["launcher_sha256"],
                        original_control_sha256=digest(control))
        put(dest / "verified.json", q.serialized(verified))
        put(dest / "SHA256SUMS", cohort.manifest(dest, count == 25))
    return d.file_hash(folder / "SHA256SUMS")


@pytest.fixture(scope="module")
def fixture(tmp_path_factory):
    work = tmp_path_factory.mktemp("invented")
    git = MemoryGit(work)
    with pytest.MonkeyPatch.context() as patch:
        for module in (q, d, cohort):
            patch.setattr(module, "git", git)
        patch.setattr(d, "BASE", "d" * 40)
        patch.setattr(cohort, "DECISION", digest(b"synthetic historical decision"))
        links, selected, skips, scope = make_join()
        data = archives(work, git, patch, links, selected, skips)
        reserve(work, git, patch, data[2])
        manifest = freeze(work, git, patch, selected, skips, scope, *data)
        single = dict(revision=git.revision, tree=git.tree, code_sha256=adapter.code_hashes(),
                      manifest_sha256=manifest, stage="control",
                      scope={k: scope[k] for k in ("control", "terminal")})
        yield work, git, single, scope


def run(fixture, release, *, responses=(), **kwargs):
    iterator = iter(responses)
    raw = adapter.execute(fixture[0], release, driver._hash(release["scope"]), display=io.StringIO(),
                          reader=lambda: next(iterator), **kwargs)
    assert next(iterator, None) is None
    return raw


def followup(fixture, saved):
    return dict(fixture[2], stage="followup", scope=fixture[3], replayed_control_sha256=digest(saved))


def test_replay_from_another_clone_reads_the_sealed_profiles(fixture, tmp_path, monkeypatch):
    work, git, single, _ = fixture
    first = run(fixture, single, responses=answers("direct"))
    monkeypatch.setattr(git, "root", tmp_path)
    assert run(fixture, single, saved=first) == first
    plan = json.loads((work / adapter.COHORT / "plan.json").read_bytes())
    archived = Path(plan["inputs"]["profiles"])
    alias = tmp_path / "alias"
    alias.symlink_to(work, target_is_directory=True)
    plan["inputs"]["profiles"] = str(alias / archived.relative_to(work))
    adapter._sources(work, plan, git.revision)
    altered = tmp_path / "data/profiles/profiles.jsonl"
    put(altered, archived.read_bytes() + b'{"accession":"new"}\n')
    plan["inputs"]["profiles"] = str(altered)
    with pytest.raises(ValueError, match="input hash differs"):
        adapter._sources(work, plan, git.revision)
    plan["inputs"]["profiles"] = "data/profiles/profiles.jsonl"
    with pytest.raises(ValueError, match="invalid profile archive"):
        adapter._sources(work, plan, git.revision)


def test_dated_layout_single_then_separate_followup_and_replay(fixture, monkeypatch):
    work, _, single, scope = fixture
    seen = []
    original = adapter.build_packet

    def observe(visit, *args):
        seen.append([visit.trait_id, visit.protein_id])
        return original(visit, *args)

    monkeypatch.setattr(adapter, "build_packet", observe)
    before = {p: d.file_hash(p) for p in work.rglob("*") if p.is_file()}
    first = run(fixture, single, responses=answers("direct"))
    assert seen == [scope["control"]]
    assert run(fixture, single, saved=first) == first
    one = json.loads(first)
    assert len(one["packets"]) == one["audit"]["pairs"] == 1
    assert one["bindings"]["reserved"] == 337 and one["bindings"]["combined"] == 362
    assert one["bindings"]["historical_reviewer_kind"] == "unspecified"
    assert one["audit"]["historical_counts"] == {"selected": 25, "filtered": 2551, "excluded": 98, "skipped": 131}
    assert one["audit"]["reviewer_kinds"] == {"ai": 1}
    assert next(iter(one["packets"].values()))["exclusions"]["shared_reserved_protein"]
    release = followup(fixture, first)
    # Deliberately use the same conservative answer for every newly opened context.
    seen.clear()
    many = run(fixture, release, responses=answers("unclear") * 31, control=first)
    assert len(seen) == 32 and seen[0] == scope["control"]
    assert run(fixture, release, control=first, saved=many) == many
    result = json.loads(many)
    audit = result["audit"]
    assert audit["status"] == "provisional" and audit["promotions"] == result["promotions"] == 0
    assert audit["pairs"] == len(result["packets"]) == 32 and audit["reviewer_kinds"] == {"ai": 32}
    held = scope["role_holds"] + scope["context_holds"] + [scope["earlier_skip"], scope["outside_cap"]]
    assert [list(q.pair(row["original"])) for row in audit["rows"]] == sorted(scope["leads"] + held)
    assert Counter(h["category"] for h in result["retained_controls"]) == {
        "role_holds": 3, "context_holds": 3, "outside_cap": 1, "earlier_skip": 1}
    assert all(h["status"] == "held" for h in result["retained_controls"])
    by_pair = {q.pair(r["original"]): r for r in audit["rows"]}
    assert by_pair[tuple(scope["control"])] == one["audit"]["rows"][0]
    assert by_pair[tuple(scope["role_holds"][0])]["original"]["prior_decision"]["decision"] == "hold"
    assert "same_trait_selected_elsewhere" in by_pair[tuple(scope["earlier_skip"])]["holds"]
    assert "outside_stored_cap" in by_pair[tuple(scope["outside_cap"])]["holds"]
    assert b'"sequence":' not in many and str(work).encode() not in many
    assert before == {p: d.file_hash(p) for p in work.rglob("*") if p.is_file()}


@pytest.mark.parametrize("change", ["lead", "negative", "duplicate", "control", "stage", "code", "missing"])
def test_closed_release_rejected_before_access(fixture, monkeypatch, change):
    marker = b"fixture checkpoint"
    release = deepcopy(followup(fixture, marker))
    roster = release["scope"]
    expected = driver._hash(roster)
    if change == "lead":
        roster["leads"][2] = pair(129, 102)
    elif change == "negative":
        roster["context_holds"][2] = pair(129, 180)
    elif change == "control":
        roster["control"] = roster["leads"][1]
    elif change == "code":
        release["code_sha256"].clear()
    elif change == "duplicate":
        roster["role_holds"][0] = roster["earlier_skip"]
        expected = driver._hash(roster)
    elif change == "stage":
        release["stage"] = "control"
    else:
        marker = None
    monkeypatch.setattr(adapter, "reconstruct", forbidden)
    errors = {"stage": "only the single control", "code": "adapter or dependency",
              "missing": "separate release", "duplicate": "overlapping scope"}
    with pytest.raises(ValueError, match=errors.get(change, "independent roster mismatch")):
        adapter.execute(fixture[0], release, expected, reader=forbidden, display=io.StringIO(), control=marker)


def test_control_wrapper_and_evidence_are_rechecked_before_other_packets(fixture, monkeypatch):
    single = fixture[2]
    changed = json.loads(run(fixture, single, responses=answers("direct")))
    next(iter(changed["packets"].values()))["context"]["functions"][0]["text"] = "Drift"
    raw = q.serialized(changed)
    original = adapter.build_packet

    def guarded(visit, *args):
        assert [visit.trait_id, visit.protein_id] == single["scope"]["control"]
        return original(visit, *args)

    monkeypatch.setattr(adapter, "build_packet", guarded)
    with pytest.raises(ValueError, match="adapter replay"):
        run(fixture, followup(fixture, raw), control=raw)


@pytest.mark.parametrize("change, message", [
    ("manifest", "input digest mismatch"), ("helper", "historical plan or helper drift"), ("revision", "release drift"),
    ("terminal", "ledger membership or terminal drift"), ("reserved", "installed reservation drift"),
    ("record", "trait drift"), ("role", "decision"), ("profile", "shared reservation pin drift"),
    ("hold", "ordered selections, skips or prefix drift"), ("selector", "ordered selections, skips or prefix drift"),
    ("prefix", "archived prefix accounting drift"),
])
def test_drift_fails_closed(fixture, monkeypatch, change, message):
    _, git, single, scope = fixture
    release = deepcopy(single)
    if change == "manifest":
        release["manifest_sha256"] = "0" * 64
    elif change == "helper":
        monkeypatch.setattr(cohort, "DECISION", "changed")
    elif change == "revision":
        release["revision"] = "0" * 40
    elif change == "terminal":
        release["scope"]["terminal"] = scope["later_selection"]
    elif change == "reserved":
        monkeypatch.setitem(git.objects, "data/traits/sequence/mock/reserved-310.yaml", b"changed")
    elif change == "record":
        path = next(p for p in git.objects if p.endswith(trait(357).split(":")[1] + ".yaml"))
        monkeypatch.setitem(git.objects, path, b"{}")
    elif change == "profile":
        read_profiles = d.read_profiles

        def altered(*args):
            profiles, links = read_profiles(*args)
            profile, line, _ = profiles[pid(100)]
            profile["name"] += " drift"
            profiles[pid(100)] = profile, line, digest(q.serialized(profile))
            return profiles, links

        monkeypatch.setattr(d, "read_profiles", altered)
    else:
        original = adapter._archive

        def drift(*args):
            plan, dry, holds, reviews, hashes = original(*args)
            if change == "role":
                next(iter(reviews.saved.values()))["dat_row_sha256"] = "changed"
            if change == "hold":
                holds[0], holds[1] = holds[1], holds[0]
            if change == "selector":
                dry["rows"][1], dry["rows"][2] = dry["rows"][2], dry["rows"][1]
            if change == "prefix":
                dry["selection"]["prefix_counts"]["fragment"] -= 1
            return plan, dry, holds, reviews, hashes

        monkeypatch.setattr(adapter, "_archive", drift)
    monkeypatch.setattr(adapter, "build_packet", forbidden)
    with pytest.raises(ValueError, match=message):
        run(fixture, release)


def test_private_cli_pins_and_reviewer_provenance(fixture, tmp_path, monkeypatch):
    work, _, release, _ = fixture

    def flags(name, raw):
        path = tmp_path / (name + ".json")
        return ["--" + name, str(path), "--" + name + "-sha256", put(path, raw)]

    common = ["--work-root", str(work), "--scope-sha256", driver._hash(release["scope"]),
              *flags("release", q.serialized(release))]
    replies = iter(answers("unclear"))
    monkeypatch.setattr("builtins.input", lambda: next(replies))
    receipt = adapter.main(["review", *common])
    monkeypatch.setattr("builtins.input", forbidden)
    saved = flags("receipt", receipt)
    assert adapter.main(["replay", *common, *saved]) == receipt
    with pytest.raises(ValueError, match="digest mismatch"):
        adapter.main(["replay", *common, *saved[:-1], "0" * 64])
    row, = json.loads(receipt)["audit"]["rows"]
    position = str(row["original"]["position"])
    review = dict(row["assessment"]["review"], reviewer_kind="human")
    explicit = {position: {"kind": "explicit_human_decision", "review": review}}
    human = flags("human", q.serialized(explicit))
    imported = adapter.main(["review", *common, *human])
    obj = json.loads(imported)
    assert obj["human_sha256"] == human[-1] and obj["audit"]["reviewer_kinds"] == {"human": 1}
    assert obj["status"] == "provisional" and obj["promotions"] == 0
    replay = ["replay", *common, *flags("receipt", imported)]
    assert adapter.main([*replay, *human]) == imported
    with pytest.raises(ValueError, match="reviewer kind"):
        adapter.main(replay)
    with pytest.raises(ValueError, match="explicit decision"):
        adapter.main(["review", *common, *flags("human", q.serialized(None))])


@pytest.mark.parametrize("field", ["sequence_version", "sequence_sha256", "registry_row_sha256",
                                    "profile_row_sha256", "dat_row_sha256", "fasta_row_sha256"])
def test_shared_protein_pins_cannot_change(fixture, monkeypatch, field):
    original = adapter._reservations

    def drift(*args):
        pairs, rows = original(*args)
        assert field in rows[0]
        rows[0][field] = rows[0][field] + 1 if field == "sequence_version" else "0" * 64
        return pairs, rows

    monkeypatch.setattr(adapter, "_reservations", drift)
    monkeypatch.setattr(adapter, "build_packet", forbidden)
    with pytest.raises(ValueError, match="shared reservation pin"):
        run(fixture, fixture[2])


def test_manifest_membership_and_actual_artifact_bytes(fixture, tmp_path):
    work, _, single, _ = fixture
    source, dest = work / adapter.COHORT, tmp_path / adapter.COHORT
    for path in source.rglob("*"):
        if path.is_file():
            put(dest / path.relative_to(source), path.read_bytes())
    put(dest / "one/role-review.json", q.serialized({}))
    with pytest.raises(ValueError, match="manifest"):
        adapter._archive(tmp_path, single, "unused")
    put(dest / "one/role-review.json", (source / "one/role-review.json").read_bytes())
    put(dest / "unexpected", b"unused")
    with pytest.raises(ValueError, match="archive contents"):
        adapter._archive(tmp_path, single, "unused")
