"""Replay frozen Arabidopsis evidence for #2006 (2026-12-31).

Inputs: original Swiss-Prot archive + fetch receipt (audit), or its two
pinned members, Rhea directions and the #2002 private inventory (screen).
Output: private canonical evidence JSON on stdout, never a fetch receipt,
approval, membership snapshot or installable queue. No network or data writes.
Run with PYTHONPATH=scripts. See research/archived-function-replay.md.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import tarfile
from tempfile import TemporaryDirectory

import yaml

import audit_example_mappings as audit
import check_functional_receipts
from check_functional_receipts import INVENTORY, paired_plant_screen
import screen_functional_examples as screen
import verify_plant_carbon_evidence as carbon
from verify_plant_carbon_evidence import HASHES, RELEASE, canonical_fasta, check, digest
import cross_mech_proteins
from cross_mech_proteins import (
    CANDIDATE_RESOLUTION_REASONS, RHEA_DIRECTIONS_SHA256, load_rhea_directions,
)
import ground_uniprot_examples as native
import uniprot_membership_snapshot
import uniprot_record_content_gate
from uniprot_membership_snapshot import expected_mapping_method

REVISION = "eae48ba61c67236fcc4a2f77cf34cc91d8e5d39e"
ARCHIVE = "uniprot_sprot-only2026_03.tar.gz"
URL = "https://ftp.uniprot.org/pub/databases/uniprot/previous_releases/release-2026_03/knowledgebase/" + ARCHIVE
SOURCE = {
    "url": URL, "archive_sha256": "12e2a115784fcc5a389adada32a3fca34c87c2fec990b1ba7c9aa40e6d48bd69",
    "bytes": 1738792501,
    "receipt_sha256": "b89cc086f9a628dd92a580eb46c3f9ee1d69217d9f84be15aabb7592b4260731",
    "members": {f"uniprot_sprot.{k}.gz": HASHES[k] for k in ("dat", "fasta")},
}
PANEL = {"proteins": 147, "distinct_traits": {"RHEA": 277, "GO": 243}}
ROOT = Path(__file__).resolve().parents[2]
HELPERS = (
    audit, screen, carbon, native, check_functional_receipts, cross_mech_proteins,
    uniprot_membership_snapshot, uniprot_record_content_gate,
)


def encode(report):
    return (json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n").encode()


def helper_pins(modules):
    pins = {}
    for module in modules:
        path = Path(module.__file__).resolve()
        name = path.relative_to(ROOT).as_posix()
        expected = audit.git("cat-file", "blob", REVISION + ":" + name)
        check(path.read_bytes() == expected, f"changed replay helper: {name}")
        pins[name] = digest(expected)
    return pins


def stream_digest(stream):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(block)
    return h.hexdigest()


def verify_archive(path, receipt):
    """Re-establish the public member pins from the original private acquisition."""
    data = receipt.read_bytes()
    check(digest(data) == SOURCE["receipt_sha256"], "different acquisition receipt")
    meta = json.loads(data)
    check(meta["requested_url"] == meta["resolved_url"] == SOURCE["url"]
          and meta["sha256"] == SOURCE["archive_sha256"]
          and path.stat().st_size == meta["bytes"] == SOURCE["bytes"], "archive acquisition")
    found = {}
    with path.open("rb") as raw:
        check(stream_digest(raw) == SOURCE["archive_sha256"],
              "archive digest")
        raw.seek(0)
        with tarfile.open(fileobj=raw, mode="r|gz") as archive:
            for member in archive:
                if member.name in SOURCE["members"]:
                    check(member.isfile() and member.name not in found, "ambiguous member")
                    with archive.extractfile(member) as stream:
                        found[member.name] = stream_digest(stream)
    check(found == SOURCE["members"], "missing or different archive members")
    return SOURCE


def cohort(path):
    data = path.read_bytes()
    check(digest(data) == INVENTORY, "use the original #2002 inventory")
    pairs = json.loads(data)["pairs"]
    check(paired_plant_screen(pairs) == PANEL, "changed plant panel")
    groups = defaultdict(list)
    control = []
    for p in pairs:
        if p["taxon"] != screen.TAXON or p["disposition"] != "screened":
            continue
        if p["protein"] == screen.PID and p["trait"] in screen.CONTROL:
            check(p["status"] == "HOLD_RELEASE_CONFLICT", "missing prior hold")
            control.append(p)
        elif (p["protein"] != screen.PID and p["trait"] not in screen.CONTROL
              and p["status"] == "DISCOVERY_ONLY"):
            groups[p["protein"]].append(p)
    check(len(control) == 2 and {p["trait"] for p in control} == set(screen.CONTROL), "control")
    panel = [p for group in groups.values() if {item["source"] for item in group} == {"GO", "RHEA"}
             for p in group]
    check(len({(p["protein"], p["trait"]) for p in control + panel}) == len(control + panel),
          "duplicate pair")
    return control, panel


def evidence(raw, trait, rec, tokens, directions):
    """Independent checks on one assertion. Never inherit from another GO or reaction."""
    if trait.startswith("GO:"):
        # The compact DR format lacks the original annotation relation/qualifiers.
        matches = [rest for db, key, rest in audit.DR.findall(raw)
                   if db == b"GO" and key.decode() == trait]
        if len(matches) != 1 or not re.fullmatch(rb" [CFP]:[^;]+; IDA:[A-Za-z0-9_:-]+\.", matches[0]):
            return "hold_go_ambiguous"
        return "hold_go_qualifiers"
    if directions.get(trait) != trait:
        return "hold_nonmaster"

    blocks = []
    for part in raw.decode().split("\nCC   -!- CATALYTIC ACTIVITY:\n")[1:]:
        lines = []
        for line in part.splitlines():
            if not line.startswith("CC       "):
                break
            lines.append(line[9:].strip())
        block = " ".join(lines)
        if re.search(r"Rhea:" + re.escape(trait) + r"\b", block):
            blocks.append(block)
    if len(blocks) != 1:
        return "hold_ambiguous_reaction"
    master, separator, direction = blocks[0].partition(" PhysiologicalDirection=")
    match = re.fullmatch(
        r"Reaction=([^;]+); Xref=Rhea:(RHEA:\d+)((?:, ChEBI:CHEBI:\d+)+); "
        r"(?:EC=([\d.-]+); )?Evidence=\{([^{}]+)\};", master)
    if not match or match[2] != trait:
        return "hold_reaction_scope"
    if separator:
        child = re.fullmatch(
            r"(?:left-to-right|right-to-left|bidirectional); Xref=Rhea:(RHEA:\d+);"
            r"(?: Evidence=\{ECO:\d{7}(?:\|[^, {};]+)?(?:, ECO:\d{7}(?:\|[^, {};]+)?)*\};)?",
            direction,
        )
        if not child or child[1] == trait or directions.get(child[1]) != trait:
            return "hold_direction_conflict"
    if " ".join(match[1].split()) != " ".join(rec["label"].split()):
        return "hold_equation"
    chemicals = set(re.findall(r"ChEBI:(CHEBI:\d+)", match[3]))
    if chemicals != {c.get("chebi") for c in rec.get("chemical_participants", [])}:
        return "hold_participants"
    ecs = {x["object"] for x in rec.get("mapped_xrefs", []) if x["object"].startswith("EC:")}
    if ecs and match[4] and "EC:" + match[4] not in ecs:
        return "hold_ec"
    cited = set(re.findall(rb"\nRX   PubMed=(\d+);", raw))
    # Discovery extracts only the positive tokens. Account for the entire field.
    if not tokens or sorted(match[5].split(", ")) != sorted(set(tokens)) or any(
        not re.fullmatch(r"ECO:0000269\|PubMed:[1-9]\d*", token)
        or token.split(":")[-1].encode() not in cited
        for token in tokens
    ):
        return "hold_reference"
    return "review_reaction"


def reference(raw, fasta, ref):
    pid = ref["protein_id"]
    check(raw.startswith(b"ID   ") and b" Reviewed;" in raw.splitlines()[0]
          and b"\n//" not in raw and raw.partition(b"\nAC   ")[2].split(b";", 1)[0].decode()
          == pid.removeprefix("UniProtKB:") and ref["taxon_id"] == screen.TAXON
          and not re.search(rb"\nDE   Flags:[^\n]*\bFragments?\b", raw)
          and audit.registry_agrees(raw, ref), "unverified primary reference")
    seq = b"".join(raw.rpartition(b"\nSQ   ")[2].partition(b"\n")[2].split())
    check(fasta == (seq.decode("ascii"), ref["sequence_version"]), "FASTA disagreement")
    # Labels remain registry metadata. Reconstruct the identity fields independently.
    rebuilt = dict(ref, sequence=seq.decode(), sequence_sha256=digest(seq), sequence_length=len(seq),
                   sequence_version=fasta[1], uniprot_release=RELEASE, reviewed=True)
    check(rebuilt == ref, "different registry identity")
    return rebuilt


def candidate(pair, rec, ref):
    trait = pair["trait"]
    row = {
        "trait_id": trait, "record_path": pair["path"], "trait_axis": rec["trait_axis"],
        "trait_category": rec["trait_category"], "source_namespace": pair["source"],
        "source_trait_id": trait, "protein_id": pair["protein"], "taxon_id": pair["taxon"],
        "sequence_length": ref["sequence_length"], "sequence_sha256": ref["sequence_sha256"],
        "sequence_release": RELEASE, "source_release": RELEASE, "scope": "WHOLE_PROTEIN",
        "mapping_method": expected_mapping_method(trait), "evidence_source": "UniProtKB",
        "reasons": list(CANDIDATE_RESOLUTION_REASONS),
    }
    row["candidate_id"] = native.derive_candidate_id(row)
    return row


def dry_run(row, ref, rebuilt, path):
    pid = row["protein_id"]
    merged = native._merge_protein_reference_rows({pid: ref}, {pid: rebuilt}, [row])
    check(merged == {pid: ref}, "unexpected registry change")
    context = native.ProviderContext(
        providers={"protein-registry", "uniprot-membership"}, residue_path=Path("."),
        registry=merged, registry_evidence_path=audit.REGISTRY,
    )
    # Never substitute archive attestations for the resolver's REST memberships.
    result, selected = native._resolve_candidate({**row, "record_path": str(path)}, context, path.parent)
    check(selected is None and result["qualification_status"] == result["candidate_status"] == "REJECTED"
          and result["candidate_id"] == row["candidate_id"]
          and result["reasons"] == ["missing:exact_uniprot_membership"],
          f"unexpected native outcome: {result['reasons']}")
    return result["reasons"]


def assess(pair, raw, ref, rebuilt, path, directions):
    tid = pair["trait"]
    data = path.read_bytes()
    rec = yaml.load(data, Loader=yaml.CSafeLoader)
    check(rec["identifier"] == tid and rec["trait_axis"] == "FUNCTION"
          and (rec["definition_source"] == "Rhea" and not rec.get("canonical_examples")
               if tid.startswith("RHEA:") else rec["definition_source"].startswith("GO (")),
          "unexpected record")
    support = screen.direct_support(raw).get(tid)
    check(digest(raw) == pair["entry_sha256"] and support == pair["evidence"]
          and screen.hold(tid, rec, ref, support, (set(), set())) == "screened",
          "prior screen no longer reproducible")
    row = candidate(pair, rec, ref)
    result = {
        "candidate": row, "prior_status": pair["status"], "trait_sha256": digest(data),
        "registry_row_sha256": digest(encode(ref)), "sequence_version": ref["sequence_version"],
        "dat_record_sha256": digest(raw + b"\n//\n"), "evidence": support,
        "assessment": evidence(raw, tid, rec, support, directions),
        "native_rejection": dry_run(row, ref, rebuilt, path),
    }
    return {**result, "archive_binding_sha256": digest(encode(result))}


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["assessment"]].append(row["candidate"])
    outcomes = {}
    for name, group in groups.items():
        counts = Counter(r["trait_id"] for r in group)
        outcomes[name] = {
            "pairs": len(group), "traits": len(counts),
            "proteins": len({r["protein_id"] for r in group}),
            "traits_with_one_candidate": sum(n == 1 for n in counts.values()),
        }
    return {
        "proteins": len({r["candidate"]["protein_id"] for r in rows}),
        "pairs": len(rows),
        "outcomes": outcomes,
        "native_blockers": dict(Counter(reason for r in rows for reason in r["native_rejection"])),
    }


def report(stage, rows, helpers, control=None):
    check(len({row["candidate"]["candidate_id"] for row in rows}) == len(rows), "duplicate ID")
    return encode({
        "stage": stage, "revision": REVISION, "provider": "SWISSPROT_ARCHIVE_REVIEW_ONLY",
        "release": RELEASE, "source": SOURCE, "registry": HASHES["registry"],
        "directions": RHEA_DIRECTIONS_SHA256, "inventory": INVENTORY,
        "script": digest(Path(__file__).read_bytes()), "helpers": helpers, "control_sha256": control,
        "summary": summarize(rows), "rows": rows,
    })


def same(path, expected):
    check(path.read_bytes() == expected, "receipt does not replay exactly")


def run(args):
    helpers = helper_pins(HELPERS)
    check(audit.git("rev-parse", "HEAD:data") == audit.git("rev-parse", REVISION + ":data")
          == audit.git("rev-parse", screen.BASE + ":data"), "different PTM snapshot")
    control, panel = cohort(args.inventory)
    directions, pin = load_rhea_directions(args.directions)
    check(pin == RHEA_DIRECTIONS_SHA256 and args.dat.stat().st_size and args.fasta.stat().st_size,
          "missing inputs")
    if args.stage == "plan":
        return encode({"control_pairs": len(control), "panel_pairs": len(panel), **PANEL})
    full = args.stage == "panel"
    check(full == bool(args.control), "supply --control only for the panel")
    pairs = control + panel if full else control
    ids = {p["protein"] for p in pairs}
    refs = screen.read_registry()
    fasta = canonical_fasta(args.fasta, ids, HASHES["fasta"])
    entries = {}
    for raw in audit.entries(args.dat):
        pid = "UniProtKB:" + raw.partition(b"\nAC   ")[2].partition(b";")[0].decode("ascii")
        if pid in ids:
            check(pid not in entries, "duplicate primary")
            entries[pid] = raw
    check(ids == set(fasta) == set(entries), "missing primary")
    with TemporaryDirectory() as tmp:
        def review(group):
            rows = []
            for p in group:
                pid = p["protein"]
                ref, raw = refs[pid], entries[pid]
                rebuilt = reference(raw, fasta[pid], ref)
                path = Path(tmp) / Path(p["path"]).name
                path.write_bytes(audit.git("show", REVISION + ":" + p["path"]))
                rows.append(assess(p, raw, ref, rebuilt, path, directions))
            return rows

        sample = review(control)
        check({r["candidate"]["trait_id"]: r["assessment"] for r in sample}
              == {"RHEA:19605": "review_reaction", "GO:0047746": "hold_go_qualifiers"},
              f"control outcomes: {summarize(sample)}")
        result = report("control", sample, helpers)
        if full:
            same(args.control, result)
            result = report("panel", review(panel), helpers, digest(result))
    if args.replay:
        same(args.replay, result)
        return encode(json.loads(result)["summary"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="stage", required=True)
    archive = commands.add_parser("archive")
    archive.add_argument("tarball", type=Path)
    archive.add_argument("receipt", type=Path)
    for stage in ("plan", "control", "panel"):
        cmd = commands.add_parser(stage)
        for name in ("inventory", "dat", "fasta", "directions"):
            cmd.add_argument("--" + name, required=True, type=Path)
        if stage != "plan":
            cmd.add_argument("--replay", type=Path)
        if stage == "panel":
            cmd.add_argument("--control", type=Path, required=True)
        else:
            cmd.set_defaults(control=None)
    args = parser.parse_args()
    data = encode(verify_archive(args.tarball, args.receipt)) if args.stage == "archive" else run(args)
    print(data.decode(), end="")


if __name__ == "__main__":
    main()
