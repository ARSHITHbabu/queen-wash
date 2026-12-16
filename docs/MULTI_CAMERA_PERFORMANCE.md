# Multi-camera performance

* **Measured:** 2026-12-16 with `scripts/bench_streams.py`. Results: [evaluation/stream_benchmark.json](evaluation/stream_benchmark.json).
* **Machine:** Intel i7-1165G7 laptop (4 cores / 8 threads, 12–28 W configurable TDP, power-managed), 31.7 GB RAM, Windows 11, onnxruntime 1.32 CPU, 4 intra-op threads per session.
* **Background load:** other applications (editor, browsers) were open but idle. Treat the numbers as indicative for this class of CPU, not as a specification.

## 1. What was measured

* **Streams:** N simultaneous streams, each a thread doing what a live camera worker does:
  1. decode;
  2. sample at 5 fps;
  3. run the full pipeline (YOLOX-S vehicle detection → **tinylens-small** plate detection → OCR ensemble);
  4. update the tracker.
* **Pacing:** streams process frames as fast as the CPU allows for 40 s each. The result is the **sustainable analysed frames per second**.
* **Videos:**
  * **traffic:** `kochi_traffic_cc0.webm`. Busy road, many vehicles, plates too small to read, so OCR runs rarely. This is a lower bound on OCR cost.
  * **plates720p:** a 720p slideshow of 60 Bapatla phone photos (CC BY 4.0), with a readable plate in almost every frame, so OCR runs on most frames. This is an upper bound on OCR cost.
* **Modes:**
  * **locked:** the application's behaviour. One shared model set and one global inference lock, so streams take turns.
  * **parallel:** no global lock. Streams run inference concurrently on the shared sessions.

## 2. Results

| Video | Mode | Streams | Total analysed fps | Per-stream fps (min) | Frame latency median / p95 (ms) | System CPU % | Peak RSS (MB) |
|---|---|---|---|---|---|---|---|
| traffic | locked | 1 | 2.03 | 2.03 | 402 / 548 | 70 | 658 |
| traffic | locked | 2 | 2.36 | 1.18 | 660 / 869 | 90 | 1017 |
| traffic | locked | 3 | 2.42 | 0.79 | 1062 / 1314 | 94 | 1133 |
| traffic | locked | 4 | 2.54 | 0.64 | 1395 / 1578 | 91 | 1386 |
| traffic | locked | 6 | 2.64 | 0.42 | 2100 / 2257 | 89 | 1873 |
| traffic | parallel | 1 | 1.93 | 1.93 | 394 / 602 | 72 | 728 |
| traffic | parallel | 2 | 2.77 | 1.37 | 550 / 797 | 88 | 1055 |
| traffic | parallel | 3 | 2.92 | 0.97 | 784 / 998 | 99 | 1517 |
| traffic | parallel | 4 | 3.28 | 0.80 | 986 / 1232 | 100 | 1629 |
| traffic | parallel | 6 | 3.44 | 0.56 | 1421 / 1744 | 100 | 2240 |
| plates720p | locked | 1 | 1.48 | 1.48 | 456 / 1441 | 82 | 522 |
| plates720p | locked | 2 | 1.60 | 0.80 | 864 / 3253 | 81 | 525 |
| plates720p | locked | 4 | 1.45 | 0.36 | 1547 / 6506 | 81 | 576 |
| plates720p | locked | 6 | 1.36 | 0.21 | 1949 / 9835 | 80 | 610 |
| plates720p | parallel | 1 | 1.51 | 1.51 | 439 / 1240 | 80 | 573 |
| plates720p | parallel | 2 | 2.13 | 1.03 | 663 / 2551 | 97 | 732 |
| plates720p | parallel | 4 | 1.69 | 0.42 | 1683 / 5268 | 100 | 1202 |
| plates720p | parallel | 6 | 1.79 | 0.29 | 1755 / 7769 | 100 | 1597 |

* Model load: about 1.4 s.
* Resident memory after loading: about 170 MB.

## 3. Interpretation

1. **The CPU is the limit, and it is reached with one camera.** This laptop sustains about 2 analysed frames/s on one stream and **about 2.5–3.4 frames/s in total, however many streams there are**. Adding cameras divides the same budget.
   * **The 5 fps per-camera target is not met even for one camera.** TRACKING_EVALUATION.md shows that 5 fps matters for stop-and-go queues.
   * With 4 cameras, each gets about 0.6–0.8 frames/s in busy conditions.
2. **Removing the global lock helps modestly.**
   * The gain is +17 % to +30 % total throughput with 2–6 streams on traffic, and +12 % to +33 % on the plate-heavy video.
   * The cost is 100 % CPU and up to 2.2 GB RSS.
   * One stream is no faster.
   * **Not adopted.** The gain is small, CPU saturation would starve the web server and database, and thread-safety of every OCR component under concurrent use has not been verified (the benchmark only showed it did not crash). Verdict: OPTIMISE, RESEARCH REQUIRED.
3. **Plate-heavy frames are the expensive case.** OCR runs two engines, each on the original and a low-light-enhanced crop. When several plates are visible, frame time and its p95 grow sharply: up to about 10 s at p95 with 6 streams locked.
4. **Busy scenes do not represent a wash.** A wash-bay camera sees one vehicle at a time, and often nothing. **Motion gating** (added in this audit; default on) analyses only frames with motion or an active vehicle track, plus one keepalive frame every 2 s.
   * **Busy footage:** measured on two moving-traffic videos, it skipped nothing and produced identical results.
   * **Empty bay:** it reduces analysis from 5 frames/s to 0.5 frames/s per camera.
   * **The real saving is unmeasured.** It depends on the site's idle time, so measure it on site.

## 4. Practical capacity on this class of CPU (estimate, not a guarantee)

| Cameras | Expected behaviour with motion gating |
|---|---|
| 1–2 | Workable. Each camera gets about 1–2 analysed frames/s while vehicles move. Vehicles are tracked but with more ID switches in queues than at 5 fps. |
| 3–4 | Only if vehicles rarely move in front of several cameras at once. When they do, each camera drops below 1 analysed frame/s and plates may be missed on fast passes. |
| 6 | **Not recommended** on this CPU. |

See HARDWARE_REQUIREMENTS.md for sizing and the options to go beyond this.

## 5. Not measured (research required)

* INT8-quantised models, and the OpenVINO execution provider on the Iris Xe iGPU.
* A desktop CPU with more cores.
* Using camera sub-streams for detection.
* YOLOX-tiny for vehicles.
* Skipping the low-light second OCR pass when the first pass is confident.

Each of these is a plausible 1.5–4× gain according to the published material, but **none is claimed** until measured.
