"""Browser tests of the real web app (Playwright driving the locally installed Edge/Chrome).

Starts a real server (real models, SQLite, scheduler, mock WhatsApp) on a fresh data folder,
seeds data through the UI and API, then exercises every page as OWNER, COUNTER and BAY.
Records console errors, uncaught page exceptions, failed network requests and screenshots.

Also runs functional flows: recognition uploads (image + video progress), WebSocket live updates,
review queue, visit -> register -> bill -> pay -> deliver -> (mock) notifications, customer/vehicle forms,
settings persistence, analytics, BAY masking, mobile viewport, session expiry, not-found routes and
server stop/restart reconnection.

Writes docs/evaluation/browser_results.json and screenshots to docs/evaluation/browser_screens/
(docs/BROWSER_TEST_RESULTS.md is written by hand from these results).
Usage: --only <login|pages|owner|counter|bay|flows|static|states|recognition|live|review|visit|customers|
settings|bay|mobile|session|notfound|reconnect> (flows depend on data created by earlier flows).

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
        self.finalize()
        self.cur = {"name": name, "checks": [], "console_errors": [], "page_errors": [], "failed_requests": [], "error": None, "screens": [],
                    "expected_console": [], "aborted_by_navigation": [], "expected_during_outage": [],
                    "_console": [], "_aborted": [], "_navs": [], "_allowed_seen": set()}
        self.results.append(self.cur)
        print(f"\n=== {name}")
        return self.cur

    def finalize(self) -> None:
        """Classify noise collected during the finished test.

        - "Failed to load resource: ... status of N" console messages are expected only if a response
          with status N was allow-listed in this test; otherwise they count as console errors.
        - net::ERR_ABORTED is "aborted_by_navigation" only if a main-frame navigation / page close
          happened within 3 s of it; otherwise it is a failed request.
        """
        r = self.cur
        if r is None or "_console" not in r:
            return
        for text in r["_console"]:
            m = re.search(r"Failed to load resource: the server responded with a status of (\d{3})", text)
            if m and int(m.group(1)) in r["_allowed_seen"]:
                r["expected_console"].append(text)
            else:
                r["console_errors"].append(text)
        for ts, desc in r["_aborted"]:
            if any(abs(ts - n) <= 3.0 for n in r["_navs"]):
                r["aborted_by_navigation"].append(desc)
            else:
                r["failed_requests"].append(desc)
        for k in ("_console", "_aborted", "_navs", "_allowed_seen", "_allow", "_outage"):
            r.pop(k, None)

    def not_tested(self, what: str, reason: str) -> None:
        self.cur["checks"].append({"check": what, "pass": None, "observed": f"NOT TESTED: {reason}"})
        print(f"  [NOT TESTED] {what}  ({reason})")

    def check(self, what: str, ok: bool, observed=None) -> bool:
        if self.cur is None:
            raise RuntimeError("check outside a test")
        self.cur["checks"].append({"check": what, "pass": bool(ok), "observed": observed})
        print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({observed})" if observed is not None else ""))
        return ok

    def shot(self, page: Page, name: str, full: bool = True) -> None:
        SHOTS.mkdir(parents=True, exist_ok=True)
        f = SHOTS / f"{name}.png"
        page.screenshot(path=str(f), full_page=full)
        self.cur["screens"].append(f.name)


def attach(page: Page, run: Run, allow_status: tuple[int, ...] = ()) -> None:
    def cur():
        return run.cur if run.cur is not None and "_console" in run.cur else None

    def on_console(msg):
        if msg.type == "error" and cur() is not None:
            if run.cur.get("_outage"):
                run.cur["expected_during_outage"].append("console: " + msg.text[:300])
            else:
                run.cur["_console"].append(msg.text[:300])

    def on_pageerror(exc):
        if run.cur is not None:
            run.cur["page_errors"].append(str(exc)[:300])

    def on_response(resp):
        if cur() is None or resp.status < 400:
            return
        if IGNORED_FAILS.search(resp.url) or resp.status in allow_status or resp.status in run.cur.get("_allow", ()):
            run.cur["_allowed_seen"].add(resp.status)
            return
        run.cur["failed_requests"].append(f"{resp.status} {resp.request.method} {resp.url.replace(BASE, '')}")

    def on_failed(req):
        if cur() is None or "/ws" in req.url:
            return
        desc = f"FAILED {req.method} {req.url.replace(BASE, '')} {req.failure}"
        if run.cur.get("_outage"):
            run.cur["expected_during_outage"].append(desc)
        elif "ERR_ABORTED" in (req.failure or ""):
            run.cur["_aborted"].append((time.time(), desc))
        else:
            run.cur["failed_requests"].append(desc)

    def on_nav(frame):
        if cur() is not None and frame == page.main_frame:
            run.cur["_navs"].append(time.time())

    def on_close(_p):
        if cur() is not None:
            run.cur["_navs"].append(time.time())

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    page.on("response", on_response)
    page.on("requestfailed", on_failed)
    page.on("framenavigated", on_nav)
    page.on("close", on_close)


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


# ------------------------------------------------------------------------------- functional flows
# Shared ids between flows (filled as flows run; a flow that depends on a missing id records NOT TESTED).
S: dict = {}
PHONE_REG = "9847012345"  # synthetic numbers
PHONE_NEW = "9847055501"
STATUS_LABEL = {"ARRIVED": "Waiting", "WASH_STARTED": "Washing", "WASH_COMPLETED": "Wash complete", "READY_FOR_PICKUP": "Ready", "DELIVERED": "Delivered"}


def new_page(browser, run: Run, who: str | None, viewport=(1366, 860), **ctx_kw):
    ctx = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]}, **ctx_kw)
    pg = ctx.new_page()
    attach(pg, run)
    if who:
        login(pg, who)
    return ctx, pg


def ws_topics(page: Page) -> list[str]:
    """Collect topics of WebSocket messages received by this page."""
    topics: list[str] = []

    def on_ws(ws):
        def on_frame(payload):
            try:
                topics.append(json.loads(payload).get("topic", ""))
            except Exception:  # noqa: BLE001
                pass
        ws.on("framereceived", on_frame)

    page.on("websocket", on_ws)
    return topics


def device_key(c: httpx.Client, code: str) -> str:
    sid = {s["code"]: s["id"] for s in c.get("/sources").json()}[code]
    r = c.post(f"/sources/{sid}/api-key")
    r.raise_for_status()
    return r.json()["api_key"]


def ingest(key: str, plate: str, conf: float, support: int, agreement: float = 1.0, vehicle_type: str = "CAR") -> dict:
    body = {"plate_raw": plate, "vehicle_type": vehicle_type, "ocr_confidence": conf, "detection_confidence": 0.9, "plate_detection_confidence": 0.9,
            "support": support, "agreement": agreement, "observations": support, "captured_at": datetime.now(IST).isoformat()}
    r = httpx.post(BASE + "/api/v1/ingest/events", json=body, headers={"X-API-Key": key, "X-Requested-With": "queen-wash"}, timeout=60)
    r.raise_for_status()
    return r.json()


def no_hscroll(page: Page) -> tuple[bool, dict]:
    m = page.evaluate("() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth})")
    return m["sw"] <= m["iw"] + 1, m


def main_text(page: Page) -> str:
    return page.locator("main").inner_text(timeout=10000) if page.locator("main").count() else page.inner_text("body")


def wait_text(page: Page, pattern: str, timeout: float = 15, where: str = "main") -> str | None:
    """Poll the text of `where` until it matches; return the match or None."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            txt = page.locator(where).first.inner_text(timeout=2000)
            m = re.search(pattern, txt, re.I)
            if m:
                return m.group(0)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(300)
    return None


