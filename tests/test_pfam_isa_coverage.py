"""Coverage regression checks for the public Pfam tables after #1869, 2026-12-23."""

import base64
import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from adhoc import audit_pfam_isa_coverage as ledger  # noqa: E402


def test_published_coverage():
    result = ledger.audit()
    assert result["tables_revision"] == result["traits_revision"]
    assert set(result["cohorts"]) == set(ledger.EXAMPLES) <= set(ledger.CATALOGUES)
    assert result["cohorts"]["human-mouse"] == {"selections": 212, "traits": 106}
    metrics = result["coverage"]
    assert metrics["traits"] == 402
    assert metrics["selected_occurrences"] == metrics["distinct_protein_trait_pairs"] == 508
    assert metrics["distinct_proteins"] == 455
    assert metrics["missing_taxon_rows"] == metrics["missing_sequence_sha256_rows"] == 40
    # Current canonical coverage may grow independently of the immutable tables.
    assert (metrics["traits_with_canonical_examples"] + metrics["traits_without_canonical_examples"]
            + len(metrics["retired_traits"])) == 402


def test_control_and_plan():
    result = ledger.audit("HEAD", control=True)
    assert result["coverage"]["traits"] == result["coverage"]["selected_occurrences"] == 1
    assert result["coverage"]["missing_sequence_sha256_rows"] == 1
    plan = ledger.audit("HEAD", control=True, plan=True)
    assert plan["cohorts"] == result["cohorts"]
    assert "coverage" not in plan


def test_tampered_example_bytes(monkeypatch):
    original = ledger.inputs._git_blob

    def tamper(repo, revision, path):
        raw = original(repo, revision, path)
        return raw + b"\n" if path.endswith("examples.tsv") else raw

    monkeypatch.setattr(ledger.inputs, "_git_blob", tamper)
    with pytest.raises(ValueError, match="digest"):
        ledger.audit(control=True)


@pytest.mark.parametrize("field,value", [
    ("model_accession", "PF00001.1"),
    ("target_taxon_id", "NCBITaxon:10090"),
    ("taxon_id", "NCBITaxon:10090"),
    ("protein_id", "UniProtKB:INVALID"),
    ("trait_id", "Pfam:PF00001"),
    ("sequence_sha256", ""),
    ("evidence_class", "DISCOVERY"),
    ("uniprot_release", "2026_03"),
    ("occurrence_id", ""),
    ("alignment_from", "0"),
    ("hmm_to", "999999"),
])
def test_corrupt_paired_selection(field, value):
    raw = ledger.inputs._git_blob(ROOT, "HEAD", "data/methods/human-mouse-pfam-examples.tsv")
    rows = list(csv.DictReader(io.StringIO(raw.decode("ascii")), delimiter="\t"))[:2]
    model = rows[0]["model_accession"]
    group = {model: ledger.inputs.PAIRED_MODELS[model]}
    ledger.check_rows("human-mouse", group, rows)
    rows[0][field] = value
    with pytest.raises(ValueError):
        ledger.check_rows("human-mouse", group, rows)


@pytest.mark.parametrize("field,error", [
    ("occurrence_id", "duplicate occurrence"),
    ("protein_id", "duplicate selected protein"),
])
def test_reused_identity(monkeypatch, field, error):
    check = ledger.check_rows

    def reuse(name, models, rows):
        check(name, models, rows)
        if name == "human-mouse":
            rows[1][field] = rows[0][field]

    monkeypatch.setattr(ledger, "check_rows", reuse)
    with pytest.raises(ValueError, match=error):
        ledger.tables("HEAD", False)


@pytest.mark.parametrize("broken", [{}, {"protein_id": "UniProtKB:OTHER"}, {"protein_id": 1}])
def test_bad_canonical_accession_cannot_supply_coverage(broken):
    models, rows, _ = ledger.tables("HEAD", True)
    model, raw = next(ledger.read_traits("HEAD", models))
    record = yaml.safe_load(raw)
    record["canonical_examples"] = [{"protein_id": rows[0]["protein_id"]}, broken]
    with pytest.raises(ValueError, match="invalid canonical protein_id"):
        ledger.summarize(models, rows, [(model, yaml.safe_dump(record).encode())])


