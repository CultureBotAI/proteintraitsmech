"""PTM #1977 and #1980, 2026-12-29. Offline controls for a proposed manual deferral.

The 48 existing cases and EXTRA use invented strings. Tests require only
checked-in files. A tiny synthetic registry exercises the private input gates.
"""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
try:
    import interpro_deferrals_1977 as audit
finally:
    sys.path.pop(0)


# Name, label, frozen first-hit result, additional manual deferral.
EXTRA = (
    ("stem-number", "Transcription initiation factor TFI 87q", "group-6", False),
    ("stem-case", "TRANSCRIPTION INITIATION FACTOR tfi subunit 87Q", "group-6", False),
    ("factor-only", "Polyadenylation factor 89q", "group-6", False),
    ("factor-homolog", "Polyadenylation factor homolog 89q", "group-6", False),
    ("factor-prefix", "Partner of polyadenylation factor 89q", "group-6", True),
    ("factor-compound", "Mock/cleavage and polyadenylation factor 97", "group-6", True),
    ("factor-attached", "Polyadenylation factor 89q-binding partner", "group-6", True),
    ("factor-parenthesis", "Cleavage and polyadenylation factor 97 (partner)", "group-6", True),
    ("factor-wrong-head", "Cleavage and polyadenylation partner 89q", "group-6", True),
    ("factor-qualifier", "Cleavage and polyadenylation factor 97-like", "group-6", True),
    ("stem-slash", "Transcription initiation factor TFI/mock 87q", "group-6", True),
    ("stem-dash", "Transcription initiation factor TFI\u2011mock 87q", "group-6", True),
    ("stem-space", "Transcription initiation factor TFI - mock 87q", "group-6", True),
    ("stem-compound", "Mock/Transcription initiation factor TFI subunit 87q", "group-6", True),
    ("stem-underscore", "Transcription initiation factor TFI_mock 87q", "unmatched", False),
    ("stem-partner", "Transcription initiation factor TFI subunit 87q partner", "group-6", True),
    ("stem-extended", "Transcription initiation factor TFIID-mock 87q", "unmatched", False),
    ("other-group-six", "Mock histone H3-associated partner", "group-6", False),
    ("first-hit", "Chaperonin / transcription initiation factor TFI-mock", "group-5", False),
    ("uncertain", "Possible polyadenylation factor 89q partner", "uncertain", False),
    ("incomplete", "Polyadenylation factor 89q partner (fragment)", "fragment", False),
    ("restricted", "Drug / transcription initiation factor TFI-mock 87q", "restricted", False),
)


class DeferralTests(unittest.TestCase):
    def test_controls(self):
        state = audit.inputs(None)
        _, cases, _, _ = state
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory).resolve()
            for stage in ("plan", "control"):
                (out / (stage + ".json")).write_bytes(audit.report(stage, state, out))
            result = json.loads(audit.report("full", state, out))
        rows = result["rows"]
        self.assertEqual([r["cohort"] for r in rows], ["controls"] * 48 + ["extra"] * 22)
        # One tag per line in the reviewed receipt, including the final newline.
        tags = "".join(r["rank"] + "\n" for r in rows)
        self.assertEqual(audit.digest(tags.encode()),
                         "57b94b23b3c1665f2ff0e4e3521c456e7f7fd01757c3d26071bd21407b1b9cf7")
        expected = {"old-boundary", "old-forward-partner", "old-factor"}
        expected.update(key for key, _, _, flag in EXTRA if flag)
        retained = {"old-stem", "forward-qualified", "forward-plain", "stem-number",
                    "stem-case", "factor-only", "factor-homolog"}
        self.assertEqual([row["original"] for row in rows], [case[-1] for case in cases])
        self.assertEqual({row["rank"] for row in rows if row["defer"]}, expected)
        self.assertEqual({row["rank"] for row in rows if row["in_scope"]}, expected | retained)
        self.assertTrue(all(row["original"] == "group-6" for row in rows if row["in_scope"]))
        self.assertEqual((result["evaluated"], result["scoped"], result["deferred"]), (70, 21, 14))

    def test_plan_and_control(self):
        state = audit.inputs(None)
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory).resolve()
            with patch.object(audit, "compare", wraps=audit.compare) as compare:
                (out / "plan.json").write_bytes(audit.report("plan", state, out))
                compare.assert_not_called()
                raw = audit.report("control", state, out)
                self.assertEqual(compare.call_count, 1)
            row, = json.loads(raw)["rows"]
            self.assertEqual(row["rank"], "old-forward-partner")
            self.assertTrue(row["defer"])
            (out / "control.json").write_bytes(raw + b" ")
            with self.assertRaisesRegex(ValueError, "control changed"):
                audit.report("full", state, out)
            (out / "plan.json").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "plan changed"):
                audit.report("control", state, out)

    def test_order_repeated_protein_and_drift(self):
        rules = audit.frozen.vocabulary(audit.inputs(None)[-1])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            registry = root / "data/grounding/protein_registry.jsonl"
            registry.parent.mkdir(parents=True)
            identity = dict(protein_id="synthetic", taxon_id="synthetic")
            label = "Polyadenylation factor 89q partner"
            ref = dict(identity, protein_label=label, reviewed=True, uniprot_release="2026_03")
            raw = (json.dumps(ref) + "\n").encode()
            registry.write_bytes(raw)
            rows = [dict(identity, rank=i, name_rule=6, registry_line=1,
                         registry_row_sha256=audit.digest(raw)) for i in (1, 2)]
            proposal = root / "synthetic.json"
            proposal.write_bytes(audit.encoded(rows))
            pins = ((2, audit.digest(proposal.read_bytes())),)
            with patch.multiple(audit, ROOT=root, PROPOSALS=pins, REGISTRY=audit.digest(raw)):
                cases = audit.history([proposal])
                self.assertEqual([case[1] for case in cases], [1, 2])
                self.assertEqual([case[2] for case in cases], [label, label])
                with self.assertRaisesRegex(ValueError, "priority"):
                    audit.compare((*cases[0][:-1], "group-1"), rules)
                results = [audit.compare(case, rules) for case in cases]
                self.assertEqual([r["rank"] for r in results if r["defer"]], [1, 2])
                self.assertNotIn(label, json.dumps(results))
                self.assertNotIn("synthetic", json.dumps(results))
                proposal.write_bytes(audit.encoded(rows[::-1]))
                with self.assertRaisesRegex(ValueError, "pin drift"):
                    audit.history([proposal])
                # Isolate the file pin from the proposal and the referenced row (#1982).
                proposal.write_bytes(audit.encoded(rows))
                self.assertEqual(audit.history([proposal]), cases)
                registry.write_bytes(raw + b"{}\n")
                with self.assertRaisesRegex(ValueError, "pin drift"):
                    audit.history([proposal])
                # The changed row must also fail when the whole file has a valid pin.
                changed = raw.rstrip(b"\n") + b" \n"
                registry.write_bytes(changed)
                with patch.object(audit, "REGISTRY", audit.digest(changed)):
                    with self.assertRaisesRegex(ValueError, "registry row drift"):
                        audit.history([proposal])


if __name__ == "__main__":
    unittest.main()