# ---- 11a. empty, loading and error states (fresh database)
def t_states(browser, run: Run) -> None:
    run.test("Empty, loading and error states")
    ctx, page = new_page(browser, run, "owner")
    try:
        page.goto(BASE + "/review")
        settle(page)
        run.check("empty review queue shows an empty-state message", bool(re.search(r"Nothing to review", main_text(page))), main_text(page)[-120:])
        page.goto(BASE + "/board")
        settle(page)
        run.check("empty board columns say 'No vehicles'", main_text(page).count("No vehicles") == 4, main_text(page).count("No vehicles"))

        # Loading state: delay the board request and look for the spinner (role=status "Loading…").
        held: list = []
        page.route("**/api/v1/visits/board", lambda route: held.append(route))  # hold the request: board stays loading
        page.goto(BASE + "/board")
        spinner = page.get_by_role("status").filter(has_text=re.compile("Loading", re.I))
        try:
            spinner.first.wait_for(state="visible", timeout=8000)
            seen = True
        except Exception:  # noqa: BLE001
            seen = False
        for _ in range(20):
            if held:
                break
            page.wait_for_timeout(200)
        for r in held:
            r.continue_()
        run.check("loading spinner is shown while the board request is pending", seen)
        settle(page)
        run.check("spinner disappears when data arrives", spinner.count() == 0, spinner.count())
        page.unroute("**/api/v1/visits/board")

        # Error state: the API answers 500 -> an error box, not a blank page.
        run.cur["_allow"] = (500,)
        page.route("**/api/v1/visits/board", lambda r: r.fulfill(status=500, content_type="application/problem+json",
                                                                  body=json.dumps({"title": "Simulated server failure", "status": 500, "code": "test"})))
        page.goto(BASE + "/board")
        alert = page.get_by_role("alert").first
        try:
            alert.wait_for(state="visible", timeout=20000)  # the query retries twice on 5xx before failing
            shown = alert.inner_text()
        except Exception:  # noqa: BLE001
            shown = None
        run.check("API 500 on the board shows an error message", bool(shown and "Simulated server failure" in shown), shown)
        run.check("page chrome still rendered during API error", page.get_by_role("navigation", name="Main").count() > 0)
        run.shot(page, "state_board_error")
        page.unroute("**/api/v1/visits/board")
    finally:
        ctx.close()


