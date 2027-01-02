"""Preview #446, #452 and #503 as TSV on stdout. Never write a trait or change a grounding.

Run python scripts/preview_provenance.py --preview [--raw data/raw].
Requires interpro/interpro.xml.gz, go.obo and ec/ec2go under the raw directory.
"""

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from audit_equivalence_consistency import ACCEPTED_SOURCES
from build_equivalence import member_curie
from interpro_text import iter_member_signatures
from measure_id_label_drift import _norm, classify, load_obo

DATA = Path(__file__).resolve().parents[1] / "data"
SOURCE = "interpro-member-list"
OVERLAY_DBS = ("CDD:", "PROSITE:", "NCBIfam:")


def memberships(xml):
    result = defaultdict(set)
    for db, key, ipr in iter_member_signatures(xml):
        subject = member_curie(db, key)
        if subject:
            result[subject].add("InterPro:" + ipr)
    return result


def mappings(ident, xrefs, overlay, members):
    """Require a unique integration. Example proteins' classifications are not evidence."""
    targets = members.get(ident, set())
    for ref in xrefs:
        if ref.get("mapping_source") == "pfam2interpro":
            obj = ref["object"]
            ok = ident.startswith("Pfam:") and targets == {obj}
            yield (446, "preview" if ok else "hold", obj, "pfam2interpro",
                   SOURCE if ok else "pfam2interpro", "member_list" if ok else "check integration")
    asserted = {x["object"] for x in xrefs if x.get("mapping_source") in ACCEPTED_SOURCES}
    for obj in sorted(overlay - asserted):
        ok = targets == overlay == {obj} and not any(
            x["object"].startswith("InterPro:") for x in xrefs)
        yield (452, "preview" if ok else "hold", "mapped_xrefs", "(absent)",
               f"{obj} via {SOURCE}" if ok else "(absent)",
               "overlay + member_list" if ok else f"check {obj} against {sorted(targets)}")


def go_sources(raw):
    names, synonyms = load_obo(raw / "go.obo")
    reverse = defaultdict(set)
    for term, name in names.items():
        for form in (name, *synonyms.get(term, ())):
            reverse[_norm(form)].add(term)
    ec = defaultdict(set)
    for line in (raw / "ec/ec2go").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("!"):
            accession, value = line.split(" > GO:", 1)
            name, term = value.rsplit(" ; ", 1)
            ec[accession].add((term, name))
    if not names or not ec:
        raise ValueError("empty GO or ec2go input")
    return names, synonyms, reverse, ec


def label_change(node, sources):
    names, synonyms, reverse, ec = sources
    label, term = node["label"], node["grounding"]
    match = re.fullmatch(r"enzymatic activity EC (\d+\.\d+\.\d+\.\d+)", label)
    if match:
        key = "EC:" + match[1]
        if node.get("xrefs") == [key] and ec.get(key) == {(term, names.get(term))}:
            return "preview", names[term], "unique ec2go and node xref"
    if term not in names:
        return "hold", label, "GO term missing"
    if label.startswith("enzymatic activity EC "):
        why = "check EC scope or mapping"
    elif (term, label) == ("GO:0046677", "antibiotic resistance phenotype"):
        why = "review wording"
    else:
        options = sorted(reverse.get(_norm(label), ()))
        why = "review grounding" + (f" (name or synonym at {', '.join(options)})" if options else "")
    return "hold", label, f"{why} vs {names[term]}"


def run(traits, raw, overlay, output):
    members = memberships(raw / "interpro/interpro.xml.gz")
    if not members:
        raise ValueError("no member signatures in InterPro")
    sources = go_sources(raw)
    pairs = defaultdict(set)
    counts = Counter()
    with overlay.open(encoding="utf-8") as stream:
        for r in csv.DictReader(stream, delimiter="\t"):
            if r["predicate"] == "biolink:close_match" and r["object"].startswith("InterPro:"):
                counts["overlay"] += 1
                if r["subject"].startswith(OVERLAY_DBS):
                    pairs[r["subject"]].add(r["object"])
    writer = csv.writer(output, delimiter="\t", lineterminator="\n")
    writer.writerow(("issue", "action", "field", "before", "after", "basis", "identifier", "path"))
    for path in sorted(traits.rglob("*.yaml")):
        data = path.read_bytes()
        counts["records"] += 1
        if not any(key in data for key in (b"pfam2interpro", b"CDD:", b"PROSITE:", b"NCBIfam:")) \
                and not (b"grounding" in data and b"GO:" in data):
            continue
        doc = yaml.load(data, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        ident = doc["identifier"]
        rel = path.relative_to(traits).as_posix()
        for row in mappings(ident, doc.get("mapped_xrefs") or [], pairs.pop(ident, set()), members):
            counts[f"{row[0]} {row[1]}"] += 1
            writer.writerow((*row, ident, rel))
        for graph in doc.get("causal_graphs") or []:
            for node in graph.get("nodes") or []:
                term = node.get("grounding") or ""
                if not term.startswith("GO:") or not node.get("label"):
                    continue
                verdict = classify(term, node["label"], *sources[:2])
                counts[f"GO {verdict}"] += 1
                if verdict.startswith("OK_"):
                    continue
                action, after, why = label_change(node, sources)
                counts[f"503 {action}"] += 1
                field = f"{graph['graph_id']}/{node['node_id']} {term}"
                writer.writerow((503, action, field, node["label"], after, why, ident, rel))
    if pairs or not counts["records"]:
        raise ValueError(f"check record directory and overlay ({len(pairs)} missing subjects)")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", required=True, help="print TSV, no writes")
    parser.add_argument("--raw", type=Path, default=DATA / "raw")
    args = parser.parse_args()
    stats = run(DATA / "traits", args.raw, DATA / "equivalence/cross_source.tsv", sys.stdout)
    for key, count in sorted(stats.items()):
        print(f"{key}: {count}", file=sys.stderr)
