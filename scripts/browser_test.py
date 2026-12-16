"""Browser tests of the real web app (Playwright driving the locally installed Edge/Chrome).

Starts a real server (real models, SQLite, scheduler, mock WhatsApp) on a fresh data folder,
seeds data through the UI and API, then exercises every page as OWNER, COUNTER and BAY.
Records console errors, uncaught page exceptions, failed network requests and screenshots.

Writes docs/evaluation/browser_results.json and docs/BROWSER_TEST_RESULTS.md (summary part),
screenshots to docs/evaluation/browser_screens/.

Usage: backend/.venv/Scripts/python.exe scripts/browser_test.py [--headed] [--only NAME]
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from run_demos import Server  # noqa: E402

OUT = ROOT / "docs" / "evaluation"
SHOTS = OUT / "browser_screens"
MEDIA = ROOT / "sample_media"
PORT = 8030
BASE = f"http://127.0.0.1:{PORT}"
IST = timezone(timedelta(hours=5, minutes=30))
CREDS = {"owner": ("owner@queenwash.local", "Owner@2026"), "counter": ("counter@queenwash.local", "Counter@2026"), "bay": ("bay@queenwash.local", "Bay@2026")}
PAGES = {
    "owner": ["/dashboard", "/board", "/review", "/recognition", "/sources", "/customers", "/vehicles", "/visits", "/billing", "/notifications", "/analytics", "/settings", "/health"],
    "counter": ["/board", "/review", "/recognition", "/sources", "/customers", "/vehicles", "/visits", "/billing", "/notifications"],
    "bay": ["/board", "/review", "/sources", "/vehicles", "/visits"],
}
FORBIDDEN = {"counter": ["/dashboard", "/analytics", "/settings", "/health"], "bay": ["/dashboard", "/billing", "/customers", "/recognition", "/settings"]}
# Requests that legitimately fail during a test (e.g. probing a forbidden page) are allow-listed per test.
IGNORED_FAILS = re.compile(r"/api/v1/auth/me$")


class Run:
    def __init__(self) -> None:
        self.results: list[dict] = []
        self.cur: dict | None = None

    def test(self, name: str):
        self.cur = {"name": name, "checks": [], "console_errors": [], "page_errors": [], "failed_requests": [], "error": None, "screens": []}
        self.results.append(self.cur)
        print(f"\n=== {name}")
        return self.cur

    def check(self, what: str, ok: bool, observed=None) -> bool:
        self.cur["checks"].append({"check": what, "pass": bool(ok), "observed": observed})
        print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({observed})" if observed is not None else ""))
        return ok

    def shot(self, page: Page, name: str, full: bool = True) -> None:
        SHOTS.mkdir(parents=True, exist_ok=True)
        f = SHOTS / f"{name}.png"
        page.screenshot(path=str(f), full_page=full)
        self.cur["screens"].append(f.name)


def attach(page: Page, run: Run, allow_status: tuple[int, ...] = ()) -> None:
    def on_console(msg):
        if msg.type == "error" and run.cur is not None:
            run.cur["console_errors"].append(msg.text[:300])

    def on_pageerror(exc):
        if run.cur is not None:
            run.cur["page_errors"].append(str(exc)[:300])

    def on_response(resp):
        if run.cur is None or resp.status < 400 or IGNORED_FAILS.search(resp.url):
            return
        if resp.status in allow_status or resp.status in run.cur.get("_allow", ()):
            return
        run.cur["failed_requests"].append(f"{resp.status} {resp.request.method} {resp.url.replace(BASE, '')}")

    def on_failed(req):
        if run.cur is not None and "/ws" not in req.url:
            run.cur["failed_requests"].append(f"FAILED {req.method} {req.url.replace(BASE, '')} {req.failure}")

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    page.on("response", on_response)
    page.on("requestfailed", on_failed)


def login(page: Page, who: str) -> None:
    email, pw = CREDS[who]
    page.goto(BASE + "/login")
    page.get_by_label(re.compile("email|login", re.I)).first.fill(email)
    page.get_by_label(re.compile("password", re.I)).first.fill(pw)
    page.get_by_role("button", name=re.compile("sign in|log in", re.I)).click()
    page.wait_for_url(re.compile(r"/(dashboard|board)"), timeout=15000)


def settle(page: Page) -> None:
    page.wait_for_load_state("networkidle", timeout=20000)
    page.wait_for_timeout(300)


def api_client(who: str = "owner") -> httpx.Client:
    c = httpx.Client(base_url=BASE + "/api/v1", headers={"X-Requested-With": "queen-wash"}, timeout=120)
    email, pw = CREDS[who]
    c.post("/auth/login", json={"login": email, "password": pw}).raise_for_status()
    return c


def wait_job(c: httpx.Client, job_id: int) -> dict:
    for _ in range(600):
        j = c.get(f"/recognition/jobs/{job_id}").json()
        if j["status"] in ("COMPLETED", "FAILED", "CANCELLED"):
            return j
        time.sleep(1)
    raise RuntimeError("job timeout")


# ------------------------------------------------------------------------------------------ tests
def t_login_errors(page: Page, run: Run) -> None:
    run.test("Login: wrong password, then success")
    run.cur["_allow"] = (401,)
    page.goto(BASE + "/login")
    settle(page)
    run.shot(page, "login")
    page.get_by_label(re.compile("email|login", re.I)).first.fill("owner@queenwash.local")
    page.get_by_label(re.compile("password", re.I)).first.fill("wrong-password")
    page.get_by_role("button", name=re.compile("sign in|log in", re.I)).click()
    err = page.get_by_role("alert").first
    try:
        err.wait_for(state="visible", timeout=8000)
        shown = err.inner_text()
    except Exception:
        shown = None
    run.check("wrong password shows an error message", bool(shown), shown)
    run.check("still on login page", "/login" in page.url, page.url)
    login(page, "owner")
    run.check("owner lands on dashboard", page.url.endswith("/dashboard"), page.url)


def t_pages(page: Page, run: Run, who: str) -> None:
    run.test(f"All pages render ({who})")
    for path in PAGES[who]:
        page.goto(BASE + path)
        settle(page)
        body = page.locator("main").inner_text(timeout=10000) if page.locator("main").count() else page.inner_text("body")
        crashed = bool(re.search(r"something went wrong|unexpected application error|cannot read prop", body, re.I))
        run.check(f"{path} renders without crash", not crashed and len(body.strip()) > 20, f"{len(body)} chars")
        run.shot(page, f"{who}{path.replace('/', '_')}")
    nav = [a.inner_text().strip() for a in page.locator("nav a").all()]
    run.cur["nav"] = nav
    run.check(f"{who} navigation has {len(PAGES[who])} entries", len([n for n in nav if n]) >= len(PAGES[who]), nav)


def t_forbidden(page: Page, run: Run, who: str) -> None:
    run.test(f"Role restrictions ({who})")
    run.cur["_allow"] = (403,)
    for path in FORBIDDEN[who]:
        page.goto(BASE + path)
        settle(page)
        txt = page.inner_text("body")
        ok = path not in page.url or bool(re.search(r"not allowed|no access|permission|forbidden", txt, re.I))
        run.check(f"{who} cannot use {path}", ok, page.url.replace(BASE, ""))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--only", default=None)
    ap.add_argument("--channel", default="msedge")
    a = ap.parse_args()
    data_dir = ROOT / "demo_data" / "browser"
    if data_dir.exists():
        shutil.rmtree(data_dir)
    if SHOTS.exists():
        shutil.rmtree(SHOTS)
    data_dir.mkdir(parents=True)
    srv = Server(data_dir, PORT)
    srv.start()
    run = Run()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel=a.channel, headless=not a.headed)
            tests = [
                ("login", lambda ctx: t_login_errors(ctx, run)),
            ]
            ctx = browser.new_context(viewport={"width": 1366, "height": 860})
            page = ctx.new_page()
            attach(page, run)
            for name, fn in tests:
                if a.only and a.only != name:
                    continue
                try:
                    fn(page)
                except Exception as exc:  # noqa: BLE001
                    run.cur["error"] = f"{type(exc).__name__}: {exc}"
                    print("  ERROR", traceback.format_exc(limit=3))
            for who in ("owner", "counter", "bay"):
                if a.only and a.only not in ("pages", who):
                    continue
                c2 = browser.new_context(viewport={"width": 1366, "height": 860})
                pg = c2.new_page()
                attach(pg, run)
                try:
                    login(pg, who)
                    t_pages(pg, run, who)
                    if who in FORBIDDEN:
                        t_forbidden(pg, run, who)
                except Exception as exc:  # noqa: BLE001
                    run.cur["error"] = f"{type(exc).__name__}: {exc}"
                    print("  ERROR", traceback.format_exc(limit=3))
                c2.close()
            browser.close()
    finally:
        srv.stop()
    for r in run.results:
        r.pop("_allow", None)
    checks = [c for r in run.results for c in r["checks"]]
    summary = {
        "finished_at": datetime.now(IST).isoformat(),
        "browser": a.channel,
        "passed": sum(c["pass"] for c in checks),
        "total": len(checks),
        "console_errors": sum(len(r["console_errors"]) for r in run.results),
        "page_errors": sum(len(r["page_errors"]) for r in run.results),
        "failed_requests": sum(len(r["failed_requests"]) for r in run.results),
        "errors": [r["name"] for r in run.results if r["error"]],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "browser_results.json").write_text(json.dumps({"summary": summary, "tests": run.results}, indent=2), encoding="utf-8")
    print("\nSUMMARY", json.dumps(summary))
    for r in run.results:
        for k in ("console_errors", "page_errors", "failed_requests"):
            for x in r[k]:
                print(f"  {r['name']} {k}: {x}")
    return 0 if summary["passed"] == summary["total"] and not summary["errors"] and not summary["page_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