# ---- 1. recognition uploads
def t_recognition(browser, run: Run) -> None:
    run.test("Recognition: image upload, result, bounding boxes")
    ctx, page = new_page(browser, run, "owner")
    try:
        page.goto(BASE + "/recognition")
        settle(page)
        img = MEDIA / "images" / "kl_plate_crop_kodungallur.jpg"  # manifest expects KL47F7878
        page.locator("input[type=file]").set_input_files(str(img))
        run.check("selected file name shown", img.name in main_text(page))
        page.get_by_role("button", name=re.compile("Upload & process")).click()
        page.wait_for_url(re.compile(r"/recognition/jobs/\d+"), timeout=60000)
        job_id = int(page.url.rsplit("/", 1)[1])
        status = wait_text(page, r"\b(COMPLETED|FAILED|CANCELLED)\b", timeout=240)
        run.check("image job reaches COMPLETED in the UI", status == "COMPLETED", status)
        settle(page)
        txt = main_text(page)
        det = page.locator("section.panel").filter(has_text=re.compile(r"^Detections \(")).first
        plates = [t.strip() for t in det.locator("td .plate").all_inner_texts()] if det.count() else []
        explicit = re.findall(r"needs staff|not read|No vehicles or plates detected|no valid plate", txt)
        run.check("result shows a plate text or an explicit not-recognised / needs-staff state", bool(plates) or bool(explicit), {"plates": plates, "states": explicit})
        S["image_plates"] = plates
        exp = "KL47F7878"
        run.cur["observed_vs_expected"] = {"expected": exp, "read": plates}
        # Bounding boxes: drawn server-side into the "annotated" image (backend/app/vision/annotate.py), not as DOM overlays.
        ann = page.locator("img[alt='annotated result']")
        run.check("annotated image (server-drawn boxes) is present", ann.count() == 1, ann.count())
        if ann.count():
            ann.scroll_into_view_if_needed()
            page.wait_for_function("() => { const i = document.querySelector(\"img[alt='annotated result']\"); return i && i.complete && i.naturalWidth > 0 }", timeout=20000)
            diff = page.evaluate("""async () => {
                const load = (src) => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = src; });
                const a = await load(document.querySelector("img[alt='annotated result']").src);
                const o = await load(document.querySelector("img[alt='original upload']").src);
                const w = Math.min(a.naturalWidth, 800), h = Math.round(w * a.naturalHeight / a.naturalWidth);
                const px = (im) => { const c = document.createElement('canvas'); c.width = w; c.height = h; const x = c.getContext('2d'); x.drawImage(im, 0, 0, w, h); return x.getImageData(0, 0, w, h).data; };
                const A = px(a), O = px(o); let n = 0;
                for (let i = 0; i < A.length; i += 4) if (Math.max(Math.abs(A[i]-O[i]), Math.abs(A[i+1]-O[i+1]), Math.abs(A[i+2]-O[i+2])) > 90) n++;
                return {changed_px: n, total_px: w*h, sizes: [a.naturalWidth, a.naturalHeight, o.naturalWidth, o.naturalHeight]};
            }""")
            run.check("annotated image differs from the original by drawn boxes (>0.2% of pixels strongly changed)", diff["changed_px"] / diff["total_px"] > 0.002, diff)
        crops = page.locator("img[alt='plate crop']")
        run.check("plate-box crop thumbnails rendered for detections", crops.count() >= 1 or not plates, crops.count())
        j = api_client().get(f"/recognition/jobs/{job_id}").json()
        run.check("UI detection count matches API summary", det.count() == 1 and f"{j['summary'].get('plates')} plate(s)" in det.inner_text(), j.get("summary", {}).get("plates"))
        run.shot(page, "recognition_image_result")
    finally:
        ctx.close()

    run.test("Recognition: video upload with progress")
    ctx, page = new_page(browser, run, "owner")
    try:
        page.goto(BASE + "/recognition")
        settle(page)
        vid = MEDIA / "demo_videos" / "single_car_TS02EH8889.webm"
        page.locator("input[type=file]").set_input_files(str(vid))
        page.get_by_label("Video frames / second").fill("5")
        page.get_by_role("button", name=re.compile("Upload & process")).click()
        page.wait_for_url(re.compile(r"/recognition/jobs/\d+"), timeout=120000)
        samples: list[dict] = []
        final = None
        end = time.time() + 600
        while time.time() < end:
            try:
                txt = main_text(page)
            except Exception:  # noqa: BLE001
                txt = ""
            m = re.search(r"Processing… (\d+)(?: / (\d+))? frame", txt)
            bar = page.evaluate("() => { const b = [...document.querySelectorAll('main .bg-brand.transition-all')].pop(); return b ? b.style.width : null }")
            st = re.search(r"\b(QUEUED|RUNNING|COMPLETED|FAILED|CANCELLED)\b", txt)
            samples.append({"t": round(time.time(), 1), "status": st.group(1) if st else None, "frames": int(m.group(1)) if m else None,
                             "of": int(m.group(2)) if m and m.group(2) else None, "bar": bar, "waiting": "Waiting for a worker" in txt})
            if st and st.group(1) in ("COMPLETED", "FAILED", "CANCELLED"):
                final = st.group(1)
                break
            page.wait_for_timeout(400)
        running = [x for x in samples if x["frames"] is not None]
        uniq = sorted({x["frames"] for x in running})
        run.cur["progress_samples"] = [x for x in samples if x["frames"] is not None or x["status"] != "RUNNING"][:60]
        run.check("progress indicator visible while processing (frame counter shown)", bool(running), f"{len(running)} samples, distinct frame counts {uniq[:15]}")
        run.check("progress updates without reload (>=2 distinct frame counts)", len(uniq) >= 2, uniq[:15])
        fr = [x["frames"] for x in running]
        run.check("progress never goes backwards", all(b >= a for a, b in zip(fr, fr[1:])), fr[:30])
        run.check("video job reaches COMPLETED", final == "COMPLETED", final)
        settle(page)
        txt = main_text(page)
        m = re.search(r"Frames analysed\s+(\d+)", txt)
        run.check("final summary shows frames analysed > 0", bool(m and int(m.group(1)) > 0), m.group(1) if m else None)
        run.check("progress bar removed after completion", "Processing…" not in txt)
        tr = page.locator("section.panel").filter(has_text="Tracked vehicles").first
        plates = tr.locator("td .plate").all_inner_texts() if tr.count() else []
        run.cur["observed_vs_expected"] = {"expected": "TS02EH8889", "read": plates}
        run.check("tracked-vehicle result shows a plate or explicit none/invalid state", bool(plates) or bool(re.search(r"\bnone\b|invalid|Nothing to show", tr.inner_text() if tr.count() else "")), plates)
        run.shot(page, "recognition_video_result")
        run.not_tested("upload (XHR) progress bar during file transfer", "2 MB upload to localhost completes in milliseconds; the bar cannot be observed reliably. Server-side job progress is tested above.")
    finally:
        ctx.close()


