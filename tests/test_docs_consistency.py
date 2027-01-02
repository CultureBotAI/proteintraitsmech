"""Docs claims that a test can check, checked.

`CLAUDE.md` is loaded into context at the start of every session, so stale statements
there shape work before an agent reads code. Mutable metrics live behind
`just corpus-stats`; stable catalogs and path claims are checked here.
"""

from __future__ import annotations

import json
import pathlib
import re
import runpy

ROOT = pathlib.Path(__file__).resolve().parent.parent
CLAUDE_MD = ROOT / "CLAUDE.md"
PROMPTS = ROOT / "prompts"
PROMPTS_README = PROMPTS / "README.md"


def _listed_in_prompt_catalog() -> set[str]:
    return set(
        re.findall(
            r"^- `([A-Za-z0-9._-]+\.md)`",
            PROMPTS_README.read_text(encoding="utf-8"),
            re.M,
        )
    )


def test_prompt_catalog_lists_every_prompt():
    """Every prompt must appear in prompts/README.md.

    A prompt nobody can find is a prompt nobody runs — which was the whole point of
    #129, the PR that added the list.
    """
    on_disk = {p.name for p in PROMPTS.glob("*.md") if p != PROMPTS_README}
    missing = on_disk - _listed_in_prompt_catalog()
    assert not missing, (
        "these prompts exist but prompts/README.md does not mention them: "
        + ", ".join(sorted(missing)))


def test_prompt_catalog_lists_no_prompt_that_is_gone():
    """The other direction: a rename or deletion must not leave a dangling reference.

    #126 renamed `prompts/goal.md` to `prompts/backlog-loop-goal.md`; nothing then
    pointed at the old name, but nothing would have caught it if something had.
    """
    on_disk = {p.name for p in PROMPTS.glob("*.md") if p != PROMPTS_README}
    dangling = _listed_in_prompt_catalog() - on_disk
    assert not dangling, (
        "prompts/README.md points at prompts that do not exist: "
        + ", ".join(sorted(dangling)))


def test_grounding_guide_covers_panel_certification_before_audit():
    guide = (ROOT / ".claude/skills/ground-protein-example/SKILL.md").read_text()
    instructions, audit, _ = guide.partition("just audit-uniprot-grounding")
    assert audit and "interpro_grouped_locations.json" in instructions
    assert "just certify-interpro-frame --apply" in instructions


def test_no_prompt_is_wrapped_as_a_skill():
    """#126 deleted `.claude/skills/goal/` because it SHADOWED the native `/goal`.

    Both that PR and `prompts/backlog-loop-goal.md` say in words that such a wrapper
    should be deleted rather than repointed if it reappears. This is that instruction
    as a check, since the failure mode is silent: a custom command of the same name
    simply wins, and the prompt stops being what runs.
    """
    skills = ROOT / ".claude" / "skills"
    if not skills.is_dir():
        return
    offenders = []
    for skill in skills.iterdir():
        f = skill / "SKILL.md"
        if f.is_file() and re.search(r"prompts/[A-Za-z0-9._-]+\.md", f.read_text(encoding="utf-8")):
            offenders.append(skill.name)
    assert not offenders, (
        "these skills wrap a prompt, which #126 removed on purpose — delete them rather "
        "than repointing: " + ", ".join(sorted(offenders)))


def test_every_prompt_says_how_it_is_used():
    """#117: a reader must be able to tell what kind of document they are holding.

    `prompts/` mixes three kinds — a live workflow that picks its own target, scoped
    runs that are spent once executed, and one meant for an *independent* reviewer
    rather than for the agent reading it. Confusing the last for the first is the
    expensive mistake: `schema-review.md` says explicitly not to make code changes.

    Gated rather than documented, for the same reason as the list above: the prompts
    list went stale twice while the mitigation was "remember to check".
    """
    missing = [p.name for p in PROMPTS.glob("*.md") if p != PROMPTS_README
               if not p.read_text(encoding="utf-8").split("\n\n")[1].startswith("**Use:**")]
    assert not missing, (
        "these prompts do not open with a `**Use:**` line: " + ", ".join(sorted(missing)))


def test_a_spent_prompt_names_the_issues_it_closed():
    """A spent marker must cite something DURABLE and checkable.

    It used to require `Executed as #NNN`, naming the PR. That was worse than useless:
    the check verified the *pattern*, not the number, so a wrong PR passed silently —
    and writing the marker means naming a PR that does not exist yet, so I guessed one
    and happened to be right (#137).

    The issues a prompt closed are the durable fact, are decided before the marker is
    written, and are verifiable by anyone in one click. Which PR carried them is in
    `git log`, where it cannot go stale.
    """
    import re
    bad = []
    for p in PROMPTS.glob("*.md"):
        if p == PROMPTS_README:
            continue
        use = p.read_text(encoding="utf-8").split("\n\n")[1]
        if "spent" in use and not re.search(r"closed #\d+", use):
            bad.append(p.name)
    assert not bad, f"these say 'spent' without naming the issues they closed: {bad}"


def test_no_prompt_claims_a_pull_request_number():
    """Guards the specific mistake #137 recorded, so it cannot come back.

    A `Use:` line naming a PR is unverifiable at the moment it is written — the PR does
    not exist yet — and nothing downstream can tell a wrong number from a right one.
    """
    import re
    bad = [p.name for p in PROMPTS.glob("*.md") if p != PROMPTS_README
           if re.search(r"Executed as #\d+", p.read_text(encoding="utf-8").split("\n\n")[1])]
    assert not bad, (
        "these cite a PR number in their Use line, which cannot be verified when written: "
        + ", ".join(sorted(bad)))


