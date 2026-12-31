"""PTM after #1991, 2026-12-30. Count sequence coverage and Swiss-Prot leads.

Inputs: committed traits and registry plus an existing 2026_03 Swiss-Prot DAT.gz.
Output: aggregate JSON on stdout. No downloads, record writes or candidate approvals.
"""

import argparse
from collections import Counter, defaultdict
import gzip
import io
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_swissprot_profiles import DB2PREFIX  # noqa: E402
from example_coordinates import coordinate_status  # noqa: E402
from plant_registry_coverage import sequence_backed  # noqa: E402
from uniprot_membership_snapshot import (  # noqa: E402
    GO_QUALIFYING_EVIDENCE, RHEA_QUALIFYING_ECO, XREF_SPECS,
)
from validate_uniprot_grounding import _whole_protein_allowed, validate_protein_reference  # noqa: E402
from verify_plant_carbon_evidence import HASHES, RELEASE, check, digest, verified_stream  # noqa: E402

CONTROL = "InterPro:IPR005824"
ONE = "data/traits/sequence/domain/interpro/kow-ipr005824.yaml"
REGISTRY = "data/grounding/protein_registry.jsonl"
NAMESPACES = {**DB2PREFIX, **{db: prefix for _, db, prefix in XREF_SPECS}}
DR = re.compile(rb"\nDR   ([^;\n]+); ([^;\n]+);([^\n]*)")
EC = re.compile(rb"\nDE   +EC=(\d+[.]\d+[.]\d+[.]\d+)(?=[ ;])")
RHEA = re.compile(rb"(?:Xref=|, )Rhea:(RHEA:\d+)(?=[,;])")


def git(*args, data=None):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT, input=data)


def records(files):
    for offset in range(0, len(files), 256):
        part = files[offset:offset + 256]
        stream = io.BytesIO(git("cat-file", "--batch", data=b"".join(k + b"\n" for k, _ in part)))
        for oid, path in part:
            key, kind, size = stream.readline().split()
            check((key, kind) == (oid, b"blob"), "unexpected Git object")
            doc = yaml.load(stream.read(int(size)), Loader=yaml.CSafeLoader)
            check(stream.read(1) == b"\n", "truncated Git object")
            yield path, doc
        check(not stream.read(), "extra Git objects")


def direct_ids(raw):
    """Return direct IDs and the subset with explicit GO or Rhea evidence codes.

    This conservative screen omits conditional Swiss-Prot policy exceptions.
    No GO closure, Rhea direction expansion, name joins or qualification.
    """
    result, tagged = set(), set()
    for db, key, rest in DR.findall(raw):
        source = db.decode("ascii")
        if source == "GO":
            code = rest.rpartition(b"; ")[2].partition(b":")[0].decode("ascii")
            if code and code != "ND":
                result.add(key.decode("ascii"))
                if code in GO_QUALIFYING_EVIDENCE:
                    tagged.add(key.decode("ascii"))
        elif source in NAMESPACES:
            local = key.decode("ascii")
            if source == "Gene3D":
                local = local.removeprefix("G3DSA:")
            result.add(f"{NAMESPACES[source]}:{local}")
    result.update("EC:" + key.decode("ascii") for key in EC.findall(raw))
    for section in raw.split(b"\nCC   -!- CATALYTIC ACTIVITY:\n")[1:]:
        lines = []
        for line in section.split(b"\n"):
            if not line.startswith(b"CC       "):
                break
            lines.append(line[9:].strip())
        comment = b" ".join(lines).partition(b"PhysiologicalDirection=")[0]
        if comment.startswith(b"Reaction="):
            keys = {key.decode("ascii") for key in RHEA.findall(comment)}
            result.update(keys)
            evidence = comment.partition(b"Evidence=")[2]
            if any(code.decode() in RHEA_QUALIFYING_ECO
                   for code in re.findall(rb"ECO:\d+", evidence)):
                tagged.update(keys)
    return result, tagged


