"""The writer-safety audit (#492, for #484 item 4).

`record_io.write_record` is the choke point that makes `merge_on_reseed` reachable, and
#455 measured what that protects: a `--force` re-seed shortened 27,784 definitions when
one rule inside it failed to fire. This audit answers "does every writer of a trait record
go through it, or is it a declared exception?".

The tests that matter are the ones proving the audit CATCHES something, because during
development its detector cleared a known writer four times, each for a different reason:
a three-hop loop chain, an expression receiver, a root name it did not guess, and a root
IMPORTED from a sibling module. An audit that clears real writers is worse than none.
"""

from __future__ import annotations

import importlib.util
import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "audit_writers.py"


def _load():
    spec = importlib.util.spec_from_file_location("audit_writers", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A = _load()


def test_the_repo_passes_today():
    out = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True,
                         cwd=REPO)
    assert out.returncode == 0, out.stdout[-1200:]
    assert "OK: every writer of a trait record" in out.stdout


def test_panther_comments_do_not_hide_unregistered_writes(tmp_path, monkeypatch, capsys):
    writers = ("repair_panther_definitions", "enrich_panther_from_subfamilies")
    for name in (*writers, "seed_panther"):  # Both writers import OUT_DIR from the seeder.
        (tmp_path / f"{name}.py").write_bytes((A.SCRIPTS / f"{name}.py").read_bytes())
    monkeypatch.setattr(A, "SCRIPTS", tmp_path)
    monkeypatch.setattr(A, "BYPASS", {})
    monkeypatch.setattr(A, "VALIDATED_WRITERS", {})
    monkeypatch.setattr(A, "registered_editors", set)
    monkeypatch.setattr(sys, "argv", ["audit_writers.py"])
    assert A.main() == 1
    report = capsys.readouterr().out
    for name in writers:
        assert f"{name}: writes trait records in place" in report


def test_the_registry_is_READ_from_the_guard_test_not_copied():
    """Two lists of the same thing is how slugify reached 31 copies (#110). A script added
    to one and not the other would otherwise pass both checks."""
    editors = A.registered_editors()
    assert "enrich_pfam_definitions" in editors
    guard = (REPO / "tests" / "test_inplace_editor_guards.py").read_text(encoding="utf-8")
    for name in editors:
        assert f'"{name}"' in guard


def test_no_script_is_in_BOTH_registries():
    assert not (set(A.BYPASS) & A.registered_editors())
    assert not (set(A.VALIDATED_WRITERS) & set(A.BYPASS))
    assert not (set(A.VALIDATED_WRITERS) & A.registered_editors())


def test_every_bypass_entry_carries_a_reason():
    """"It has always been in the list" is how an allow-list stops being a decision."""
    for name, reason in A.BYPASS.items():
        assert reason and len(reason) > 12, name


