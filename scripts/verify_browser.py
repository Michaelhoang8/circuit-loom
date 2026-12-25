"""Hosted-only actual Chromium workflow and recording; never a mockup capture."""

import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    process = None
    checks, errors, bad_responses, console_errors = [], [], [], []
    base = "http://127.0.0.1:8923"
    with (output / "server.log").open("wb") as log:
        try:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "run.py",
                    "--port",
                    "8923",
                    "--workspace",
                    str(output / "workspace"),
                ],
                cwd=ROOT,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                try:
                    with urllib.request.urlopen(base + "/api/runs", timeout=1):
                        break
                except OSError:
                    if process.poll() is not None:
                        raise RuntimeError("Preview process exited")
                    time.sleep(0.1)
            with sync_playwright() as browser_api:
                browser = browser_api.chromium.launch()
                context = browser.new_context(
                    viewport={"width": 1440, "height": 1000},
                    record_video_dir=str(output / "video"),
                    reduced_motion="reduce",
                )
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on(
                    "console",
                    lambda message: console_errors.append(
                        {"text": message.text, "location": message.location}
                    )
                    if message.type == "error"
                    else None,
                )

                def observe_response(response):
                    if response.status < 400:
                        return
                    row = {"url": response.url, "status": response.status}
                    if response.status == 409 and response.url.endswith("/cancel"):
                        row["body"] = response.json()
                        row["request"] = response.request.post_data_json
                    bad_responses.append(row)

                page.on(
                    "response",
                    observe_response,
                )
                page.goto(base)
                expect(page.locator("#gate")).to_have_text("Passed", timeout=15000)
                expect(page.locator("#export-csv")).to_have_attribute(
                    "aria-disabled", "false"
                )
                expect(page.locator("#cursor-readout")).to_contain_text("ns")
                checks.append(
                    "retained native waveform and frame-specific exports ready"
                )
                page.get_by_role("button", name="Turning on", exact=True).click()
                expect(page.locator("#delay")).not_to_have_text("—")
                page.screenshot(path=str(output / "waveforms.png"))
                page.get_by_role("button", name="All nine times", exact=True).click()
                expect(page.locator(".surface-cell:not([disabled])")).to_have_count(9)
                expect(page.locator("#edge")).to_have_value("delay_rise_ps")
                selected_delay = float(
                    page.locator('.surface-cell[aria-pressed="true"]').get_attribute(
                        "data-delay-ps"
                    )
                )
                expect(page.locator("#delay")).to_have_text(f"{selected_delay:.2f} ps")
                page.locator("#edge").select_option("delay_fall_ps")
                selected_delay = float(
                    page.locator('.surface-cell[aria-pressed="true"]').get_attribute(
                        "data-delay-ps"
                    )
                )
                expect(page.locator("#delay")).to_have_text(f"{selected_delay:.2f} ps")
                expect(page.locator("#delay-label")).to_contain_text("turning off")
                checks.append("waveform and surface share one explicit output edge")
                values = page.locator(".surface-cell").evaluate_all(
                    "nodes => nodes.map(n => ({value:Number(n.dataset.delayPs), fraction:Number(n.dataset.scaleFraction)}))"
                )
                least, most = (
                    min(v["value"] for v in values),
                    max(v["value"] for v in values),
                )
                assert most > least
                assert all(
                    abs(v["fraction"] - (v["value"] - least) / (most - least)) < 1e-12
                    for v in values
                )
                checks.append(
                    "nine real delay values map linearly to the displayed scale"
                )
                page.screenshot(path=str(output / "timing-surface.png"))
                page.locator(".surface-cell").last.click()
                expect(page.locator("#wave-view")).to_be_visible()
                expect(page.locator("#gate")).to_have_text("Passed")
                page.locator("#configure-open").click()
                page.locator("#profile").select_option("short-window")
                page.locator("#submit").click()
                expect(page.locator("#gate")).to_have_text("Refused", timeout=60000)
                expect(page.locator("#failure")).to_contain_text("crossing")
                expect(page.locator("#export-lib")).to_have_attribute(
                    "aria-disabled", "true"
                )
                checks.append(
                    "actual short-window native run withheld missing metrics and Liberty"
                )
                page.screenshot(path=str(output / "short-window.png"))
                page.locator("#configure-open").click()
                page.locator("#profile").select_option("standard")
                page.locator("#submit").click()
                expect(page.locator("#gate")).to_have_text("Passed", timeout=60000)
                expect(page.locator("#export-csv")).to_have_attribute(
                    "aria-disabled", "false", timeout=15000
                )
                expect(page.locator("#cursor-readout")).to_contain_text("ns")
                with page.expect_download() as download:
                    page.locator("#export-report").click()
                saved = output / "browser-report.json"
                download.value.save_as(saved)
                report = json.loads(saved.read_bytes())
                assert (
                    report["accepted"]
                    and report["cases"][0]["native"]["exit_code"] == 0
                )
                assert report["specification"]["profile"] == "standard"
                assert (
                    report["specification"]["slew_ps"] == 200
                    and report["specification"]["load_ff"] == 30
                )
                checks.append(
                    "actual recovery run and native attachment download retain selected conditions"
                )
                page.screenshot(path=str(output / "actual-native-run.png"))
                page.locator("#configure-open").click()
                page.locator("#scope").select_option("grid")
                with page.expect_response(
                    lambda response: response.url == base + "/api/runs"
                    and response.request.method == "POST"
                ) as admission:
                    page.locator("#submit").click()
                cancellation_id = admission.value.json()["id"]
                page.locator("#configure-open").click()
                expect(page.locator("#cancel")).to_be_enabled(timeout=10000)
                page.locator("#cancel").click()
                expect(page.locator("#job-feedback")).to_contain_text(
                    "cancelled", timeout=15000
                )
                # A handled CAS conflict is allowed only for this exact cancelled run,
                # with one durable cancellation intent and no report publication.
                connection = sqlite3.connect(
                    (output / "workspace/ledger.sqlite").as_uri() + "?mode=ro", uri=True
                )
                try:
                    terminal = connection.execute(
                        "SELECT status,report_sha FROM jobs WHERE id=?",
                        (cancellation_id,),
                    ).fetchone()
                    cancellation_events = connection.execute(
                        "SELECT count(*) FROM events WHERE job_id=? AND type='cancel-requested'",
                        (cancellation_id,),
                    ).fetchone()[0]
                    assert terminal == ("cancelled", None) and cancellation_events == 1
                finally:
                    connection.close()
                page.locator("#configure-close").click()
                expect(page.locator("#export-report")).to_have_attribute(
                    "aria-disabled", "true"
                )
                checks.append(
                    "actual queued/running grid cancellation has no exported report"
                )
                page.screenshot(path=str(output / "cancelled.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                page.reload()
                expect(page.locator("#gate")).to_have_text("Passed", timeout=15000)
                dimensions = page.evaluate(
                    "() => ({client:document.documentElement.clientWidth, scroll:document.documentElement.scrollWidth, font:getComputedStyle(document.body).fontFamily, schematic:document.getElementById('schematic').getBoundingClientRect().width})"
                )
                assert (
                    dimensions["scroll"] <= dimensions["client"]
                    and dimensions["schematic"] >= 270
                )
                assert "Instrument" in dimensions["font"]
                checks.append(
                    "390px layout has no page overflow and a full-width pin schematic"
                )
                page.screenshot(path=str(output / "mobile.png"), full_page=True)
                page.goto(base + "/legacy")
                expect(page.locator("h1")).to_contain_text("Logic")
                assert "Instrument" in page.evaluate(
                    "() => getComputedStyle(document.body).fontFamily"
                )
                checks.append("preserved logic bench loads with bundled typography")
                page.goto(base + "/relay/")
                page.get_by_role("button", name="Hot, with weak power").click()
                for runner in range(1, 5):
                    page.get_by_role(
                        "button", name=f"Runner {runner}: long wire"
                    ).click()
                page.get_by_role("button", name="Skip to the end").click()
                expect(page.locator("#rows")).to_contain_text("1,548 ps")
                expect(page.locator("#rows")).to_contain_text("34% too early")
                page.screenshot(path=str(output / "relay.png"))
                checks.append("the relay race shows the slowest recorded team")
                cancel_url = base + f"/api/runs/{cancellation_id}/cancel"
                handled_conflicts = [
                    row
                    for row in bad_responses
                    if row["url"] == cancel_url
                    and row["status"] == 409
                    and row.get("body")
                    == {"error": "Run changed or is no longer cancellable"}
                    and isinstance(row.get("request"), dict)
                    and set(row["request"]) == {"revision"}
                ]
                unexpected_http = [
                    row for row in bad_responses if row not in handled_conflicts
                ]
                handled_console = [
                    row
                    for row in console_errors
                    if handled_conflicts
                    and row["location"].get("url") == cancel_url
                    and row["text"]
                    == "Failed to load resource: the server responded with a status of 409 (Conflict)"
                ]
                unexpected_console = [
                    row for row in console_errors if row not in handled_console
                ]
                assert len(handled_conflicts) <= 2
                assert len(handled_console) <= len(handled_conflicts)
                assert (
                    errors == [] and unexpected_http == [] and unexpected_console == []
                ), (errors, unexpected_http, unexpected_console)
                context.close()
                browser.close()
                result = {
                    "passed": True,
                    "checks": checks,
                    "errors": errors,
                    "unexpected_http": unexpected_http,
                    "unexpected_console": unexpected_console,
                    "handled_cancellation_conflicts": handled_conflicts,
                    "handled_conflict_console": handled_console,
                    "cancelled_run": {
                        "id": cancellation_id,
                        "status": terminal[0],
                        "report_sha256": terminal[1],
                        "cancel_request_events": cancellation_events,
                    },
                    "mobile": dimensions,
                    "browser_report_sha256": hashlib.sha256(
                        saved.read_bytes()
                    ).hexdigest(),
                    "run_id": report["id"],
                    "source_sha256": report["source_sha256"],
                    "implementation_sha256": report["implementation"]["sha256"],
                    "scope": "Actual hosted Chromium and native ngspice run, rejection/recovery/cancellation, saved attachment and video. No silicon, STA or hardware execution.",
                }
                (output / "workflow.json").write_text(
                    json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
                )
        finally:
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


if __name__ == "__main__":
    main()