def test_changed_canonical_record_and_exact_overlap():
    models, rows, _ = ledger.tables("HEAD", True)
    model, raw = next(ledger.read_traits("HEAD", models))
    record = yaml.safe_load(raw)
    record["canonical_examples"] = [{"protein_id": rows[0]["protein_id"] + "-2"}]
    stats = ledger.summarize(models, rows, [(model, yaml.safe_dump(record).encode())])
    assert stats["traits_with_canonical_examples"] == stats["traits_changed_since_catalogue"] == 1
    assert stats["pairs_in_canonical_examples"] == stats["traits_without_canonical_examples"] == 0
    record["canonical_examples"].append({"protein_id": rows[0]["protein_id"]})
    stats = ledger.summarize(models, rows, [(model, yaml.safe_dump(record).encode())])
    assert stats["traits_with_canonical_examples"] == stats["pairs_in_canonical_examples"] == 1
    record["identifier"] = "Pfam:PF00001"
    with pytest.raises(ValueError, match="identity"):
        ledger.summarize(models, rows, [(model, yaml.safe_dump(record).encode())])
    with pytest.raises(ValueError, match="missing trait"):
        ledger.summarize(models, rows, [])


def run_control(tmp_path, *options, raw=None, filename=None):
    """Run the command, optionally against a throwaway commit holding only `raw` as the control trait."""
    env = dict(os.environ)
    if raw is not None:
        objects = tmp_path / "objects"
        objects.mkdir()
        real = subprocess.check_output(["git", "rev-parse", "--path-format=absolute", "--git-path", "objects"],
                                       cwd=ROOT, text=True).strip()
        # New objects stay in tmp_path. The repository's own store is only read.
        env.update(GIT_OBJECT_DIRECTORY=str(objects), GIT_ALTERNATE_OBJECT_DIRECTORIES=real,
                   GIT_INDEX_FILE=str(tmp_path / "index"))

        def git(*args, data=None):
            identity = ["-c", "user.name=test", "-c", "user.email=test"]
            return subprocess.check_output(["git", *identity, *args], cwd=ROOT, env=env, input=data).decode().strip()

        models, _, _ = ledger.tables("HEAD", True)
        (trait,) = models.values()
        path = f"data/traits/sequence/{trait['category']}/pfam/{filename or trait['slug']}.yaml"
        blob = git("hash-object", "-w", "--stdin", data=raw)
        git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
        options = (*options, "--traits-revision", git("commit-tree", git("write-tree"), "-m", "test"))
    return subprocess.run([sys.executable, "-B", ledger.__file__, "--control", *options],
                          cwd=ROOT, env=env, capture_output=True, text=True)


def control_trait():
    models, rows, _ = ledger.tables("HEAD", True)
    _, raw = next(ledger.read_traits("HEAD", models))
    record = yaml.safe_load(raw)
    record.pop("canonical_examples", None)
    return record, rows[0]["protein_id"]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("duplicate", ["canonical_examples", "identifier", "protein_id"])
def test_duplicate_yaml_key_stops_the_audit(tmp_path, duplicate, reverse):
    record, protein = control_trait()
    listed = "canonical_examples:\n- protein_id: %s\n"
    if duplicate == "canonical_examples":
        pair = ["canonical_examples: []\n", listed % protein]
    elif duplicate == "identifier":
        pair = [f"identifier: {record.pop('identifier')}\n", "identifier: Pfam:PF00001\n"]
    else:
        pair = [listed % protein, "  protein_id: 1\n"]
        if reverse:
            pair = [listed % 1, f"  protein_id: {protein}\n"]
    if reverse and duplicate != "protein_id":
        pair.reverse()
    done = run_control(tmp_path, raw=(yaml.safe_dump(record) + "".join(pair)).encode())
    assert done.returncode != 0
    assert done.stdout == ""
    assert f"Pfam:PF04702: duplicate key {duplicate} at line " in done.stderr


