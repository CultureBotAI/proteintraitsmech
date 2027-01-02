"""Network-free acquisition, immutable publication, and native receipt replay."""

import copy
from dataclasses import replace
import http.client
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_interpro_native as fetch
from interpro_native_groups import NativeCaptureError
from test_interpro_native_capture import (
    FakeResponse, body, change_body, change_header, paginated, synthetic_bundles,
)


class Response(FakeResponse):
    closed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True


class Opener:
    def __init__(self, bundle, prefix=()):
        self.items = [*prefix, bundle[0], bundle[2], *bundle[1], bundle[3]]
        self.calls = []
        self.responses = []

    def open(self, request, timeout):
        self.calls.append((request, timeout))
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        assert request.get_method() == "GET"
        assert request.data is None
        assert request.get_header("Accept-encoding") == "identity"
        if isinstance(item, http.client.HTTPResponse):
            assert request.full_url == item.geturl()
            return item
        assert request.full_url == item.requested_url
        response = Response(item)
        self.responses.append(response)
        return response


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "RAW_ROOT", tmp_path / "raw")
    bundle = copy.deepcopy(synthetic_bundles()["P05719"])
    registry = tmp_path / "references.jsonl"
    registry.write_text(json.dumps(bundle[4]) + "\n")
    plan = fetch.request_plan(registry, bundle[4]["protein_id"], tmp_path / "raw/run/P05719",
                              release="110.0", minor="0")
    return bundle, plan


def test_plan_and_cli_dry_run_have_no_network_or_output(prepared, capsys, monkeypatch):
    bundle, plan = prepared
    monkeypatch.setattr(fetch, "build_opener", lambda *a: pytest.fail("dry-run network"))
    assert not Path(plan["output"]).exists()
    assert fetch.main(["--registry", plan["registry_path"], "--protein", plan["protein_id"],
                       "--out", plan["output"], "--expect-release", "110.0",
                       "--expect-minor", "0"]) == 0
    assert json.loads(capsys.readouterr().out) == plan
    assert not Path(plan["output"]).parent.exists()
    assert plan["reference"] == bundle[4]


def test_complete_capture_replays_from_raw_files_and_closes_responses(prepared):
    bundle, plan = prepared
    opener = Opener(paginated(bundle))
    result = fetch.acquire(plan, opener=opener)
    assert result["pages"] == 2 and result["entries"] == 10
    assert len(opener.calls) == 5 and all(r.closed for r in opener.responses)
    directory = Path(result["output"])
    replay = fetch.replay_bundle(directory, expected_sha256=result["bundle_sha256"])
    locations = next(e for e in replay["discovery"]["source_entries"]
                     if e["native_accession"] == "IPR000055")["locations"]
    assert [p["intervals"] for p in locations] == [[{"start": 7, "end": 190}],
                                                  [{"start": 348, "end": 403}]]
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    with pytest.raises(NativeCaptureError, match="already exists"):
        fetch.acquire(plan, opener=Opener(bundle))
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before