# ---- 2. live updates over WebSocket
def t_live(browser, run: Run) -> None:
    run.test("Live updates: board updates without reload")
    ctx, page = new_page(browser, run, "counter")
    topics = ws_topics(page)
    try:
        page.goto(BASE + "/board")
        settle(page)
        page.wait_for_function("() => document.body.innerText.includes('Live')", timeout=20000)
        page.evaluate("() => { window.__qwNoReload = 1 }")
        before = page.locator("article").count()
        c = api_client("owner")
        S["cam1_key"] = device_key(c, "CAM-1")
        r = ingest(S["cam1_key"], "KL07BB1234", 0.99, support=4)
        S["live_visit"] = r.get("visit_id")
        run.check("camera event (ingest API, CAM-1) applied and created a visit", r["processing_status"] == "APPLIED" and bool(r.get("visit_id")), r)
        t0 = time.time()
        card = page.locator("article").filter(has_text=re.compile(r"KL\s*07\s*BB\s*1234"))
        try:
            card.first.wait_for(state="visible", timeout=15000)
            dt = round(time.time() - t0, 1)
        except Exception:  # noqa: BLE001
            dt = None
        run.check("new vehicle appears on the open board within 15 s", dt is not None, f"{dt} s; cards {before} -> {page.locator('article').count()}")
        run.check("no page reload happened", page.evaluate("() => window.__qwNoReload === 1"))
        run.check("a visit.* WebSocket message was received", any(t.startswith("visit.") for t in topics), sorted(set(topics))[:10])
        # Status change from another client also propagates.
        v = c.get(f"/visits/{S['live_visit']}").json()
        c.post(f"/visits/{S['live_visit']}/status", json={"status": "WASH_STARTED", "expected_version": v["version"]}).raise_for_status()
        washing = page.get_by_role("region", name="Washing").locator("article").filter(has_text=re.compile(r"KL\s*07\s*BB\s*1234"))
        try:
            washing.first.wait_for(state="visible", timeout=15000)
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        run.check("status change made elsewhere moves the card to 'Washing' live", ok)
        run.shot(page, "live_board_updated")
    finally:
        ctx.close()


# ---- 3. review queue
def t_review(browser, run: Run) -> None:
    run.test("Review queue: low-confidence read confirmed in UI")
    ctx, page = new_page(browser, run, "counter")
    try:
        c = api_client("owner")
        key = S.get("cam1_key") or device_key(c, "CAM-1")
        r = ingest(key, "KL07CC4321", 0.45, support=1)
        S["review_event"] = r
        run.check("low-confidence event is not auto-applied", r["processing_status"] == "NEEDS_REVIEW", r)
        page.goto(BASE + "/review")
        settle(page)
        card = page.locator("section.panel").filter(has_text="KL07CC4321")
        try:
            card.first.wait_for(state="visible", timeout=10000)
        except Exception:  # noqa: BLE001
            pass
        run.check("review item for the low-confidence read is listed", card.count() >= 1, card.count())
        m = re.search(r"Open \((\d+)\)", main_text(page))
        open_before = int(m.group(1)) if m else None
        if card.count():
            first = card.first
            run.check("item shows the confidence value", bool(re.search(r"45(\.0)?%|0\.45", first.inner_text())), first.inner_text()[:200])
            inp = first.get_by_label("Plate as seen in the image")
            run.check("plate input pre-filled with the camera read", inp.input_value().replace(" ", "") == "KL07CC4321", inp.input_value())
            first.get_by_role("button", name="Confirm plate").click()
            gone = False
            end = time.time() + 15
            while time.time() < end:
                if page.locator("section.panel").filter(has_text="KL07CC4321").count() == 0:
                    gone = True
                    break
                page.wait_for_timeout(300)
            run.check("confirmed item leaves the open queue", gone)
            m = re.search(r"Open \((\d+)\)", main_text(page))
            open_after = int(m.group(1)) if m else None
            run.check("open count decreases by 1", open_before is not None and open_after == open_before - 1, f"{open_before} -> {open_after}")
            page.get_by_role("tab", name="Resolved").click()
            settle(page)
            run.check("item appears under Resolved", page.locator("section.panel").filter(has_text="KL07CC4321").count() >= 1)
            vid = r.get("visit_id")
            if vid:
                vv = c.get(f"/visits/{vid}").json()
                run.check("linked visit no longer needs review and has the confirmed plate", not vv["needs_review"] and vv["plate_canonical"] == "KL07CC4321", {"needs_review": vv["needs_review"], "plate": vv["plate_canonical"]})
            run.shot(page, "review_resolved")
    finally:
        ctx.close()


# ---- 4. visit detail: register, status, bill, pay, deliver, notifications
def _status_via_modal(page: Page, target: str, accept: str | None = None) -> str | None:
    page.get_by_role("button", name="Change status").click()
    dlg = page.get_by_role("dialog")
    sel = dlg.get_by_label("New status")
    sel.wait_for(state="visible", timeout=5000)
    page.wait_for_function("() => document.querySelectorAll('[role=dialog] select option').length > 1", timeout=10000)
    sel.select_option(target)
    if dlg.get_by_label("Reason").count():
        dlg.get_by_label("Reason").select_option(index=1)
    dlg.get_by_role("button", name="Apply").click()
    try:
        dlg.wait_for(state="detached", timeout=10000)
    except Exception:  # noqa: BLE001
        return "dialog stayed open: " + dlg.inner_text()[-200:]
    return wait_text(page, accept or rf"\b{re.escape(STATUS_LABEL[target])}\b", timeout=10, where="main .panel")


