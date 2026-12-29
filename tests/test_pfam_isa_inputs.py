"""Offline input-contract tests for the bounded Pfam ISA scanner."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pfam_isa_inputs as inputs  # noqa: E402

REVISION = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True).strip()
CONTROL = json.loads((ROOT / "data/methods/enolase-eno2-reference/protein_registry.jsonl").read_bytes())


def test_documented_archive_members_match_scanner_allowlist():
    guide = (ROOT / "data/methods/sequence-controls.md").read_text(encoding="utf-8")
    section = guide.split("## Persist Pfam ISA occurrences\n", 1)[1].lstrip()
    paragraph = section.split("\n\n", 1)[0]
    members = re.findall(r"\bPF\d{5}\.\d+\b", paragraph)
    assert "(plant-pfam-expansion.tsv)" in paragraph
    assert "(structure-pfam-expansion.tsv)" in paragraph
    assert "(all-taxa-pfam-expansion.tsv)" in paragraph
    assert "(human-mouse-pfam-expansion.tsv)" in paragraph
    assert "(model-organism-pfam-expansion.tsv)" in paragraph
    assert "(yeast-maize-pfam-expansion.tsv)" in paragraph
    assert "(cellular-pfam-expansion.tsv)" in paragraph
    assert "(yeast-plant-pfam-expansion.tsv)" in paragraph
    assert sorted(members + list(inputs.EXPANSION_MODELS)) == sorted(inputs.PILOT_MODELS)


def registry(tmp_path, rows):
    path = tmp_path / "registry.jsonl"
    raw = "".join(inputs.canonical_json(row) + "\n" for row in rows).encode()
    path.write_bytes(raw)
    return path, hashlib.sha256(raw).hexdigest()


def targets(tmp_path, rows, ids=(), release="2026_03"):
    path, digest = registry(tmp_path, rows)
    return inputs.load_targets(path, digest, ids, release, repo=ROOT, revision=REVISION)


def test_canonical_targets_keep_accessions_with_identical_sequence_and_unknown_fragment(tmp_path):
    other = dict(CONTROL, protein_id="UniProtKB:P00001", fragment=True)
    projected, source = targets(tmp_path, [other, CONTROL])
    assert list(projected) == [other["protein_id"], CONTROL["protein_id"]]
    assert projected[other["protein_id"]]["fragment"] is True
    assert projected[CONTROL["protein_id"]]["fragment"] is None
    assert source["registry_rows"] == 2
    assert set(source["control_pin_files"]) == set(inputs.CONTROLS)
    path = tmp_path / "registry.jsonl"
    assert projected[CONTROL["protein_id"]]["registry_line_sha256"] == hashlib.sha256(
        path.read_bytes().splitlines(keepends=True)[1]
    ).hexdigest()


@pytest.mark.parametrize(("changes", "message"), [
    ({"sequence_version": 100}, "differs from pinned"),
    ({"taxon_id": "NCBITaxon:1"}, "differs from pinned"),
    ({"sequence_sha256": "0" * 64}, "does not match sequence"),
    ({"sequence_length": True}, "positive integer"),
    ({"fragment": 1}, "must be true or false"),
    ({"reviewed": False}, "expected a reviewed canonical"),
    ({"protein_id": "UniProtKB:P09104-2", "isoform": 2}, "expected a reviewed canonical"),
])
def test_target_identity_rejects_tamper(tmp_path, changes, message):
    with pytest.raises(ValueError, match=message):
        targets(tmp_path, [dict(CONTROL, **changes)])


def test_selected_subset_and_full_cohort_have_distinct_release_contracts(tmp_path):
    earlier = dict(CONTROL, protein_id="UniProtKB:P00001", uniprot_release="2026_02")
    rows = [earlier, CONTROL]
    assert list(targets(tmp_path, rows, [CONTROL["protein_id"]])[0]) == [CONTROL["protein_id"]]
    with pytest.raises(ValueError, match="expected a reviewed canonical"):
        targets(tmp_path, rows)
    with pytest.raises(ValueError, match="incomplete"):
        targets(tmp_path, rows, ["UniProtKB:P12345"])
    with pytest.raises(ValueError, match="duplicate"):
        targets(tmp_path, [CONTROL, CONTROL])
    with pytest.raises(ValueError, match="duplicate requested"):
        targets(tmp_path, [CONTROL], [CONTROL["protein_id"]] * 2)


def test_registry_snapshot_pin_and_canonical_encoding(tmp_path):
    path, _ = registry(tmp_path, [CONTROL])
    with pytest.raises(ValueError, match="registry SHA-256 mismatch"):
        inputs.load_targets(path, "0" * 64, [], "2026_03", repo=ROOT, revision=REVISION)
    bad = json.dumps(CONTROL).encode() + b"\n"
    path.write_bytes(bad)
    with pytest.raises(ValueError, match="noncanonical"):
        inputs.load_targets(path, hashlib.sha256(bad).hexdigest(), [], "2026_03", repo=ROOT,
                            revision=REVISION)


@pytest.fixture
def test_model(tmp_path, monkeypatch):
    # Private HMM bytes are unnecessary for contract tests. Trust this miniature
    # only inside pytest; the executable retains its fixed release digests.
    raw = b"HMMER3/f [test]\nNAME  Enolase_C\nACC   PF00113.29\nLENG  4\nALPH  amino\nGA    5 6;\n//\n"
    path = tmp_path / "test.hmm"
    path.write_bytes(raw)
    slug, _ = inputs.PILOT_MODELS["PF00113.29"]
    monkeypatch.setitem(inputs.PILOT_MODELS, "PF00113.29", (slug, hashlib.sha256(raw).hexdigest()))
    return path


def test_mapping_binds_hmm_and_git_blobs_in_sparse_checkout(test_model):
    (mapping, raw), = inputs.load_models(ROOT, REVISION, [test_model])
    assert mapping["trait_id"] == "Pfam:PF00113" and mapping["model_accession"] == "PF00113.29"
    assert mapping["sequence_ga"] == 5 and mapping["domain_ga"] == 6
    for key in ("trait", "catalogue"):
        blob = subprocess.check_output(["git", "-C", ROOT, "show", f"{REVISION}:{mapping[key + '_path']}"])
        assert hashlib.sha256(blob).hexdigest() == mapping[key + "_sha256"]
    assert hashlib.sha256(raw).hexdigest() == mapping["model_sha256"]
    assert mapping["mapping_id"] == "isa-mapping:" + mapping["mapping_sha256"]
    assert mapping["mapping_sha256"] == inputs.value_sha256(
        {k: v for k, v in mapping.items() if k not in {"revision", "mapping_id", "mapping_sha256"}}
    )
    with pytest.raises(ValueError, match="duplicate"):
        inputs.load_models(ROOT, REVISION, [test_model] * 2)
    with pytest.raises(ValueError, match="full Git commit"):
        inputs.load_models(ROOT, "HEAD", [test_model])
    test_model.write_bytes(raw.replace(b"5 6", b"1 2"))
    with pytest.raises(ValueError, match="differs from pinned"):
        inputs.load_models(ROOT, REVISION, [test_model])


@pytest.mark.parametrize(("field", "old", "new", "error"), [
    ("catalogue", b"hmmsearch --cut_ga Pfam-A.hmm", b"hmmsearch --cut_nc Pfam-A.hmm", "gathering-cutoff"),
    ("trait", b"identifier: Pfam:PF00113", b"identifier: Pfam:PF03952", "map exactly"),
])
def test_changed_method_or_trait_cannot_borrow_signature(test_model, monkeypatch, field, old, new, error):
    original = inputs._git_blob

    def changed(repo, revision, path):
        raw = original(repo, revision, path)
        return raw.replace(old, new) if (path == inputs.CATALOGUE) == (field == "catalogue") else raw

    monkeypatch.setattr(inputs, "_git_blob", changed)
    with pytest.raises(ValueError, match=error):
        inputs.load_models(ROOT, REVISION, [test_model])


def test_rejects_truncated_archive_even_after_selected_member(tmp_path, monkeypatch, test_model):
    # Exercise publication and EOF verification independently of the large release download.
    monkeypatch.setattr(inputs, "archive_digest", lambda source: None)
    archive = tmp_path / "test.gz"
    output = tmp_path / "profiles"
    archive.write_bytes(gzip.compress(test_model.read_bytes() + b"HMMER3/f unfinished"))
    with pytest.raises(ValueError, match="incomplete HMM"):
        inputs.extract_profiles(archive, ["PF00113"], output)
    assert not output.exists()
    archive.write_bytes(gzip.compress(test_model.read_bytes()))
    inputs.extract_profiles(archive, ["PF00113"], output)
    assert (output / "PF00113.29.hmm").read_bytes() == test_model.read_bytes()
    with pytest.raises(FileExistsError):
        inputs.extract_profiles(archive, ["PF00113"], output)


def test_interrupted_profile_publication_can_retry(tmp_path, monkeypatch, test_model):
    monkeypatch.setattr(inputs, "archive_digest", lambda source: None)
    archive = tmp_path / "models.gz"
    archive.write_bytes(gzip.compress(test_model.read_bytes()))
    destination = tmp_path / "profiles"

    def interrupt(stage, target):
        assert target == destination and not destination.exists()
        assert (stage / "PF00113.29.hmm").read_bytes() == test_model.read_bytes()
        raise InterruptedError("before rename")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", interrupt)
        with pytest.raises(InterruptedError, match="before rename"):
            inputs.extract_profiles(archive, ["PF00113"], destination)
    assert not destination.exists()
    inputs.extract_profiles(archive, ["PF00113"], destination)
    assert (destination / "PF00113.29.hmm").read_bytes() == test_model.read_bytes()


def test_extract_profiles_preserves_preexisting_empty_directory(tmp_path, monkeypatch, test_model):
    archive = tmp_path / "models.gz"
    archive.write_bytes(gzip.compress(test_model.read_bytes()))
    destination = tmp_path / "profiles"
    # Another caller claims this path while our archive read is in progress.
    monkeypatch.setattr(inputs, "archive_digest", lambda source: destination.mkdir())
    with pytest.raises(FileExistsError):
        inputs.extract_profiles(archive, ["PF00113"], destination)
    assert list(destination.iterdir()) == []


def test_unknown_signature_or_unverified_archive_cannot_produce_models(tmp_path):
    bad = tmp_path / "other.hmm"
    bad.write_bytes(b"HMMER3/f\nACC   PF12345.1\n//\n")
    with pytest.raises(ValueError, match="unsupported"):
        inputs.load_models(ROOT, REVISION, [bad])
    output = tmp_path / "profiles"
    with pytest.raises(ValueError, match="archive size"):
        inputs.extract_profiles(bad, ["PF00113"], output)
    assert not output.exists()
    with pytest.raises(ValueError, match="distinct Pfam"):
        inputs.extract_profiles(bad, ["PF12345"], output)
    assert not output.exists()


@pytest.fixture
def cohort(tmp_path, monkeypatch):
    rows = [dict(CONTROL, protein_id="UniProtKB:P00001", fragment=False), CONTROL]
    path, digest = registry(tmp_path, rows)
    path = path.rename(tmp_path / "protein_registry.jsonl")
    projected, _ = inputs.load_targets(path, digest, [], "2026_03", repo=ROOT, revision=REVISION)
    fasta = inputs.canonical_registry_fasta(projected.values())
    flags = b"protein_id\tfragment\nUniProtKB:P00001\tfalse\nUniProtKB:P09104\ttrue\n"
    (tmp_path / "targets.fasta").write_bytes(fasta)
    (tmp_path / "fragments.tsv").write_bytes(flags)
    length = CONTROL["sequence_length"]
    # This miniature private-to-pytest source is outside the production allowlist.
    monkeypatch.setitem(inputs.SWISS_PROT_SOURCES, ("2026_03", "control", "a" * 64),
                        (3, length * 3, 1, 1))
    manifest = {
        "algorithm": "taxon-round-robin-sha256-v1", "seed": "test", "release": "2026_03",
        "source_scope": "control", "complete_input": False, "requested_entries": 2, "input_sha256": "a" * 64,
        "source": {"entries": 3, "taxa": 1, "fragments": 1, "residues": length * 3},
        "cohort": {"entries": 2, "taxa": 1, "fragments": 1, "residues": length * 2,
                   "shortest": length, "longest": length},
        "outputs": {"protein_registry.jsonl": digest, "targets.fasta": hashlib.sha256(fasta).hexdigest(),
                    "fragments.tsv": hashlib.sha256(flags).hexdigest()},
    }
    return tmp_path, manifest, digest, fasta, projected


def bind_fixture(cohort, *, pin=None):
    directory, manifest, digest, fasta, projected = cohort
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode()
    path = directory / "manifest.json"
    path.write_bytes(raw)
    return inputs.bind_cohort(path, pin or hashlib.sha256(raw).hexdigest(), digest, fasta, projected, "2026_03")


def test_verified_cohort_attaches_consistent_flags_after_full_replay(cohort):
    *_, targets = cohort
    assert targets[CONTROL["protein_id"]]["fragment"] is None
    proof = bind_fixture(cohort)
    assert targets[CONTROL["protein_id"]]["fragment"] is True
    assert targets["UniProtKB:P00001"]["fragment"] is False
    assert proof == {**cohort[1], "manifest_sha256": hashlib.sha256((cohort[0] / "manifest.json").read_bytes()).hexdigest()}
    assert bind_fixture(cohort) == proof


@pytest.mark.parametrize(("file", "error"), [
    ("targets.fasta", "FASTA"), ("fragments.tsv", "extra rows"), ("protein_registry.jsonl", "extra rows"),
])
def test_changed_cohort_file_withholds_all_fragment_updates(cohort, file, error):
    directory, *_, targets = cohort
    with (directory / file).open("ab") as stream:
        stream.write(b"extra\n")
    with pytest.raises(ValueError, match=error):
        bind_fixture(cohort)
    assert targets[CONTROL["protein_id"]]["fragment"] is None


@pytest.mark.parametrize("section,key,value,error", [
    ("cohort", "entries", 2.0, "cohort census"), ("cohort", "residues", 10, "cohort census"),
    ("cohort", "taxa", 0, "cohort census"), ("cohort", "shortest", 1, "cohort census"),
    ("cohort", "longest", 5, "cohort census"), ("cohort", "fragments", False, "cohort census"),
    ("source", "fragments", 100, "source census"), ("outputs", "../other", "a" * 64, "output paths"),
    ("outputs", "protein_registry.jsonl", "0" * 64, "full cohort"),
    ("outputs", "fragments.tsv", "1" * 64, "SHA-256 mismatch"),
])
def test_repinned_invalid_cohort_declaration_is_rejected(cohort, section, key, value, error):
    cohort[1][section][key] = value
    with pytest.raises(ValueError, match=error):
        bind_fixture(cohort)
    assert cohort[-1][CONTROL["protein_id"]]["fragment"] is None


def test_cohort_rejects_wrong_pin_subset_and_conflicting_flag(cohort):
    with pytest.raises(ValueError, match="manifest SHA-256"):
        bind_fixture(cohort, pin="f" * 64)
    with pytest.raises(ValueError, match="full cohort"):
        bind_fixture((*cohort[:-1], {CONTROL["protein_id"]: cohort[-1][CONTROL["protein_id"]]}))
    path = cohort[0] / "fragments.tsv"
    data = path.read_bytes().replace(b"P00001\tfalse", b"P00001\ttrue")
    path.write_bytes(data)
    cohort[1]["outputs"]["fragments.tsv"] = hashlib.sha256(data).hexdigest()
    with pytest.raises(ValueError, match="flag conflicts"):
        bind_fixture(cohort)
    assert cohort[-1][CONTROL["protein_id"]]["fragment"] is None


def test_cohort_rechecks_registry_identity_and_consistency_of_source_counts(cohort):
    _, manifest, *_, targets = cohort
    manifest["source"]["entries"] = manifest["cohort"]["entries"]
    with pytest.raises(ValueError, match="source census"):
        bind_fixture(cohort)
    manifest["source"]["entries"] += 1
    targets[CONTROL["protein_id"]]["sequence_version"] += 1
    with pytest.raises(ValueError, match="metadata disagrees"):
        bind_fixture(cohort)
    assert targets[CONTROL["protein_id"]]["fragment"] is None


@pytest.mark.parametrize(("scope", "complete"), [
    ("control", False), ("control", True), ("release", False), ("release", True),
])
def test_sample_and_complete_modes_for_each_scope(cohort, monkeypatch, scope, complete):
    manifest = cohort[1]
    manifest["source_scope"] = scope
    if complete:
        manifest.update(complete_input=True, algorithm="all-accessions-sorted-v1", seed=None)
        manifest["source"] = {k: manifest["cohort"][k] for k in ("entries", "residues", "taxa", "fragments")}
    counts = tuple(manifest["source"][k] for k in ("entries", "residues", "taxa", "fragments"))
    monkeypatch.setitem(inputs.SWISS_PROT_SOURCES, ("2026_03", scope, manifest["input_sha256"]), counts)
    proof = bind_fixture(cohort)
    assert proof["source_scope"] == scope and proof["complete_input"] is complete


@pytest.mark.parametrize(("key", "bad_value", "reason"), [
    ("source_scope", "release", "source digest"), ("source_scope", "subset", "source scope"),
    ("input_sha256", "0" * 64, "source digest"), ("release", "2026_04", "release"),
    ("requested_entries", 2.0, "requested size"), ("requested_entries", True, "requested size"),
    ("requested_entries", 4, "requested size"), ("complete_input", 0, "complete_input"),
    ("complete_input", True, "complete_input"), ("algorithm", "all-accessions-sorted-v1", "sampled input"),
    ("seed", None, "seed"), ("seed", "", "seed"), ("seed", 7, "seed"),
])
def test_repinned_wrong_source_or_projection_mode(cohort, key, bad_value, reason):
    cohort[1][key] = bad_value
    with pytest.raises(ValueError, match=reason):
        bind_fixture(cohort)
    assert cohort[-1][CONTROL["protein_id"]]["fragment"] is None


def test_legacy_manifest_and_repinned_false_full_release_rejected(cohort):
    manifest = cohort[1]
    del manifest["source_scope"], manifest["complete_input"]
    with pytest.raises(ValueError, match="manifest fields"):
        bind_fixture(cohort)
    manifest.update(source_scope="release", complete_input=True, algorithm="all-accessions-sorted-v1",
                    seed=None, input_sha256="a9c3496aa727e61d25d9e1291c9ba28d2c2ad19c0e26569dc083d53ec4169536")
    with pytest.raises(ValueError, match="source census"):
        bind_fixture(cohort)
    manifest["source"] = {"entries": 575748, "residues": 209017843, "taxa": 14919, "fragments": 9308}
    with pytest.raises(ValueError, match="complete_input"):
        bind_fixture(cohort)


def test_complete_control_uses_registered_scope_and_null_seed(cohort):
    # One-record curated control. Exercise receipt validation without allocating a whole release.
    manifest = dict(cohort[1], requested_entries=1, algorithm="all-accessions-sorted-v1", seed=None,
                    complete_input=True, input_sha256="a92b37165ccc002665f75c402d82ea199a6292109fceb371a5a68351cf9f6106",
                    source={"entries": 1, "taxa": 1, "fragments": 0, "residues": 1241})
    inputs._check_selection(manifest, "2026_03", 1)
    for delta, reason in [
        ({"source_scope": "release"}, "source digest"), ({"seed": "used-only-by-samples"}, "null seed"),
        ({"algorithm": "taxon-round-robin-sha256-v1"}, "sorted-accession"), ({"complete_input": 1}, "boolean"),
        ({"source": {**manifest["source"], "entries": True}}, "source census"),
    ]:
        with pytest.raises(ValueError, match=reason):
            inputs._check_selection({**manifest, **delta}, "2026_03", 1)
    with pytest.raises(ValueError, match="source digest"):
        inputs._check_selection(dict(manifest, release="2026_04"), "2026_04", 1)


@pytest.mark.parametrize(("name", "pin", "scope", "count", "fragments", "complete"), [
    ("sample-canary-reviewed", "00cf7389485589b67b42b17e475da59a313cfe79423780bb10b95076c33a707d",
     "control", 1, 0, False),
    ("complete-canary-reviewed", "022f5a4b7d3169a9a988067f8d5bca0c552d895841ba366ab738974940433645",
     "control", 1, 0, True),
    ("pilot-10000-reviewed", "90145b3a0daf1815128ab0aa5d4a26183041574a658404432391eef4f425ce06",
     "release", 10000, 1286, False),
])
def test_reviewed_cohort_readonly(name, pin, scope, count, fragments, complete):
    """Replay artifacts emitted by the reviewed selector without creating a scan generation."""
    root = os.environ.get("PTM_ISA_REVIEWED_COHORTS")
    if not root:
        pytest.skip("set PTM_ISA_REVIEWED_COHORTS to the retained reviewed selector products")
    directory = Path(root) / name
    path = directory / "manifest.json"
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == pin
    sha = json.loads(raw)["outputs"]["protein_registry.jsonl"]
    targets, _ = inputs.load_targets(directory / "protein_registry.jsonl", sha, [], "2026_03",
                                    repo=ROOT, revision=REVISION)
    proof = inputs.bind_cohort(path, pin, sha, inputs.canonical_registry_fasta(targets.values()), targets, "2026_03")
    assert proof["source_scope"] == scope and proof["complete_input"] is complete
    assert len(targets) == count and sum(row["fragment"] for row in targets.values()) == fragments


@pytest.mark.parametrize(("acc", "name", "length", "ga", "slug"), [
    ("PF01559.22", "Zein", 246, 24.6, "zein-pf01559"),
    ("PF05969.17", "PSII_Ycf12", 33, 24.0, "psii-ycf12-pf05969"),
    ("PF06514.18", "PsbU", 93, 24.5, "psbu-pf06514"),
    ("PF06596.17", "PsbX", 39, 25.0, "psbx-pf06596"),
    ("PF07465.19", "PsaM", 29, 21.1, "psam-pf07465"),
    ("PF08041.17", "PetM", 30, 25.1, "petm-pf08041"),
])
def test_family_mapping_requires_the_pinned_category_path_and_model_name(tmp_path, monkeypatch, acc, name, length, ga, slug):
    raw = f"HMMER3/f [test]\nNAME  {name}\nACC   {acc}\nLENG  {length}\nALPH  amino\nGA    {ga} {ga};\n//\n".encode()
    model = tmp_path / "family.hmm"
    model.write_bytes(raw)
    assert inputs.PILOT_MODELS[acc][0] == slug
    monkeypatch.setitem(inputs.PILOT_MODELS, acc, (slug, hashlib.sha256(raw).hexdigest()))
    if acc == "PF08041.17":
        # Exercise the real family path, category and synonym even before #1780 lands.
        # The separate two-revision test below exercises the production pin unchanged.
        path = f"data/traits/sequence/family/pfam/{slug}.yaml"
        current = inputs._git_blob(ROOT, REVISION, path)
        monkeypatch.setattr(inputs, "PETM_TRAIT_SHA256", hashlib.sha256(current).hexdigest())
    (mapping, _), = inputs.load_models(ROOT, REVISION, [model])
    assert mapping["trait_id"] == "Pfam:" + acc.split(".")[0] and mapping["model_name"] == name
    assert mapping["trait_path"] == f"data/traits/sequence/family/pfam/{slug}.yaml"
    original = inputs._git_blob
    for old, wrong in ((b"SEQ_FAMILY", b"SEQ_DOMAIN"), (b"EXACT_SYNONYM", b"RELATED_SYNONYM")):
        def changed(repo, revision, path):
            blob = original(repo, revision, path)
            return blob.replace(old, wrong) if path == mapping["trait_path"] else blob

        monkeypatch.setattr(inputs, "_git_blob", changed)
        with pytest.raises(ValueError, match="map exactly"):
            inputs.load_models(ROOT, REVISION, [model])


def test_petm_production_pin_and_original_git_objects(tmp_path, monkeypatch):
    # Exact Git blobs from ef128429 (subunit IV) and 1bbeec64 (subunit 7).
    # CI need not have the sibling correction branch or any private HMM bytes.
    fixtures = ROOT / "tests/fixtures/petm_isa"
    stale = (fixtures / "subunit-iv.yaml").read_bytes()
    corrected = (fixtures / "subunit-7.yaml").read_bytes()
    stale_sha = "1674277eccd9bd87b2d4dc2a7681786740c89b85b0295eb5291b5f677a15fab0"
    corrected_sha = "eac8a58dbae651c2914874c78349214c22a5a53ec626279e0d460a492160bd00"
    assert hashlib.sha256(stale).hexdigest() == stale_sha
    assert hashlib.sha256(corrected).hexdigest() == corrected_sha == inputs.PETM_TRAIT_SHA256

    model = tmp_path / "petm.hmm"
    model.write_bytes(b"HMMER3/f [test]\nNAME  PetM\nACC   PF08041.17\nLENG  30\nALPH  amino\nGA    25.1 25.1;\n//\n")
    slug, _ = inputs.PILOT_MODELS["PF08041.17"]
    monkeypatch.setitem(inputs.PILOT_MODELS, "PF08041.17", (slug, hashlib.sha256(model.read_bytes()).hexdigest()))
    catalogue = inputs._git_blob(ROOT, REVISION, inputs.CATALOGUE)
    # Neither a parent repository's index nor local hooks should affect the fixture.
    for variable in tuple(os.environ):
        if variable.startswith("GIT_"):
            monkeypatch.delenv(variable)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)

    def git(*args):
        return subprocess.check_output([
            "git", "-C", tmp_path, "-c", f"core.hooksPath={os.devnull}",
            "-c", "user.name=ISA fixture", "-c", "user.email=isa-test", *args,
        ])

    git("init", "-q", "--template=", "--object-format=sha1", "-b", "petm-fixture")
    method = tmp_path / inputs.CATALOGUE
    method.parent.mkdir(parents=True)
    method.write_bytes(catalogue)
    path = "data/traits/sequence/family/pfam/petm-pf08041.yaml"
    trait = tmp_path / path
    trait.parent.mkdir(parents=True)

    def commit(blob):
        trait.write_bytes(blob)
        git("add", "--", path, inputs.CATALOGUE)
        git("commit", "-qm", "PetM fixture")
        return git("rev-parse", "HEAD").decode().strip()

    old, new = commit(stale), commit(corrected)
    (mapping, _), = inputs.load_models(tmp_path, new, [model])
    assert mapping["trait_sha256"] == corrected_sha and mapping["trait_id"] == "Pfam:PF08041"
    assert mapping["trait_path"] == path and mapping["model_name"] == "PetM"
    for original, wrong in ((b"SEQ_FAMILY", b"SEQ_DOMAIN"), (b"EXACT_SYNONYM", b"RELATED_SYNONYM")):
        changed = commit(corrected.replace(original, wrong))
        with pytest.raises(ValueError, match="map exactly"):
            inputs.load_models(tmp_path, changed, [model])
    with pytest.raises(ValueError, match="corrected PetM subunit 7"):
        inputs.load_models(tmp_path, old, [model])

    git("replace", old, new)
    assert git("cat-file", "blob", f"{old}:{path}") == corrected
    with pytest.raises(ValueError, match="corrected PetM subunit 7"):
        inputs.load_models(tmp_path, old, [model])
    blob_id = git("rev-parse", f"{new}:{path}").decode().strip()
    git("update-ref", f"refs/replace/{blob_id}", new)
    assert git("cat-file", "-t", blob_id) == b"commit\n"
    with pytest.raises(ValueError, match="unavailable PTM commit"):
        inputs._require_commit(tmp_path, blob_id)
