"""Rebuild the single Swiss-Prot archive control for #2006, 2027-01-01.

Inputs are the original pinned observation, its exact DAT entry, decision
history and current PTM data. Return native staging bytes. Never write data.
"""

import csv
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import subprocess

import yaml

import ground_uniprot_examples as native
import uniprot_membership_snapshot as membership
from uniprot_record_content_gate import RecordContentGate

ENTRY = "entry.dat"
SOURCE = "source.jsonl"
RESOLVED = "resolved.jsonl"
PROTEIN = "protein_registry.jsonl"
EVIDENCE = "occurrence_evidence.jsonl"
MEMBERSHIP = "uniprot_memberships.jsonl"
REVIEW = "review.tsv"

# Immutable scientific observation from #2049. Its recommendation is not
# an approval. No other review, even an identical copy elsewhere, is covered.
REVIEW_ID = "20270102T030233Z-o22527-rhea19605"
REVIEWED_CANDIDATE = "ug-bfab41aa045809675b412d5be8608b04ef4793415e85c470f22057676c8c191f"
REVIEWED_RESOLUTION = "a3dcefcd15e532a546bcd9b38fdca922cf3ceee6a58c6fa58f3bded09d514837"
REVIEW_FILES = {
    "review.yaml": "aaae9d5c6db61f30e100f89ddb064644bc3bd90fa4763b7f87a41dc8db7d3cc6",
    "review.md": "b41882e1a45d1e4a40007eb6875610b31c03bf5efd51dd3be4ed1a02a86bbcd6",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_history(root, candidate, acknowledgement=None):
    """Check local decisions, including ignored review batches. Never edit them."""
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=native.REPO_ROOT, capture_output=True, text=True,
    )
    root = root.resolve()
    require(common.returncode == 0 and Path(common.stdout.strip()).resolve() == root / ".git",
            "archive history must come from the primary PTM checkout")
    needles = [candidate[key].encode() for key in ("candidate_id", "trait_id")]
    batches = root / "reports/uniprot-grounding/review-batches"
    reviewed = candidate["candidate_id"] == REVIEWED_CANDIDATE
    expected = {}
    if reviewed or acknowledgement is not None:
        require(reviewed and acknowledgement == REVIEW_ID,
                "acknowledge only the exact archived Rhea review with --acknowledge-archive-review")
        require(native.derive_candidate_id(candidate) == REVIEWED_CANDIDATE,
                "reviewed candidate changed")
        if "resolution_digest" in candidate:
            require(candidate["resolution_digest"] == REVIEWED_RESOLUTION
                    and native._resolution_digest(candidate) == REVIEWED_RESOLUTION,
                    "reviewed resolution changed")
        expected = {root / "reviews/structured" / REVIEW_ID / name: sha
                    for name, sha in REVIEW_FILES.items()}
        # A sparse checkout or a local deletion can hide a committed conflict
        # from os.walk. Check both snapshots, including binary-looking files.
        matches = subprocess.run(
            ["git", "--no-replace-objects", "grep", "--no-textconv", "-l", "-a", "-z", "-F",
             "-e", candidate["candidate_id"], "-e", candidate["trait_id"],
             "HEAD", "--", "reviews/structured"],
            cwd=root, capture_output=True,
        )
        allowed = {b"HEAD:" + path.relative_to(root).as_posix().encode() for path in expected}
        require(matches.returncode == 0 and set(matches.stdout.split(b"\0")) == allowed | {b""},
                "reconcile committed review history before staging")

    def fail(error):
        raise error

    for directory in (batches, root / "reviews/structured"):
        require(directory.resolve() == directory, "redirected review directory")
        seen = False
        for parent, dirs, files in os.walk(directory, onerror=fail):
            require(not any((Path(parent) / name).is_symlink() for name in dirs),
                    "redirected review directory")
            for name in files:
                if directory == batches and not (name.endswith(".tsv") or "decision" in name):
                    continue
                path = Path(parent) / name
                require(path.is_file() and not path.is_symlink(), "unsafe review input")
                data = path.read_bytes()
                seen |= bool(data) and (directory != batches or name.endswith(".approved.tsv"))
                if path in expected:
                    committed = subprocess.run(
                        ["git", "--no-replace-objects", "show", "HEAD:" + path.relative_to(root).as_posix()],
                        cwd=root, capture_output=True,
                    )
                    require(committed.returncode == 0 and committed.stdout == data
                            and hashlib.sha256(data).hexdigest() == expected[path],
                            "archive review changed or uncommitted")
                    del expected[path]
                    continue
                require(not any(key in data for key in needles), "reconcile prior review before staging")
        require(seen, "missing decision history")
    require(not expected, "incomplete archive review")


