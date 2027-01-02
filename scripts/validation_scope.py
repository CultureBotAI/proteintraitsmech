#!/usr/bin/env python3
"""Choose changed-file or full-corpus validation for a pull request.

Trait-only changes can be validated in isolation. Changes to the schema, validators,
their dependency declaration, or this workflow can affect records outside the diff and
must validate the whole corpus. Keeping that decision here makes it unit-testable; the
old workflow embedded an incomplete regular expression and silently skipped validation
for a ``mech_shared.yaml``-only change (#515).
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path
from typing import Iterable


FULL_VALIDATION_PATHS = frozenset(
    {
        ".github/workflows/validate-strict.yaml",
        "pyproject.toml",
        ".python-version",
        # pyproject pins a RANGE (linkml>=1.10.0); uv.lock pins the version that
        # is actually installed, and the job runs `uv sync --extra dev`, which is
        # lockfile-driven. Without this a `uv lock --upgrade` PR changes the
        # validator and never runs it against the corpus (#537).
        "uv.lock",
        "scripts/audit_causal_graphs.py",
        "scripts/uniprot_record_content_gate.py",
        "scripts/validate_strict.py",
        "scripts/validate_uniprot_grounding.py",
        "scripts/trait_yaml.py",
        # Native source replay can invalidate qualifications on unchanged records.
        "scripts/iedb_peptide_grounding.py",
        "scripts/iedb_peptide_snapshot.py",
        "scripts/iedb_peptide_source.py",
        "scripts/mcsa_native_grounding.py",
        "scripts/mcsa_native_snapshot.py",
        "scripts/mcsa_native_source.py",
        "scripts/interpro_native_grounding.py",
        "scripts/interpro_native_snapshot.py",
        "scripts/interpro_native_sources.py",
        "scripts/interpro_native_capture.py",
        "scripts/interpro_native_groups.py",
        "scripts/fetch_interpro_native.py",
        "scripts/grounding_fetch_receipt.py",
        "scripts/example_coordinates.py",
        # The grounding validator reads the durable registries through it (#801).
        "scripts/grounding_registry_layout.py",
        "scripts/adhoc/check_pdxk_live.py",
        "scripts/adhoc/pdxk_installed_preflight.py",
        "scripts/fetch_pdxk_native_receipts.py",
        "scripts/pdxk_reference_reuse.py",
        "scripts/pdxk_public_site.py",
        "scripts/pdxk_verified_receipt.py",
        "scripts/pdxk_variant.py",
        "scripts/pdxk_sifts.py",
        "scripts/pdxk_metalpdb.py",
        "scripts/pdxk_candidate.py",
        "scripts/pdxk_fetch_generation.py",
        "scripts/pdxk_fixture_promotion.py",
        "scripts/pdxk_fixture_content_gate.py",
        "scripts/stage_pdxk_site_canary.py",
        "scripts/qualifying_resolution.py",
        "scripts/pdxk_registered_approvals.py",
        "scripts/ground_uniprot_examples.py",
        # The grounding validator imports its UniProt fact method and evidence policy
        # from here (#977).
        "scripts/uniprot_membership_snapshot.py",
        # GO true-path edges for inherited GO annotations, and its OBO reader (#1002).
        "scripts/go_true_path.py",
        "scripts/obo_syntax.py",
        "scripts/elife_metallophore_grounding.py",
        "scripts/elife_metallophores.py",
        "data/curation/elife109154_traits.yaml",
        "data/curation/elife109154_example_decisions.jsonl",
        "scripts/validation_scope.py",
        "src/proteintraitsmech/schema/mech_shared.yaml",
        "src/proteintraitsmech/schema/proteintraitsmech.yaml",
    }
)

# Directory inputs, matched by prefix rather than by exact path. A registry edit
# can invalidate a QUALIFIED record that no diff mentions -- the same argument
# that puts the schema above -- so it forces a full run. The workflow spells each
# of these as ``<prefix>**``; tests/test_validation_scope.py holds the two
# spellings to each other so neither can drift alone.
FULL_VALIDATION_PREFIXES = frozenset({"data/grounding/", "data/grounding_snapshots/pdxk-4en4/"})

TRIGGER_GLOB_SUFFIX = "**"


def choose_scope(changed_paths: Iterable[str]) -> tuple[str, list[str]]:
    """Return ``(mode, changed trait YAMLs)`` for repository-relative paths."""
    changed = {path for path in changed_paths if path}
    if changed & FULL_VALIDATION_PATHS:
        return "full", []
    if any(path.startswith(prefix) for path in changed for prefix in FULL_VALIDATION_PREFIXES):
        return "full", []
    traits = sorted(
        path
        for path in changed
        if path.startswith("data/traits/") and Path(path).suffix.lower() in {".yaml", ".yml"}
    )
    return "changed", traits


def git_changed_paths(base: str, head: str) -> list[str]:
    """Return paths changed between two commits, failing loudly if Git cannot diff."""
    result = subprocess.run(
        ["git", "diff", "--name-only", "-z", base, head],
        check=True,
        capture_output=True,
    )
    return [
        part.decode("utf-8", errors="surrogateescape")
        for part in result.stdout.split(b"\0")
        if part
    ]


def write_outputs(
    mode: str,
    traits: list[str],
    *,
    github_output: Path,
    changed_traits: Path,
) -> None:
    """Write the GitHub Actions outputs and the changed-record argument file."""
    changed_traits.write_text("".join(f"{path}\n" for path in traits), encoding="utf-8")
    with github_output.open("a", encoding="utf-8") as handle:
        handle.write(f"mode={mode}\n")
        handle.write(f"changed_count={len(traits)}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="base commit")
    parser.add_argument("--head", required=True, help="head commit")
    parser.add_argument("--github-output", required=True, type=Path)
    parser.add_argument("--changed-traits", default="changed_traits.txt", type=Path)
    args = parser.parse_args()

    mode, traits = choose_scope(git_changed_paths(args.base, args.head))
    write_outputs(
        mode,
        traits,
        github_output=args.github_output,
        changed_traits=args.changed_traits,
    )
    if mode == "full":
        print("A schema, validator, dependency, or workflow change requires full validation.")
    else:
        print(f"{len(traits)} changed trait file(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
