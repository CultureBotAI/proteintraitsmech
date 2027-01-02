"""Replay the single archived Rhea control into private staging (#2006, 2027-01-01).

Inputs are the original inventory, control receipt, DAT, FASTA, directions
and local PTM review history. Outputs are a new private directory of native
resolution files and a blank review template. No downloads or approvals.
"""

import argparse
import json
from pathlib import Path

import yaml

import archived_rhea_control as control
import preview_archived_rhea as preview
from preview_archived_rhea import archive, check, encode, membership, native


def preflight(directory, receipt, history):
    """Reopen the files and replay a prospective installation entirely in memory."""
    args = native._parser().parse_args([
        "promote", "--resolved", str(directory / control.RESOLVED),
        "--approved", str(directory / control.REVIEW),
        "--protein-registry", str(directory / control.PROTEIN),
        "--membership-registry", str(directory / control.MEMBERSHIP),
        "--evidence-registry", str(directory / control.EVIDENCE),
        "--archived-rhea-control", str(receipt), "--archive-history", str(history),
    ])
    rows = native._read_jsonl(args.resolved)
    row, = rows
    failures = native._verify_provider_evidence(row, args, native._provider_cache(rows, args))
    check(not failures, f"staging provider mismatch: {failures}")
    refs = native._semantic_registry(args.protein_registry)
    ledger = native._semantic_evidence_registry(args.evidence_registry, registry=refs)
    refs, ledger = native._selected_registry_rows(rows, refs, ledger)
    existing = native._semantic_registry(args.durable_protein_registry)
    merged_refs = native._merge_protein_reference_rows(existing, refs, rows)
    check(native._registry_text(merged_refs).encode() == args.durable_protein_registry.read_bytes(),
          "control would rewrite the registry")
    facts = native._selected_membership_rows(
        rows, refs, membership.load_memberships(args.membership_registry),
        args.durable_membership_registry,
    )
    merged = membership.merge_memberships(
        membership.load_memberships(args.durable_membership_registry), facts,
    )
    native._require_installed_uniprot_facts(rows, refs, merged)
    path = native.REPO_ROOT / row["record_path"]
    original = path.read_text(encoding="utf-8")
    check(native._text_digest(original) == row["record_sha256"], "stale control YAML")
    rec = yaml.safe_load(original)
    preview.validate_projection(row, refs[row["protein_id"]], rec, merged, args.durable_membership_registry)
    projected, changed = native._install_example(rec, row)
    prospective = native._replace_examples_block(original, projected)
    parsed = yaml.safe_load(prospective)
    check(native._same_json_value(parsed, projected) and not native._strict_errors_for_text(prospective),
          "prospective YAML did not replay")
    projection, findings = native._content_gate_projection(
        control.RecordContentGate([projected]), projected, row, args,
    )
    check(changed and not findings, "control projection withheld")
    eid = row["grounding_evidence"]["evidence_id"]
    binding = native._qualified_record_binding(
        evidence_id=eid, candidate_id=row["candidate_id"], trait_id=row["trait_id"],
        record_path=path, record_sha256=native._text_digest(prospective),
        content_gate_projection=projection,
    )
    validated_id, failures = preview.validator._validate_qualified_record_binding(
        binding, path=args.durable_qualified_record_bindings, line=1,
        evidence_registry=ledger, registry=refs, binding_resolution_ledger=None,
        binding_approval_ledger=None, binding_approval_sha256=None,
        record_cache={path: (parsed, archive.digest(prospective.encode()), [])},
        repo_root=native.REPO_ROOT, traits_root=native.DEFAULT_TRAITS,
    )
    check(validated_id == eid and not failures, f"binding mismatch: {[f.code for f in failures]}")
    try:
        native.promote(args)
    except native.GroundingError as exc:
        check("no decision=APPROVED" in str(exc), "unexpected promoter rejection")
    else:
        raise ValueError("blank review accepted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "inventory", "directions", "dat", "fasta", "history"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--acknowledge-archive-review", metavar="REVIEW_ID",
                        help="acknowledge the exact saved observation without granting approval")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--out", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    receipt = args.control.read_bytes()
    obs, fact = membership.archive_control(receipt)
    proof = membership.ArchivedRheaPreview("control", receipt)
    check(preview.choose(proof) == [obs], "selector mismatch")
    candidate = obs["candidate"]
    pid, tid = candidate["protein_id"], candidate["trait_id"]
    control.check_history(args.history, candidate, args.acknowledge_archive_review)
    directions, pin = archive.load_rhea_directions(args.directions)
    check(pin == archive.RHEA_DIRECTIONS_SHA256, "unexpected directions")
    pairs, _ = archive.cohort(args.inventory)
    pair, = [p for p in pairs if (p["protein"], p["trait"]) == (pid, tid)]
    check(args.dat.stat().st_size and args.fasta.stat().st_size, "missing sources")
    if args.plan:
        print("One control. Provider SHA-256", membership.membership_entry_sha256(fact))
        return
    directory = args.out or args.verify
    check(not directory.resolve().is_relative_to(native.REPO_ROOT), "use private staging")
    membership.dump_memberships([fact])
    fasta = archive.canonical_fasta(args.fasta, {pid}, archive.HASHES["fasta"])
    entry = archive.carbon.dat_entries(args.dat, {pid}, archive.HASHES["dat"])[pid]
    raw = entry.removesuffix(b"\n//\n")
    ref = native._semantic_registry(native.DEFAULT_DURABLE_PROTEIN_REGISTRY)[pid]
    rebuilt = archive.reference(raw, fasta[pid], ref)
    path = native.REPO_ROOT / candidate["record_path"]
    observed = archive.assess(pair, raw, ref, rebuilt, path, directions)
    check(encode(observed) == encode(obs), "original assertion did not replay")
    files = control.build(receipt, entry, args.history, directory.resolve(), args.acknowledge_archive_review)
    check(args.control.read_bytes() == receipt, "control changed during replay")
    if args.out:
        preview.publish(directory, files)
    else:
        preview.verify(directory, files)
    preflight(directory, args.control, args.history)
    print(json.dumps({"verified_files": len(files), "control": 1, "installed": 0,
                      "decision": "PENDING", "registry_changed": False}))


if __name__ == "__main__":
    main()