def test_claude_md_routes_every_tracked_skill_exactly_once():
    skill_root = ROOT / ".claude" / "skills"
    on_disk = {path.parent.name for path in skill_root.glob("*/SKILL.md")}
    listed = re.findall(r"\.claude/skills/([a-z0-9-]+)/SKILL\.md", CLAUDE_MD.read_text())
    assert set(listed) == on_disk
    assert len(listed) == len(set(listed)), "CLAUDE.md lists a skill more than once"


def test_documented_axis_paths_match_the_repository_contract():
    expected = {"sequence", "structure", "sequence_structure", "function", "evolution"}
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    claude = CLAUDE_MD.read_text(encoding="utf-8")
    for axis in expected:
        assert f"data/traits/{axis}/" in claude
        assert f"{axis}/<category>/<slug>.yaml" in readme
    assert "mixed/<category>/<slug>.yaml" not in readme
    assert "gitignored, regenerable upstream downloads" in readme

    # Sparse developer worktrees may omit data/traits. A normal checkout and CI include
    # it, where this catches a documented axis whose live path disappeared.
    traits = ROOT / "data" / "traits"
    if traits.is_dir():
        missing = {axis for axis in expected if not (traits / axis).is_dir()}
        assert not missing, f"documented axis paths missing on disk: {sorted(missing)}"


def test_startup_guidance_contains_no_point_in_time_corpus_claims():
    claude = CLAUDE_MD.read_text(encoding="utf-8")
    skill_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (ROOT / ".claude" / "skills").glob("*/SKILL.md")
    )
    assert "just corpus-stats" in claude
    for stale in (
        "~200,600",
        "**0 records**",
        "currently unpopulated",
        "~70k",
        "~2,700 motif",
        "~22k",
        "~7.4k",
        "~48 records",
        "~240 records",
        "~48 cells",
        "Takes ~1-2 min",
        "Catalog status (2026-07)",
        "69,684",
        "675 review candidates",
        "25,685 same-label",
        "0 today",
        "85% are structural",
    ):
        assert stale not in claude
        assert stale not in skill_text


def test_browser_guidance_matches_filter_aware_shards_and_detail_loading():
    claude = CLAUDE_MD.read_text(encoding="utf-8")
    builder = (ROOT / "scripts" / "build_docs_index.py").read_text(encoding="utf-8")
    browser = (ROOT / "docs" / "browse.js").read_text(encoding="utf-8")
    assert "axis, category, source, and" in claude
    assert "bucketed detail sidecar" in claude
    assert "fetches lean record shards lazily" in builder
    assert "function neededShards()" in browser
    assert "function loadDetail" in browser


def test_pfam_seed_table_matches_the_seeder_routes():
    routes = runpy.run_path(str(ROOT / "scripts/seed_pfam.py"))["TYPE_MAP"]
    clans = runpy.run_path(str(ROOT / "scripts/seed_pfam_clans.py"))["OUT_DIR"]
    expected = {route[2] for route in routes.values()} | {clans.relative_to(ROOT / "data/traits").as_posix()}
    row = next(line for line in (ROOT / "README.md").read_text().splitlines()
               if line.startswith("| [Pfam-A]"))
    paths = re.search(r"data/traits/\{([^}]+)\}/pfam/", row)
    assert paths
    assert {f"{folder}/pfam" for folder in paths[1].split(",")} == expected
    assert f"Coiled-coil→{routes['Coiled-coil'][1]}" in row


def test_browser_budgets_cover_each_lazy_request():
    guide = (ROOT / ".claude/skills/scalability-check/SKILL.md").read_text()
    budgets = json.loads((ROOT / "conf/pages_budgets.json").read_text())
    warn = runpy.run_path(str(ROOT / "scripts/audit_pages_size.py"))["DEFAULT_WARN_FRACTION"]
    for metric in ("largest_browse_shard_bytes", "largest_detail_bucket_bytes"):
        limit = budgets[metric] / 1_000_000
        row = next((line for line in guide.splitlines() if line.startswith("|") and metric in line), "")
        assert f"< {limit * warn:g} MB" in row, metric
        assert f"> {limit:g} MB" in row, metric
    assert "Σ shards" not in guide and "records loaded in-memory" not in guide


def test_startup_commands_and_script_paths_resolve():
    guidance = CLAUDE_MD.read_text(encoding="utf-8")
    recipes = set(re.findall(r"^([\w-]+)(?: [^:\n]*)?:", (ROOT / "justfile").read_text(), re.M))
    commands = set(re.findall(r"(?:^|`)just ([a-z][\w-]*)", guidance, re.M))
    assert commands and not commands - recipes, sorted(commands - recipes)
    for script in re.findall(r"\bscripts/[\w./-]+\.py\b", guidance):
        assert (ROOT / script).is_file(), script


def test_guidance_does_not_freeze_catalog_sizes():
    # Historical examples and batch limits in the two skills below are intentional.
    exceptions = {
        "review-open-issues": {"6,174", "3,425", "22,902", "~23k"},
        "ground-protein-example": {"1,000", "15,120"},
    }
    for path in [CLAUDE_MD, *(ROOT / ".claude/skills").glob("*/SKILL.md")]:
        text = path.read_text(encoding="utf-8")
        counts = set(re.findall(r"\b\d{1,3}(?:,\d{3})+\b|~\d+(?:\.\d+)?k\b", text))
        assert counts <= exceptions.get(path.parent.name, set()), (path, counts)
    assert not re.search(r"\b[A-Z_]+ axis is empty\b", CLAUDE_MD.read_text())