def build(receipt, entry, history, directory, acknowledgement=None):
    """Reconstruct, never import, the reviewed selection and all its provider links."""
    obs, fact = membership.archive_control(receipt)
    snapshot = membership.dump_memberships([fact]).encode()
    candidate = obs["candidate"]
    pid = candidate["protein_id"]
    require(hashlib.sha256(entry).hexdigest() == obs["dat_record_sha256"],
            "DAT entry differs from pinned control")
    check_history(history, candidate, acknowledgement)
    path = native.REPO_ROOT / candidate["record_path"]
    require(path.resolve() == path and path.is_relative_to(native.DEFAULT_TRAITS), "unsafe trait path")
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == obs["trait_sha256"], "stale control trait")
    record = yaml.safe_load(data)
    require(record["identifier"] == candidate["trait_id"] and not record.get("canonical_examples"),
            "expected empty control trait")
    ref = native._semantic_registry(native.DEFAULT_DURABLE_PROTEIN_REGISTRY)[pid]
    require(membership.archive_reference_sha256(ref) == obs["registry_row_sha256"],
            "stale control reference")
    source = dict(ref, fragment=False)
    context = native.ProviderContext(
        providers={"protein-registry", "uniprot-membership"}, residue_path=Path("."),
        registry={pid: source}, registry_path=directory / SOURCE,
        memberships=[fact], membership_path=directory / MEMBERSHIP,
        durable_membership_path=native.DEFAULT_DURABLE_MEMBERSHIP_REGISTRY,
        content_gate=RecordContentGate([record]),
    )
    row, selected = native._resolve_candidate(candidate, context, native.DEFAULT_TRAITS)
    require(row["candidate_id"] == candidate["candidate_id"] == native.derive_candidate_id(row)
            and row["record_sha256"] == obs["trait_sha256"] and selected == ref
            and row["qualification_status"] == "QUALIFIED" and not row["reasons"]
            and row["uniprot_fragment"] is False and row["scope"] == "WHOLE_PROTEIN"
            and not row["intervals"] and not row["residue_positions"], "archive resolution changed")
    row["provider_evidence"].append(native._provider_evidence(
        "protein_registry", directory / PROTEIN, pid, ref,
        {"source": "UniProt", "release": ref["uniprot_release"]},
    ))
    row["archive_control"] = fact["database_cross_reference"]["archive"]
    row["resolution_digest"] = native._resolution_digest(row)
    if acknowledgement is not None:
        require(row["resolution_digest"] == REVIEWED_RESOLUTION, "reviewed resolution changed")
    evidence = row["grounding_evidence"]
    native._assert_exact_staging_projection([row], {pid: ref}, {evidence["evidence_id"]: evidence})
    return {
        ENTRY: entry, SOURCE: native._registry_text({pid: source}).encode(),
        PROTEIN: native._registry_text({pid: ref}).encode(),
        EVIDENCE: native._registry_text({evidence["evidence_id"]: evidence}).encode(),
        MEMBERSHIP: snapshot, RESOLVED: native._registry_text({pid: row}).encode(),
        REVIEW: native.render_review_tsv([row], interpro={}).encode(),
    }


def verify_form(template, approval):
    """Compare the actual reviewer-visible fields, including prior hold flags."""
    def read(raw):
        try:
            header, row = csv.reader(StringIO(raw.decode(), newline=""), delimiter="\t", strict=True)
        except (ValueError, csv.Error) as exc:
            raise ValueError("expected one complete archive review") from exc
        require(len(header) == len(set(header)) == len(row), "invalid archive review columns")
        return header, {k: v for k, v in zip(header, row, strict=True)
                        if k not in {"decision", "reviewer", "reviewed_at", "review_notes"}}

    require(read(template) == read(approval), "archive review differs from the original selection")


def verify(args, selected, approval):
    """Require one exact archive batch with separate curator and owner decisions."""
    require(not (args.fetch_request_plan or args.fetch_receipt or args.allow_offline_uniprot_fixture),
            "cannot mix REST and archive proofs")
    require(args.archive_history is not None, "missing archive decision history")
    require(args.approved_sha256 and args.selected_approval_sha256 == args.approved_sha256,
            "independent approval TSV digest required for archive control")
    require(not args.apply or args.archive_owner_cleared, "explicit archive owner clearance required")
    require(args.traits.resolve() == native.DEFAULT_TRAITS
            and args.durable_protein_registry.resolve() == native.DEFAULT_DURABLE_PROTEIN_REGISTRY
            and args.durable_membership_registry.resolve() == native.DEFAULT_DURABLE_MEMBERSHIP_REGISTRY
            and args.durable_evidence_registry.resolve() == native.DEFAULT_DURABLE_EVIDENCE_REGISTRY
            and args.durable_qualified_record_bindings.resolve() == native.DEFAULT_DURABLE_QUALIFIED_RECORD_BINDINGS,
            "archive control requires canonical targets")
    directory = args.resolved.resolve().parent
    paths = {RESOLVED: args.resolved, MEMBERSHIP: args.membership_registry,
             PROTEIN: args.protein_registry, EVIDENCE: args.evidence_registry}
    require(not directory.is_relative_to(native.REPO_ROOT)
            and all(path.resolve() == directory / name for name, path in paths.items()),
            "expected private archive staging directory")
    files = build(args.archived_rhea_control.read_bytes(), (directory / ENTRY).read_bytes(),
                  args.archive_history, directory, args.acknowledge_archive_review)
    verify_form(files[REVIEW], approval)
    for name, expected in files.items():
        path = directory / name
        require(not path.is_symlink() and path.read_bytes() == expected, f"archive stage changed: {name}")
    require(native._same_json_value(selected, [json.loads(files[RESOLVED])]),
            "selection differs from archived control")
    return json.loads(files[MEMBERSHIP])