def t_visit_flow(browser, run: Run) -> None:
    run.test("Visit detail: register, status, bill, pay, deliver, notifications")
    vid = S.get("live_visit")
    if not vid:
        run.not_tested("visit flow", "no visit from the live-update flow")
        return
    ctx, page = new_page(browser, run, "counter")
    try:
        page.goto(BASE + f"/visits/{vid}")
        settle(page)
        run.check("unregistered vehicle offers 'Register customer'", page.get_by_role("button", name="Register customer").count() == 1)
        page.get_by_role("button", name="Register customer").click()
        dlg = page.get_by_role("dialog")
        notice = wait_text(page, r"Queen Wash records your vehicle number", timeout=8, where="[role=dialog]")
        run.check("consent notice is shown in the registration form", bool(notice) and bool(re.search(r"Read to the customer", dlg.inner_text(), re.I)), dlg.inner_text()[:400])
        run.cur["_allow"] = (422,)
        dlg.get_by_label("Mobile number").fill("12345")
        dlg.get_by_label("Name", exact=True).fill("Browser Test Customer")
        dlg.get_by_label(re.compile("Customer agrees to WhatsApp")).check()
        dlg.get_by_role("button", name="Register", exact=True).click()
        err = dlg.get_by_role("alert")
        try:
            err.wait_for(state="visible", timeout=8000)
            etxt = err.inner_text()
        except Exception:  # noqa: BLE001
            etxt = None
        run.check("invalid phone rejected with a visible error", bool(etxt), etxt)
        dlg.get_by_label("Mobile number").fill(PHONE_REG)
        dlg.get_by_role("button", name="Register", exact=True).click()
        dlg.wait_for(state="detached", timeout=10000)
        card = page.locator("section.panel").filter(has_text="Customer & vehicle")
        got = wait_text(page, r"Browser Test Customer", timeout=10)
        run.check("customer shown on the visit after registration", bool(got))
        run.check("WhatsApp consent badge shown", "WhatsApp consent" in card.inner_text() and "No WhatsApp consent" not in card.inner_text(), card.inner_text()[:200])
        # The visit was moved to WASH_STARTED in the live flow.
        got = _status_via_modal(page, "WASH_COMPLETED", accept=r"Wash complete|Ready")
        run.check("status changed to WASH_COMPLETED via the status dialog (may auto-advance to Ready: workflow.ready_delay_minutes default 0)", got in ("Wash complete", "Ready"), got)
        if got == "Wash complete":
            got = _status_via_modal(page, "READY_FOR_PICKUP")
            run.check("status changed to READY_FOR_PICKUP via the status dialog", got == "Ready", got)
        else:
            run.cur["auto_ready"] = "system moved WASH_COMPLETED -> READY_FOR_PICKUP immediately (ready delay 0 min)"
        # Bill
        page.get_by_role("button", name="Create bill").click()
        bill = page.locator("#bill")
        ok = wait_text(page, r"Unpaid", timeout=10, where="#bill")
        run.check("bill created and shown as Unpaid", bool(ok), bill.inner_text()[:200])
        run.check("bill number shown", bool(re.search(r"[A-Z]+[-/]?\d", bill.inner_text())), bill.inner_text()[:80])
        page.get_by_role("button", name="Paid by CASH").click()
        ok = wait_text(page, r"Paid \(CASH\)", timeout=10, where="#bill")
        run.check("payment recorded (Paid (CASH))", bool(ok))
        got = _status_via_modal(page, "DELIVERED")
        run.check("visit marked Delivered", got == "Delivered", got)
        run.shot(page, "visit_delivered")
        bill_no = re.search(r"QW/[\d-]+/\d+", page.locator("#bill").inner_text())
        page.get_by_role("link", name="Open bill / receipt").click()
        page.wait_for_url(re.compile(r"/billing/\d+"), timeout=10000)
        settle(page)
        bt_ = main_text(page)
        run.check("bill / receipt page shows the bill number and paid state", bool(bill_no) and bill_no.group(0) in bt_ and bool(re.search(r"\bPaid\b|PAID", bt_)), (bill_no.group(0) if bill_no else None, bt_[:160]))
        run.shot(page, "bill_receipt")
        page.go_back()
        settle(page)
        # Messages: wait for the scheduler to process the outbox.
        page.wait_for_timeout(4000)
        page.reload()
        settle(page)
        msgs = page.locator("section.panel").filter(has_text="WhatsApp messages")
        mt = msgs.inner_text() if msgs.count() else ""
        run.check("visit page lists WhatsApp messages", msgs.count() == 1, mt[:300])
        run.check("visit page labels them as mock / not really sent", "Mock provider – nothing is really sent" in mt)
        run.check("each message status is labelled SIMULATED", bool(re.findall(r"SIMULATED", mt)) and not re.search(r"(?<!SIMULATED )\b(DELIVERED|READ|SENT)\b", mt), re.findall(r"SIMULATED \w+", mt))
        page.goto(BASE + "/notifications")
        settle(page)
        nt = main_text(page)
        run.check("notifications page shows the simulation notice", "Simulation mode" in nt and "no messages are actually sent" in nt)
        rows = page.locator("tr").filter(has_text=re.compile(r"98470\s?12345|\+919847012345|KL\s?07\s?BB\s?1234"))
        run.check("notifications page lists messages for this customer", rows.count() >= 1, rows.count())
        if rows.count():
            rt = " | ".join(rows.all_inner_texts())[:400]
            run.check("listed messages carry the SIMULATED badge", "SIMULATED" in rt, rt)
        run.shot(page, "notifications_simulated")
    finally:
        ctx.close()


