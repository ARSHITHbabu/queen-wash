"""End-to-end demonstration run (spec scenarios A-K) against a REAL server process.

* Starts `uvicorn app.main:app` on a private port with a fresh data directory
  (default: ./demo_data - never the normal ./data), so the real ANPR models,
  job runner, scheduler, mock WhatsApp provider and SQLite database are all exercised.
* Drives everything through the public HTTP API exactly as the web UI does.
* Records what was OBSERVED (plates read, confidences, statuses) - nothing is assumed.
  Each check compares the observation with the expectation and is reported PASS/FAIL.
* Restarts the server for scenario K (persistence).

Writes docs/evaluation/demo_results.json and docs/evaluation/DEMO_RESULTS.md.

Usage:  backend/.venv/Scripts/python.exe scripts/run_demos.py [--data-dir demo_data] [--port 8010] [--keep]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
MEDIA = ROOT / "sample_media"
OUT = ROOT / "docs" / "evaluation"
H = {"X-Requested-With": "queen-wash"}
IST = timezone(timedelta(hours=5, minutes=30))


class Demo:
    def __init__(self, base: str):
        self.base = base
        self.c: httpx.Client | None = None
        self.results: list[dict[str, Any]] = []
        self.cur: dict[str, Any] | None = None
        self.sources: dict[str, int] = {}

    # ------------------------------------------------------------------ plumbing
    def connect(self) -> None:
        self.c = httpx.Client(base_url=self.base + "/api/v1", headers=H, timeout=120)
        r = self.c.post("/auth/login", json={"login": "owner@queenwash.local", "password": "Owner@2026"})
        r.raise_for_status()
        self.sources = {s["code"]: s["id"] for s in self.get("/sources")}

    def get(self, path: str, **params) -> Any:
        r = self.c.get(path, params={k: v for k, v in params.items() if v is not None})
        if r.status_code >= 400:
            raise RuntimeError(f"GET {path} -> {r.status_code}: {r.text[:300]}")
        return r.json()

    def send(self, method: str, path: str, body: Any = None, ok=(200, 201)) -> Any:
        r = self.c.request(method, path, json=body)
        if r.status_code not in ok:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
        return r.json()

    def scenario(self, key: str, title: str) -> None:
        self.cur = {"key": key, "title": title, "steps": [], "checks": [], "error": None}
        self.results.append(self.cur)
        print(f"\n=== {key}: {title}")

    def note(self, text: str, data: Any = None) -> None:
        self.cur["steps"].append({"note": text, "data": data})
        print(f"  - {text}" + (f": {json.dumps(data, default=str)[:400]}" if data is not None else ""))

    def check(self, what: str, ok: bool, observed: Any = None) -> bool:
        self.cur["checks"].append({"check": what, "pass": bool(ok), "observed": observed})
        print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  (observed: {observed})" if observed is not None else ""))
        return ok

    def upload(self, rel: str, *, mode: str, source: str | None = None, at: datetime | None = None, fps: float | None = None) -> dict:
        data = {"mode": mode}
        if source:
            data["source_id"] = str(self.sources[source])
        if at:
            data["recorded_at"] = at.isoformat()
        if fps:
            data["sample_fps"] = str(fps)
        path = MEDIA / rel
        with path.open("rb") as fh:
            r = self.c.post("/recognition/jobs", data=data, files={"file": (path.name, fh)})
        if r.status_code != 201:
            raise RuntimeError(f"upload {rel} -> {r.status_code}: {r.text[:300]}")
        job_id = r.json()["id"]
        t0 = time.time()
        while True:
            job = self.get(f"/recognition/jobs/{job_id}")
            if job["status"] in ("COMPLETED", "FAILED", "CANCELLED"):
                break
            if time.time() - t0 > 900:
                raise RuntimeError(f"job {job_id} did not finish")
            time.sleep(1)
        job["_wall_seconds"] = round(time.time() - t0, 1)
        return job

    def visits(self, plate: str | None = None, **kw) -> list[dict]:
        return self.get("/visits", q=plate, limit=200, **kw)["items"]

    def open_visit(self, plate: str) -> dict | None:
        for v in self.visits(plate):
            if v.get("plate_canonical") == plate and v["status"] not in ("DELIVERED", "CANCELLED"):
                return v
        return None


def det_summary(job: dict) -> list[dict]:
    out = []
    for d in (job.get("summary") or {}).get("detections", []):
        pa = d.get("plate_analysis") or {}
        out.append({
            "vehicle": (d.get("vehicle") or {}).get("class") if isinstance(d.get("vehicle"), dict) else d.get("vehicle"),
            "plate_found": bool(d.get("plate")),
            "read": pa.get("canonical") or ((d.get("ocr") or {}).get("text") if isinstance(d.get("ocr"), dict) else None),
            "confidence": (d.get("ocr") or {}).get("confidence") if isinstance(d.get("ocr"), dict) else None,
            "plate_det_conf": (d.get("plate") or {}).get("confidence") if isinstance(d.get("plate"), dict) else None,
            "support": d.get("support"),
            "accepted": d.get("accepted"),
            "not_accepted_reason": d.get("not_accepted_reason"),
        })
    return out


def ev_summary(job: dict) -> list[dict]:
    return [
        {k: e.get(k) for k in ("plate_canonical", "ocr_confidence", "plate_detection_confidence", "support", "agreement", "observations", "processing_status", "outcome", "visit_id")}
        for e in job.get("events", [])
    ]


# ---------------------------------------------------------------------- scenarios
def run_all(d: Demo, restart) -> None:
    now = datetime.now(IST).replace(microsecond=0)
    t = lambda minutes: now - timedelta(minutes=minutes)  # noqa: E731  minutes before "now"

    # A ---------------------------------------------------------------------------
    d.scenario("A", "Single image recognition (recognition-only, no visit changes)")
    before = len(d.visits())
    job = d.upload("images/kl_car_pink_patrol_kollam.jpg", mode="RECOGNITION_ONLY")
    dets = det_summary(job)
    d.note("job", {"status": job["status"], "seconds": job["_wall_seconds"], "timings_ms": (job.get("summary") or {}).get("timings_ms")})
    d.note("detections", dets)
    d.check("job completed", job["status"] == "COMPLETED", job["status"])
    d.check("label KL01BY8401 read and accepted", any(x["read"] == "KL01BY8401" and x["accepted"] for x in dets), [x["read"] for x in dets])
    d.check("confidence comes from the models (numeric)", all(isinstance(x["confidence"], (int, float)) for x in dets if x["read"]))
    d.check("recognition-only did not create visits", len(d.visits()) == before, len(d.visits()) - before)

    # B ---------------------------------------------------------------------------
    d.scenario("B", "Multiple vehicles in one image")
    for rel, labels in (("images/wb_ambassador_and_bus.jpg", ["WB04C3337", "WB513398"]), ("images/tn_taxi_parking_two_cars.jpg", ["TN59AQ1515"])):
        job = d.upload(rel, mode="RECOGNITION_ONLY")
        s = job.get("summary") or {}
        dets = det_summary(job)
        d.note(rel, {"vehicles": s.get("vehicles"), "plates": s.get("plates"), "plates_accepted": s.get("plates_accepted"), "detections": dets})
        d.check(f"{rel}: more than one vehicle detected", (s.get("vehicles") or 0) >= 2, s.get("vehicles"))
        read = {x["read"] for x in dets if x["accepted"]}
        d.check(f"{rel}: accepted reads are only labelled plates (no invented plates)", read <= set(labels), sorted(read))
        d.note(f"{rel}: labelled plates recognised", sorted(read & set(labels)))

    # C ---------------------------------------------------------------------------
    d.scenario("C", "Video tracking and de-duplication (CAM-1 entry, operational)")
    job = d.upload("demo_videos/two_vehicles_in_sequence.webm", mode="OPERATIONAL", source="CAM-1", at=t(180))
    s = job.get("summary") or {}
    d.note("job", {"status": job["status"], "frames_processed": s.get("frames_processed"), "tracks": len(s.get("tracks") or []),
                   "stats": s.get("stats"), "seconds": job["_wall_seconds"], "frame_read_count": job.get("frame_read_count")})
    d.note("events", ev_summary(job))
    applied = [e for e in job["events"] if e["processing_status"] == "APPLIED"]
    plates = sorted({e["plate_canonical"] for e in applied if e["plate_canonical"]})
    d.check("one event per vehicle despite many frames", len(job["events"]) <= 2 and len(applied) == 2, {"events": len(job["events"]), "reads": job.get("frame_read_count")})
    d.check("both labelled plates recognised", plates == ["KL07AA8514", "TS02EH8889"], plates)
    rerun = d.upload("demo_videos/two_vehicles_in_sequence.webm", mode="OPERATIONAL", source="CAM-1", at=t(178))
    d.note("same clip uploaded again 2 min later", ev_summary(rerun))
    n_open = len([v for v in d.visits() if v.get("plate_canonical") in ("KL07AA8514", "TS02EH8889") and v["status"] == "ARRIVED"])
    d.check("re-upload did not create duplicate visits", n_open == 2, n_open)

    # D ---------------------------------------------------------------------------
    d.scenario("D", "New customer registration from an unknown-plate visit")
    v = d.open_visit("KL07AA8514")
    d.check("visit for KL07AA8514 has no customer yet", v is not None and v.get("customer_id") is None, v and v.get("customer_id"))
    reg = d.send("POST", "/registrations", {"phone": "+919800012345", "name": "Demo Customer A (synthetic)", "whatsapp_consent": True,
                                             "plate": "KL07AA8514", "vehicle_type": "AUTO"})
    d.note("registered", {"customer_id": reg["customer"]["id"], "created": reg["customer_created"]})
    v = d.open_visit("KL07AA8514")
    d.check("open visit linked to the new customer", v["customer_id"] == reg["customer"]["id"], v["customer_id"])
    reg2 = d.send("POST", "/registrations", {"phone": "+919800000000", "name": "Demo Customer B (synthetic, mock-fail number)",
                                              "whatsapp_consent": True, "plate": "TS02EH8889", "vehicle_type": "CAR"})
    d.note("second customer (phone ends 0000 -> mock provider simulates a failure)", {"customer_id": reg2["customer"]["id"]})

    # F (first half) + G ----------------------------------------------------------
    d.scenario("F", "Full lifecycle via virtual cameras CAM-1 -> CAM-2 -> CAM-2B -> CAM-3, billing, delivery")
    for cam, mins, exp in (("CAM-2", 160, ("WASH_STARTED", "BAY_1")), ("CAM-2B", 145, ("WASH_STARTED", "BAY_2"))):
        job = d.upload("demo_videos/single_auto_KL07AA8514.webm", mode="OPERATIONAL", source=cam, at=t(mins))
        v = d.open_visit("KL07AA8514")
        d.note(f"{cam}", {"events": ev_summary(job), "visit": {"status": v["status"], "location": v["location"]}})
        d.check(f"{cam} moved KL07AA8514 to {exp}", (v["status"], v["location"]) == exp, (v["status"], v["location"]))

    d.scenario("G", "Several vehicles active at different stages")
    job = d.upload("demo_videos/single_car_TN09AV1872.webm", mode="OPERATIONAL", source="CAM-1", at=t(150))
    d.note("TN09AV1872 at CAM-1", ev_summary(job))
    job = d.upload("demo_videos/single_car_TN09AV1872.webm", mode="OPERATIONAL", source="CAM-2", at=t(140))
    d.note("TN09AV1872 at CAM-2", ev_summary(job))
    board = d.get("/visits/board")
    d.note("live board (open visits)", [(x.get("plate_display") or x.get("visit_no"), x["status"], x["location"]) for x in board["items"]])
    locs = {}
    for p in ("KL07AA8514", "TS02EH8889", "TN09AV1872"):
        v = d.open_visit(p)
        locs[p] = v and v["location"]
    d.check("three vehicles open at three different locations", len({x for x in locs.values() if x}) == 3, locs)

    d.scenario("F2", "Lifecycle continued: wash complete, ready, bill, pay, deliver")
    job = d.upload("demo_videos/single_auto_KL07AA8514.webm", mode="OPERATIONAL", source="CAM-3", at=t(120))
    v = d.open_visit("KL07AA8514")
    d.note("CAM-3", {"events": ev_summary(job), "visit": {"status": v["status"], "location": v["location"]}})
    d.check("CAM-3 completed the wash; ready delay 0 -> READY_FOR_PICKUP", v["status"] == "READY_FOR_PICKUP", v["status"])
    draft = d.get(f"/visits/{v['id']}/bill-draft")
    bill = d.send("POST", "/bills", {"visit_id": v["id"], "lines": draft.get("lines")})
    d.note("bill", {"bill_no": bill["bill_no"], "total_paise": bill["total_paise"], "lines": [(l["kind"], l["description"], l["unit_paise"]) for l in bill["lines"]]})
    r = d.c.post(f"/visits/{v['id']}/status", json={"status": "DELIVERED"})
    d.check("delivery refused while bill unpaid", r.status_code in (409, 422), r.status_code)
    paid = d.send("POST", f"/bills/{bill['id']}/pay", {"payment_mode": "UPI"})
    d.check("bill paid", paid["status"] == "PAID", paid["status"])
    out = d.send("POST", f"/visits/{v['id']}/status", {"status": "DELIVERED"})
    d.check("visit delivered", out["status"] == "DELIVERED", out["status"])
    detail = d.get(f"/visits/{v['id']}")
    d.note("timeline", [(i.get("kind"), i.get("from"), i.get("to"), i.get("at"), i.get("source")) for i in detail.get("timeline", [])][:25])

    # I ---------------------------------------------------------------------------
    d.scenario("I", "WhatsApp notification (SIMULATED provider)")
    time.sleep(4)  # outbox is dispatched by the scheduler
    notes = d.get("/notifications", visit_id=v["id"])
    items = notes["items"] if isinstance(notes, dict) else notes
    d.note("messages for KL07AA8514 visit", [(n["template_code"], n["status"], n.get("delivery_label"), n.get("to_phone")) for n in items])
    d.check("READY message created for consenting customer", any(n["template_code"] == "READY" for n in items), [n["template_code"] for n in items])
    d.check("every message labelled SIMULATED", all("SIMULATED" in (n.get("delivery_label") or "") for n in items), [n.get("delivery_label") for n in items])
    provider = notes.get("provider") if isinstance(notes, dict) else None
    d.note("provider", provider)
    # failing number
    for cam, mins in (("CAM-2", 130), ("CAM-3", 110)):
        d.upload("images/ts_honda_jazz.jpg", mode="OPERATIONAL", source=cam, at=t(mins))
    v2 = d.open_visit("TS02EH8889")
    d.note("TS02EH8889 visit", v2 and {"status": v2["status"], "location": v2["location"]})
    time.sleep(4)
    if v2:
        items2 = d.get("/notifications", visit_id=v2["id"])
        items2 = items2["items"] if isinstance(items2, dict) else items2
        d.note("messages for TS02EH8889 (number ends 0000)", [{k: n.get(k) for k in ("template_code", "status", "delivery_label", "attempts", "max_attempts", "error", "next_attempt_at")} for n in items2])
        d.check("simulated failure is recorded (error + retry scheduled or FAILED), never shown as delivered",
                bool(items2) and all(n["status"] not in ("DELIVERED", "READ", "SENT") and n.get("attempts", 0) >= 1 and n.get("error") for n in items2),
                [(n["status"], n.get("attempts"), n.get("error")) for n in items2])

    # H ---------------------------------------------------------------------------
    d.scenario("H", "Unreadable / partial plate -> manual review (no invented plate)")
    job = d.upload("images/kl_car_two_line_old.jpg", mode="OPERATIONAL", source="CAM-1", at=t(100))
    d.note("detections (label KL11K432)", det_summary(job))
    d.note("events", ev_summary(job))
    vids = [e["visit_id"] for e in job["events"] if e.get("visit_id")]
    vis = d.get(f"/visits/{vids[0]}") if vids else None
    d.check("visit flagged for review", bool(vis and vis["needs_review"]), vis and {"needs_review": vis["needs_review"], "plate": vis.get("plate_canonical"), "flags": vis.get("flags")})
    d.check("system did not assign the full label it could not read", not vis or vis.get("plate_canonical") != "KL11K432", vis and vis.get("plate_canonical"))
    items = d.get("/review", status="OPEN")
    items = items["items"] if isinstance(items, dict) else items
    mine = [i for i in items if vis and i.get("visit_id") == vis["id"]]
    d.check("review item opened", bool(mine), len(mine))
    if mine:
        res = d.send("POST", f"/review/{mine[0]['id']}/confirm-plate", {"plate": "KL11K432", "reason": "Read from snapshot by staff"})
        d.note("staff confirmed plate", {"status": res.get("status")})
        vis = d.get(f"/visits/{vis['id']}")
        d.check("visit now carries staff-confirmed plate and is cleared", vis["plate_canonical"] == "KL11K432" and not vis["needs_review"], (vis["plate_canonical"], vis["needs_review"]))

    # E ---------------------------------------------------------------------------
    d.scenario("E", "Returning customer recognised on a later visit")
    job = d.upload("images/kl_auto_two_line.jpg", mode="OPERATIONAL", source="CAM-1", at=t(30))
    d.note("events", ev_summary(job))
    v = d.open_visit("KL07AA8514")
    d.check("new visit opened for KL07AA8514", v is not None, v and v["visit_no"])
    if v:
        cust = d.get(f"/customers/{v['customer_id']}") if v.get("customer_id") else None
        d.check("visit linked to the existing customer", bool(cust) and cust["id"] == reg["customer"]["id"], v.get("customer_id"))
        d.note("customer history", cust and {"visit_count": cust.get("visit_count"), "visits": len(cust.get("visits") or [])})

    # J ---------------------------------------------------------------------------
    d.scenario("J", "Manual operation with AI recognition disabled")
    d.send("PUT", "/settings", {"values": {"recognition.enabled": False}})
    r = d.c.post("/recognition/jobs", data={"mode": "OPERATIONAL", "source_id": str(d.sources["CAM-1"])},
                 files={"file": ("x.jpg", (MEDIA / "images/ts_nexon_ev_green.jpg").read_bytes())})
    d.note("upload while AI disabled", {"status_code": r.status_code, "body": r.text[:200]})
    if r.status_code == 201:
        jid = r.json()["id"]
        for _ in range(60):
            j = d.get(f"/recognition/jobs/{jid}")
            if j["status"] not in ("QUEUED", "RUNNING"):
                break
            time.sleep(1)
        d.check("no inference performed while disabled", j["status"] != "COMPLETED" or not j.get("events"), {"status": j["status"], "error": j.get("error")})
    else:
        d.check("upload refused while disabled", r.status_code >= 400, r.status_code)
    mv = d.send("POST", "/visits", {"plate": "KL45X1234", "vehicle_type": "CAR", "notes": "manual check-in demo"})
    occ = d.get("/bays/occupancy")
    bay1 = next(b for b in occ["bays"] if b["bay"] == "BAY_1")
    d.note("bay occupancy before manual start", {b["bay"]: [occ["visits"][str(i)]["plate_display"] for i in b["occupants"]] for b in occ["bays"]})
    if not bay1["free"]:
        # Bay capacity is enforced (default 1): starting another wash in an occupied Bay 1 is refused, not double-booked.
        r = d.send("POST", f"/visits/{mv['id']}/status", {"status": "WASH_STARTED"}, ok=(409,))
        d.check("start refused while Bay 1 is occupied (no double booking)", r.get("code") == "bay_occupied", r.get("code"))
        for vid in bay1["occupants"]:  # operator finishes the vehicle that is in Bay 1
            d.send("POST", f"/visits/{vid}/status", {"status": "WASH_COMPLETED"})
    for st in ("WASH_STARTED", "WASH_COMPLETED"):
        mv = d.send("POST", f"/visits/{mv['id']}/status", {"status": st})
    d.check("manual visit progresses without AI", mv["status"] in ("WASH_COMPLETED", "READY_FOR_PICKUP"), mv["status"])
    ev = d.send("POST", "/recognition/manual-event", {"source_id": d.sources["CAM-1"], "plate": "KL46Y5678", "vehicle_type": "BIKE"}, ok=(200, 201, 422))
    d.note("manual detection at CAM-1", {k: ev.get(k) for k in ("processing_status", "outcome", "visit_id", "title")} if isinstance(ev, dict) else ev)
    d.send("PUT", "/settings", {"values": {"recognition.enabled": True}})
    d.note("AI re-enabled")

    # K ---------------------------------------------------------------------------
    d.scenario("K", "Persistence across a server restart")
    snapshot = {"visits": d.get("/visits", limit=1)["total"], "customers": len(d.get("/customers", limit=200)["items"] if isinstance(d.get("/customers", limit=200), dict) else d.get("/customers", limit=200)),
                "bills": d.get("/bills", limit=1)["total"]}
    d.note("before restart", snapshot)
    restart()
    d.connect()
    after = {"visits": d.get("/visits", limit=1)["total"], "customers": len(d.get("/customers", limit=200)["items"] if isinstance(d.get("/customers", limit=200), dict) else d.get("/customers", limit=200)),
             "bills": d.get("/bills", limit=1)["total"]}
    d.note("after restart", after)
    d.check("all records still present", snapshot == after, after)
    d.check("delivered visit still DELIVERED", any(x["status"] == "DELIVERED" for x in d.visits("KL07AA8514")))


# ---------------------------------------------------------------------- server
class Server:
    def __init__(self, data_dir: Path, port: int):
        self.data_dir, self.port, self.proc = data_dir, port, None
        self.log = data_dir.parent / f"{data_dir.name}_server.log"

    def start(self) -> None:
        env = os.environ | {"QW_DATA_DIR": str(self.data_dir), "QW_ENVIRONMENT": "development", "QW_NOTIFICATION_PROVIDER": "mock",
                            "QW_SCHEDULER_INTERVAL_SECONDS": "1"}
        py = BACKEND / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        logf = self.log.open("ab")
        self.proc = subprocess.Popen([str(py), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
                                     cwd=BACKEND, env=env, stdout=logf, stderr=subprocess.STDOUT)
        for _ in range(120):
            try:
                if httpx.get(f"http://127.0.0.1:{self.port}/api/v1/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            if self.proc.poll() is not None:
                raise RuntimeError(f"server exited; see {self.log}")
            time.sleep(1)
        raise RuntimeError("server did not start")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(20)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def write_reports(results: list[dict], meta: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "demo_results.json").write_text(json.dumps({"meta": meta, "scenarios": results}, indent=2, default=str), encoding="utf-8")
    lines = ["# Demonstration run (scenarios A-K)", "",
             f"Generated by `scripts/run_demos.py` on {meta['finished_at']} against a real server process "
             f"(real ANPR models on CPU, SQLite, mock WhatsApp provider). Every value below was observed, not assumed.", "",
             "Inputs: openly licensed photos from `sample_media/images` and SYNTHETIC clips from `sample_media/demo_videos` "
             "(animated stills, not CCTV footage). Phone numbers are synthetic. WhatsApp delivery is SIMULATED.", "",
             f"**Checks passed: {meta['passed']}/{meta['total']}**", ""]
    for s in results:
        n_ok = sum(c["pass"] for c in s["checks"])
        lines += [f"## {s['key']}. {s['title']}  ({n_ok}/{len(s['checks'])})", ""]
        if s["error"]:
            lines += [f"**Error:** `{s['error']}`", ""]
        for c in s["checks"]:
            obs = f" — observed `{json.dumps(c['observed'], default=str)[:200]}`" if c["observed"] is not None else ""
            lines.append(f"- {'PASS' if c['pass'] else '**FAIL**'}: {c['check']}{obs}")
        if s["steps"]:
            lines += ["", "<details><summary>Observations</summary>", ""]
            for st in s["steps"]:
                data = f"\n\n  ```json\n  {json.dumps(st['data'], default=str)[:1500]}\n  ```" if st["data"] is not None else ""
                lines.append(f"- {st['note']}{data}")
            lines += ["", "</details>"]
        lines.append("")
    (OUT / "DEMO_RESULTS.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(ROOT / "demo_data"))
    ap.add_argument("--port", type=int, default=8010)
    ap.add_argument("--keep", action="store_true", help="keep an existing demo data dir instead of starting fresh")
    a = ap.parse_args()
    data_dir = Path(a.data_dir).resolve()
    if data_dir == (ROOT / "data").resolve():
        print("Refusing to run demos against the normal ./data directory.")
        return 2
    if data_dir.exists() and not a.keep:
        shutil.rmtree(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    srv = Server(data_dir, a.port)
    d = Demo(f"http://127.0.0.1:{a.port}")
    started = datetime.now(IST)
    srv.start()

    def restart():
        srv.stop()
        srv.start()

    try:
        d.connect()
        try:
            run_all(d, restart)
        except Exception as exc:  # record, keep the partial report
            if d.cur:
                d.cur["error"] = repr(exc)
            print("ERROR:", exc)
    finally:
        srv.stop()
    checks = [c for s in d.results for c in s["checks"]]
    meta = {"started_at": started.isoformat(), "finished_at": datetime.now(IST).isoformat(), "data_dir": str(data_dir),
            "passed": sum(c["pass"] for c in checks), "total": len(checks), "python": sys.version.split()[0]}
    write_reports(d.results, meta)
    print(f"\nChecks passed {meta['passed']}/{meta['total']}. Report: {OUT / 'DEMO_RESULTS.md'}")
    return 0 if meta["passed"] == meta["total"] and not any(s["error"] for s in d.results) else 1


if __name__ == "__main__":
    sys.exit(main())