def test_renamed_record_follows_identifier_not_slug(tmp_path):
    record, protein = control_trait()
    record["canonical_examples"] = [{"protein_id": protein}]
    done = run_control(tmp_path, raw=yaml.safe_dump(record).encode(), filename="renamed")
    assert done.returncode == 0, done.stderr
    coverage = json.loads(done.stdout)["coverage"]
    assert coverage["pairs_in_canonical_examples"] == 1
    assert coverage["retired_traits"] == []


def test_retired_record_is_separate_from_live_coverage(tmp_path):
    record, protein = control_trait()
    record["mapping_status"] = "DEPRECATED"
    record["canonical_examples"] = [{"protein_id": protein}]
    done = run_control(tmp_path, raw=yaml.safe_dump(record).encode())
    assert done.returncode == 0, done.stderr
    coverage = json.loads(done.stdout)["coverage"]
    assert coverage["retired_traits"] == ["Pfam:PF04702"]
    assert coverage["traits"] == coverage["selected_occurrences"] == 1
    assert coverage["traits_with_canonical_examples"] == coverage["traits_without_canonical_examples"] == 0
    assert coverage["pairs_in_canonical_examples"] == 0


def test_unrelated_renamed_record_is_not_retirement(tmp_path):
    record, _ = control_trait()
    record["identifier"] = "Pfam:PF00001"
    record["notes"] = "Pfam:PF04702"
    done = run_control(tmp_path, raw=yaml.safe_dump(record).encode(), filename="other")
    assert done.returncode != 0 and not done.stdout
    assert "missing expected trait" in done.stderr


def test_unique_keys_in_a_changed_revision_are_counted(tmp_path):
    record, protein = control_trait()
    record["canonical_examples"] = [{"protein_id": protein}]
    done = run_control(tmp_path, raw=yaml.safe_dump(record).encode())
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert result["traits_revision"] != result["tables_revision"]
    assert result["coverage"]["pairs_in_canonical_examples"] == 1


@pytest.mark.parametrize("mode", [(), ("--plan",)])
@pytest.mark.parametrize("revision", ["", "  ", "no-such-revision"])
def test_unusable_traits_revision_is_not_replaced_by_head(tmp_path, revision, mode):
    done = run_control(tmp_path, *mode, "--traits-revision", revision)
    assert done.returncode != 0
    assert done.stdout == ""


def test_omitted_traits_revision_uses_head(tmp_path):
    done = run_control(tmp_path, "--plan")
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert result["traits_revision"] == result["tables_revision"] == ledger.commit("HEAD")


@pytest.mark.parametrize("damage,problem", [
    (lambda record: [record], "not a mapping"),
    (lambda record: {}, "identifier"),
    (lambda record: record | {"trait_axis": "STRUCTURE"}, "trait_axis"),
    (lambda record: record | {"trait_category": "SEQ_OTHER"}, "trait_category"),
    (lambda record: record | {"canonical_examples": "none"}, "canonical example list"),
])
def test_error_names_the_damaged_trait(damage, problem):
    models, rows, _ = ledger.tables("HEAD", False)
    blobs = list(ledger.read_traits("HEAD", models))
    model, raw = blobs[200]
    blobs[200] = model, yaml.safe_dump(damage(yaml.safe_load(raw))).encode()
    with pytest.raises(ValueError, match=f"^{ledger.trait_id(model)}: .*{problem}"):
        ledger.summarize(models, rows, blobs)


def as_binary(name):
    return "!!binary " + base64.b64encode(name.encode()).decode()