@pytest.mark.parametrize("mutation,match", [
    ("missing_header", "missing or duplicate interpro-version"),
    ("changed_minor", "minor-release drift"),
    ("sequence", "native protein sequence mismatch"),
    ("count", "captures disagree"),
    ("cycle", "pagination cycle"),
    ("foreign_next", "unexpected URL origin"),
    ("truncated", "failed after 3 attempts.*IncompleteRead"),
    ("redirect", "unexpected URL endpoint"),
    ("wrong_protein_next", "unexpected URL endpoint"),
])
def test_failure_cannot_publish_a_bundle(prepared, mutation, match):
    bundle, plan = prepared
    if mutation == "missing_header":
        bundle[1][0] = change_header(bundle[1][0], "InterPro-Version", None)
    elif mutation == "changed_minor":
        bundle[1][0] = change_header(bundle[1][0], "InterPro-Version-Minor", "1")
    elif mutation == "sequence":
        value = body(bundle[2])
        value["metadata"]["sequence"] = "A" + value["metadata"]["sequence"][1:]
        bundle[2] = change_body(bundle[2], value)
    elif mutation == "count":
        value = body(bundle[2])
        value["metadata"]["counters"]["entries"] += 1
        bundle[2] = change_body(bundle[2], value)
    elif mutation in {"cycle", "foreign_next", "wrong_protein_next"}:
        cap = bundle[1][0]
        value = body(cap)
        value["next"] = cap.requested_url
        if mutation == "foreign_next":
            value["next"] = value["next"].replace("www.ebi.ac.uk", "example.org")
        elif mutation == "wrong_protein_next":
            value["next"] = value["next"].replace("P05719", "Q796K8")
        bundle[1][0] = change_body(cap, value)
    elif mutation == "truncated":
        short = change_header(bundle[1][0], "Content-Length", "999999")
        bundle[1][:] = [short] * plan["attempts"]
    elif mutation == "redirect":
        cap = bundle[1][0]
        bundle[1][0] = replace(cap, resolved_url=cap.resolved_url.replace("P05719", "Q796K8"))
    opener = Opener(bundle)
    with pytest.raises(NativeCaptureError, match=match):
        fetch.acquire(plan, opener=opener, sleep=lambda _: None)
    output = Path(plan["output"])
    assert not (output / "bundle.json").exists()
    assert json.loads((output / "failure.json").read_text())["complete_bundle"] is False
    assert all(r.closed for r in opener.responses)
    assert all("example.org" not in r.full_url and "Q796K8" not in r.full_url
               for r, _ in opener.calls)


def test_retry_uses_a_new_get_and_records_failures(prepared):
    bundle, plan = prepared
    failed_body = io.BytesIO(b"busy")
    opener = Opener(bundle, prefix=[HTTPError(fetch.CATALOG_URL, 503, "busy", {}, failed_body)])
    sleeps = []
    result = fetch.acquire(plan, opener=opener, sleep=sleeps.append)
    assert len(opener.calls) == 5 and sleeps == [1] and failed_body.closed
    receipt = json.loads((Path(result["output"]) / "catalog-before.capture.json").read_text())
    assert receipt["failed_attempts"] == [{"attempt": 1, "http_status": 503}]
    assert receipt["method"] == "GET"


def test_short_content_length_retries_before_saving(prepared):
    bundle, plan = prepared
    # HTTPResponse.read(n) returns the bytes it got on a clean but early EOF.
    wire = (b"HTTP/1.1 200 OK\r\nContent-Length: 258\r\nContent-Type: application/json\r\n"
            b"InterPro-Version: 110.0\r\nInterPro-Version-Minor: 0\r\n\r\n" + b"x" * 60)
    short = http.client.HTTPResponse(SimpleNamespace(makefile=lambda *_: io.BytesIO(wire)))
    short.url = fetch.CATALOG_URL
    short.begin()
    opener = Opener(bundle, prefix=[short])
    sleeps = []
    result = fetch.acquire(plan, opener=opener, sleep=sleeps.append)
    assert short.closed and sleeps == [1]
    output = Path(result["output"])
    assert (output / "catalog-before.body.json").read_bytes() == bundle[0].body
    receipt = json.loads((output / "catalog-before.capture.json").read_text())
    failure, = receipt["failed_attempts"]
    assert (failure["attempt"], failure["error_type"]) == (1, "IncompleteRead")


DEEP_JSON = b"[" * 10000 + b"]" * 10000


def test_strict_json_refuses_deep_nesting():
    with pytest.raises(NativeCaptureError, match="nesting"):
        fetch.strict_json(DEEP_JSON)


