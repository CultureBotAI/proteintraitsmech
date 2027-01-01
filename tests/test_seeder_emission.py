"""The seeders' emission helpers, now that there is one of each (#93, #109, #110).

WHAT THIS FILE USED TO BE
-------------------------
A differential harness: it discovered every copy of `yaml_escape`, `folded` and
`slugify` by parsing `scripts/`, and asserted the property each had to satisfy wherever
it lived — because there were 43, 35 and 31 of them, and testing one proved nothing
about the other 42.

That worked. It found three real gaps in `yaml_escape` (#109) and measured that
`slugify` had 28 distinct implementations deciding record FILENAMES (#110). Both are now
consolidated into `scripts/yaml_emit.py`, so the harness is no longer how the behaviour
is tested. It is kept for one job: proving the copies have not come back.

WHY `slugify` STILL HAS 28 DEFINITIONS
---------------------------------------
Deliberately. The 28 differed in exactly two parameters — `max_len` and the `fallback`
for an empty slug — and in nothing else. Picking one would have renamed records under
`ecod/` (34,959), `prosite/` (3,425), `mcsa/` (1,003) and `cazy/` (557). So each seeder
keeps a one-line wrapper passing its own two values to the shared implementation: the
logic is shared, the parameters stay visible at the call site, and nothing is renamed.
`test_every_slugify_delegates_to_the_shared_one` is what stops real logic reappearing.
"""

from __future__ import annotations

import ast
import pathlib
import sys

import pytest
import yaml

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"


def _load(path):
    """Import a script by path, the way the interpreter would when running it.

    Two details are load-bearing and both were learned by getting them wrong:

    * the module must be registered in `sys.modules` BEFORE `exec_module`. `@dataclass`
      with `from __future__ import annotations` resolves annotations through
      `sys.modules[cls.__module__].__dict__`, so an unregistered module makes `seed_obo`
      fail with a baffling `'NoneType' object has no attribute '__dict__'` that reads
      like a defect in the seeder rather than in the loader;
    * `scripts/` must be on `sys.path`, because seeders import their siblings
      (`from yaml_emit import ...`) exactly as they do when run as scripts.
    """
    import importlib.util

    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    name = f"_ptm_{path.stem}"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def _implementations(func_name: str) -> list[tuple[str, object]]:
    """Every distinct source-level implementation of `func_name` under scripts/."""
    seen: dict[str, tuple[str, object]] = {}
    for path in sorted(SCRIPTS.glob("*.py")):
        try:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
        except (SyntaxError, UnicodeDecodeError):
            continue
        node = next((n for n in tree.body
                     if isinstance(n, ast.FunctionDef) and n.name == func_name), None)
        if node is None:
            continue
        text = ast.get_source_segment(src, node) or ""
        if text in seen:
            continue
        try:
            fn = getattr(_load(path), func_name)
        except Exception:
            continue
        seen[text] = (path.name, fn)
    return list(seen.values())


_emit = _load(SCRIPTS / "yaml_emit.py")
yaml_escape, folded, slugify = _emit.yaml_escape, _emit.folded, _emit.slugify


# --- the copies must not come back ----------------------------------------------

def test_yaml_escape_has_exactly_one_implementation():
    """43 copies, 10 of them different, is how the three #109 gaps survived unseen."""
    impls = [n for n, _ in _implementations("yaml_escape")]
    assert impls == ["yaml_emit.py"], f"yaml_escape reappeared in: {impls}"