# ---- 5. customers and vehicles forms
def t_customers(browser, run: Run) -> None:
    run.test("Customers & vehicles: create via forms, validation")
    ctx, page = new_page(browser, run, "counter")
    run.cur["_allow"] = (422,)
    try:
        page.goto(BASE + "/customers")
        settle(page)
        page.get_by_role("button", name="New customer").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Phone").fill("12345")
        dlg.get_by_label("Name", exact=True).fill("Form Test Customer")
        dlg.get_by_role("button", name="Create customer").click()
        err = dlg.get_by_role("alert")
        try:
            err.wait_for(state="visible", timeout=8000)
            etxt = err.inner_text()
        except Exception:  # noqa: BLE001
            etxt = None
        run.check("invalid phone shows a validation error", bool(etxt), etxt)
        run.check("dialog stays open on error", dlg.count() == 1)
        dlg.get_by_label("Phone").fill(PHONE_NEW)
        dlg.get_by_label(re.compile("Customer agrees to receive WhatsApp")).check()
        dlg.get_by_role("button", name="Create customer").click()
        try:
            page.wait_for_url(re.compile(r"/customers/\d+"), timeout=10000)
        except Exception:  # noqa: BLE001
            pass
        run.check("customer created and detail page opened", bool(re.search(r"/customers/\d+$", page.url)), page.url.replace(BASE, ""))
        settle(page)
        run.check("detail shows name and phone", "Form Test Customer" in main_text(page) and bool(re.search(r"98470\s?55501|\+919847055501", main_text(page))))
        S["customer_id"] = int(page.url.rsplit("/", 1)[1]) if re.search(r"/customers/\d+$", page.url) else None
        # Vehicle: invalid plate first
        page.get_by_role("button", name="Add vehicle").click()
        dlg = page.get_by_role("dialog")
        dlg.locator("input.plate").fill("ABCDEFGHIJKLM1")  # 14 chars: not a standard plate and too long for manual OTHER (4-12)
        live = wait_text(page, r"Not a recognised plate format|does not match[^\n]*", timeout=5, where="[role=dialog]")
        run.check("plate input shows live format feedback for a bad plate", bool(live), live)
        dlg.get_by_role("button", name="Register", exact=True).click()
        err = dlg.get_by_role("alert")
        try:
            err.wait_for(state="visible", timeout=8000)
            etxt = err.inner_text()
        except Exception:  # noqa: BLE001
            etxt = None
        run.check("server rejects the invalid plate with a visible error", bool(etxt), etxt)
        dlg.locator("input.plate").fill("KL07DD5678")
        dlg.get_by_label("Make").fill("Maruti")
        dlg.get_by_label("Model").fill("Swift")
        dlg.get_by_role("button", name="Register", exact=True).click()
        try:
            dlg.wait_for(state="detached", timeout=10000)
        except Exception:  # noqa: BLE001
            pass
        got = wait_text(page, r"KL\s?07\s?DD\s?5678", timeout=10)
        run.check("vehicle listed on the customer", bool(got), got)
        page.goto(BASE + "/vehicles")
        settle(page)
        run.check("vehicle appears on the Vehicles page with owner", bool(re.search(r"KL\s?07\s?DD\s?5678", main_text(page))) and "Form Test Customer" in main_text(page))
        run.shot(page, "vehicles_list")
    finally:
        ctx.close()


# ---- 6. settings persistence + analytics
def t_settings_analytics(browser, run: Run) -> None:
    run.test("Settings persist; analytics shows data")
    ctx, page = new_page(browser, run, "owner")
    try:
        page.goto(BASE + "/settings")
        settle(page)
        lbl = "Alert when a camera is silent for (seconds)"
        inp = page.get_by_label(lbl)
        orig = inp.input_value()
        inp.fill("5")
        run.check("out-of-range value shows an inline error", bool(wait_text(page, r"Must be between 30 and 3600", timeout=3)))
        run.check("save disabled while invalid", page.get_by_role("button", name="Save changes").is_disabled())
        inp.fill("777")
        page.get_by_role("button", name="Save changes").click()
        run.check("save confirmation shown", bool(wait_text(page, r"Saved: 1 setting changed", timeout=10)))
        page.reload()
        settle(page)
        val = page.get_by_label(lbl).input_value()
        run.check("value persisted after reload", val == "777", f"{orig} -> {val}")
        page.get_by_label(lbl).fill(orig)
        page.get_by_role("button", name="Save changes").click()
        wait_text(page, r"Saved", timeout=10)

        page.goto(BASE + "/analytics")
        settle(page)
        page.wait_for_timeout(1000)
        txt = main_text(page)
        arr = re.search(r"ARRIVALS\s+(\d+)", txt, re.I)
        rev = re.search(r"REVENUE\s+(₹\s?[\d,\.]+)", txt, re.I)
        run.check("Arrivals KPI counts the visits from earlier flows (>=2)", bool(arr and int(arr.group(1)) >= 2), arr.group(1) if arr else None)
        run.check("Revenue KPI shows the paid bill (non-zero)", bool(rev and re.search(r"[1-9]", rev.group(1))), rev.group(1) if rev else None)
        charts = page.locator(".recharts-surface").count()
        run.check("charts rendered (recharts SVG)", charts >= 1, charts)
        run.check("simulated notifications are labelled on analytics", "SIMULATED" in txt or "Simulated statuses" in txt)
        run.shot(page, "analytics_with_data")
    finally:
        ctx.close()