@pytest.mark.parametrize("empty_list", ["absent", "before", "after"])
@pytest.mark.parametrize("name", ["!!null canonical_examples", as_binary("canonical_examples")])
def test_canonical_list_under_a_key_that_is_not_a_string(tmp_path, name, empty_list):
    """Such a key looks like the field, but a lookup by name would miss the list."""
    record, protein = control_trait()
    parts = [f"{name}:\n- protein_id: {protein}\n"]
    if empty_list != "absent":
        parts.insert(0 if empty_list == "before" else 1, "canonical_examples: []\n")
    done = run_control(tmp_path, raw=(yaml.safe_dump(record) + "".join(parts)).encode())
    assert done.returncode != 0
    assert done.stdout == ""
    assert "Pfam:PF04702: field name is not a string" in done.stderr


@pytest.mark.parametrize("name", [
    pytest.param('"canonical_examples "', id="trailing-space"),
    pytest.param("? |\n  canonical_examples\n", id="trailing-newline"),
    pytest.param('"canonical\\u200b_examples"', id="invisible-character"),
    pytest.param("Canonical_Examples", id="capitals"),
])
def test_field_name_that_only_looks_right(tmp_path, name):
    record, protein = control_trait()
    done = run_control(tmp_path, raw=(yaml.safe_dump(record) + f"{name}:\n- protein_id: {protein}\n").encode())
    assert done.returncode != 0
    assert done.stdout == ""
    assert "Pfam:PF04702: malformed field name" in done.stderr


@pytest.mark.parametrize("name", ["!!null protein_id", as_binary("protein_id"), "1", "<<", "[protein_id]"])
def test_example_field_name_that_is_not_a_string(tmp_path, name):
    record, protein = control_trait()
    listed = f"canonical_examples:\n- protein_id: {protein}\n  {name}: {{}}\n"
    done = run_control(tmp_path, raw=(yaml.safe_dump(record) + listed).encode())
    assert done.returncode != 0
    assert done.stdout == ""
    assert "Pfam:PF04702: field name is not a string" in done.stderr


def test_disjoint_yaml_merge_is_refused(tmp_path):
    record, _ = control_trait()
    record.pop("synonyms", None)
    merged = "synonyms:\n- <<: {synonym_text: Vicilin_N}\n  synonym_type: EXACT_SYNONYM\n"
    raw = yaml.safe_dump(record) + merged
    assert yaml.safe_load(raw)["synonyms"][0]["synonym_text"] == "Vicilin_N"
    done = run_control(tmp_path, raw=raw.encode())
    assert done.returncode != 0 and done.stdout == ""
    assert "field name is not a string" in done.stderr


@pytest.mark.parametrize("value", ["omitted", [], None])
def test_canonical_list_presence(tmp_path, value):
    record, _ = control_trait()
    if value != "omitted":
        record["canonical_examples"] = value
    done = run_control(tmp_path, raw=yaml.safe_dump(record).encode())
    if value is None:
        assert done.returncode != 0 and done.stdout == ""
        assert "malformed canonical example list" in done.stderr
    else:
        assert done.returncode == 0, done.stderr
        assert json.loads(done.stdout)["coverage"]["traits_without_canonical_examples"] == 1


@pytest.mark.parametrize("where", ["trait", "example", "synonym"])
def test_field_name_scope(tmp_path, where):
    record, protein = control_trait()
    record["canonical_examples"] = [{"protein_id": protein}]
    record["synonyms"] = [{"synonym_text": "Vicilin_N"}]
    parent, key = {
        "trait": (record, "canonical_examples"),
        "example": (record["canonical_examples"][0], "protein_id"),
        "synonym": (record["synonyms"][0], "synonym_text"),
    }[where]
    parent[key + " "] = parent.pop(key)
    done = run_control(tmp_path, raw=yaml.safe_dump(record).encode())
    if where == "synonym":
        assert done.returncode == 0, done.stderr
        assert json.loads(done.stdout)["coverage"]["pairs_in_canonical_examples"] == 1
    else:
        assert done.returncode != 0 and done.stdout == ""
        assert "malformed field name" in done.stderr