def test_every_validated_writer_carries_a_reason_and_uses_the_route():
    for name, reason in A.VALIDATED_WRITERS.items():
        assert reason and len(reason) > 12, name
        source = (REPO / "scripts" / f"{name}.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        assert A.calls_validated_route(tree, allow_transaction=name == "repair_tigrfams_attribution"), name
        assert not A.calls_write_record(tree)
        assert not A.writes_trait_records(tree), name


def test_only_calls_count_as_using_write_record():
    assert A.calls_write_record(ast.parse("write_record(path, record)"))
    assert A.calls_write_record(ast.parse("record_io.write_record(path, record)"))
    assert not A.calls_write_record(ast.parse('message = "write_record()"'))


def test_only_the_imported_grounding_transaction_counts_as_an_indirect_validated_route():
    call = "_install_promotion_transaction([], {})"
    for source in (call, "from unrelated import _install_promotion_transaction\n" + call,
                   "from ground_uniprot_examples import _install_promotion_transaction"):
        assert not A.calls_validated_route(ast.parse(source), allow_transaction=True)
    source = "from ground_uniprot_examples import _install_promotion_transaction\n" + call
    assert A.calls_validated_route(ast.parse(source), allow_transaction=True)
    assert not A.calls_validated_route(ast.parse(source))


# --- the detector, against the four shapes that fooled it -------------------------------

import ast  # noqa: E402


def _writes(src: str) -> bool:
    return A.writes_trait_records(ast.parse(src))


def test_it_sees_the_direct_loop():
    assert _writes('TRAITS = ROOT / "data" / "traits"\n'
                   'for p in TRAITS.rglob("*.yaml"):\n    p.write_text("x")\n')


def test_it_sees_a_THREE_HOP_chain():
    """`paths = sorted(...)` then `for i, path in enumerate(paths)` then
    `path.write_text`. A single-pass detector binds only `paths` and clears the script."""
    assert _writes('TRAITS = ROOT / "data" / "traits"\n'
                   'paths = sorted(TRAITS.rglob("*.yaml"))\n'
                   'for i, path in enumerate(paths):\n    path.write_text("x")\n')


def test_it_sees_an_EXPRESSION_receiver():
    """`(TRAITS / dst / p.name).write_text(...)` -- the receiver is derived from the loop
    variable, not the variable. migrate_axis_split_fixes writes every record that way."""
    # the receiver must NOT mention the loop variable, or the loop-variable rule catches
    # it and this test proves nothing. The first version wrote `(TRAITS / "x" / p.name)`,
    # whose dump contains `id='p'` -- so deleting the rule under test left it green.
    assert _writes('TRAITS = ROOT / "data" / "traits"\n'
                   'for p in TRAITS.rglob("*.yaml"):\n'
                   '    (TRAITS / "x" / "fixed.yaml").write_text("y")\n')


def test_it_does_NOT_fire_on_a_script_that_only_reads():
    """Every audit names a traits root. Naming one is not writing to one."""
    assert not _writes('TRAITS = ROOT / "data" / "traits"\n'
                       'REPORT = ROOT / "reports" / "x.tsv"\n'
                       'for p in TRAITS.rglob("*.yaml"):\n'
                       '    pass\n'
                       'REPORT.write_text("done")\n')


def test_it_does_NOT_fire_on_a_script_with_no_traits_root():
    assert not _writes('RAW = ROOT / "data" / "raw"\n'
                       'for p in RAW.rglob("*.json"):\n    p.write_text("x")\n')


def test_an_UNDECLARED_writer_is_caught(tmp_path):
    """The whole point. A new script that writes records by an undeclared route must fail
    the audit rather than pass silently -- which is how #455 and #148 happened."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "sneaky_writer.py").write_text(
        'from pathlib import Path\n'
        'TRAITS = Path("data") / "traits"\n'
        'for p in TRAITS.rglob("*.yaml"):\n'
        '    p.write_text("clobbered")\n', encoding="utf-8")
    mod = _load()
    mod.SCRIPTS = scripts
    assert mod.writes_trait_records(
        ast.parse((scripts / "sneaky_writer.py").read_text(encoding="utf-8"))), (
        "the audit would not see a new in-place writer")
    assert "sneaky_writer" not in mod.BYPASS and "sneaky_writer" not in mod.registered_editors()


# --- the ENFORCEMENT path, which nothing covered -----------------------------------------

def test_main_EXITS_1_on_an_undeclared_writer(tmp_path, monkeypatch):
    """Four mutations survived the first version of this file because no test ever ran
    `main()` on a failing tree: deleting `return 1`, and disabling the stale-BYPASS, the
    registry-overlap and the examined-nothing guards all stayed green.

    `test_an_UNDECLARED_writer_is_caught` looked end-to-end and was not -- it called
    `writes_trait_records` on a synthetic source and asserted registry membership
    separately, and its `mod.SCRIPTS = scripts` line was assigned and never read.
    """
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "sneaky_writer.py").write_text(
        'from pathlib import Path\n'
        'TRAITS = Path("data") / "traits"\n'
        'for p in TRAITS.rglob("*.yaml"):\n'
        '    p.write_text("clobbered")\n', encoding="utf-8")
    mod = _load()
    monkeypatch.setattr(mod, "SCRIPTS", scripts)
    monkeypatch.setattr(sys, "argv", ["audit_writers.py"])
    assert mod.main() == 1


def test_main_EXITS_1_on_a_stale_bypass_entry(tmp_path, monkeypatch):
    """An allow-list that outlives what it allows silently covers a future script that
    reuses the name."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "harmless.py").write_text("x = 1\n", encoding="utf-8")
    mod = _load()
    monkeypatch.setattr(mod, "SCRIPTS", scripts)
    monkeypatch.setattr(mod, "BYPASS", {"gone_away": "a reason long enough to pass"})
    monkeypatch.setattr(sys, "argv", ["audit_writers.py"])
    assert mod.main() == 1


def test_main_EXITS_1_WHEN_IT_EXAMINED_NOTHING(tmp_path, monkeypatch):
    """#418/#432/#469. The guard whose own comment cites those issues was itself
    uncertified — deleting it left every test green."""
    empty = tmp_path / "scripts"
    empty.mkdir()
    mod = _load()
    monkeypatch.setattr(mod, "SCRIPTS", empty)
    monkeypatch.setattr(mod, "BYPASS", {})
    monkeypatch.setattr(sys, "argv", ["audit_writers.py"])
    assert mod.main() == 1


def test_a_declared_bypass_may_not_name_a_plain_seeder(tmp_path, monkeypatch):
    """BYPASS means "writes records WITHOUT write_record". Subtracting `seeders` from the
    stale check meant `BYPASS["seed_prosite"] = "..."` kept the audit green while asserting
    something false about that script."""
    mod = _load()
    monkeypatch.setattr(sys, "argv", ["audit_writers.py"])
    monkeypatch.setitem(mod.BYPASS, "seed_prosite", "a reason long enough to pass the check")
    assert mod.main() == 1


def test_registered_editor_without_validated_write_fails(tmp_path, monkeypatch):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "unsafe_editor.py").write_text(
        'from pathlib import Path\n'
        '# write_validated_record(...) is only a comment and must not count\n'
        'TRAITS = Path("data") / "traits"\n'
        'for p in TRAITS.rglob("*.yaml"):\n'
        '    p.write_text("unsafe")\n',
        encoding="utf-8",
    )
    guard = tmp_path / "guard.py"
    guard.write_text('EDITORS = [\n    "unsafe_editor",\n]\n', encoding="utf-8")
    mod = _load()
    monkeypatch.setattr(mod, "SCRIPTS", scripts)
    monkeypatch.setattr(mod, "GUARD_TEST", guard)
    monkeypatch.setattr(mod, "BYPASS", {})
    monkeypatch.setattr(sys, "argv", ["audit_writers.py"])

    assert mod.main() == 1


