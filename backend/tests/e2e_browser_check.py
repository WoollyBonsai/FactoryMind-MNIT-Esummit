"""Automated E2E browser verification against live Vite + FastAPI stack, saving screenshots."""

from __future__ import annotations

import os
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get("FACTORYMIND_URL", "http://localhost:5173")
SCREENSHOT_DIR = Path(__file__).resolve().parents[2] / "screenshots"


def run_e2e_browser_suite() -> None:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    page_errors: list[str] = []
    http_errors: list[str] = []

    with sync_playwright() as p:
        chrome_bin = Path("/usr/bin/google-chrome")
        launch_kwargs: dict = {"headless": True, "args": ["--no-sandbox", "--disable-gpu"]}
        if chrome_bin.exists():
            launch_kwargs["executable_path"] = str(chrome_bin)
        browser = p.chromium.launch(**launch_kwargs)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on("response", lambda r: http_errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)

        # Reset simulation first so overview starts nominal with populated ticks
        page.request.post(f"{BASE_URL}/api/plant/reset")
        page.wait_for_timeout(2500)

        # 1. Load app & wait for live WebSocket telemetry
        page.goto(BASE_URL, wait_until="networkidle")
        page.wait_for_selector("text=FactoryMind", timeout=10000)
        page.wait_for_timeout(1600)
        page.screenshot(path=str(SCREENSHOT_DIR / "01_plant_overview.png"), full_page=True)

        # 2. Switch right sub-tab to Inventory & Orders
        page.get_by_role("button", name="Inventory & Orders").click()
        page.wait_for_selector("text=spindle_bearing", timeout=5000)
        page.wait_for_timeout(350)
        page.screenshot(path=str(SCREENSHOT_DIR / "02_inventory_orders.png"), full_page=True)

        # 3. Simulate Thermal Fault -> Supervisor Authorization dialog opens
        page.get_by_role("button", name="Simulate Thermal Fault").click()
        page.wait_for_selector("role=dialog", timeout=8000)
        page.wait_for_timeout(600)
        page.screenshot(path=str(SCREENSHOT_DIR / "03_authorization_dialog.png"), full_page=True)

        # Close dialog, inspect Diagnostics & Scheduling + trigger Mid-Plan Stockout
        page.get_by_role("button", name="Close").click()
        page.get_by_role("button", name="Diagnostics & Scheduling").click()
        page.wait_for_selector("text=Agent Diagnostics", timeout=5000)
        page.get_by_role("button", name="Simulate Stockout").click()
        page.wait_for_timeout(700)
        # Re-open dialog if it popped open or screenshot scheduling tab cleanly
        if page.locator("role=dialog").count() > 0:
            page.get_by_role("button", name="Authorize Execution").click()
            page.wait_for_timeout(500)
        page.screenshot(path=str(SCREENSHOT_DIR / "04_diagnostics_scheduling.png"), full_page=True)

        # 4. Fault & Security tab
        page.get_by_role("button", name="Fault & Security").click()
        page.wait_for_selector("text=Test Payload Sanitization", timeout=5000)
        page.get_by_role("button", name="Test Payload Sanitization").click()
        page.wait_for_timeout(450)
        page.get_by_role("button", name="Verify Overspeed Interlock").click()
        page.wait_for_timeout(450)
        page.screenshot(path=str(SCREENSHOT_DIR / "05_fault_security.png"), full_page=True)

        # 5. Benchmark & Audit tab
        page.get_by_role("button", name="Benchmark & Audit").click()
        page.get_by_role("button", name="Execute Benchmark").click()
        page.wait_for_selector("text=factorymind", timeout=10000)
        page.get_by_role("button", name="Verify Audit Log").click()
        page.wait_for_selector("text=records verified", timeout=5000)
        page.wait_for_timeout(450)
        page.screenshot(path=str(SCREENSHOT_DIR / "06_benchmark_audit.png"), full_page=True)

        # Reset simulation cleanly before exit
        page.get_by_role("button", name="Reset Simulation").click()
        page.wait_for_timeout(400)
        browser.close()

    assert not http_errors, f"HTTP 4xx/5xx responses: {http_errors}"
    assert not page_errors, f"Uncaught page errors: {page_errors}"
    assert not console_errors, f"Browser console errors: {console_errors}"
    print(f"E2E browser test passed! Saved 6 screenshots to {SCREENSHOT_DIR}")


if __name__ == "__main__":
    run_e2e_browser_suite()
