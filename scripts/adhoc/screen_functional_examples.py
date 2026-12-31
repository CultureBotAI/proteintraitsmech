"""Screen direct protein-level examples after #1997, 2026-12-31.

Read the pinned Git tree, private reservations and archived UniProt materials.
Print private discovery JSON only. No fetch receipt, approval or record writes.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

import yaml

import audit_example_mappings as audit
from verify_plant_carbon_evidence import HASHES, RELEASE, canonical_fasta, check, digest
from fetch_uniprot_registry import Target, _entry_reference, entry_fragment_status
from ground_uniprot_examples import (
    GroundingError, _merge_protein_reference_rows, _same_protein_reference_except_release,
)
from uniprot_membership_snapshot import (
    expected_mapping_method, extract_entry_memberships, fact_evidence_failure,
)
from uniprot_record_content_gate import RecordContentGate

BASE = "bf230d29d247b415c1942fe4f7d0f2af556c8a60"
LAST_PLAN = "b6c9489690908a90dddf270969a2fb7cfccb4301"
PID = "UniProtKB:O22527"
TAXON = "NCBITaxon:3702"
CONTROL = {
    "RHEA:19605": "data/traits/function/enzymatic_activity/rhea/a-chlorophyll-h2o-a-chlorophyllide-phytol-h-rhea19605.yaml",
    "GO:0047746": "data/traits/function/molecular_function/go/chlorophyllase-activity-go0047746.yaml",
}
PINS = {
    "excluded-traits.txt": "57a5694745265d8a5ee292f7253f220ec5fa34f09813b4f8af844413f6d2bdba",
    "avoided-carriers.txt": "fd1c6161cbfc123bca5ba18b6afe6612afd7b8dd4ce9e3609b886c34a5214da8",
    "panel": "bcfb0938c6b37d25cb17c1952fbb7f205f02d276c13c763299511c61f5dc1e8c",
    "entry": "e587b51a802792fa490bec1b018d08fcc23743011cc7eb6303b2ab466ff01538",
    "headers": "cb192cc1938d0d1213a0565e8369733d209f8fcdef4110e3836adbf33e783266",
}
LATER = "2026_04"
CONTROL_PAIRS_SHA256 = "d7c0b58a432da08c94a2df0550ce0e1ada1d6fd769a74266c35234b126a3b77b"
EXPECTED = {"RHEA": 4124, "GO": 13640}
TRACKS = {"RHEA": "empty", "GO": "registry"}


def pinned(path, key):
    data = path.read_bytes()
    check(digest(data) == PINS[key], f"changed {key}")
    return data


def reservations(args):
    """Conservatively exclude known reservations. This is not curator clearance."""
    def lines(key):
        return set(pinned(args.prior / key, key).decode().splitlines())

    traits = lines("excluded-traits.txt")
    proteins = lines("avoided-carriers.txt")
    for item in json.loads(pinned(args.panel, "panel"))["rows"]:
        traits.add(item["trait"])
        proteins.add(item["protein"])
    for path in ("cross_mech/protein_inventory.jsonl", "grounding/uniprot_memberships.jsonl"):
        for line in audit.git("show", f"{BASE}:data/{path}").splitlines():
            proteins.add(json.loads(line)["protein_id"])
    # Also reserve all carriers on records visited by subsequent installations.
    paths = audit.git("diff", "--name-only", "-z", LAST_PLAN, BASE, "--", "data/traits")
    for path in paths.decode().strip("\0").split("\0"):
        record = yaml.safe_load(audit.git("show", f"{BASE}:{path}"))
        traits.add(record["identifier"])
        proteins.update(ex["protein_id"] for ex in record.get("canonical_examples") or [])
    return traits, proteins


def read_registry():
    raw = audit.git("show", f"{BASE}:{audit.REGISTRY}")
    check(digest(raw) == HASHES["registry"], "registry changed")
    refs = {}
    for n, line in enumerate(raw.splitlines(), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in refs and not audit.validate_protein_reference(
            ref, path=Path(audit.REGISTRY), line=n), "invalid reference")
        refs[pid] = ref
    return refs


def targets(refs, full):
    files = []
    for line in audit.git("ls-tree", "-rz", BASE, "data/traits/function").split(b"\0"):
        if not line:
            continue
        header, name = line.split(b"\t", 1)
        path = name.decode()
        if not path.endswith(".yaml") or not ("/go/" in path or "/rhea/" in path):
            continue
        if full or path in CONTROL.values():
            mode, kind, oid = header.split()
            check((mode, kind) == (b"100644", b"blob"), "unexpected trait entry")
            files.append((oid, path))
    rows = list(audit.records(files))
    _, _, gaps, _, allowed = audit.inventory(rows, refs)
    return {rec["identifier"]: (path, rec) for path, rec in rows
            if rec["identifier"] in allowed
            and gaps.get(rec["identifier"]) == TRACKS[rec["identifier"].split(":")[0]]}


def direct_support(raw):
    """Keep IDA with a named provider and single-master, publication-backed reactions."""
    result = defaultdict(set)
    for db, key, rest in audit.DR.findall(raw):
        if db == b"GO":
            code = rest.rpartition(b"; ")[2]
            if re.fullmatch(rb"IDA:[A-Za-z0-9_:-]+\.", code):
                result[key.decode()].add(code[:-1].decode())
    for part in raw.split(b"\nCC   -!- CATALYTIC ACTIVITY:\n")[1:]:
        lines = []
        for line in part.split(b"\n"):
            if not line.startswith(b"CC       "):
                break
            lines.append(line[9:].strip())
        block = b" ".join(lines).partition(b"PhysiologicalDirection=")[0].rstrip()
        # Evidence on a second field, molecule or directional child cannot qualify the master.
        fields = [field.strip() for field in block.split(b";")]
        if (not fields[0].startswith(b"Reaction=") or not fields[0][9:].strip()
                or block.count(b"Reaction=") != 1):
            continue
        xrefs = [field for field in fields[1:] if field.startswith(b"Xref=")]
        if len(xrefs) != 1:
            continue
        matches = audit.RHEA.findall(xrefs[0] + b";")
        evidence = re.search(rb"; Evidence=\{([^{}]+)\};?$", block)
        if len(matches) == 1 and evidence and block.count(b"Evidence=") == 1:
            for token in evidence[1].split(b", "):
                if re.fullmatch(rb"ECO:0000269\|PubMed:[1-9]\d*", token):
                    result[matches[0].decode()].add(token.decode())
    return {key: sorted(values) for key, values in result.items()}


def specific_examples(rec, ref):
    return [ex for ex in rec.get("canonical_examples") or []
            if ex["protein_id"] == ref["protein_id"] and ex.get("taxon_id") == ref["taxon_id"]
            and ex.get("sequence_length") == ref["sequence_length"]]


def hold(trait, rec, ref, evidence, reserved):
    closed, avoid = reserved
    if trait in closed or ref["protein_id"] in avoid:
        return "reserved"
    if not evidence:
        return "outside_strict_evidence"
    if trait.startswith("GO:"):
        examples = specific_examples(rec, ref)
        if len(examples) != 1 or sum(ex["protein_id"] == ref["protein_id"]
                                     for ex in rec["canonical_examples"]) != 1:
            return "ambiguous_example"
        ex = examples[0]
        if (ex.get("source") != "SWISSPROT_PROFILE" or ex.get("reviewed") is not True
                or ex.get("qualification_status", "LEGACY_UNVERIFIED") != "LEGACY_UNVERIFIED"
                or ex.get("trait_occurrences") or any(k in ex for k in (
                    "sequence", "sequence_sha256", "uniprot_release", "sequence_version"))
                or ex.get("protein_label") != ref["protein_label"]):
            return "legacy_metadata"
    if RecordContentGate([rec]).evaluate(rec):
        return "content_signal"
    return "screened"


def collect_pairs(rows, refs, records, reserved):
    pairs = []
    seen = set()
    for raw in rows:
        acc = raw.partition(b"\nAC   ")[2].partition(b";")[0].decode("ascii")
        pid = "UniProtKB:" + acc
        check(acc and pid not in seen, "missing or duplicate primary")
        seen.add(pid)
        ref = refs.get(pid)
        if not ref or re.search(rb"\nDE   Flags:[^\n]*\bFragments?\b", raw):
            continue
        if not audit.registry_agrees(raw, ref):
            continue
        _, tagged = audit.direct_ids(raw)
        support = direct_support(raw)
        for trait in sorted(tagged):
            if trait not in records:
                continue
            path, rec = records[trait]
            if trait.startswith("GO:") and not specific_examples(rec, ref):
                continue
            evidence = support.get(trait, [])
            pairs.append({
                "trait": trait, "path": path, "protein": pid, "taxon": ref["taxon_id"],
                "source": trait.split(":")[0], "evidence": evidence,
                "disposition": hold(trait, rec, ref, evidence, reserved),
                "entry_sha256": digest(raw), "status": "DISCOVERY_ONLY",
            })
    return pairs, len(seen)


def scan(rows, refs, records, reserved):
    pairs, count = collect_pairs(rows, refs, records, reserved)
    check(count == 575748, "incomplete release")
    return pairs


def check_control(pairs):
    # Pin both evidence locators, exact proteins, methods and holds independently of the script version.
    canonical = json.dumps(pairs, sort_keys=True, separators=(",", ":")) + "\n"
    check(digest(canonical.encode()) == CONTROL_PAIRS_SHA256, "unexpected control assertions")


def check_release_change(ref, later):
    check(ref["uniprot_release"] == RELEASE and later["uniprot_release"] == LATER
          and _same_protein_reference_except_release(ref, later), "expected release-only difference")


def compare_control(entry, ref, pairs):
    """Separately check the archived JSON. It is never a native batch fetch receipt."""
    check(entry_fragment_status(entry) == (False, None), "unknown or fragment")
    target = Target(PID, PID.split(":")[1], (), ref["sequence_length"], ref["sequence_sha256"], LATER)
    later, errors = _entry_reference(entry, target, LATER)
    check(not errors and later["reviewed"] and later["sequence_version"] == ref["sequence_version"]
          and later["taxon_id"] == ref["taxon_id"] == TAXON, "control identity changed")
    check_release_change(ref, later)
    facts = extract_entry_memberships(entry, protein_id=PID, sequence_sha256=later["sequence_sha256"],
                                      uniprot_release=LATER)
    check(len(pairs) == 2 and {p["trait"] for p in pairs} == set(CONTROL), "missing control")
    for pair in pairs:
        tid = pair["trait"]
        check(pair["path"] == CONTROL[tid] and pair["protein"] == PID
              and pair["disposition"] == "screened", f"{tid} control withheld: {pair['disposition']}")
        matches = [fact for fact in facts if fact["source_trait_id"] == tid]
        check(len(matches) == 1 and fact_evidence_failure(matches[0]) is None, "control fact changed")
        method = expected_mapping_method(tid)
        selected = [{"protein_id": PID, "mapping_method": method, "source_trait_id": tid}]
        try:
            _merge_protein_reference_rows({PID: ref}, {PID: later}, selected)
        except GroundingError as exc:
            if not str(exc).startswith("conflict: durable ProteinReference"):
                raise
        else:
            raise ValueError("release policy changed, re-evaluate the control")
        pair.update(method=method, later_membership_id=matches[0]["membership_id"],
                    status="HOLD_RELEASE_CONFLICT")
    return sorted(pairs, key=lambda p: p["trait"])


def summary(pairs):
    """Count distinct traits and proteins separately from the pair dispositions."""
    out = {}
    for source in TRACKS:
        rows = [p for p in pairs if p["source"] == source]
        ids = {p["trait"] for p in rows}
        clear = [p for p in rows if p["disposition"] == "screened"]
        plants = [p for p in clear if p["taxon"] == TAXON and p["protein"] != PID
                  and p["trait"] not in CONTROL]
        out[source] = {
            "traits": len(ids), "pairs": len(rows),
            "reserved_only": len(ids - {p["trait"] for p in rows if p["disposition"] != "reserved"}),
            "pair_dispositions": dict(Counter(p["disposition"] for p in rows)),
            "screened_traits": len({p["trait"] for p in clear}),
            "screened_proteins": len({p["protein"] for p in clear}),
            "plant_traits_excluding_control": len({p["trait"] for p in plants}),
            "plant_proteins_excluding_control": len({p["protein"] for p in plants}),
        }
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "inventory"))
    for name in ("prior", "dat", "fasta", "panel", "entry", "headers"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--control", type=Path)
    args = parser.parse_args()
    check(audit.git("rev-parse", "HEAD:data/traits") == audit.git("rev-parse", BASE + ":data/traits"),
          "selected snapshot differs from HEAD")
    refs = read_registry()
    reserved = reservations(args)
    entry = json.loads(pinned(args.entry, "entry"))
    headers = pinned(args.headers, "headers").decode().splitlines()
    check([h for h in headers if h.lower().startswith("x-uniprot-release:")] ==
          ["x-uniprot-release: " + LATER], "unexpected release")
    check(args.dat.stat().st_size and args.fasta.stat().st_size, "missing archive")
    inputs = {"base": BASE, "release": RELEASE, "later": LATER, "pins": PINS,
              "registry": HASHES["registry"], "dat": HASHES["dat"], "fasta": HASHES["fasta"],
              "script": digest(Path(__file__).read_bytes())}
    if args.stage == "plan":
        print(json.dumps(inputs, sort_keys=True))
        return
    full = args.stage == "inventory"
    if full:
        previous = json.loads(args.control.read_bytes()) if args.control else {}
        check(previous.get("stage") == "control" and previous.get("inputs") == inputs
              and len(previous.get("pairs", [])) == 2, "run control first")
        check_control(previous["pairs"])
    records = targets(refs, full)
    pairs = scan(audit.entries(args.dat), refs if full else {PID: refs[PID]}, records, reserved)
    ids = {p["protein"] for p in pairs}
    fasta = canonical_fasta(args.fasta, ids, HASHES["fasta"], taxa={p: refs[p]["taxon_id"] for p in ids})
    check(all(fasta.get(p) == (refs[p]["sequence"], refs[p]["sequence_version"]) for p in ids),
          "FASTA mismatch")
    sample = compare_control(entry, refs[PID], [dict(p) for p in pairs
                                               if p["protein"] == PID and p["trait"] in CONTROL])
    check_control(sample)
    if full:
        check(previous["pairs"] == sample, "control did not reproduce")
        held = {p["trait"]: p for p in sample}
        pairs = [held[p["trait"]] if p["protein"] == PID and p["trait"] in held else p for p in pairs]
        totals = summary(pairs)
        check({k: v["traits"] for k, v in totals.items()} == EXPECTED, "denominator drift")
    else:
        pairs, totals = sample, {}
    print(json.dumps({"inputs": inputs, "stage": args.stage, "counts": totals,
                      "pairs": sorted(pairs, key=lambda p: (p["trait"], p["protein"]))},
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
