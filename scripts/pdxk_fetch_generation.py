"""Install the captured O00764 UniProt REST generation for offline canary replay."""

import json
from pathlib import Path

import fetch_uniprot_registry as fetch


CAPTURE_DIR = (
    Path(__file__).resolve().parents[1]
    / "data/grounding_snapshots/pdxk-4en4/site-capture-uniprot-2026_04"
)
MANIFEST_SHA256 = "e4c95e357f07b050ead47d61ea4d5bb685aa71ba75f8a66da1744859d3d52031"
STAGE_PATH = Path("reports/uniprot-grounding/pdxk-site-canary")
OUTPUTS = {
    "protein_registry": "fetched-protein.jsonl",
    "membership_registry": "fetched-memberships.jsonl",
    "blocked_registry": "fetch-blocked.tsv",
    "fetch_receipt": "fetch-receipt.json",
}
PLAN = "request-plan.json"


def _capture_bundle(directory: Path) -> dict[str, fetch.CapturedArtifact]:
    manifest = fetch._capture(directory / "manifest.json", description="PDXK capture manifest")
    if manifest.sha256 != MANIFEST_SHA256:
        raise ValueError("PDXK capture manifest digest mismatch")
    pins = json.loads(manifest.raw)
    names = {*OUTPUTS.values(), PLAN, "selector.json"}
    if pins.get("schema_version") != 1 or set(pins["files"]) != names:
        raise ValueError("unexpected files in the PDXK fetch generation manifest")
    artifacts = {}
    for name in sorted(names):
        artifact = fetch._capture(directory / name, description="PDXK capture " + name)
        if artifact.sha256 != pins["files"][name]:
            raise ValueError(f"PDXK captured {name} digest mismatch")
        artifacts[name] = artifact
    return artifacts


def captured_selector() -> bytes:
    """Original selector bytes bound by the historical REST request plan."""
    return _capture_bundle(CAPTURE_DIR)["selector.json"].raw


def _replay(stage: Path, capture_dir: Path, *, install: bool) -> None:
    paths = {role: stage / name for role, name in OUTPUTS.items()}
    fetch_receipt = paths["fetch_receipt"]
    captures = _capture_bundle(capture_dir)
    # Bind all existing outputs before deciding whether any recovery is allowed.
    bound = fetch._bind_output_paths(paths, forbidden_artifacts=list(captures.values()))
    try:
        output = bound.by_role["fetch_receipt"]
        if output.existing_identity is None:
            if any(item.existing_identity is not None for item in bound.by_role.values()):
                raise ValueError(
                    "PDXK fetched outputs exist without their receipt or pending marker"
                )
            if not install:
                return
        if fetch._stable_path(stage) != STAGE_PATH.as_posix():
            raise ValueError(f"the PDXK fetch generation belongs at {STAGE_PATH}")
        plan = json.loads(captures[PLAN].raw)
        receipt_artifact = captures[OUTPUTS["fetch_receipt"]]
        receipt = json.loads(receipt_artifact.raw)
        if (
            receipt["acquisition_mode"] != "UNIPROT_REST"
            or receipt["network_action_performed"] is not True
            or receipt["observed_uniprot_release"] != "2026_04"
            or receipt["request_count"] != 1
            or receipt["target_count"] != 1
            or plan["candidate_artifact"]["candidate_id_count"] != 1
            or [row["protein_id"] for row in plan["target_rows"]] != ["UniProtKB:O00764"]
        ):
            raise ValueError("expected the single-target O00764 UniProt 2026_04 REST generation")
        if plan["output_paths"] != {role: fetch._stable_path(path) for role, path in paths.items()}:
            raise ValueError("PDXK output paths differ from captured plan")
        complete = False
        if output.existing_identity is not None:
            existing = fetch._capture_bound_output(output, description="installed fetch receipt")
            complete = existing.raw == receipt_artifact.raw
            if not complete:
                pending = fetch._generation_pending_marker(
                    plan=plan, intended_receipt_id=receipt["receipt_id"]
                )
                if existing.raw != (fetch._canonical_json(pending) + "\n").encode():
                    raise ValueError(
                        "installed PDXK fetch receipt differs from the captured generation"
                    )

        # Both the native writer and a recovered pending generation require the
        # original selector and request plan to have been installed first.
        _, plan_artifact = fetch._load_request_plan(stage / PLAN)
        if plan_artifact.raw != captures[PLAN].raw:
            raise ValueError("regenerated PDXK request plan differs from captured plan")
        inputs = [plan_artifact]
        for field, filename in (
            ("candidate_artifact", "selected.jsonl"),
            ("selector_manifest_artifact", "selector.json"),
        ):
            artifact = fetch._capture(stage / filename, description=filename)
            if (
                plan[field]["path"] != (STAGE_PATH / filename).as_posix()
                or plan[field]["sha256"] != artifact.sha256
            ):
                raise ValueError(f"PDXK {filename} differs from the captured fetch generation")
            inputs.append(artifact)
        # Keep every input distinct from the descriptor-bound leaves written below.
        input_ids = {(item.device, item.inode) for item in inputs}
        if any(item.existing_identity in input_ids for item in bound.by_role.values()):
            raise ValueError("PDXK fetch output aliases a bound input")
        if not complete:
            if not install:
                return
            fetch._install_generation(
                bound=bound,
                plan=plan,
                registry_text=captures[OUTPUTS["protein_registry"]].raw.decode(),
                membership_text=captures[OUTPUTS["membership_registry"]].raw.decode(),
                blocked_text=captures[OUTPUTS["blocked_registry"]].raw.decode(),
                receipt_text=receipt_artifact.raw.decode(),
                receipt_id=receipt["receipt_id"],
            )
    finally:
        bound.close()
    fetch.verify_fetch_receipt(receipt_path=fetch_receipt, request_plan_path=stage / PLAN)


def preflight_generation(stage: Path, capture_dir: Path = CAPTURE_DIR) -> None:
    """Check the existing fetch boundary under the stage lock, before reconstructing inputs."""
    try:
        _replay(stage, capture_dir, install=False)
    except fetch.RegistryBuildError as exc:
        raise ValueError(f"PDXK fetch generation verification failed: {exc}") from exc


def install_generation(stage: Path, capture_dir: Path = CAPTURE_DIR) -> None:
    """Replay the original REST generation under the caller's existing stage lock."""
    try:
        _replay(stage, capture_dir, install=True)
    except fetch.RegistryBuildError as exc:
        raise ValueError(f"PDXK fetch generation verification failed: {exc}") from exc
