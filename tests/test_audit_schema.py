"""Schema-quality probes (#496).

The recipe originally pointed to a missing script. CI now runs it directly.

The tests exercise both passing and broken schemas.
A probe that only ever reports OK on the real schema would reproduce the original defect
exactly — a check nobody has seen fire.
"""

from __future__ import annotations

import importlib.util
import pathlib
import subprocess
import sys

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "audit_schema.py"
sys.path.insert(0, str(SCRIPT.parent))


def _load():
    spec = importlib.util.spec_from_file_location("audit_schema", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A = _load()
REAL = A.load_schema(A.SCHEMA)


def _run(schema: dict, tmp_path) -> subprocess.CompletedProcess:
    path = tmp_path / "s.yaml"
    path.write_text(yaml.safe_dump(schema, sort_keys=False), encoding="utf-8")
    traits = tmp_path / "traits"
    traits.mkdir(exist_ok=True)
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--schema",
            str(path),
            "--traits",
            str(traits),
            "--allow-empty-corpus",
            "--show",
            "1000",
        ],
        capture_output=True,
        text=True,
        cwd=REPO,
    )


def test_the_real_schema_is_structurally_coherent(tmp_path):
    """Schema structure does not require a second real-corpus enum-usage scan.

    Named for what it checks. It runs with an empty corpus, so it demonstrates the
    schema's internal coherence and NOT an end-to-end `just audit-schema` as CI runs
    it; the end-to-end path is gated by the recipe in checks.yml (#532).
    """
    out = _run(REAL, tmp_path)
    assert out.returncode == 0, out.stdout[-1500:]
    assert "OK: schema is internally coherent" in out.stdout


def test_an_UNREACHABLE_class_fails(tmp_path):
    """Dead weight that still reaches generated dataclasses and docs."""
    broken = yaml.safe_load(yaml.safe_dump(REAL))
    broken["classes"]["OrphanedThing"] = {"description": "reachable from nothing"}
    out = _run(broken, tmp_path)
    assert out.returncode == 1, out.stdout
    assert "OrphanedThing" in out.stdout


def test_additional_document_roots_are_not_reported_as_dead(tmp_path):
    """Profiles and release-stamped protein references are real document types.

    The first version assumed one root and reported ProfileTrait as unreachable — an audit
    calling a design a defect, which is how a gate loses its credibility.
    """
    out = _run(REAL, tmp_path)
    assert out.returncode == 0, out.stdout[-800:] + out.stderr[-400:]
    # A root can have a string-range advisory without being unreachable.
    assert "every class reachable from a root: yes" in out.stdout
    assert {"ProteinProfile", "ProfileTrait", "ProteinReference"} <= A.reachable_classes(REAL)


def test_a_rule_that_CANNOT_FIRE_fails(tmp_path):
    """A rule whose pattern matches no category enforces nothing while looking exactly
    like enforcement — the same shape as the missing script this file is about."""
    broken = yaml.safe_load(yaml.safe_dump(REAL))
    broken["classes"]["ProteinTraitRecord"]["rules"].append(
        {
            "title": "ghost_rule",
            "preconditions": {"slot_conditions": {"trait_category": {"pattern": "^NOSUCH_"}}},
            "postconditions": {"slot_conditions": {"trait_axis": {"equals_string": "SEQUENCE"}}},
        }
    )
    out = _run(broken, tmp_path)
    assert out.returncode == 1, out.stdout
    assert "ghost_rule" in out.stdout


def test_a_category_prefix_NO_RULE_COVERS_fails(tmp_path):
    """The dangerous direction: a category with no rule binding it to an axis can be filed
    on ANY axis, and every record carrying it validates."""
    broken = yaml.safe_load(yaml.safe_dump(REAL))
    broken["enums"]["ProteinTraitCategoryEnum"]["permissible_values"]["ROGUE_THING"] = {
        "description": "bound to no axis"
    }
    out = _run(broken, tmp_path)
    assert out.returncode == 1, out.stdout
    assert "ROGUE_" in out.stdout


def test_the_documented_axis_free_categories_do_NOT_fail():
    """README: "`UPPER` / `OTHER` are administrative and may appear on any axis." The first
    version flagged both, i.e. reported a documented decision as a defect."""
    assert A.AXIS_FREE_CATEGORIES == {"UPPER", "OTHER"}
    dead, uncovered = A.rule_coverage(REAL)
    assert not dead and not uncovered


def test_a_schema_with_no_classes_does_not_report_a_clean_result(tmp_path):
    """#418/#432/#469 — the guard that this probe examined something."""
    out = _run({"classes": {}, "enums": {}}, tmp_path)
    assert out.returncode == 1
    assert "examined nothing" in out.stdout


