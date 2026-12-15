"""Keep reaction evidence bound to the exact Arabidopsis activity during DAT discovery."""

from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
from stage_calvin_rhea_examples import historical_trait_bytes, reaction_evidence  # noqa: E402


REACTION = "RHEA:23124"
DIRECT = "Reaction=A = B; Xref=Rhea:RHEA:23124;"


def test_direct_reaction_keeps_wrapped_source_and_other_reaction_evidence_separate():
    block = (
        DIRECT + " EC=4.1.1.39; Evidence={ECO:0000255|HAMAP-\n"
        "    Rule:MF_01338, ECO:0000305|PubMed:29372894};\n"
        "    PhysiologicalDirection=right-to-left; Xref=Rhea:RHEA:23126;"
        " Evidence={ECO:0000269|PubMed:123456};"
    )
    expected = [
        {"evidenceCode": "ECO:0000255", "source": "HAMAP-Rule:MF_01338"},
        {"evidenceCode": "ECO:0000305", "source": "PubMed:29372894"},
    ]
    assert reaction_evidence(block, REACTION) == {
        "equation": "A = B", "ec": "4.1.1.39", "evidence": expected,
        "evidence_policy_failure": None,
    }
    assert reaction_evidence(block, "RHEA:23126") is None


@pytest.mark.parametrize("block", [
    "Reaction=A = B; Xref=Rhea:RHEA:231240;",
    "Reaction=A = B; Xref=Rhea:RHEA-COMP:23124;",
    "Reaction=A = B; Note=similar to Rhea:RHEA:23124;",
    "[Isoform 1]: " + DIRECT,
    "Reaction=A = B; Xref=Rhea:RHEA:99999; PhysiologicalDirection=L; Xref=Rhea:RHEA:23124;",
])
def test_other_identity_and_inferred_direction_are_excluded(block):
    assert reaction_evidence(block, REACTION) is None


def test_automated_only_evidence_is_held():
    assert reaction_evidence(DIRECT + " Evidence={ECO:0000255|HAMAP-Rule:MF_01338};",
                             REACTION)["evidence_policy_failure"]


@pytest.mark.parametrize("tail", [
    " Evidence=unparsed;", " Evidence={unknown};", " Evidence;", " Xref=Rhea:RHEA:23126;",
])
def test_ambiguous_fields_do_not_fall_back_to_evidence_free(tail):
    with pytest.raises(ValueError):
        reaction_evidence(DIRECT + tail, REACTION)


def test_historical_trait_bytes_ignore_git_replace(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path)

    git("init", "--quiet")
    record = tmp_path / "control.yaml"
    commits = []
    for text in ("original", "replacement"):
        record.write_text(text)
        git("add", record.name)
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgSign=false", "commit", "--quiet", "-m", text)
        commits.append(git("rev-parse", "HEAD").decode().strip())
    git("replace", commits[0], commits[1])
    assert git("show", f"{commits[0]}:{record.name}") == b"replacement"
    assert historical_trait_bytes(tmp_path, commits[0], record.name) == b"original"
