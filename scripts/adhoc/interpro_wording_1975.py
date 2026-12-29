"""PTM #1975, 2026-12-29. Offline, synthetic-only rule 6 comparison.

Use Python -I -B -S from the assigned checkout. Read frozen Git expressions
and the literal test matrix only. Write a dry plan and pinned JSON receipts
to a private sibling. Control and repeat visit just the first fixture. Full
requires separate release and rechecks that exact control before proceeding.
There is no user label input, source lookup, eligibility test or writer.
"""

import argparse
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
TEST = ROOT / "tests/test_interpro_wording_1975.py"
BASE = "7eec25f85148dcba5677b49abafebce2bffa4f61"
TREE = "74aaa5950e49b597e5dfd632a1c38bcbc2e5130e"
BRANCH = "m5/interpro-lexical-tests-after-1975"
CURRENT = "scripts/adhoc/m5_interpro_next50_1966.py"
EARLIER = "scripts/adhoc/m5_registry_round_20261228.py"
TAIL = "scripts/adhoc/m5_registry_tail_20261228.py"
GUARDS = "scripts/adhoc/m5_registry_discovery_20261226.py"
INPUTS = (CURRENT, EARLIER, TAIL, GUARDS, "scripts/adhoc/triage_registry_leads_1971.py",
          "research/interpro-vocabulary-review-1973.md",
          "research/registry-review-priorities-1971.md")

# Deliberately bounded test grammar. No arbitrary prefix, trailing partner,
# qualifier stripping, wildcards over the head, or change to a frozen boundary.
NUMBER = r"(?P<suffix>[1-9][0-9]?[a-z]?)"
EXTENSION = re.compile(r"transcription initiation factor TFIID (?P<head>subunit) " + NUMBER,
                       re.I | re.ASCII)
FACTOR = r" (?P<head>factor)(?P<qualifier> homolog)? " + NUMBER
FORWARD = re.compile("cleavage and polyadenylation" + FACTOR, re.I | re.ASCII)
REVERSE = re.compile("polyadenylation and cleavage" + FACTOR, re.I | re.ASCII)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def encoded(obj):
    return (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode()


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", "--no-replace-objects", *args],
                                   cwd=ROOT)


def read(path, pin=None):
    check(path == path.resolve() and path.is_file() and path.stat().st_nlink == 1, "aliased file")
    data = path.read_bytes()
    check(data and (pin is None or digest(data) == pin), "pin drift")
    return data


def literal(raw, key, compiled=False):
    """Extract constants without importing or executing any selector workflow."""
    node, = (n.value for n in ast.parse(raw).body if isinstance(n, ast.Assign)
             and len(n.targets) == 1 and getattr(n.targets[0], "id", "") == key)
    if compiled:
        check(isinstance(node, ast.Call) and ast.unparse(node.func) == "re.compile"
              and len(node.args) == 2 and ast.unparse(node.args[1]) == "re.I"
              and not node.keywords, "unexpected frozen regex flags")
        return re.compile(ast.literal_eval(node.args[0]), re.I)
    return ast.literal_eval(node)


def frozen():
    return {path: git("show", f"{BASE}:{path}") for path in INPUTS}


def vocabulary(blobs):
    patterns = literal(blobs[CURRENT], "PATTERNS")
    earlier = literal(blobs[EARLIER], "RULES")
    check(len(patterns) == 7 and len(earlier) == 6, "vocabulary drift")
    return ([re.compile(p, re.I) for p in patterns],
            [(name, re.compile(p, re.I)) for name, p in earlier],
            [literal(blobs[path], key, True) for path, key in
             ((GUARDS, "EXCLUDE"), (EARLIER, "EXTRA"), (TAIL, "SUBJECT"))],
            literal(blobs[GUARDS], "UNCERTAIN", True), literal(blobs[CURRENT], "UNSUITABLE", True))


def baseline(label, plant, rules):
    """Mirror only the frozen label gates and first-hit order, on synthetic strings."""
    current, earlier, restrictions, uncertain, unsuitable = rules
    words = " ".join(label.split())
    forms = (words, re.sub(r"[-_/]+", " ", words), re.sub(r"(?<=\w)[-_/]+(?=\w)", "", words))
    if any(p.search(text) for text in forms for p in restrictions):
        return "restricted"
    if uncertain.search(label):
        return "uncertain"
    if "fragment" in label.lower():
        return "fragment"
    if unsuitable.search(label):
        return "unsuitable"
    for index, regex in enumerate(current, 1):
        if regex.search(label):
            return f"group-{index}"
    for name, regex in earlier:
        if (name != "photosynthesis" or plant) and regex.search(label):
            return "earlier-" + name
    return "unmatched"


