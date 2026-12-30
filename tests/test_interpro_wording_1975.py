"""PTM #1975, 2026-12-29. Synthetic wording fixtures and offline receipt checks.

The helper reads the ordered literal tuple as its sole example input. These
are invented strings with artificial suffixes. No names come from source data.
During the singleton gate, run DryPlanTests only. MatrixTests exercises the
same comparison function after release. Tests print no individual decisions.
"""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
try:
    import interpro_wording_1975 as wording
finally:
    sys.path.pop(0)


# Key, synthetic text, expected original gate, expected addition, optional
# synthetic plant context. Explicit unchanged hits expose broad legacy matches.
CASES = (
    ("exact-extension", "Transcription initiation factor TFIID subunit 87q",
     "unmatched", "extension"),
    ("extension-case", "TRANSCRIPTION INITIATION FACTOR tfiid SUBUNIT 93",
     "unmatched", "extension"),
    ("old-stem", "Transcription initiation factor TFI subunit 87q", "group-6", None),
    ("old-boundary", "Transcription initiation factor TFI-mock 87q", "group-6", None),
    ("generic", "Synthetic transcription factor 87q", "unmatched", None),
    ("no-initiation", "Transcription factor TFIID subunit 87q", "unmatched", None),
    ("no-stem", "Synthetic TFIID subunit 87q", "unmatched", None),
    ("no-subunit", "Transcription initiation factor TFIID 87q", "unmatched", None),
    ("wrong-head", "Transcription initiation factor TFIID component 87q", "unmatched", None),
    ("suffix", "Transcription initiation factor TFIQ subunit 87q", "unmatched", None),
    ("longer-token", "Transcription initiation factor TFIIDZ subunit 87q", "unmatched", None),
    ("compound-short", "Mock complex/transcription factor TFIID complex subunit 87q",
     "unmatched", None),
    ("compound-full", "Mock complex/Transcription initiation factor TFIID subunit 87q",
     "unmatched", None),
    ("subunit-partner", "Transcription initiation factor TFIID subunit 87q-binding partner",
     "unmatched", None),
    ("subunit-qualifier", "Transcription initiation factor TFIID subunit 87q-like",
     "unmatched", None),
    ("subunit-junk", "Transcription initiation factor TFIID subunit 87qq", "unmatched", None),
    ("subunit-unfinished", "Transcription initiation factor TFIID subunit", "unmatched", None),
    ("subunit-non-ascii", "Transcription initiation factor TF\u0130ID subunit 87q",
     "unmatched", None),
    ("forward-qualified", "Cleavage and polyadenylation factor homolog 89q", "group-6", None),
    ("reverse-qualified", "Polyadenylation and cleavage factor homolog 89q",
     "unmatched", "reversal"),
    ("forward-plain", "Cleavage and polyadenylation factor 97", "group-6", None),
    ("reverse-plain", "Polyadenylation and cleavage factor 97", "unmatched", "reversal"),
    ("reverse-case", "POLYADENYLATION AND CLEAVAGE FACTOR HOMOLOG 89Q",
     "unmatched", "reversal"),
    ("old-factor", "Mock polyadenylation factor 89q", "group-6", None),
    ("old-forward-partner", "Cleavage and polyadenylation factor homolog 89q partner",
     "group-6", None),
    ("reverse-partner", "Polyadenylation and cleavage factor homolog 89q partner",
     "unmatched", None),
    ("partner-only", "Synthetic polyadenylate-binding protein-interacting partner 89q",
     "unmatched", None),
    ("generic-factor", "Synthetic coordinated factor homolog 89q", "unmatched", None),
    ("reverse-no-head", "Polyadenylation and cleavage homolog 89q", "unmatched", None),
    ("reverse-other-head", "Polyadenylation and cleavage enzyme homolog 89q", "unmatched", None),
    ("reverse-or", "Polyadenylation or cleavage factor homolog 89q", "unmatched", None),
    ("reverse-slash", "Polyadenylation/cleavage factor homolog 89q", "unmatched", None),
    ("reverse-insert", "Polyadenylation and mock cleavage factor homolog 89q", "unmatched", None),
    ("reverse-compound", "Mock scaffold/Polyadenylation and cleavage factor homolog 89q",
     "unmatched", None),
    ("reverse-qualifier", "Polyadenylation and cleavage factor homolog-like 89q",
     "unmatched", None),
    ("reverse-reordered", "Polyadenylation and cleavage homolog factor 89q", "unmatched", None),
    ("reverse-extra", "Polyadenylation and cleavage factor homolog 89q-like", "unmatched", None),
    ("reverse-incomplete", "Polyadenylation and cleavage factor homolog", "unmatched", None),
    ("uncertainty", "Predicted transcription initiation factor TFIID subunit 87q",
     "uncertain", None),
    ("fragment", "Polyadenylation and cleavage factor homolog 89q (fragment)", "fragment", None),
    ("unsuitable", "Uncharacterized cleavage and polyadenylation factor 97", "unsuitable", None),
    ("gate-before-hit", "Possible transcription initiation factor TFI subunit 87q",
     "uncertain", None),
    ("earlier-current", "Mock chaperonin / cleavage and polyadenylation factor 97",
     "group-5", None),
    ("prior-priority", "Mock RNA polymerase II subunit 91q / "
     "transcription initiation factor TFIID subunit 87q", "group-1", None),
    ("later-current", "Mock tRNA ligase / polyadenylation and cleavage factor 97",
     "group-7", None),
    ("prior-wording", "Mock spindle / transcription initiation factor TFIID subunit 87q",
     "earlier-cytoskeleton", None),
    ("plant-prior", "Mock photosystem / polyadenylation and cleavage factor 97",
     "earlier-photosynthesis", None, True),
    ("other-context", "Mock photosystem / polyadenylation and cleavage factor 97",
     "unmatched", None),
)