def entries(dat):
    with verified_stream(dat, HASHES["dat"]) as source, gzip.open(source) as stream:
        pending = b""
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            *complete, pending = (pending + block).split(b"\n//\n")
            for raw in complete:
                check(raw.startswith(b"ID   ") and b" Reviewed;" in raw.split(b"\n", 1)[0],
                      "not a reviewed record")
                yield raw
        check(not pending, "truncated DAT")


def inventory(rows, refs):
    traits, examples = Counter(), Counter()
    gaps, existing = {}, defaultdict(list)
    seen, protein_scope = set(), set()
    for path, record in rows:
        tid = record["identifier"]
        check(tid not in seen, f"duplicate identifier {tid}")
        seen.add(tid)
        items = record.get("canonical_examples") or []
        locations = set()
        qualified = False
        for item in items:
            if sequence_backed({"identifier": tid, "canonical_examples": [item]}, path, refs):
                status = coordinate_status(item, tid)
                examples[status] += 1
                locations.add(status)
                qualified |= item.get("qualification_status") == "QUALIFIED"
        if locations:
            traits["WITH_COORDINATES" if "WITH_COORDINATES" in locations else "WITHOUT_COORDINATES"] += 1
            traits["both_example_classes"] += len(locations) == 2
            traits["qualified"] += qualified
            continue
        group = "empty" if not items else (
            "registry" if any(x["protein_id"] in refs for x in items) else "other_accession")
        gaps[tid] = group
        if _whole_protein_allowed(record):
            protein_scope.add(tid)
        traits[group] += 1
        for item in items:
            existing[item["protein_id"]].append((
                tid, item.get("sequence_length"), item.get("taxon_id"),
                item.get("source") == "SWISSPROT_PROFILE"
                and tid in (item.get("family_classifications") or []),
            ))
    traits["total"] = len(seen)
    return traits, examples, gaps, existing, protein_scope


def registry_agrees(raw, ref):
    """Tighten the inventory on the same carrier, without adjudicating any example."""
    if not ref.get("sequence_version"):
        return False
    sequence = b"".join(raw.rpartition(b"\nSQ   ")[2].partition(b"\n")[2].split())
    return (ref["reviewed"] and ref["uniprot_release"] == RELEASE
            and ref["sequence_sha256"] == digest(sequence)
            and ref["sequence_length"] == len(sequence)
            and re.findall(rb"\nOX   NCBI_TaxID=(\d+)", raw)
            == [ref["taxon_id"].removeprefix("NCBITaxon:").encode()]
            and re.findall(rb"\nDT   [\dA-Z-]+, sequence version (\d+)\.\n", raw)
            == [str(ref["sequence_version"]).encode()])