def compare(case, rules):
    tag, label, expected, addition, *context = case
    check(context in ([], [True]), "unexpected fixture context")
    before = baseline(label, bool(context), rules)
    extension = EXTENSION.fullmatch(label) if before == "unmatched" else None
    reversal = REVERSE.fullmatch(label) if before == "unmatched" else None
    found = "extension" if extension else "reversal" if reversal else None
    check((before, found) == (expected, addition), f"unexpected comparison for {tag}")
    # Preserve the complete head, qualifier and suffix for both orders in the receipt.
    match = extension or reversal or (FORWARD.fullmatch(label) if before == "group-6" else None)
    return dict(case=tag, text=label, plant_context=bool(context), frozen=before,
                extension_only="group-6" if extension else before,
                reversal_only="group-6" if reversal else before,
                combined="group-6" if found else before, addition=found,
                wording=match.groupdict() if match else None, manual_only=True)


def prepare():
    check(Path.cwd() == ROOT and sys.dont_write_bytecode and sys.flags.isolated
          and sys.flags.no_site and os.environ.get("GIT_NO_LAZY_FETCH") == "1"
          and os.environ.get("GIT_OPTIONAL_LOCKS") == "0"
          and os.environ.get("GIT_NO_REPLACE_OBJECTS") == "1", "offline isolated Python required")
    check(git("symbolic-ref", "--short", "HEAD").decode().strip() == BRANCH
          and git("rev-parse", "HEAD", "HEAD^{tree}").decode().splitlines() == [BASE, TREE],
          "wrong checkout")
    for flags in ([], ["--cached"]):
        check(not git("diff", "--no-ext-diff", "--no-textconv", *flags, "--name-only", BASE),
              "tracked drift")
    code = {p.relative_to(ROOT).as_posix(): digest(read(p)) for p in (HERE, TEST)}
    check(set(git("ls-files", "--others").decode().splitlines()) == set(code), "file drift")
    blobs = frozen()
    tests = read(TEST, code[TEST.relative_to(ROOT).as_posix()])
    cases = literal(tests, "CASES")
    check(len(cases) > 1 and len({c[0] for c in cases}) == len(cases), "fixture order drift")
    plan = encoded(dict(stage="plan", synthetic_only=True, evaluated=0, cases=len(cases),
                        first=cases[0][0], base=BASE, tree=TREE, branch=BRANCH, code=code,
                        python=sys.version.split()[0], matrix=digest(encoded(cases)),
                        frozen={p: digest(data) for p, data in blobs.items()}))
    return plan, cases, blobs


def report(stage, plan, cases, blobs, out, pins):
    control = stage != "plan"
    repeat = stage not in ("plan", "control")
    full = stage.startswith("full")
    check([v is not None for v in pins] == [control, repeat, stage == "full-repeat"],
          "incorrect pins for stage")
    if not control:
        return plan
    plan_pin, control_pin, full_pin = pins
    check(read(out / "plan.json", plan_pin) == plan, "plan drift")
    if repeat:
        saved = read(out / "control.json", control_pin)
        if full:
            check(read(out / "repeat.json", control_pin) == saved, "control replay drift")
    rules = vocabulary(blobs)
    rows = [compare(cases[0], rules)]
    first = encoded(dict(stage="control", synthetic_only=True, plan=plan_pin,
                         evaluated=1, pending=len(cases) - 1, rows=rows))
    if repeat:
        check(saved == first, "control mismatch")
    if not full:
        return first
    rows.extend(compare(case, rules) for case in cases[1:])
    result = encoded(dict(stage="full", synthetic_only=True, plan=plan_pin, control=control_pin,
                          evaluated=len(rows), pending=0, rows=rows))
    if full_pin is not None:
        check(read(out / "full.json", full_pin) == result, "full replay drift")
    return result


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("stage", choices=("plan", "control", "repeat", "full", "full-repeat"))
    p.add_argument("--dry-run", action="store_true", required=True)
    p.add_argument("--released-full", action="store_true")
    p.add_argument("--out", type=Path, required=True)
    for key in ("plan", "control", "full"):
        p.add_argument("--" + key + "-pin")
    args = p.parse_args()
    out, stage = args.out, args.stage
    check(args.released_full == stage.startswith("full"), "wrong release gate")
    check(out == out.resolve() and out.parent == ROOT.parent and out != ROOT, "wrong output")
    state = prepare()
    if stage == "plan":
        out.mkdir(mode=0o700)
    check(out.is_dir() and out.stat().st_mode & 0o077 == 0, "not a private directory")
    target = out / (stage + ".json")
    check(not target.exists() and not target.is_symlink(), "receipt already exists")
    raw = report(stage, *state, out, (args.plan_pin, args.control_pin, args.full_pin))
    check(prepare() == state, "inputs changed")
    with target.open("xb") as stream:
        stream.write(raw)
    check(read(target) == raw, "saved bytes differ")
    print(target.name, digest(raw))


if __name__ == "__main__":
    main()