def test_registered_validated_writer_without_validated_write_fails(tmp_path, monkeypatch):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "unsafe_promoter.py").write_text("x = 1\n", encoding="utf-8")
    guard = tmp_path / "guard.py"
    guard.write_text("EDITORS = [\n]\n", encoding="utf-8")
    mod = _load()
    monkeypatch.setattr(mod, "SCRIPTS", scripts)
    monkeypatch.setattr(mod, "GUARD_TEST", guard)
    monkeypatch.setattr(mod, "BYPASS", {})
    monkeypatch.setattr(
        mod,
        "VALIDATED_WRITERS",
        {"unsafe_promoter": "a reason long enough to pass the registry check"},
    )
    monkeypatch.setattr(sys, "argv", ["audit_writers.py"])

    assert mod.main() == 1


def test_report_writers_do_not_hide_record_writes(tmp_path, monkeypatch, capsys):
    names = {
        "build_docs_index": "TRAITS_DIR",
        "build_sequence_structure_alignment": "TRAITS",
        "validate_uniprot_grounding": "DEFAULT_TRAITS",
    }
    for name, root in names.items():
        source = (A.SCRIPTS / f"{name}.py").read_text(encoding="utf-8")
        assert not _writes(source), name
        write = f'for record in {root}.rglob("*.yaml"):\n    record.write_text("x")\n'
        assert _writes(source + "\n" + write), name
        # Exercise main's dispatch under the same filenames as the real modules.
        (tmp_path / f"{name}.py").write_text(f'{root} = ROOT / "data" / "traits"\n' + write)

    monkeypatch.setattr(A, "SCRIPTS", tmp_path)
    monkeypatch.setattr(A, "BYPASS", {})
    monkeypatch.setattr(A, "VALIDATED_WRITERS", {})
    monkeypatch.setattr(A, "registered_editors", lambda: set())
    monkeypatch.setattr(sys, "argv", ["audit_writers.py"])
    assert A.main() == 1
    report = capsys.readouterr().out
    for name in names:
        assert f"{name}: writes trait records" in report


def test_a_helper_can_write_the_record_passed_to_it():
    assert _writes('TRAITS = ROOT / "data" / "traits"\n'
                   'def save(path):\n    path.write_text("x")\n'
                   'for path in TRAITS.glob("*.yaml"):\n    save(path)\n')


def test_literal_rows_keep_the_record_column_visible():
    source = ('TRAITS = ROOT / "data" / "traits"\n'
              'REPORT = ROOT / "reports" / "out.tsv"\n'
              'for p in TRAITS.glob("*.yaml"):\n'
              '    for out, record in ((REPORT, p),):\n')
    assert not _writes(source + '        out.write_text("x")\n')
    assert _writes(source + '        record.write_text("x")\n')


def test_redirecting_an_existing_output_to_traits_is_detected():
    for name, output in [
        ("build_docs_index", 'REPO_ROOT / "docs" / "data"'),
        ("build_sequence_structure_alignment", 'REPO_ROOT / "data" / "equivalence"'),
    ]:
        src = (A.SCRIPTS / f"{name}.py").read_text(encoding="utf-8")
        assert output in src
        assert _writes(src.replace(output, 'REPO_ROOT / "data" / "traits"', 1)), name