def test_unused_enum_values_are_REPORTED_not_failed(tmp_path):
    """A permissible value may be aspirational, so this must not gate. But the number has
    to be visible, or nobody ever prunes one."""
    traits = tmp_path / "traits"
    traits.mkdir()
    (traits / "one.yaml").write_text("trait_axis: SEQUENCE\n", encoding="utf-8")
    path = tmp_path / "s.yaml"
    path.write_text(yaml.safe_dump(REAL, sort_keys=False), encoding="utf-8")
    out = subprocess.run(
        [sys.executable, str(SCRIPT), "--schema", str(path), "--traits", str(traits)],
        capture_output=True,
        text=True,
        cwd=REPO,
    )
    assert out.returncode == 0
    assert "unused permissible values" in out.stdout
    assert "total unused:" in out.stdout


@pytest.mark.parametrize("missing", ["classes", "enums"])
def test_it_survives_a_schema_missing_a_top_level_key(missing, tmp_path):
    """`returncode in (0, 1)` accepted the crash this test is named for -- an uncaught
    exception also exits 1. It asserts NO TRACEBACK instead."""
    broken = {k: v for k, v in yaml.safe_load(yaml.safe_dump(REAL)).items() if k != missing}
    out = _run(broken, tmp_path)
    assert "Traceback" not in out.stderr, out.stderr[-600:]
    assert out.returncode in (0, 1), out.stdout + out.stderr


def test_a_malformed_class_does_not_crash_it(tmp_path):
    """`classes: {Broken: "a string"}` raised AttributeError and exited 1 -- which the old
    assertion accepted as success."""
    broken = yaml.safe_load(yaml.safe_dump(REAL))
    broken["classes"]["Broken"] = "a string, not a mapping"
    out = _run(broken, tmp_path)
    assert "Traceback" not in out.stderr, out.stderr[-600:]


def test_a_rule_binding_the_RIGHT_categories_to_the_WRONG_axis_fails(tmp_path):
    """The probe read only preconditions, so a rule could match every FUNC_* category and
    require EVOLUTION -- mis-axising the whole corpus -- while the audit reported
    "bound to an axis: yes". This is the invariant the PR body calls central."""
    broken = yaml.safe_load(yaml.safe_dump(REAL))
    for rule in broken["classes"]["ProteinTraitRecord"]["rules"]:
        pre = (rule.get("preconditions") or {}).get("slot_conditions") or {}
        if (pre.get("trait_category") or {}).get("pattern", "").startswith("^FUNC"):
            rule["postconditions"]["slot_conditions"]["trait_axis"]["equals_string"] = "EVOLUTION"
    out = _run(broken, tmp_path)
    assert out.returncode == 1, out.stdout
    assert "asserts trait_axis" in out.stdout


def test_a_precondition_this_probe_cannot_EVALUATE_is_reported(tmp_path):
    """A rule keyed on `equals_string` was silently skipped, so a whole class of dead rule
    was unauditable -- and a LIVE one would have made the coverage check emit a false
    failure, since its categories never entered `covered`."""
    broken = yaml.safe_load(yaml.safe_dump(REAL))
    broken["classes"]["ProteinTraitRecord"]["rules"].append(
        {
            "title": "opaque_rule",
            "preconditions": {
                "slot_conditions": {"trait_category": {"equals_string": "SEQ_DOMAIN"}}
            },
            "postconditions": {"slot_conditions": {"trait_axis": {"equals_string": "SEQUENCE"}}},
        }
    )
    out = _run(broken, tmp_path)
    assert out.returncode == 1, out.stdout
    assert "cannot evaluate" in out.stdout


def test_a_ROOT_CLASS_the_schema_no_longer_declares_fails(tmp_path):
    """Additions were asked about; REMOVALS were silent, and that is the direction that
    turns an exemption into a lie."""
    broken = yaml.safe_load(yaml.safe_dump(REAL))
    del broken["classes"]["ProteinProfile"]
    del broken["classes"]["ProfileTrait"]
    out = _run(broken, tmp_path)
    assert out.returncode == 1, out.stdout
    assert "ROOT_CLASSES names" in out.stdout


def test_removing_the_protein_registry_root_fails(tmp_path):
    broken = yaml.safe_load(yaml.safe_dump(REAL))
    del broken["classes"]["ProteinReference"]
    out = _run(broken, tmp_path)
    assert out.returncode == 1, out.stdout
    assert "ROOT_CLASSES names" in out.stdout


