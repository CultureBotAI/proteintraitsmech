"""Prepare a private, non-promotable native Rhea preview for #2006, 2026-12-31.

Inputs: original #2002 inventory, #2007 receipts and pinned release members.
Outputs: a deterministic preview and an unadjudicated native review TSV.
No downloads, approvals, durable records or REST membership files.
"""

import argparse
from collections import Counter
import json
from pathlib import Path

import yaml

import replay_archived_functions as archive
from replay_archived_functions import audit, check, digest, encode, native, screen
import select_uniprot_review_batch as selector
import uniprot_membership_snapshot as membership
import validate_uniprot_grounding as validator

ROOT = Path(__file__).resolve().parents[2]
BASE = "3710234ac3e286d26f5b4466361a1646659a010b"
PREVIEW_HELPERS = {
    membership: "8e0300f48a6d913fdf2a22265a6ba0c71705e07316c440cd2f5e161102db37d4",
    native: "bc9282210bafc43a6f6adbdc495cbf7780f673eb7c014b3d95d64d4042bcdfe6",
}
SOURCE = "preview-source.jsonl"


def inputs(args):
    check(audit.git("rev-parse", "HEAD:data") == audit.git("rev-parse", BASE + ":data")
          == audit.git("rev-parse", archive.REVISION + ":data"), "data snapshot changed")
    check(not audit.git("status", "--porcelain", "--", "data"), "uncommitted data changes")
    modules = (*archive.HELPERS, archive, validator, selector)
    pins = {}
    for module in modules:
        path = Path(module.__file__).resolve()
        name = path.relative_to(ROOT).as_posix()
        expected = PREVIEW_HELPERS.get(module) or digest(audit.git("show", BASE + ":" + name))
        check(digest(path.read_bytes()) == expected, f"unexpected helper: {name}")
        pins[name] = expected
    pins["preview"] = digest(Path(__file__).read_bytes())
    directions, pin = archive.load_rhea_directions(args.directions)
    check(pin == archive.RHEA_DIRECTIONS_SHA256, "Rhea directions missing")
    check(args.dat.stat().st_size and args.fasta.stat().st_size, "source members missing")
    return pins, directions, archive.cohort(args.inventory)


def choose(proof):
    """Keep every candidate in each selected record. Never break a multi-lead tie."""
    rows = proof.observations()
    records = selector._trait_records(
        [dict(r["candidate"], _queue_line=i) for i, r in enumerate(rows, 1)],
        preferred_taxon_ids=[screen.TAXON],
    )
    chosen = selector.select_records(records, selector.MAX_REVIEW_BATCH)
    by_id = {r["candidate"]["candidate_id"]: r for r in rows}
    check(len(by_id) == len(chosen) == len(rows) == {"control": 1, "panel": 144}[proof.stage],
          "unexpected selection")
    selected = []
    for record in chosen:
        check(len(record.candidates) == 1, "ambiguous selection")
        candidate, = record.candidates
        row = by_id[candidate["candidate_id"]]
        check(candidate == row["candidate"] and native.derive_candidate_id(candidate) == candidate["candidate_id"]
              and candidate["source_namespace"] == "RHEA" and candidate["source_trait_id"] == record.trait_id
              and candidate["scope"] == "WHOLE_PROTEIN" and candidate["mapping_method"] == "SOURCE_MEMBERSHIP",
              "changed selector binding")
        selected.append(row)
    return selected


def validate_projection(row, reference, rec, proof, receipt):
    """Exercise the real example constructor and validators only in memory."""
    evidence = row["grounding_evidence"]
    registry = {reference["protein_id"]: reference}
    ledger = {evidence["evidence_id"]: evidence}
    record, changed = native._install_example(rec, row)
    check(changed and not rec.get("canonical_examples"), "would replace an existing example")
    uses = validator._qualified_membership_uses(record, file=row["record_path"])
    check(len(uses) == 1 and uses[0].evidence_id == evidence["evidence_id"], "missing preview occurrence")
    findings = validator.validate_record(record, registry, evidence_registry=ledger, require_qualified=True)
    findings.extend(validator.validate_membership_replay(
        uses, ledger, proof, membership_path=receipt, registry=registry,
    ))
    check(not findings, f"preview validation failed: {[f.code for f in findings]}")
    return digest(encode(record))


def resolve(observation, ref, record, proof, receipt, source):
    c = observation["candidate"]
    # The reviewed, nonfragment entry was verified by archive.reference.
    # Fragment status is a staging input, not a change to the durable reference.
    context = native.ProviderContext(
        providers={"protein-registry", "uniprot-membership"}, residue_path=Path("."),
        registry={ref["protein_id"]: dict(ref, fragment=False)}, registry_path=source,
        memberships=proof, membership_path=receipt, durable_membership_path=receipt,
        content_gate=screen.RecordContentGate([record]),
    )
    row, selected = native._resolve_candidate(c, context, ROOT / "data/traits")
    check(row["candidate_id"] == c["candidate_id"] == native.derive_candidate_id(row)
          and row["record_sha256"] == observation["trait_sha256"], "native identity drift")
    check(row["qualification_status"] == "QUALIFIED" and not row["reasons"] and selected == ref,
          f"native resolution withheld: {row['reasons']}")
    check(row["uniprot_fragment"] is False and row["scope"] == "WHOLE_PROTEIN"
          and not row["intervals"] and not row["residue_positions"], "scope drift")
    preview_digest = validate_projection(row, selected, record, proof, receipt)
    row["archive_review_only"] = {
        "binding": observation["archive_binding_sha256"], "evidence": observation["evidence"],
        "previous_status": observation["prior_status"], "preview_record_sha256": preview_digest,
    }
    row["resolution_digest"] = native._resolution_digest(row)
    return row