@pytest.mark.parametrize("case", ["protocol", "deep-json"])
def test_cli_refuses_failed_capture_without_traceback(prepared, monkeypatch, capsys, case):
    bundle, plan = prepared
    if case == "protocol":
        opener = Opener(bundle, prefix=[http.client.BadStatusLine("junk")])
    else:
        bundle[0] = change_body(bundle[0], DEEP_JSON)
        opener = Opener(bundle)
    monkeypatch.setattr(fetch, "build_opener", lambda *args: opener)
    args = ["--registry", plan["registry_path"], "--protein", plan["protein_id"],
            "--out", plan["output"], "--expect-release", "110.0", "--expect-minor", "0",
            "--attempts", "1"]
    assert fetch.main(args) == 0
    saved = Path(plan["registry_path"]).with_name("plan.json")
    saved.write_text(capsys.readouterr().out)
    with pytest.raises(SystemExit) as exc:
        fetch.main([*args, "--request-plan", str(saved), "--apply"])
    err = capsys.readouterr().err
    assert exc.value.code == 1 and err.startswith("Native InterPro capture refused:")
    assert "Traceback" not in err and len(opener.calls) == 1
    output = Path(plan["output"])
    failure = json.loads((output / "failure.json").read_text())
    assert failure["error_type"] == "NativeCaptureError" and not failure["complete_bundle"]
    assert not (output / "bundle.json").exists()


@pytest.mark.parametrize("error", [
    URLError("offline"), http.client.BadStatusLine("junk"),
    http.client.LineTooLong("header"), http.client.HTTPException("too many headers"),
])
def test_retry_exhaustion_retains_failure_without_success(prepared, error):
    bundle, plan = prepared
    opener = Opener(bundle, prefix=[error] * plan["attempts"])
    sleeps = []
    with pytest.raises(NativeCaptureError, match="failed after 3 attempts"):
        fetch.acquire(plan, opener=opener, sleep=sleeps.append)
    assert len(opener.calls) == 3 and sleeps == [1, 2]
    assert not (Path(plan["output"]) / "bundle.json").exists()


def test_no_retry_for_a_permanent_http_failure(prepared):
    bundle, plan = prepared
    stream = io.BytesIO(b"missing")
    opener = Opener(bundle, prefix=[HTTPError(fetch.CATALOG_URL, 404, "missing", {}, stream)])
    with pytest.raises(HTTPError):
        fetch.acquire(plan, opener=opener, sleep=lambda t: pytest.fail("permanent retry"))
    assert len(opener.calls) == 1 and stream.closed


def test_redirect_handler_refuses_before_following():
    with pytest.raises(NativeCaptureError, match="redirect refused"):
        fetch.NoRedirect().redirect_request(None, None, 302, "redirect", {}, "https://example.org")


def test_changed_registry_or_producer_cannot_execute_saved_plan(prepared, monkeypatch):
    bundle, plan = prepared
    registry = Path(plan["registry_path"])
    registry.write_text(registry.read_text() + "\n")
    with pytest.raises(NativeCaptureError, match="plan changed"):
        fetch.acquire(plan, opener=Opener(bundle))
    assert not Path(plan["output"]).exists()
    registry.write_text(json.dumps(bundle[4]) + "\n")
    monkeypatch.setattr(fetch, "PRODUCER_FILES", ("fetch_interpro_native.py",))
    with pytest.raises(NativeCaptureError, match="plan changed"):
        fetch.acquire(plan, opener=Opener(bundle))
    assert not Path(plan["output"]).exists()


@pytest.mark.parametrize("filename", ["page-0000.body.json", "protein.capture.json", "bundle.json"])
def test_altered_saved_files_fail_replay(prepared, filename):
    bundle, plan = prepared
    result = fetch.acquire(plan, opener=Opener(bundle))
    output = Path(result["output"])
    path = output / filename
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(NativeCaptureError, match="digest mismatch"):
        fetch.replay_bundle(output, expected_sha256=result["bundle_sha256"])


def test_missing_or_symlink_raw_file_fails_replay(prepared, tmp_path):
    bundle, plan = prepared
    result = fetch.acquire(plan, opener=Opener(bundle))
    output = Path(result["output"])
    raw = output / "page-0000.body.json"
    other = tmp_path / "external.json"
    other.write_bytes(raw.read_bytes())
    raw.unlink()
    raw.symlink_to(other)
    with pytest.raises(NativeCaptureError, match="regular capture file"):
        fetch.replay_bundle(output, expected_sha256=result["bundle_sha256"])


