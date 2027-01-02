"""Keep personal checkout paths out of the commands and guides shipped to users."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = (
    "scripts", "src", "justfile", ".github", "workflow", ".claude", ".agents",
    "docs", "guides", "prompts", "templates", "conf", ".env.example", "download.yaml",
    "research/prompts", "research/uniprot-organism-protein-grounding-plan.md",
    "research/model-organism-sequence-links.md",
    ":(glob)data/methods/*.md", ":(glob)data/**/README.md", ":(top,glob)*.md", ":(top,glob)*.rst",
    ":(exclude)docs/data", ":(exclude)data/grounding_snapshots",
)
HOME = re.compile(
    r"(?<![\w.])/(?:Users|home)/[\w.-]+|[A-Za-z]:[\\/]+Users[\\/]+[\w.-]+[\\/]"
    r"""|Path\.home\(\)\s*/\s*['"](?:Documents|agent-work)/"""
    r"|(?:~/|\$HOME/|\$\{HOME\}/)Documents/|(?<![\w~])~[a-z_][\w.-]*/",
    re.IGNORECASE,
)


def test_public_files_have_no_personal_paths():
    names = subprocess.check_output(["git", "ls-files", "-z", "--", *PUBLIC], cwd=ROOT)
    findings = []
    for name in names.decode().split("\0"):
        path = ROOT / name
        if path.is_symlink():
            text = str(path.readlink())
        elif path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
        else:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if HOME.search(line):
                findings.append(f"{name}:{number}")
    assert not findings, "Personal home path in " + ", ".join(findings)