def promotion_guard(rows):
    """The standard production receipt gate must still reject this preview."""
    try:
        native._verify_uniprot_fact_receipt(argparse.Namespace(fetch_request_plan=None, fetch_receipt=None), rows)
    except native.GroundingError as exc:
        if "verified UniProt fetch receipt" not in str(exc):
            raise
    else:
        raise ValueError("review-only evidence passed the production receipt gate")


def source_bytes(rows, references, source):
    """Bind every source pointer to the exact fragment-enriched row it names."""
    projected = {pid: dict(references[pid], fragment=False) for pid in {r["protein_id"] for r in rows}}
    for row in rows:
        links = [p for p in row["provider_evidence"] if p["kind"] == "source_protein_registry"]
        pid = row["protein_id"]
        check(len(links) == 1 and links[0]["key"] == pid
              and links[0]["path"] == native._display_path(source)
              and links[0]["entry_sha256"] == native._value_digest(projected[pid]),
              "source reference does not replay")
    return b"".join(encode(projected[pid]) for pid in sorted(projected))


def build(stage, args, pins, directions, pairs, directory):
    source = directory.resolve() / SOURCE
    receipt = getattr(args, stage).resolve()
    proof = membership.ArchivedRheaPreview(stage, receipt.read_bytes())
    selected = choose(proof)
    ids = {r["candidate"]["protein_id"] for r in selected}
    refs = screen.read_registry()
    fasta = archive.canonical_fasta(args.fasta, ids, archive.HASHES["fasta"])
    entries = archive.carbon.dat_entries(args.dat, ids, archive.HASHES["dat"])
    check(set(entries) == set(fasta) == ids, "missing archive primary")
    discovery = {(p["protein"], p["trait"]): p for p in pairs}
    resolved = []
    for obs in selected:
        c = obs["candidate"]
        pid, trait = c["protein_id"], c["trait_id"]
        path = ROOT / c["record_path"]
        check(path.is_file() and not path.is_symlink() and path.resolve() == path, "unsafe trait path")
        data = path.read_bytes()
        check(digest(data) == obs["trait_sha256"], "stale trait")
        ref = refs[pid]
        raw = entries[pid].removesuffix(b"\n//\n")
        rebuilt = archive.reference(raw, fasta[pid], ref)
        before = archive.assess(discovery[pid, trait], raw, ref, rebuilt, path, directions)
        check(encode(before) == encode(obs), "assertion does not replay")
        resolved.append(resolve(obs, ref, yaml.safe_load(data), proof, receipt, source))
    check(receipt.read_bytes() == proof.receipt, "source receipt changed during replay")
    promotion_guard(resolved)
    registry = source_bytes(resolved, refs, source)
    tsv = native.render_review_tsv(resolved, interpro={}).encode()
    summary = {
        "traits": len(resolved), "proteins": len(ids),
        "native": dict(Counter(r["qualification_status"] for r in resolved)),
        "promotion": "BLOCKED_NO_REST_RECEIPT",
    }
    payload = encode({
        "stage": stage, "base": BASE, "review_only": True, "source_sha256": digest(proof.receipt),
        "helpers": pins, "summary": summary, "rows": resolved, "review_sha256": digest(tsv),
        "preview_registry_sha256": digest(registry),
    })
    return {"preview.json": payload, "preview.review.tsv": tsv, SOURCE: registry}


def verify(directory, files):
    check(directory.is_dir() and not directory.is_symlink(), "missing or redirected preview")
    for name, expected in files.items():
        path = directory / name
        check(not path.is_symlink() and path.read_bytes() == expected, f"changed preview: {name}")


def publish(directory, files):
    check(not directory.resolve().is_relative_to(ROOT), "keep private artifacts outside the checkout")
    directory.mkdir(mode=0o700)
    for name, data in files.items():
        with (directory / name).open("xb") as stream:
            stream.write(data)
    verify(directory, files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["plan", "control", "panel"])
    for name in ("inventory", "dat", "fasta", "directions", "control", "panel"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--control-preview", type=Path)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--out", type=Path)
    output.add_argument("--verify", type=Path)
    args = parser.parse_args()
    pins, directions, (control, panel) = inputs(args)
    if args.stage == "plan":
        check(not (args.out or args.verify or args.control_preview), "plan takes no output")
        for name in ("control", "panel"):
            proof = membership.ArchivedRheaPreview(name, getattr(args, name).read_bytes())
            print(name, len(choose(proof)))
        return
    check(args.out or args.verify, "specify --out or --verify")
    check(bool(args.control_preview) == (args.stage == "panel"), "panel requires --control-preview")
    directory = args.out or args.verify
    files = build("control", args, pins, directions, control, args.control_preview or directory)
    if args.stage == "panel":
        verify(args.control_preview, files)
        files = build("panel", args, pins, directions, panel, directory)
    if args.verify:
        verify(args.verify, files)
    else:
        publish(args.out, files)
    print(json.dumps(json.loads(files["preview.json"])["summary"], sort_keys=True))


if __name__ == "__main__":
    main()