def test_plan_rejects_duplicate_reference_and_outside_destination(prepared, tmp_path):
    _, plan = prepared
    registry = Path(plan["registry_path"])
    with pytest.raises(NativeCaptureError, match="below data/raw/interpro_native"):
        fetch.request_plan(registry, plan["protein_id"], tmp_path / "outside",
                           release="110.0", minor="0")
    registry.write_text(registry.read_text() * 2)
    with pytest.raises(NativeCaptureError, match="exact reference once"):
        fetch.request_plan(registry, plan["protein_id"], Path(plan["output"]),
                           release="110.0", minor="0")


def test_page_limit_refuses_partial_capture(prepared):
    bundle, old = prepared
    plan = fetch.request_plan(Path(old["registry_path"]), old["protein_id"], Path(old["output"]),
                              release="110.0", minor="0", max_pages=1)
    opener = Opener(paginated(bundle))
    with pytest.raises(NativeCaptureError, match="page limit exceeded"):
        fetch.acquire(plan, opener=opener)
    assert len(opener.calls) == 3
    assert not (Path(plan["output"]) / "bundle.json").exists()


@pytest.mark.parametrize("data,reason", [
    ('{"key":0,"key":1}', "duplicate JSON key"),
    ('{"key":NaN}', "nonfinite JSON"),
    ("[]", "not an object"),
    ('{"protein_id":"UniProtKB:P05719"}', "invalid selected ProteinReference"),
])
def test_plan_refuses_bad_registry_before_fetch(prepared, data, reason):
    _, plan = prepared
    registry = Path(plan["registry_path"])
    registry.write_text(data)
    with pytest.raises(NativeCaptureError, match=reason):
        fetch.request_plan(registry, plan["protein_id"], Path(plan["output"]),
                           release="110.0", minor="0")


@pytest.mark.parametrize("field,value,reason", [
    ("protein_id", "Other:P05719", "exact UniProtKB"),
    ("protein_id", "UniProtKB:bad", "invalid exact accession"),
    ("release", "110", "invalid InterPro release"),
    ("minor", "00", "invalid InterPro minor"),
    ("page_size", 201, "page size"), ("max_pages", 101, "page limit"),
    ("attempts", 0, "attempts"), ("timeout", 61, "timeout"),
    ("output", None, "new directory below"),
])
def test_plan_bounds(prepared, field, value, reason):
    _, plan = prepared
    args = dict(registry=Path(plan["registry_path"]), protein_id=plan["protein_id"],
                output=Path(plan["output"]), release="110.0", minor="0")
    args[field] = fetch.RAW_ROOT if field == "output" else value
    with pytest.raises(NativeCaptureError, match=reason):
        fetch.request_plan(**args)


@pytest.mark.parametrize("case,reason", [
    ("approved", None), ("drift", "request plan changed"),
    ("missing", "requires the reviewed"), ("unused", "only used with --apply"),
])
def test_apply_uses_reviewed_plan_and_refuses_redirects(prepared, monkeypatch, capsys, case, reason):
    bundle, plan = prepared
    opener = Opener(bundle)

    def offline(*handlers):
        assert any(isinstance(h, fetch.NoRedirect) for h in handlers)
        return opener

    monkeypatch.setattr(fetch, "build_opener", offline)
    args = ["--registry", plan["registry_path"], "--protein", plan["protein_id"],
            "--out", plan["output"], "--expect-release", "110.0", "--expect-minor", "0"]
    assert fetch.main(args) == 0
    saved = Path(plan["registry_path"]).with_name("plan.json")
    saved.write_text(capsys.readouterr().out)
    if case != "missing":
        args.extend(["--request-plan", str(saved)])
    if case != "unused":
        args.append("--apply")
    if case == "drift":
        args.extend(["--attempts", "1"])
    output = Path(plan["output"])
    if reason:
        with pytest.raises(SystemExit) as exc:
            fetch.main(args)
        assert exc.value.code == 1 and reason in capsys.readouterr().err
        assert not opener.calls and not output.exists()
    else:
        assert fetch.main(args) == 0
        assert opener.calls and (output / "bundle.json").is_file()


def test_replay_failure_prevents_publication(prepared, monkeypatch):
    bundle, plan = prepared

    def reject(directory, manifest):
        assert (directory / "protein.body.json").exists()
        raise NativeCaptureError("independent replay failed")

    monkeypatch.setattr(fetch, "replay_manifest", reject)
    with pytest.raises(NativeCaptureError, match="independent replay failed"):
        fetch.acquire(plan, opener=Opener(bundle))
    assert not (Path(plan["output"]) / "bundle.json").exists()