def test_an_AXIS_FREE_value_the_enum_no_longer_declares_fails(tmp_path):
    broken = yaml.safe_load(yaml.safe_dump(REAL))
    del broken["enums"]["ProteinTraitCategoryEnum"]["permissible_values"]["UPPER"]
    out = _run(broken, tmp_path)
    assert out.returncode == 1, out.stdout
    assert "AXIS_FREE_CATEGORIES names" in out.stdout


def test_the_axis_free_exemption_is_EXACT_not_a_prefix(tmp_path):
    """Subtracting `c.split("_")[0]` exempted the whole `OTHER_*` namespace, so a genuinely
    unbound `OTHER_UNBOUND_THING` passed. `SEQ_OTHER` / `MIXED_OTHER` already exist, so
    that naming is not hypothetical."""
    broken = yaml.safe_load(yaml.safe_dump(REAL))
    broken["enums"]["ProteinTraitCategoryEnum"]["permissible_values"]["OTHER_UNBOUND_THING"] = {
        "description": "bound to no axis"
    }
    out = _run(broken, tmp_path)
    assert out.returncode == 1, out.stdout
    assert "OTHER_UNBOUND_THING" in out.stdout


def test_enum_usage_counts_LIST_ITEM_keys(tmp_path):
    r"""`- kind: STRUCTURAL` is how every definitions[] entry renders. Anchoring on
    `^\s*kind:` missed 156,386 uses and reported DefinitionKindEnum as 3-of-3 unused."""
    traits = tmp_path / "traits"
    traits.mkdir()
    (traits / "one.yaml").write_text(
        "definitions:\n  - kind: GENERAL\n  - kind: MECHANISTIC\n  - kind: STRUCTURAL\n",
        encoding="utf-8",
    )
    usage, _records = A.enum_usage(REAL, traits)
    kinds = usage.get("DefinitionKindEnum", {})
    assert set(kinds) >= {"GENERAL", "MECHANISTIC", "STRUCTURAL"}, dict(kinds)
    assert sum(kinds.values()) == 3, sum(kinds.values())


def test_schema_only_skips_records_but_keeps_schema_failures(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["audit_schema.py", "--schema-only", "--traits", str(tmp_path)])
    monkeypatch.setattr(A, "enum_usage", lambda *_: pytest.fail("unexpected corpus scan"))
    assert A.main() == 0
    assert "total unused" not in capsys.readouterr().out

    broken = A.load_schema(A.SCHEMA)
    broken["classes"]["ProteinTraitRecord"]["attributes"]["trait_axis"]["range"] = "MissingAxis"
    schema = tmp_path / "broken.yaml"
    schema.write_text(yaml.safe_dump(broken))
    monkeypatch.setattr(sys, "argv", ["audit_schema.py", "--schema-only", "--schema", str(schema)])
    assert A.main() == 1
    assert "MissingAxis" in capsys.readouterr().out


def test_ci_checks_for_trait_files_before_the_fast_audit(tmp_path):
    workflow = yaml.safe_load((REPO / ".github/workflows/checks.yml").read_text())
    steps = workflow["jobs"]["audits"]["steps"]
    audits = {s.get("if"): s["run"] for s in steps if "just audit-schema" in s.get("run", "")}
    assert audits["github.event_name == 'push'"] == "just audit-schema"
    fast = audits["github.event_name != 'push'"]
    assert "just audit-schema --schema-only" in fast
    traits = tmp_path / "data/traits"
    (traits / "empty.yaml").mkdir(parents=True)
    (traits / ".gitkeep").touch()
    command = ["bash", "-ec", "just() { :; }\n" + fast]
    assert subprocess.run(command, cwd=tmp_path).returncode == 1
    (traits / "one.yml").touch()
    assert subprocess.run(command, cwd=tmp_path).returncode == 0


def test_an_unreadable_corpus_is_a_failure_not_a_clean_pass(tmp_path):
    """A probe that read no records must not report a coherent schema (#534).

    The existing guard covered an empty *schema*. Nothing covered an empty *corpus*,
    so a reorganisation, a wrong --traits default, or an early out in enum_usage
    produced a green `just audit-schema` in CI having measured nothing. That is the
    defect class this repo has filed #418, #432, #469 and #500 about.
    """
    path = tmp_path / "s.yaml"
    path.write_text(yaml.safe_dump(REAL, sort_keys=False), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--schema", str(path), "--traits", str(tmp_path / "gone")],
        capture_output=True,
        text=True,
        cwd=REPO,
    )
    assert result.returncode == 1, result.stdout
    assert "read no records" in result.stdout


