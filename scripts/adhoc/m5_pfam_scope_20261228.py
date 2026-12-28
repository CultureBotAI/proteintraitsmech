"""M5 PTM Pfam discovery scope check, 2026-12-28.

Read the pinned local lead census, prior holds, Swiss-Prot 2026_03 DAT, Git
records and reviewed source bindings. Report metadata for manual review on
stdout, never sequences or models. This is a read-only inventory, not a scan.
Use the project Python with -B. No public release, qualification or admission.
"""
from collections import Counter
import csv
import io
import json
from pathlib import Path
import re
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from adhoc import audit_pfam_isa_coverage as published  # noqa: E402
from adhoc.plant_panel_inputs import MANIFEST  # noqa: E402
from adhoc.select_plant_pfam import git  # noqa: E402
from adhoc.verify_plant_carbon_evidence import HASHES, check, dat_entries, digest  # noqa: E402
from pfam_isa_inputs import ORIGINAL_MODELS, PFAM_SHA256, PILOT_MODELS  # noqa: E402
from uniprot_record_content_gate import RecordContentGate, SourceConfig  # noqa: E402

BASE = "cc1aeae667ecb61096c04082c27e85dffc1f8261"
W = ROOT.parents[2]
MAIN = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip()).parent
PRIOR = W / "sequence-workers-20261224/pfam/.temp"
LAST = W / "sequence-round-20261226"
PANEL = W / "swissprot-proteomes-20261217/release-2026_04"
HISTORY = W / "pfam-all-taxa-20261220"
DAT = HISTORY / "inputs/uniprot_sprot.dat.gz"
LEADS = "1fbed781f047656aaa940435ab4ab921dead151e07234e68083102d3596c19e7"
BATCH = "70783c8309a86bae29cdf8826ed47a00d2069f4af94c2fd5efc09c915aa029b2"
EXCLUDE = re.compile(
    r"toxi|venom|virulen|pathogen|resistan|immun|defen[cs]|insecticid|antimicrob|"
    r"antifung|antibact|allerg|infect|host[- ]|phage|viral|virus|transpos|"
    r"retroelement|mobile element|plasmid|drug |antibiotic|poison|parasit|"
    r"uncharacteri[sz]ed|unknown function|function (?:is |remains )?unknown|"
    r"ribosome.inactivat|DNA damage|tolerance to|programmed cell death|"
    r"effector|herbicid|pesticid|cytolytic|killer |prion|stress response|"
    r"invasive growth|remains? to be (?:determined|elucidated)|poorly understood|small secreted|\bDUF[0-9]+", re.I,
)
ROLE = re.compile(
    r"mitochond|ribosom|translation|translatio[nc]|transcription|nucleol|"
    r"chromosom|kinetochore|centromer|spindle|cytoskelet|tubulin|microtub|"
    r"actin |vesicl|vacuol|spliceosom|proteasom|Golgi|endoplasmic reticulum|"
    r"chloroplast|photosynth|photosystem|plastid|thylakoid|chlorophyll|"
    r"seed |grain |storage protein|oleosin|zein|prolamin|starch|triacylglycerol|"
    r"organelle|nuclear pore|nucleosom|cell division|endosom|peroxisom|"
    r"protein transport|membrane organiz|RNA process|mRNA |rRNA |tRNA |ATP synth|"
    r"glycoly|porin|cell wall|protein folding|chaperon|cell cycle|septin|"
    r"chlorophyt|pyrenoid|carbon fixation|light.harvest|endocytosis|exocytosis", re.I,
)


def pin(path, expected):
    raw = path.read_bytes()
    check(digest(raw) == expected, f"input drift in {path.name}")
    return raw


def rows(path, expected):
    return list(csv.DictReader(io.StringIO(pin(path, expected).decode()), delimiter="\t"))


def blob(path):
    return git("cat-file", "blob", f"{BASE}:{path}")


