"""Keep installed PDXK verification independent of other approved batches (#1418, 2026-12-06)."""

import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

import pytest
import test_ground_uniprot_examples as provider_fixtures

from test_ground_uniprot_examples import (
    _approve,
    _prepare_sifts_candidate,
    _promote_args,
    _resolve_args,
    _sifts_resolve_args,
    ground,
)

local_sources = provider_fixtures.local_sources

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import pdxk_installed_preflight as preflight  # noqa: E402
from fetch_pdxk_native_receipts import HEADERS_SHA256, SOURCES  # noqa: E402
from qualifying_resolution import REGISTERED_APPROVALS  # noqa: E402
import uniprot_record_content_gate as content_gate  # noqa: E402


@pytest.fixture(autouse=True)
def independent_replay_settings(monkeypatch):
    for name in preflight.REPLAY_ENV:
        monkeypatch.delenv(name, raising=False)


def _reviewed(fixture, resolver_args):
    assert ground.main(resolver_args) == 0
    approval = fixture["review"].with_name("current-batch-approved.tsv")
    _approve(fixture["review"], approval)
    return _promote_args(fixture, approval)


def test_installed_replay_flags_do_not_change_pfam_or_unlock_sifts(local_sources, tmp_path, capsys):
    sources, receipts = tmp_path / "native-sources", tmp_path / "native-receipts"
    sources.mkdir()
    receipts.mkdir()
    proof = ["--pdxk-source-root", str(sources), "--pdxk-receipt-root", str(receipts)]
    pfam = _reviewed(local_sources, _resolve_args(local_sources))
    assert ground.main(pfam) == ground.main(pfam + proof) == 0
    data = json.loads(local_sources["interpro"].read_bytes())
    data["proteins"]["P12345"]["Pfam:PF00001"] = [[3, 6]]
    local_sources["interpro"].write_text(json.dumps(data))
    assert ground.main(pfam + proof) == 2
    assert "interpro_frame" in capsys.readouterr().err

    _prepare_sifts_candidate(local_sources)
    sifts = _reviewed(local_sources, _sifts_resolve_args(local_sources))
    assert ground.main(sifts + proof) == 2
    assert "SIFTS promotion is disabled" in capsys.readouterr().err


def _private_inputs(area):
    supplied = os.environ.get("PDXK_NATIVE_SOURCE_ROOT")
    if supplied:
        return Path(supplied).resolve(strict=True)
    # Optional content-addressed test store containing the original eight files.
    store = os.environ.get("PDXK_NATIVE_OBJECT_STORE")
    if not store:
        pytest.skip("original pinned PDXK inputs required")
    sources = area / "sources"
    sources.mkdir(mode=0o700)
    pins = {name: digest for name, (digest, _) in SOURCES.items()}
    pins["uniprot.headers"] = HEADERS_SHA256
    for name, digest in pins.items():
        shutil.copyfile(Path(store) / digest[:2] / digest, sources / name)
    return sources


def test_eligible_pfam_batch_with_registered_native_pdxk(local_sources, monkeypatch, capsys):
    # Build the original two-release occurrence in disposable storage. The only
    # PDXK adjudication belongs to this test and is never written into project code.
    with TemporaryDirectory() as temporary:
        area = Path(temporary).resolve()
        sources = _private_inputs(area)
        raw = Path(os.environ.get("PDXK_CONTENT_GATE_RAW", ground.REPO_ROOT / "data/raw"))
        if not (raw / "interpro/interpro.xml.gz").is_file():
            pytest.skip("pinned InterPro and PANTHER data required for four-record replay")
        checkout = area / "installed"
        preflight.prepare_sparse(checkout)
        preflight.restore_selected_target(checkout)
        receipts = area / "receipts"
        receipts.mkdir(mode=0o700)
        stage = checkout / preflight.STAGE
        run = preflight._cli(
            checkout,
            "stage_pdxk_site_canary.py",
            ["--apply", "--evidence-dir", sources, "--pdxk-receipt-root", receipts],
        )
        stage_status = run.returncode
        assert stage_status == 0
        preflight.run_installed(checkout, stage, source_root=sources, receipt_root=receipts)
        preflight._copy_full_gate_sources(raw, checkout)
        resolution = checkout / "preflight/private-replay/resolved.jsonl"
        review = checkout / "preflight/automated-test-fixture-approval.tsv"
        selected = json.loads(resolution.read_bytes())
        with review.open(newline="") as handle:
            (decision,) = csv.DictReader(handle, delimiter="\t")
        key = (selected["candidate_id"], selected["resolution_digest"])
        registration = {
            "ledger_sha256": hashlib.sha256(review.read_bytes()).hexdigest(),
            "row_sha256": ground._value_digest(decision),
            **{k: decision[k] for k in ("decision", "reviewer", "reviewed_at")},
        }

        # Resolve the fourth trait and compare the same Pfam batch against empty
        # registries and the authentic native, PANTHER and CDD installation.
        traits = checkout / "data/traits"
        pfam_path = traits / "test-pfam.yaml"
        shutil.copyfile(local_sources["record"], pfam_path)
        local_sources.update(traits=traits, record=pfam_path)
        row = local_sources["candidate"]
        row["record_path"] = str(pfam_path)
        local_sources["queue"].write_text(json.dumps(row) + "\n")
        monkeypatch.setattr(ground, "REPO_ROOT", checkout)
        monkeypatch.setattr(content_gate, "REPO_ROOT", checkout)
        pfam = _reviewed(local_sources, _resolve_args(local_sources))
        for option in ("--panther-classifications", "--panther-classifications-sha256"):
            index = pfam.index(option)
            del pfam[index : index + 2]
        pfam.extend(
            [
                "--interpro-xml",
                str(checkout / "data/raw/interpro/interpro.xml.gz"),
                "--panther-classifications",
                str(checkout / "data/raw/panther/PANTHER19.0_HMM_classifications"),
            ]
        )
        assert ground.main(pfam) == 0
        assert "DRY-RUN: 1 approved candidate(s), 1 record write(s)" in capsys.readouterr().out

        for option, registry in (
            ("--durable-protein-registry", preflight.REGISTRY),
            ("--durable-evidence-registry", preflight.EVIDENCE),
            ("--durable-qualified-record-bindings", preflight.BINDINGS),
        ):
            pfam[pfam.index(option) + 1] = str(checkout / registry)
        assert ground.main(pfam) == 2
        assert "metalpdb_provider_receipt_required" in capsys.readouterr().err
        for var, value in (
            ("PDXK_VERIFIED_SOURCE_ROOT", sources),
            ("PDXK_VERIFIED_RECEIPT_ROOT", receipts),
            ("PDXK_VERIFIED_RESOLUTION_LEDGER", resolution),
        ):
            monkeypatch.setenv(var, str(value))
        assert ground.main(pfam) == 2
        assert "approval" in capsys.readouterr().err
        monkeypatch.setitem(REGISTERED_APPROVALS, key, registration)
        before = preflight._durable_image(checkout)
        status = ground.main(pfam)
        output = capsys.readouterr()
        assert status == 0
        assert "DRY-RUN: 1 approved candidate(s), 1 record write(s)" in output.out
        assert "4 qualified-record binding(s)" in output.out
        assert preflight._durable_image(checkout) == before
