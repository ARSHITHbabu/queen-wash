# Hardware requirements

* **Basis:** measurements in MULTI_CAMERA_PERFORMANCE.md and BENCHMARK_RESULTS.md (Intel i7-1165G7 laptop, 2026-12-16).
* **Estimates:** anything not measured on that machine is labelled as an estimate.

## 1. Measured reference point

| Item | Measured on i7-1165G7 (4C/8T, laptop) |
|---|---|
| Model load | about 1.4–2.4 s |
| Resident memory | about 170 MB idle with models loaded. 0.5–1.9 GB with 1–6 streams (locked mode). |
| Single image (9 MP phone photo) | median 1.5–1.8 s, p95 4–5 s |
| Live analysis capacity | **about 2 analysed frames/s for one camera; about 2.5–3.4 frames/s in total across all cameras** |
| Disk | Application + venv about 1.5 GB; models about 125 MB. Media grows with retention settings. |

## 2. Recommended configurations

| Site | Recommendation | Status |
|---|---|---|
| **Uploads and manual entry only**, or 1–2 cameras with motion gating | A PC equivalent to the reference laptop: 4 cores / 8 threads at 2020 laptop class or better, 16 GB RAM, SSD, Windows 10/11 64-bit | **Measured** (reference machine) |
| **3–4 cameras** at the PRD's intent (reliable reads at bay entry and exit) | A desktop CPU with **≥ 8 performance cores**, 16–32 GB RAM, SSD. Use camera sub-streams for detection. Set queue cameras to 5 fps sampling where the budget allows. | **Estimate.** It must be confirmed by running `scripts/bench_streams.py` on the candidate PC before purchase. |
| **6 cameras** | One of: (a) two analysis PCs. The second posts events to the main server through the existing ingest API with a device key; no new software is needed. (b) ANPR cameras at entry and exit (on-camera recognition posting to the ingest API). (c) An Intel iGPU/NPU with the OpenVINO execution provider, **after** it is benchmarked. | (a) supported by the code but **not tested with real devices**. (b) and (c) **not tested**. |

**Rule of thumb, to be verified on site:** plan for about 2 analysed frames/s per 4 modern CPU cores with the current pipeline. Each camera needs about 2–5 analysed frames/s while a vehicle is moving in front of it.

## 3. Cameras (for recognition quality, not compute)

* A plate at least about 25 px tall (two-line plates: each line) at the read point. Frontal or rear view within about 30°.
* IR illumination for night. Shutter fast enough to avoid motion blur at walking speed.
* An H.264 RTSP main stream plus a lower-resolution sub-stream.
* Mount the bay cameras where foam and water spray do not cover the plate at the read point.
* Detail: DEPLOYMENT.md (camera placement).

## 4. Network and other

* Wired gigabit LAN for cameras and the server. The camera VLAN should be separated from guest Wi-Fi.
* A UPS for the server PC and the switch.
* Internet only for WhatsApp (Cloud API) and updates. Recognition runs fully on site.
* Backup target: an external disk or NAS for the nightly database and media backup.

## 5. What has not been verified

* No real IP camera was connected. Decode cost of real RTSP streams is not measured (benchmark videos were decoded from files).
* No desktop, iGPU or NPU measurements.
* Long-running stability (days) under continuous camera load was not tested.