def test_every_slugify_delegates_to_the_shared_one():
    """A `slugify` may pass parameters; it may not contain logic.

    This is what keeps the 28 wrappers honest. A seeder that grows a real implementation
    again — a different regex, a different strip, a different truncation — starts
    silently deciding filenames on its own, which is #110.
    """
    offenders = []
    for path in sorted(SCRIPTS.glob("*.py")):
        if path.name == "yaml_emit.py":
            continue
        try:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in tree.body:
            if not (isinstance(node, ast.FunctionDef) and node.name == "slugify"):
                continue
            body = [n for n in node.body
                    if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
            ok = (len(body) == 1 and isinstance(body[0], ast.Return)
                  and isinstance(body[0].value, ast.Call)
                  and getattr(body[0].value.func, "id", "") == "_slugify")
            if not ok:
                offenders.append(path.name)
    assert not offenders, f"these carry their own slugify logic: {offenders}"


def test_only_the_non_collapsing_folded_remains():
    """One copy left, and it is kept for a measured reason (#125).

    The two `(key, text) -> str` variants became `yaml_emit.folded_block`, which was
    verified to reproduce both callers' output byte for byte before they were switched.

    `seed_secondary_structure.folded` stays because it returns a `str` where the shared
    one returns a list of lines, so converting means changing its caller too. Its other
    difference — no whitespace collapsing — turns out NOT to be load-bearing: patching
    it to collapse and running `--apply --force` rewrote zero records, because that
    seeder skips records that already exist. The claim that it protects
    `coiled-coil.yaml`'s hand-wrapped definition was checked and did not hold.
    """
    names = sorted(n for n, _ in _implementations("folded"))
    assert names == ["seed_secondary_structure.py", "yaml_emit.py"], names


def test_every_seeder_is_importable():
    """A script that cannot be imported is invisible to every test above."""
    broken = []
    for path in sorted(SCRIPTS.glob("*.py")):
        try:
            _load(path)
        except SystemExit:
            pass
        except Exception as exc:
            broken.append(f"{path.name}: {type(exc).__name__}: {exc}")
    assert not broken, "scripts that fail to import:\n  " + "\n  ".join(broken)


# --- the shared implementation ---------------------------------------------------

ROUND_TRIPS = [
    "plain text", "has: a colon", "trailing space ", " leading space",
    "has # hash", "'single'", 'has "double"', "-leading dash", "*star", "&anchor",
    "[bracket]", "{brace}", "back\\slash", "é unicode ü", "a: b: c", "%percent",
    "|pipe", ">gt", "@at", "`tick`", "", "  ",
    "yes", "no", "on", "off", "true", "false", "null", "None", "1e5", "14-3-3",
    # the three classes that were broken in EVERY copy until this consolidation (#109)
    "123", "0755", "1.5", "-7", "1:30",
    "~", ".inf", ".nan", "-.inf",
    "line\nbreak", "tab\there", "carriage\rreturn",
]


@pytest.mark.parametrize("value", ROUND_TRIPS)
def test_yaml_escape_round_trips(value):
    """The one property the function exists to provide, now with no exceptions.

    The last three groups are the #109 gaps, asserted rather than recorded as a
    baseline because they are fixed. Fixing them changed no existing record: nothing in
    the corpus is a bare numeric, a YAML 1.1 punctuation resolver, or a value carrying a
    control character.
    """
    loaded = yaml.safe_load(f"key: {yaml_escape(value)}\n")["key"]
    assert loaded == value, f"{value!r} came back as {loaded!r} ({type(loaded).__name__})"


def test_folded_collapses_whitespace_so_a_newline_cannot_break_the_block():
    assert folded("one\ntwo   three\n\nfour") == [">-", "  one two three four"]
    assert folded("") == [">-", "  "]


@pytest.mark.parametrize("value", ["Simple Label", "with/slash", "with\\backslash", "..",
                                   ".", "a" * 300, "trailing.", "Ünïcødé", "multi   space",
                                   "PTHR12345:sub"])
def test_slugify_produces_a_usable_filename(value):
    slug = slugify(value)
    assert "/" not in slug and "\\" not in slug, f"{value!r} -> {slug!r}"
    assert slug not in {".", ".."}, f"{value!r} -> {slug!r}"
    assert not slug.startswith("/")


def test_slugify_is_idempotent():
    """Re-slugging a slug must not change it, or a re-run renames files."""
    for value in ["Simple Label", "with/slash", "Ünïcødé", "multi   space"]:
        once = slugify(value)
        assert slugify(once) == once


@pytest.mark.parametrize("max_len,expected", [(60, 60), (70, 70), (80, 80), (None, 300)])
def test_slugify_truncation_is_a_parameter(max_len, expected):
    """The whole reason 28 wrappers survive instead of one hardcoded length.

    ecod/mcsa/obo truncate at 80, cazy at 60, prosite not at all. Hardcoding 70 — the
    23-seeder majority — would have renamed records in all four of those directories.
    """
    assert len(slugify("x" * 300, max_len)) == expected


def test_slugify_fallback_is_a_parameter():
    assert slugify("", 70, "cath") == "cath"
    assert slugify("!!!", 70, "pfam") == "pfam"


# --- #122: a CCD code must not collide with a polymer pseudo-ligand ----------------

def test_biolip_ligand_identifiers_do_not_collide():
    """`ident_token` uppercases, which collapsed `dna` and `DNA` into one record.

    BioLiP's polymer pseudo-ligand `dna` is a nucleic acid with 4,233 rows; the PDB
    Chemical Component `DNA` is 1,4-dihydroxy-2-naphthoic acid with 2. They produced the
    same identifier AND the same filename, so whichever seeded last silently overwrote
    the other — the record described one molecule with the other's counts.

    Exactly one pair collides across BioLiP's 6,020 ligand ids, which is why the fix is
    narrow: the CCD that intrudes on a polymer name moves, the polymer keeps the plain
    token already published in the docs index.
    """
    mod = _load(SCRIPTS / "seed_biolip.py")
    polymers = list(mod.POLYMER_LIGANDS)
    for name in polymers:
        assert mod.ident_token(name) != mod.ident_token(name.upper()), (
            f"polymer {name!r} and CCD {name.upper()!r} share an identifier token")


def test_biolip_colliding_ligands_get_different_filenames():
    """The identifier alone is not enough — the path collided too.

    Fixing only `ident_token` left both writing `...-dna.yaml`, so there was still one
    file and the second record silently did not exist.
    """
    mod = _load(SCRIPTS / "seed_biolip.py")

    class _Lig:
        def __init__(self, ccd):
            self.ccd, self.occ, self.pdb_ids, self.examples = ccd, 1, {"1abc"}, []

    for name in mod.POLYMER_LIGANDS:
        a = mod.target_path(_Lig(name))
        b = mod.target_path(_Lig(name.upper()))
        assert a != b, f"{name!r} and {name.upper()!r} write to the same file: {a.name}"


def _force_options():
    for seeder in sorted(SCRIPTS.glob("seed_*.py")):
        for call in ast.walk(ast.parse(seeder.read_text(encoding="utf-8"))):
            if isinstance(call, ast.Call) and any(
                isinstance(arg, ast.Constant) and arg.value == "--force" for arg in call.args
            ):
                help_arg = next((kw.value for kw in call.keywords if kw.arg == "help"), None)
                yield pytest.param(seeder, help_arg, id=seeder.stem)


@pytest.mark.parametrize("seeder,help_arg", list(_force_options()))
def test_force_help_explains_the_merge_and_definition_refresh(seeder, help_arg, monkeypatch, capsys):
    """The introduction and the option description appear together in --help."""
    assert isinstance(help_arg, ast.Name) and help_arg.id == "RESEED_FORCE_HELP"
    module = _load(seeder)
    monkeypatch.setattr(sys, "argv", [str(seeder), "--help"])
    with pytest.raises(SystemExit) as exit_info:
        module.main()
    assert exit_info.value.code == 0
    help_text = " ".join(capsys.readouterr().out.split())
    assert module.RESEED_FORCE_HELP in help_text
    assert "merge" in help_text and "curated" in help_text
    assert "PTM_RESEED_REFRESH_DEFINITIONS" in help_text
    assert "overwrit" not in help_text.lower()


@pytest.mark.parametrize("name", ["seed_localstructuralfeature", "seed_secondary_structure"])
def test_force_preview_describes_merging_existing_records(name, tmp_path, monkeypatch, capsys):
    module = _load(SCRIPTS / f"{name}.py")
    existing = tmp_path / "existing.yaml"
    existing.write_text("unchanged")
    monkeypatch.setattr(module, "REPO_ROOT", tmp_path)
    if name == "seed_localstructuralfeature":
        monkeypatch.setattr(module, "TERMS", [module.TERMS[0]])
        monkeypatch.setattr(module, "target_path", lambda entry: existing)
    else:
        monkeypatch.setattr(module, "build_records", lambda: [{"path": existing}])
    monkeypatch.setattr(sys, "argv", [name, "--force"])
    assert module.main() == 0
    preview = capsys.readouterr().out.lower()
    action, _, summary = preview.partition("\n")
    assert "merge" in action and "merge" in summary
    assert "overwrit" not in preview and "enrich the 8" not in preview
    assert existing.read_text() == "unchanged"