def sources():
    check(git("rev-parse", "HEAD").decode().strip() == BASE, "wrong base")
    check(git("branch", "--show-current").strip() in
          {b"m5/pfam-round-20261228", b"m5/pfam-replay-20261228"}, "wrong worktree")
    check(not git("diff", "--name-only", BASE, "--", "scripts", "src", "data/methods"), "working copy drift")
    batch = json.loads(pin(PRIOR / "pfam-batch.json", BATCH))
    control = json.loads(pin(PRIOR / "pfam-control.json", batch["control_sha256"]))
    prior = [r for name, sha in batch["tsv_sha256"].items() for r in rows(PRIOR / name, sha)]
    short = rows(LAST / "pfam/.temp/shortlist.tsv", "4b7d6ec0af2f4343c6682c6a325d5ffae5e099e7645dbedb8fd5a217a00bade5")
    held = {r["trait_id"].split(":")[1] for r in prior + short}
    check(held == {"PF26121", "PF28459", "PF28612", "PF28618", "PF28621"}, "prior reservations")
    held.update({"PF28619", "PF06705"})  # Prior context exclusion and mixed-context family.
    caps = json.loads(pin(W / "registry-stack-20261223/caps1000.json", batch["release_pins"]["reserved"]))
    ledger = caps["rows"]
    check(len(ledger) == 310 and sum(r["status"] == "held" for r in ledger) == 53, "ledger reservations")
    for name, sha in (
        ("holds.tsv", "2b7dcfae667d8f6efd0de922cbd99dfb18cc88cd0a6af66c7501f3254ca3523a"),
        ("cohort/holds.tsv", "0295dc11cf74a94b1a4ee909a4f0c65241bfe2164ca0bd7a2060e1d89c0444b0"),
        ("cohort/candidates.tsv", "d5073070531981df5c18b11e3e5d826fb56892bfd6a0ee857047b2157cc2b111"),
    ):
        ledger.extend(rows(LAST / "registry/.temp" / name, sha))
    held.update(r["trait_id"].split(":")[1] for r in ledger if r["trait_id"].startswith("Pfam:"))
    held.update(control["exclusions"]["control_references_outside_isa"])
    census = json.loads(pin(HISTORY / "leads.json", LEADS))
    check(census["archive_sha256"] == PFAM_SHA256 and census["dat_sha256"] == HASHES["dat"]
          and census["panel_sha256"] == MANIFEST and not census["only"], "lead pins")
    check(digest((PANEL / "manifest.json").read_bytes()) == MANIFEST, "panel drift")
    held.update(k for k, v in census["excluded"].items() if v == "source_hold")
    models, examples, cohorts = published.tables(BASE, False)
    pilot = {acc.split(".")[0] for acc in PILOT_MODELS}
    enum = yaml.safe_load(blob("src/proteintraitsmech/schema/isa_occurrence.yaml"))["enums"]["PfamPilotTrait"]
    check(set(models) | ORIGINAL_MODELS == set(PILOT_MODELS) and len(pilot) == 419
          and set(enum["permissible_values"]) == {"Pfam:" + k for k in pilot}, "production model set")
    queue = {k: v for k, v in census["candidates"].items() if k not in pilot | held}
    counts = dict(census=len(census["candidates"]), pilot=len(pilot), tables=len(cohorts), published_rows=len(examples),
                  original=len(ORIGINAL_MODELS), expansions=len(models), after_exclusions=len(queue))
    return queue, batch, counts


def annotations(raw):
    header = raw.split(b"\nSQ   ", 1)[0].decode()
    if "\nOC   Eukaryota; Viridiplantae;" not in header and "\nOX   NCBI_TaxID=559292" not in header:
        return None
    if " Reviewed;" not in header.splitlines()[0] or re.search(r"^DE   Flags: .*\bFragments?;", header, re.M):
        return None
    fields = " ".join(s[5:] for s in header.splitlines() if s.startswith(("DE   ", "KW   ", "CC   ", "DR   GO;")))
    if EXCLUDE.search(fields) or not ROLE.search(fields):
        return None
    function = re.search(r"^CC   -!- FUNCTION: (.+(?:\nCC       .+)*)", header, re.M)
    if not function:
        return None
    return re.sub(r"\s+", " ", function[1].replace("\nCC       ", " ")).split(" {ECO")[0]


def gate(records, batch):
    raw = MAIN / "data/raw"
    g = RecordContentGate(records, SourceConfig(
        interpro_xml=raw / "interpro/interpro.xml.gz", pfam_clans=raw / "pfam/Pfam-A.clans.tsv.gz",
        pfam_types=raw / "pfam/pfam_types.tsv",
    ))
    check([*g.pfam_bindings, g.interpro_binding] == batch["definition_inputs"], "source binding drift")
    return g


def record(key, c):
    raw = blob(c["path"])
    check(digest(raw) == c["sha256"], f"trait drift {key}")
    category = Path(c["path"]).parts[-3]
    check(category in {"domain", "family"} and not published.canonical_proteins(c["model"], raw, category),
          f"nonempty trait {key}")
    r = yaml.safe_load(raw)
    check(r["identifier"] == "Pfam:" + key and r["term_kind"] == "CLASS" and r["mapping_status"] == "SEEDED"
          and c["label"] == r["label"] and c["name"] in
          {s["synonym_text"] for s in r.get("synonyms", []) if s["synonym_type"] == "EXACT_SYNONYM"}, "identity")
    return r


def inventory():
    queue, batch, counts = sources()
    pairs = {pid for c in queue.values() for pid in c["proteins"]}
    data = dat_entries(DAT, pairs, HASHES["dat"])
    check(data.keys() == pairs, "census primary mismatch")
    allowed = {pid: f for pid, raw in data.items() if (f := annotations(raw))}
    shortlist, reasons = {}, Counter()
    for key, c in queue.items():
        ids = sorted(set(c["proteins"]) & allowed.keys())
        if not ids or set(ids) & {"UniProtKB:P10834", "UniProtKB:Q5Q0E6"}:
            continue
        if digest(blob(c["path"])) != c["sha256"]:
            reasons["changed"] += 1
            continue
        trait = record(key, c)
        if EXCLUDE.search(trait["label"] + " " + trait["definition"]):
            reasons["context"] += 1
            continue
        shortlist[key] = (trait, ids)
    g = gate([r for r, _ in shortlist.values()], batch)
    for key, (r, ids) in sorted(shortlist.items(), key=lambda item: (-len(item[1][1]), item[0])):
        flags = g.evaluate(r)
        if flags:
            reasons.update({f.code for f in flags})
            continue
        if key not in {"PF30011", "PF28735", "PF28697", "PF30744", "PF30240"}:
            continue
        print(key, queue[key]["name"], len(ids), len(queue[key]["proteins"]), r["label"], sep="\t")
        for pid in ids[:4]:
            print(" ", pid, data[pid].split()[1].decode(), allowed[pid][:285], sep="\t")
    print(counts, dict(reasons))


if __name__ == "__main__":
    inventory()
