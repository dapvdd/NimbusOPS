"""Read-only mocked API Chromium regression for the production Applications view."""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path.home() / "AppData/Local/Temp/opencode"
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    checks = 0
    for timezone in ("UTC", "Asia/Jakarta"):
        context = browser.new_context(timezone_id=timezone, viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.on("pageerror", lambda error: print(f"Browser error: {error}"))
        probe = {"value": False}

        def respond(route):
            url = route.request.url
            if "/operators/me" in url:
                body = {"operator_id": "browser-status-viewer", "role": "VIEWER", "username": "status-review"}
            elif "/templates" in url:
                body = {"templates": []}
            elif "/hosts" in url:
                body = {"hosts": [], "count": 0}
            elif "/applications" in url:
                body = {"applications": [{
                    "deployment_id": "status-only", "host_id": "h-status", "hostname": "fixture-host",
                    "template_key": "nginx-demo", "container_name": "status-fixture",
                    "app_url": "http://127.0.0.1:28081/", "container_state": "RUNNING",
                    "http_ok": probe["value"], "reported_at": "2026-11-23T02:40:56.123456",
                    "last_operation": {"id": "op-status", "op_type": "DEPLOY", "status": "SUCCEEDED"},
                }], "count": 1}
            else:
                body = {}
            route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        page.route("**/api/v1/**", respond)
        for value, label in ((False, "Failed"), (True, "Passed"), (None, "No result")):
            probe["value"] = value
            page.goto("http://127.0.0.1:25174/applications")
            page.wait_for_load_state("networkidle")
            row = page.get_by_test_id("app-row")
            row.wait_for()
            text = row.inner_text()
            assert "Deploy succeeded" in text, text
            assert "Container: Running" in text, text
            assert f"Last HTTP probe: {label}" in text, text
            assert "2026-11-23 02:40:56 UTC" in text, text
            assert "HTTP check failing" not in text and "application responding" not in text
            assert row.evaluate("e => e.scrollWidth <= e.clientWidth"), "row overflows"
            page.screenshot(path=str(OUT / f"nimbusops-status-{timezone.replace('/', '-')}-{label.replace(' ', '-')}.png"), full_page=True)
            checks += 1
        context.close()
    browser.close()
    print(f"PASS: {checks} Chromium status scenarios across UTC and Asia/Jakarta (mocked API, no live acceptance)")
