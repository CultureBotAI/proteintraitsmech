"""PTM #1971 follow-up, 2026-12-29. Prioritize metadata review without editing records.

Inputs: sealed inventory and exclusions used in #1971, the Git snapshot and registry.
Output: deterministic private JSON on stdout. Only aggregate counts may be published.
The name rules measure review scope. No source membership or function is assigned.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from types import SimpleNamespace

import count_stored_profile_gaps_1969 as inventory
import m5_interpro_next50_1966 as selector

BASE = "b6c9489690908a90dddf270969a2fb7cfccb4301"
EXPECTED = {"InterPro": 1504, "CATH": 824, "Pfam": 813, "NCBIfam": 300, "CDD": 297, "PROSITE": 5}
SOURCES = ("InterPro", "CDD", "Pfam", "NCBIfam", "PROSITE", "CATH")
ORDER = ("name_review", "source_review", "vocabulary", "category", "path", "label")
IP_PATH = re.compile(r"data/traits/sequence/(domain|homologous_superfamily|repeat|family)/interpro/[^/]+\.yaml")
git = selector.q.git


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_inputs(lane):
    modules = (inventory, selector, selector.d, selector.old, selector.tail)
    for module in modules:
        path = Path(module.__file__).resolve()
        relative = path.relative_to(inventory.ROOT).as_posix()
        require(path.read_bytes() == git("show", f"{BASE}:{relative}"), "selector dependency drift")
    directory = lane / "preflight/plan"
    plan = json.loads(inventory.pinned(directory / "plan.json", inventory.PLAN))

    def load(name):
        return inventory.pinned(directory / name, plan["files"][name])

    prior = json.loads(load("proposal.json"))
    closed = set(load("excluded-traits.txt").decode().splitlines())
    avoid = set(load("avoided-carriers.txt").decode().splitlines())
    raw = inventory.pinned(lane / "inventory/full.json", plan["index_sha256"]["full.json"])
    index = json.loads(raw)
    require(index["base"] == plan["base"] and index["stage"] == "full"
            and len(index["rows"]) == plan["registry_gaps"] and len(prior) == plan["visits"] == 14,
            "unexpected inventory")
    registry = inventory.pinned(inventory.ROOT / selector.q.REGISTRY, index["registry_sha256"])
    refs, locations = {}, {}
    for n, line in enumerate(io.BytesIO(registry), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        require(pid not in refs, "duplicate registry accession")
        refs[pid] = {k: ref[k] for k in ("taxon_id", "reviewed", "uniprot_release", "protein_label")}
        locations[pid] = (n, sha256(line).hexdigest())

    # The ten installed traits were all reserved before this audit. Every
    # other trait and every grounding input must still have the same bytes.
    for folder, rev in (("grounding", selector.d.BASE), ("grounding", index["base"]), ("traits", BASE)):
        spec = "data/" + folder
        require(git("rev-parse", f"{rev}:{spec}") == git("rev-parse", "HEAD:" + spec), "snapshot drift")
    changed = git("diff", "--name-only", index["base"], BASE, "--", "data/traits").decode().splitlines()
    require(len(changed) == 10 and set(changed) <= {r["record_path"] for r in prior}, "unexpected changes")
    facts, bound, _ = selector.d.qualification()
    require(facts <= closed and len(bound) == plan["history"]["bound_paths"], "binding drift")
    limits = SimpleNamespace(closed=closed, paths=bound, avoid=avoid)
    return index["rows"], refs, locations, limits, prior


def remaining(rows, refs, limits, prior):
    closed = limits.closed | {p["trait_id"] for p in prior}
    avoid = limits.avoid | {p["protein_id"] for p in prior}
    seen = set()
    for row in rows:
        trait = row["trait_id"]
        require(trait not in seen, "duplicate inventory trait")
        seen.add(trait)
        if trait in closed:
            continue
        choices = {}
        for m in row["matches"]:
            pid = m["protein_id"]
            if pid in avoid or m["profile"] is not True or m["stored"] is not True:
                continue
            ref = refs[pid]
            if (ref["reviewed"] is True and ref["uniprot_release"] == selector.q.RELEASE
                    and ref["taxon_id"] in inventory.TAXA):
                choices[pid] = min(choices.get(pid, m["number"]), m["number"])
        if choices:
            require(row["path"] not in limits.paths, "qualified path still present")
            yield row, choices


def in_scope(row):
    """The frozen InterPro path and ID rules. Other sources have separate intake requirements."""
    trait, src, path = row["trait_id"], row["source"], row["path"]
    if src == "InterPro":
        return bool(re.fullmatch(r"InterPro:IPR[0-9]{6}", trait) and IP_PATH.fullmatch(path)
                    and path.endswith("-" + trait.split(":")[1].lower() + ".yaml"))
    if src == "CDD":
        return bool(re.fullmatch(r"CDD:cd[0-9]+", trait) and path.startswith("data/traits/sequence/domain/cdd/"))
    return True


def name_group(ref):
    label = ref["protein_label"]
    if (selector.tail.restricted(selector.old, [label]) or selector.d.UNCERTAIN.search(label)
            or "fragment" in label.lower() or selector.UNSUITABLE.search(label)):
        return "label"
    if selector.priority(label):
        return "current"
    for name, pattern in selector.old.PATTERNS:
        if name == "photosynthesis" and ref["taxon_id"] != selector.d.TAXA[1]:
            continue
        if pattern.search(label):
            return "earlier"
    return "unmatched"


def evaluate(row, choices, refs):
    """Count each trait once. Only count support from the strongest matching group."""
    src, path = row["source"], row["path"]
    if not in_scope(row):
        return {"source": src, "route": "category"}
    if selector.tail.restricted(selector.old, [path]) or selector.UNSUITABLE.search(path):
        return {"source": src, "route": "path"}
    groups = defaultdict(list)
    for pid, number in sorted(choices.items()):
        if re.fullmatch(r"UniProtKB:[A-Z0-9]+", pid):
            groups[name_group(refs[pid])].append((pid, number, refs[pid]["taxon_id"]))
    name = next((k for k in ("current", "earlier", "unmatched") if groups[k]), None)
    if name is None:
        return {"source": src, "route": "label"}
    if name == "unmatched":
        # Rank vocabulary audits by the number of distinct metadata references.
        # No protein identifiers leave this branch of the classifier.
        return dict(source=src, route="vocabulary", trait_id=row["trait_id"], support=len(groups[name]),
                    taxa=len({p[2] for p in groups[name]}))
    route = "name_review" if src in ("InterPro", "CDD") else "source_review"
    options = groups[name]
    return dict(source=src, route=route, name=name, trait_id=row["trait_id"], path=path, blob=row["blob"],
                support=len(options), taxa=len({item[2] for item in options}), options=options)


def summarize(results):
    counts = {src: Counter() for src in EXPECTED}
    names = {src: Counter() for src in EXPECTED}
    queue, vocabulary = [], []
    for result in results:
        src = result["source"]
        counts[src][result["route"]] += 1
        if result["route"] == "vocabulary":
            vocabulary.append(result)
        elif "options" in result:
            names[src][result["name"]] += 1
            queue.append(result)

    def axis(r):
        return r["path"].split("/")[2]

    # Start a source with current-rule matches. Favor two taxa and additional
    # references, then an isolated first review rather than a shared protein.
    uses = Counter(p for r in queue for p, _, _ in r["options"])
    queue.sort(key=lambda r: (ORDER.index(r["route"]), SOURCES.index(r["source"]), axis(r) != "sequence",
                              r["name"] != "current", -r["taxa"], -r["support"],
                              max(uses[p] for p, _, _ in r["options"]), r["trait_id"]))
    vocabulary.sort(key=lambda r: (SOURCES.index(r["source"]), -r["taxa"], -r["support"], r["trait_id"]))

    def statistics(items):
        ids = [p for r in items for p, _, _ in r.get("options", [])]
        return dict(traits=len(items), multiple=sum(r["support"] > 1 for r in items),
                    both_taxa=sum(r["taxa"] == 2 for r in items), pairs=len(ids), proteins=len(set(ids)))

    per_source = {}
    for src in EXPECTED:
        group = [r for r in queue if r["source"] == src]
        terms = [r for r in vocabulary if r["source"] == src]
        per_source[src] = dict(**statistics(group), axes=Counter(map(axis, group)),
                               vocabulary_multiple=statistics(terms)["multiple"],
                               vocabulary_both=statistics(terms)["both_taxa"])
    summary = dict(by_source=counts, by_name=names, totals=sum(counts.values(), Counter()),
                   traits=len(results), prioritized=statistics(queue), review=per_source)
    return dict(summary=summary, private_review_order=queue, vocabulary_order=vocabulary)


def control_id(path):
    value = path.read_text(encoding="utf-8").strip()
    require(re.fullmatch(r"CDD:cd[0-9]+", value), "expected one private CDD control")
    return value


def audit(lane, stage, control_sha256, control_file=None):
    rows, refs, locations, limits, prior = read_inputs(lane)
    leads = list(remaining(rows, refs, limits, prior))
    counts = Counter(row["source"] for row, _ in leads)
    require(counts == EXPECTED, "source totals drift")
    header = dict(base=BASE, plan=inventory.PLAN, counts=counts, metadata_only=True,
                  helper=sha256(Path(__file__).read_bytes()).hexdigest())
    if stage == "plan":
        return header
    requested = control_id(control_file)
    matches = [item for item in leads if item[0]["trait_id"] == requested]
    require(len(matches) == 1, "control outside the remaining inventory")
    row, choices = matches[0]
    result = evaluate(row, choices, refs)
    require(result["route"] == "name_review" and result["name"] == "current"
            and result["support"] == 1, "control routing drift")
    control = dict(header, control=row["trait_id"], **summarize([result]))
    if stage == "control":
        return control
    require(sha256(inventory.encoded(control)).hexdigest() == control_sha256, "control drift")
    replay, totals = selector.propose(rows, refs, locations, limits)
    require(replay == prior and sum(totals) == len(prior), "original selection drift")
    reserved = SimpleNamespace(closed=limits.closed | {r["trait_id"] for r in prior}, paths=limits.paths,
                               avoid=limits.avoid | {r["protein_id"] for r in prior})
    repeat, totals = selector.propose(rows, refs, locations, reserved)
    require(not repeat and not sum(totals), "remaining selector choices")
    results = [evaluate(r, c, refs) for r, c in leads]
    require(result == results[leads.index((row, choices))], "singleton drift")
    report = summarize(results)
    require(not report["summary"]["by_name"]["InterPro"]["current"], "InterPro mismatch")
    return dict(header, control_sha256=control_sha256, replayed=len(replay), remaining=len(repeat), **report)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("lane", type=Path)
    parser.add_argument("stage", choices=("plan", "control", "full"))
    parser.add_argument("--control-file", type=Path, help="private file with one CDD trait identifier")
    parser.add_argument("--control-sha256")
    args = parser.parse_args()
    if (args.stage == "full") != bool(args.control_sha256):
        parser.error("use --control-sha256 for full only")
    if (args.stage != "plan") != bool(args.control_file):
        parser.error("only control and full require --control-file")
    print(inventory.encoded(audit(args.lane, args.stage, args.control_sha256, args.control_file)).decode(), end="")


if __name__ == "__main__":
    main()