# ---- 7. BAY data minimisation
def t_bay_privacy(browser, run: Run) -> None:
    run.test("BAY role: customer phone masked")
    c = api_client("counter")
    r = c.post("/visits", json={"plate": "KL07DD5678", "vehicle_type": "CAR"})
    if r.status_code >= 300:
        run.not_tested("BAY privacy", f"could not create visit for registered vehicle: {r.status_code} {r.text[:200]}")
        return
    vid = r.json()["id"]
    S["bay_visit"] = vid
    vv = c.get(f"/visits/{vid}").json()
    run.check("precondition: visit is linked to the registered customer", bool(vv.get("customer")), (vv.get("customer") or {}).get("name"))
    ctx, page = new_page(browser, run, "bay")
    resps: list = []
    page.on("response", lambda resp: resps.append(resp) if "/api/v1/" in resp.url and "json" in (resp.headers.get("content-type") or "") else None)
    try:
        page.goto(BASE + "/board")
        settle(page)
        bt = main_text(page)
        card = page.locator("article").filter(has_text=re.compile(r"KL\s?07\s?DD\s?5678"))
        run.check("registered vehicle visible on BAY board", card.count() >= 1)
        run.check("full phone not present on BAY board", PHONE_NEW not in bt.replace(" ", ""))
        page.goto(BASE + f"/visits/{vid}")
        settle(page)
        vt = main_text(page)
        run.check("full phone not shown on BAY visit detail", PHONE_NEW not in vt.replace(" ", ""), None)
        m = re.search(r"\+91\*+\d{4}", vt)
        run.check("masked phone shown instead (+91******5501)", bool(m and m.group(0).endswith("5501")), m.group(0) if m else None)
        run.cur["name_visible_to_bay"] = "Form Test Customer" in vt  # by design: serialize.phone_for masks phone only
        run.check("BAY does not see bill / WhatsApp sections", "Create bill" not in vt and "WhatsApp messages" not in vt)
        page.wait_for_timeout(500)
        bodies = []
        for rr in resps:
            try:
                bodies.append((rr.url.replace(BASE, ""), rr.text()))
            except Exception:  # noqa: BLE001
                pass
        leaks = [u for u, b in bodies if PHONE_NEW in b]
        run.cur["bay_api_responses_checked"] = len(bodies)
        run.check("no API response to the BAY user contains the full phone", not leaks, leaks[:3])
        run.shot(page, "bay_visit_masked")
    finally:
        ctx.close()


# ---- 8. mobile viewport
def t_mobile(browser, run: Run) -> None:
    run.test("Mobile 390x844: login, board, visit detail")
    ctx, page = new_page(browser, run, None, viewport=(390, 844), is_mobile=True, has_touch=True, device_scale_factor=2)
    try:
        page.goto(BASE + "/login")
        settle(page)
        ok, m = no_hscroll(page)
        run.check("login page: no horizontal overflow", ok, m)
        login(page, "counter")
        page.goto(BASE + "/board")
        settle(page)
        ok, m = no_hscroll(page)
        run.check("board: no horizontal overflow", ok, m)
        run.check("sidebar hidden, menu button visible", page.get_by_role("button", name="Open menu").is_visible())
        run.shot(page, "mobile_board")
        page.get_by_role("button", name="Open menu").click()
        link = page.get_by_role("link", name="Visit history")
        run.check("navigation reachable via menu", link.is_visible())
        run.shot(page, "mobile_menu")
        link.click()
        page.wait_for_url(re.compile(r"/visits$"), timeout=10000)
        settle(page)
        run.check("menu closes after navigating", page.get_by_role("button", name="Close menu").count() == 0)
        ok, m = no_hscroll(page)
        run.check("visit history: no horizontal overflow", ok, m)
        vid = S.get("bay_visit") or S.get("live_visit")
        if vid:
            page.goto(BASE + f"/visits/{vid}")
            settle(page)
            ok, m = no_hscroll(page)
            run.check("visit detail: no horizontal overflow", ok, m)
            btn = page.get_by_role("button", name="Change status")
            box = btn.bounding_box()
            run.check("'Change status' button visible and inside the viewport", bool(box and box["x"] >= 0 and box["x"] + box["width"] <= 391), box)
            btn.click()
            dlg = page.get_by_role("dialog")
            dbox = dlg.bounding_box()
            run.check("status dialog fits the screen width", bool(dbox and dbox["width"] <= 391), dbox)
            page.keyboard.press("Escape")
            run.shot(page, "mobile_visit")
        else:
            run.not_tested("visit detail on mobile", "no visit id available")
    finally:
        ctx.close()


# ---- 9. session expiry
def t_session_expiry(browser, run: Run) -> None:
    run.test("Session expiry: redirect to login, no loop")
    run.cur["_allow"] = (401,)
    ctx, page = new_page(browser, run, "counter")
    try:
        page.goto(BASE + "/board")
        settle(page)
        ctx.clear_cookies(name="qw_session")
        reqs: list[str] = []
        page.on("request", lambda r: reqs.append(r.url) if "/api/v1/" in r.url else None)
        page.get_by_role("link", name="Visit history").click()  # client-side navigation -> API 401
        try:
            page.wait_for_url(re.compile(r"/login$"), timeout=15000)
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        run.check("redirected to /login after the session cookie is gone", ok, page.url.replace(BASE, ""))
        n0 = len(reqs)
        page.wait_for_timeout(5000)
        run.check("no request loop on the login page (<=2 API calls in 5 s)", len(reqs) - n0 <= 2, len(reqs) - n0)
        run.check("still on /login after 5 s", page.url.endswith("/login"), page.url.replace(BASE, ""))
        run.check("login form usable", page.get_by_role("button", name="Sign in").is_enabled())
        login(page, "counter")
        run.check("can sign in again", "/board" in page.url, page.url.replace(BASE, ""))
        # Deep link with expired session
        ctx.clear_cookies(name="qw_session")
        page.goto(BASE + "/customers")
        settle(page)
        run.check("deep link without session lands on /login", page.url.endswith("/login"), page.url.replace(BASE, ""))
        run.shot(page, "session_expired_login")
    finally:
        ctx.close()


# ---- 11b. not-found routes
def t_not_found(browser, run: Run) -> None:
    run.test("Not-found routes show a message")
    run.cur["_allow"] = (404, 422)
    ctx, page = new_page(browser, run, "owner")
    try:
        for path in ("/visits/999999", "/customers/999999", "/vehicles/999999", "/billing/999999", "/recognition/jobs/999999"):
            page.goto(BASE + path)
            settle(page)
            alert = page.get_by_role("alert")
            txt = alert.first.inner_text() if alert.count() else ""
            run.check(f"{path} shows a not-found message", bool(re.search(r"not found", txt, re.I)), txt[:120] or main_text(page)[:120])
        page.goto(BASE + "/no-such-page")
        settle(page)
        run.check("unknown route redirects to the home page (not blank)", page.url.endswith("/dashboard") and len(main_text(page)) > 20, page.url.replace(BASE, ""))
        page.goto(BASE + "/visits/abc")
        settle(page)
        body = main_text(page)
        run.check("/visits/abc (non-numeric id) shows an error, not a blank page", bool(page.get_by_role("alert").count()) and len(body) > 5, body[:120])
        run.shot(page, "not_found_visit")
    finally:
        ctx.close()