def test_enum_usage_reports_how_many_records_it_read(tmp_path):
    """The count must come from the scan, not be inferred from empty counters.

    An empty counter cannot tell "read nothing" from "read a corpus using no enum
    values", and only the first is a broken audit.
    """
    traits = tmp_path / "traits"
    (traits / "sequence" / "domain" / "pfam").mkdir(parents=True)
    (traits / "sequence" / "domain" / "pfam" / "a.yaml").write_text(
        "trait_axis: SEQUENCE\n", encoding="utf-8"
    )
    _usage, records = A.enum_usage(REAL, traits)
    assert records == 1
    _usage, records = A.enum_usage(REAL, tmp_path / "absent")
    assert records == 0


def test_enum_usage_follows_the_owner_and_reads_both_roots(tmp_path):
    schema = A.load_schema(A.SCHEMA)
    # Profile traits use plain strings for axis and category. Give profiles
    # their own enum here so missing the profile walk also fails this test.
    schema["enums"]["ProfileSource"] = {"permissible_values": {"IMPORTED": {}, "LOCAL": {}}}
    schema["classes"]["ProteinProfile"]["attributes"]["profile_source"]["range"] = "ProfileSource"
    traits, profiles = tmp_path / "traits", tmp_path / "profiles"
    traits.mkdir()
    profiles.mkdir()
    (traits / "a.yaml").write_text(
        "canonical_examples:\n  - source: CURATOR\n"
        "definitions:\n  - source: CURATOR\n    kind: STRUCTURAL\n"
        "synonyms:\n  - source: UNIPROTKB_API\n"
        "definition: >-\n  kind: GENERAL\n  source: CURATOR\n"
        "# kind: MECHANISTIC\n"
    )
    (traits / "b.yml").write_text("trait_axis: FUNCTION\n")
    (profiles / "c.yml").write_text(
        "profile_source: LOCAL\ntraits:\n  - trait_axis: SEQUENCE\n    trait_category: OTHER\n"
    )
    (profiles / "d.yaml").write_text("profile_source: IMPORTED\n")

    counts, read = A.enum_usage(schema, traits)
    assert read == 4
    assert counts["ExampleSourceEnum"] == {"CURATOR": 1}
    assert counts["DefinitionKindEnum"] == {"STRUCTURAL": 1}
    assert counts["TraitAxisEnum"] == {"FUNCTION": 1}
    assert not counts.get("ProteinTraitCategoryEnum")
    assert counts["ProfileSource"] == {"IMPORTED": 1, "LOCAL": 1}


def test_enum_usage_tolerates_a_bad_byte_in_unrelated_prose(tmp_path):
    traits = tmp_path / "traits"
    traits.mkdir()
    (traits / "damaged.yaml").write_bytes(b"definition: broken \xff prose\ntrait_axis: SEQUENCE\n")
    usage, read = A.enum_usage(REAL, traits)
    assert read == 1
    assert usage["TraitAxisEnum"] == {"SEQUENCE": 1}


def test_range_checks_distinguish_unknown_names_from_review_hints(tmp_path):
    schema = A.load_schema(A.SCHEMA)
    attrs = schema["classes"]["ProteinTraitRecord"]["attributes"]
    # Exercise a LinkML type, the shared import, a local type and a local enum.
    schema["types"] = {"LocalCode": {"typeof": "string"}}
    attrs["sample"] = {"range": "LocalCode"}
    attrs["date_seen"] = {"range": "date"}
    attrs["example_discussion"] = {"range": "Discussion"}
    attrs["sample_status"] = {"range": "MappingStatusEnum"}
    valid = _run(schema, tmp_path)
    assert valid.returncode == 0, valid.stdout + valid.stderr
    assert "ProteinTraitRecord.sample_status" not in valid.stdout

    attrs["sample_status"]["range"] = "MissingStatus"
    missing = _run(schema, tmp_path)
    assert missing.returncode == 1, missing.stdout
    assert "ProteinTraitRecord.sample_status" in missing.stdout
    assert "MissingStatus" in missing.stdout

    attrs["sample_status"]["range"] = "string"
    suspect = _run(schema, tmp_path)
    assert suspect.returncode == 0, suspect.stdout
    assert "ProteinTraitRecord.sample_status" in suspect.stdout
    assert "review" in suspect.stdout.lower()


def test_parity_guide_describes_the_installed_schema_audit():
    guide = (REPO / "docs/fleet-parity.md").read_text()
    assert "its script does not exist" not in " ".join(guide.split())
    assert "dangling ranges" in guide and "TraitMech" in guide
    recipe = (REPO / "justfile").read_text().split("\naudit-schema", 1)[1].split("\n\n", 1)[0]
    assert "scripts/audit_schema.py" in recipe