class DryPlanTests(unittest.TestCase):
    """Structural and pin checks use no lexical comparisons or data files."""

    def test_literal_matrix(self):
        self.assertEqual(wording.literal(Path(__file__).read_bytes(), "CASES"), CASES)
        self.assertEqual(len(CASES), len({case[0] for case in CASES}))
        self.assertEqual(CASES[0][0], "exact-extension")

    def test_dry_plan_is_inert(self):
        with patch.object(wording, "compare") as compare, patch.object(
                wording, "vocabulary") as vocab:
            plan = b"plan"
            result = wording.report("plan", plan, CASES, {}, Path(), (None, None, None))
            self.assertEqual(plan, result)
            compare.assert_not_called()
            vocab.assert_not_called()

    def test_missing_pins_stop_first(self):
        with patch.object(wording, "compare") as compare, patch.object(wording, "read") as read:
            for stage in ("control", "repeat", "full", "full-repeat"):
                with self.assertRaisesRegex(ValueError, "incorrect pins"):
                    wording.report(stage, b"plan", CASES, {}, Path(), (None, None, None))
            read.assert_not_called()
            compare.assert_not_called()

    def test_plan_drift_precedes_comparison(self):
        with patch.object(wording, "compare") as compare, patch.object(
                wording, "read", return_value=b"other"):
            with self.assertRaisesRegex(ValueError, "plan drift"):
                wording.report("control", b"plan", CASES, {}, Path(), ("pin", None, None))
            compare.assert_not_called()

    def test_control_replay_drift_precedes_comparison(self):
        with patch.object(wording, "compare") as compare, patch.object(
                wording, "read", side_effect=[b"plan", b"first", b"changed"]):
            with self.assertRaisesRegex(ValueError, "control replay drift"):
                wording.report("full", b"plan", CASES, {}, Path(), ("pin", "pin", None))
            compare.assert_not_called()


class MatrixTests(unittest.TestCase):
    """Held until separate release. Expectations are independent of the test regexes."""

    @patch.object(wording, "git", side_effect=AssertionError("MatrixTests must not invoke Git"))
    def test_frozen_and_each_alternative(self, git):
        paths = (wording.CURRENT, wording.EARLIER, wording.TAIL, wording.GUARDS)
        rules = wording.vocabulary({path: (wording.ROOT / path).read_bytes() for path in paths})
        checked = {}
        for case in CASES:
            key, _, original, addition, *_ = case
            with self.subTest(case=key):
                row = wording.compare(case, rules)
                self.assertEqual(row["frozen"], original)
                self.assertEqual(row["addition"], addition)
                for branch in ("extension", "reversal"):
                    self.assertEqual(row[branch + "_only"],
                                     "group-6" if addition == branch else original)
                self.assertEqual(row["combined"], "group-6" if addition else original)
                self.assertTrue(row["manual_only"])
                checked[key] = row["wording"]
        for variant, suffix, qualifier in (("qualified", "89q", " homolog"), ("plain", "97", None)):
            expected = {"head": "factor", "suffix": suffix, "qualifier": qualifier}
            self.assertEqual(checked["forward-" + variant], expected)
            self.assertEqual(checked["reverse-" + variant], expected)
        self.assertEqual(checked["exact-extension"], {"head": "subunit", "suffix": "87q"})
        git.assert_not_called()


if __name__ == "__main__":
    unittest.main()