def mapping_counts(raw_rows, gaps, existing, refs, protein_scope):
    hits = Counter()
    found = defaultdict(set)
    primary, secondary = set(), set()
    for raw in raw_rows:
        acc = raw.partition(b"\nAC   ")[2].partition(b";")[0].decode("ascii")
        pid = "UniProtKB:" + acc
        check(acc and pid not in primary, "duplicate or missing primary accession")
        primary.add(pid)
        # Keep every primary for collision checks, but only nonfragments can supply leads.
        if re.search(rb"\nDE   Flags:[^\n]*\bFragments?\b", raw):
            continue
        for line in raw.split(b"\nAC   ")[1:]:
            aliases = line.partition(b"\n")[0].rstrip(b";").split(b"; ")
            for alias in aliases:
                old = "UniProtKB:" + alias.decode("ascii")
                if old != pid and old in existing:
                    secondary.add(old)
        ids, tagged = direct_ids(raw)
        # set.intersection(dict) can traverse every gap for every protein.
        matched = {tid for tid in ids if tid in gaps}
        hits.update(matched)
        ref = refs.get(pid)
        identity = ref is not None and registry_agrees(raw, ref)
        for tid in tagged & matched:
            found[tid].add("explicit_code")
            if identity:
                found[tid].add("explicit_code_registry")
        if identity:
            for tid in matched:
                found[tid].add("direct_registry")
        for tid, length, taxon, stored in existing.get(pid, ()):
            if gaps[tid] == "registry" and ref is None:
                continue
            found[tid].add("primary")
            if tid not in ids:
                continue
            found[tid].add("same_example")
            if tid in tagged:
                found[tid].add("same_example_code")
            if identity and length == ref["sequence_length"] and taxon == ref["taxon_id"]:
                found[tid].add("same_reference")
                if tid in tagged:
                    found[tid].add("same_reference_code")
                if stored:
                    found[tid].add("also_stored")
    secondary_traits = {row[0] for pid in secondary - primary for row in existing[pid]}
    groups = defaultdict(Counter)
    by_prefix = defaultdict(lambda: defaultdict(Counter))
    for tid, group in gaps.items():
        flags = found.get(tid, set()).copy()
        if hits[tid]:
            flags.add("direct")
            if tid in protein_scope:
                flags.add("direct_protein_scope")
                if "direct_registry" in flags:
                    flags.add("direct_registry_protein_scope")
        if group == "other_accession" and tid in secondary_traits and "primary" not in flags:
            flags.add("secondary_lead")
        if "same_example" in flags and tid in protein_scope:
            flags.add("same_example_protein_scope")
        if "same_reference" in flags and tid in protein_scope:
            flags.add("same_reference_protein_scope")
        if hits[tid] >= 2:
            flags.add("multiple")
        for counts in (groups[group], by_prefix[group][tid.split(":", 1)[0]]):
            counts["traits"] += 1
            counts["pairs"] += hits[tid]
            counts.update(flags)
    return {"reviewed_entries": len(primary), "groups": groups, "by_prefix": by_prefix}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "full"))
    parser.add_argument("--dat", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--control", type=Path)
    args = parser.parse_args()
    rev = git("rev-parse", "--verify", "--end-of-options", args.revision + "^{commit}").decode().strip()
    files = []
    for line in git("ls-tree", "-rz", rev, "data/traits").split(b"\0"):
        if line.endswith((b".yaml", b".yml")):
            head, path = line.split(b"\t", 1)
            mode, kind, oid = head.split()
            check((mode, kind) == (b"100644", b"blob"), "unexpected tree entry")
            files.append((oid, path.decode()))
    check(args.dat.is_file() and args.dat.stat().st_size > 0, "missing DAT")
    raw = git("show", rev + ":" + REGISTRY)
    refs = {}
    for n, line in enumerate(raw.splitlines(), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in refs and not validate_protein_reference(ref, path=Path(REGISTRY), line=n),
              "invalid reference")
        refs[pid] = ref
    info = {"revision": rev, "files": len(files), "registry_sha256": digest(raw),
            "dat_sha256": HASHES["dat"], "release": RELEASE,
            "script_sha256": digest(Path(__file__).read_bytes())}
    if args.stage == "plan":
        print(json.dumps(info))
        return
    if args.stage == "control":
        files = [item for item in files if item[1] == ONE]
        check(len(files) == 1, "missing control")
    else:
        check(args.control, "provide verified --control")
        control = json.loads(args.control.read_bytes())
        check(control["inputs"] == info and control["stage"] == "control"
              and control["traits"]["total"] == 1 and control["groups"]["registry"]["same_reference"] == 1,
              "invalid control")
    traits, examples, gaps, existing, protein_scope = inventory(records(files), refs)
    check(traits["total"] == len(files), "incomplete inventory")
    if args.stage == "control":
        check(gaps == {CONTROL: "registry"}, "unexpected control trait")
    result = mapping_counts(entries(args.dat), gaps, existing, refs, protein_scope)
    check(result["reviewed_entries"] == 575748, "unexpected release census")
    print(json.dumps({"inputs": info, "stage": args.stage, "traits": traits,
                      "backed_examples": examples, **result}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