# ---- 10. reconnection after server restart
def t_reconnect(browser, run: Run, srv: Server) -> None:
    run.test("Reconnection: server stop and restart")
    ctx, page = new_page(browser, run, "owner")
    try:
        page.goto(BASE + "/board")
        settle(page)
        run.check("indicator shows Live before outage", bool(wait_text(page, r"\bLive\b", 10, where="header")))
        run.cur["_outage"] = True
        srv.stop()
        off = wait_text(page, r"Offline – retrying", 20, where="header")
        run.check("UI shows 'Offline – retrying' when the server is down", bool(off), off)
        page.wait_for_timeout(3000)
        run.check("board content still rendered during outage (no crash)", page.locator("section[aria-label='Waiting']").count() == 1)
        run.check("no uncaught page errors during outage", not run.cur["page_errors"], run.cur["page_errors"][:3])
        run.shot(page, "reconnect_offline")
        t0 = time.time()
        srv.start()
        run.cur["server_restart_s"] = round(time.time() - t0, 1)
        live = wait_text(page, r"\bLive\b", 60, where="header")
        run.cur["_outage"] = False
        run.check("WebSocket reconnects (indicator back to Live) without reload", bool(live), f"restart {run.cur['server_restart_s']} s")
        run.check("still signed in (not redirected to /login)", "/board" in page.url, page.url.replace(BASE, ""))
        c = api_client("owner")
        key = device_key(c, "CAM-1")
        ingest(key, "KL07EE2468", 0.99, support=4)
        card = page.locator("article").filter(has_text=re.compile(r"KL\s?07\s?EE\s?2468"))
        try:
            card.first.wait_for(state="visible", timeout=15000)
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        run.check("live updates work again after reconnect", ok)
        run.shot(page, "reconnect_live")
    finally:
        run.cur["_outage"] = False
        ctx.close()


def t_favicon(run: Run) -> None:
    run.test("Static assets")
    r = httpx.get(BASE + "/favicon.svg", timeout=10)
    run.check("favicon.svg served (200, image/svg+xml)", r.status_code == 200 and "svg" in r.headers.get("content-type", ""), f"{r.status_code} {r.headers.get('content-type')}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--only", default=None)
    ap.add_argument("--channel", default="msedge")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    data_dir = ROOT / "demo_data" / "browser"
    if data_dir.exists():
        shutil.rmtree(data_dir)
    if SHOTS.exists():
        shutil.rmtree(SHOTS)
    data_dir.mkdir(parents=True)
    srv = Server(data_dir, PORT)
    srv.start()
    run = Run()
    meta: dict = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel=a.channel, headless=not a.headed)
            meta["browser_version"] = browser.version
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
            flows = [
                ("static", lambda: t_favicon(run)),
                ("states", lambda: t_states(browser, run)),
                ("recognition", lambda: t_recognition(browser, run)),
                ("live", lambda: t_live(browser, run)),
                ("review", lambda: t_review(browser, run)),
                ("visit", lambda: t_visit_flow(browser, run)),
                ("customers", lambda: t_customers(browser, run)),
                ("settings", lambda: t_settings_analytics(browser, run)),
                ("bay", lambda: t_bay_privacy(browser, run)),
                ("mobile", lambda: t_mobile(browser, run)),
                ("session", lambda: t_session_expiry(browser, run)),
                ("notfound", lambda: t_not_found(browser, run)),
                ("reconnect", lambda: t_reconnect(browser, run, srv)),
            ]
            for name, fn in flows:
                if a.only and a.only not in (name, "flows"):
                    continue
                try:
                    fn()
                except Exception as exc:  # noqa: BLE001
                    if run.cur is not None:
                        run.cur["error"] = f"{type(exc).__name__}: {exc}"[:500]
                    print("  ERROR", traceback.format_exc(limit=4))
            run.finalize()
            browser.close()
    finally:
        srv.stop()
    for r in run.results:
        r.pop("_allow", None)
    checks = [c for r in run.results for c in r["checks"]]
    summary = {
        "finished_at": datetime.now(IST).isoformat(),
        "browser": a.channel,
        "browser_version": meta.get("browser_version"),
        "passed": sum(c["pass"] is True for c in checks),
        "failed": sum(c["pass"] is False for c in checks),
        "not_tested": sum(c["pass"] is None for c in checks),
        "total": len(checks),
        "console_errors": sum(len(r["console_errors"]) for r in run.results),
        "page_errors": sum(len(r["page_errors"]) for r in run.results),
        "failed_requests": sum(len(r["failed_requests"]) for r in run.results),
        "expected_console (allow-listed status)": sum(len(r.get("expected_console", [])) for r in run.results),
        "aborted_by_navigation": sum(len(r.get("aborted_by_navigation", [])) for r in run.results),
        "expected_during_outage": sum(len(r.get("expected_during_outage", [])) for r in run.results),
        "errors": [r["name"] for r in run.results if r["error"]],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "browser_results.json").write_text(json.dumps({"summary": summary, "tests": run.results}, indent=2), encoding="utf-8")
    print("\nSUMMARY", json.dumps(summary))
    for r in run.results:
        for k in ("console_errors", "page_errors", "failed_requests", "aborted_by_navigation"):
            for x in r[k]:
                print(f"  {r['name']} {k}: {x}")
    return 0 if summary["failed"] == 0 and not summary["errors"] and not summary["page_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