@pytest.mark.parametrize("change,reason", [
    ("version", "bundle version|bundle fields"), ("plan", "plan digest|request plan"),
    ("identity", "reference digest|reference mismatch"),
    ("reference", "invalid .*ProteinReference"), ("page_count", "page count"),
    ("files", "inventory|raw-file set"), ("result", "discovery|projection"),
    ("body_file", "body path|body filename"), ("body_bytes", "body length"),
    ("body_sha256", "body checksum"), ("failed_attempts", "attempt history"),
])
def test_replay_rederives_rehashed_manifest_and_saved_files(prepared, change, reason):
    import interpro_native_snapshot as snapshot

    bundle, plan = prepared
    result = fetch.acquire(plan, opener=Opener(bundle))
    directory = Path(result["output"])
    path = directory / "bundle.json"
    envelope = snapshot.capture_envelope(directory, result["bundle_sha256"])
    manifest = json.loads(path.read_bytes())
    saved = manifest["plan"]
    if change == "version":
        manifest["schema_version"] = 2
    elif change == "plan":
        saved["attempts"] += 1
    elif change in {"identity", "reference"}:
        if change == "identity":
            saved["reference_sha256"] = "0" * 64
        else:
            saved["reference"]["sequence_length"] += 1
            saved["reference_sha256"] = fetch.digest(saved["reference"])
        saved["plan_sha256"] = fetch.digest({k: v for k, v in saved.items() if k != "plan_sha256"})
    elif change == "result":
        manifest["result"]["capture_id"] = "other"
    elif change == "files":
        manifest["files"].pop("protein.body.json")
    elif change == "page_count":
        manifest["page_count"] = 0
    else:
        name = "protein.capture.json"
        metadata = json.loads(envelope["files"][name])
        metadata[change] = None
        raw = fetch.json_bytes(metadata)
        manifest["files"][name] = fetch.sha256(raw)
        (directory / name).write_bytes(raw)
        envelope["files"][name] = raw.decode()
    raw = fetch.json_bytes(manifest)
    path.write_bytes(raw)
    envelope["bundle_json"] = raw.decode()
    pin = fetch.sha256(raw)
    with pytest.raises(NativeCaptureError, match=reason):
        fetch.replay_bundle(directory, expected_sha256=pin)
    with pytest.raises(NativeCaptureError, match=reason):
        snapshot.verify_capture(envelope, pin)


@pytest.mark.parametrize("target", ["bundle.json", "protein.body.json", "name", "digest", "envelope"])
def test_snapshot_rejects_unsafe_or_unbound_files(prepared, target):
    import interpro_native_snapshot as snapshot

    bundle, plan = prepared
    result = fetch.acquire(plan, opener=Opener(bundle))
    directory = Path(result["output"])
    pin = result["bundle_sha256"]
    if target == "envelope":
        envelope = snapshot.capture_envelope(directory, pin)
        with pytest.raises(NativeCaptureError, match="invalid capture envelope"):
            snapshot.verify_capture({**envelope, "extra": True}, pin)
        return
    if target == "name":
        path = directory / "bundle.json"
        payload = json.loads(path.read_bytes())
        payload["files"]["unexpected"] = "0" * 64
        path.write_bytes(fetch.json_bytes(payload))
        pin = fetch.sha256(path.read_bytes())
        reason = "invalid raw capture filename"
    elif target == "digest":
        (directory / "protein.body.json").write_text("{}")
        reason = "raw acquisition file digest"
    else:
        path = directory / target
        other = path.with_suffix(".original")
        path.replace(other)
        path.symlink_to(other)
        reason = "symlink capture|regular file"
        with pytest.raises(NativeCaptureError, match="complete bundle|regular capture file"):
            fetch.replay_bundle(directory, expected_sha256=pin)
    with pytest.raises(NativeCaptureError, match=reason):
        snapshot.capture_envelope(directory, pin)