def test_explicit_string_tags_are_counted(tmp_path):
    record, protein = control_trait()
    listed = f"!!str canonical_examples:\n- !!str protein_id: !!str {protein}\n"
    done = run_control(tmp_path, raw=(yaml.safe_dump(record) + listed).encode())
    assert done.returncode == 0, done.stderr
    coverage = json.loads(done.stdout)["coverage"]
    assert coverage["traits_with_canonical_examples"] == coverage["pairs_in_canonical_examples"] == 1


MARKER = "FixtureMarker1882"


@pytest.mark.parametrize("replaced,text,located", [
    ("canonical_examples", f"canonical_examples:\n- protein_id: !!int {MARKER}\n", "protein_id at line "),
    ("canonical_examples", f"canonical_examples:\n- protein_id: !{MARKER} value\n", "protein_id at line "),
    ("canonical_examples", f"canonical_examples: !{MARKER} []\n", "canonical example list at line "),
    ("canonical_examples", f"canonical_examples:\n- protein_id: *{MARKER}\n", "unreadable YAML at line "),
    ("trait_axis", "trait_axis: 2025-02-30\n", "trait_axis at line "),
    ("trait_axis", f"trait_axis: !!float {MARKER}\n", "trait_axis at line "),
    ("trait_category", f"trait_category: {MARKER}\n", "trait_category at line "),
    ("identifier", f"identifier: !!binary {MARKER}=\n", "identifier at line "),
    # The scanner raises a plain Python error for this escape, not a YAML error.
    ("identifier", f'identifier: "{MARKER} \\UFFFFFFFF"\n', "unreadable YAML"),
    ("notes", f"{MARKER}: 1\n{MARKER}: 2\n", "duplicate key at line "),
    ("notes", f"? !!null {MARKER}\n: 1\n", "field name is not a string at line "),
])
def test_yaml_errors_locate_the_record_without_quoting_it(tmp_path, replaced, text, located):
    record, _ = control_trait()
    record.pop(replaced, None)
    done = run_control(tmp_path, raw=(yaml.safe_dump(record) + text).encode())
    assert done.returncode != 0
    assert done.stdout == ""
    message = done.stderr.splitlines()[-1]
    assert message.startswith("ValueError: Pfam:PF04702: ")
    assert located in message
    assert MARKER not in done.stderr


@pytest.mark.parametrize("raw", [
    pytest.param(b"", id="empty"),
    pytest.param(b"\xff\xfe\xff", id="not-text"),
    pytest.param(b"a: 1\n---\nb: 2\n", id="two-documents"),
    pytest.param(b"[" * 5000, id="nested-too-deeply"),
])
def test_unparseable_record_is_located(tmp_path, raw):
    done = run_control(tmp_path, raw=raw)
    assert done.returncode != 0
    assert done.stdout == ""
    assert done.stderr.splitlines()[-1].startswith("ValueError: Pfam:PF04702: ")


def test_unrelated_values_and_cycles_do_not_change_the_count(tmp_path):
    """The audit counts examples. Checking the other fields is the schema validator's job."""
    record, protein = control_trait()
    extra = f"canonical_examples:\n- protein_id: {protein}\nnotes: &loop\n- *loop\n- 2025-02-30\n"
    record.pop("notes", None)
    done = run_control(tmp_path, raw=(yaml.safe_dump(record) + extra).encode())
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["coverage"]["pairs_in_canonical_examples"] == 1


def test_pfam_control_file_hash_on_python_310(tmp_path, monkeypatch):
    import hashlib
    from adhoc.replay_isa_pfam_controls import file_sha

    monkeypatch.delattr(hashlib, "file_digest", raising=False)
    archive = tmp_path / "control"
    archive.write_bytes(b"a" * 1_000_000)
    assert file_sha(archive) == "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"
