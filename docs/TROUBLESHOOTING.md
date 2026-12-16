# Troubleshooting

Audience: whoever installs or runs Queen Wash on a Windows PC.

| Symptom | Cause | Fix |
|---|---|---|
| `setup.ps1 cannot be loaded because running scripts is disabled` | PowerShell execution policy | Run `powershell -ExecutionPolicy Bypass -File .\setup.ps1` (affects only that run). |
| `Python 3.11+ not found` | Python missing or not on PATH | Install Python 3.12 from python.org (tick "Add to PATH") or the Microsoft Store, open a new terminal. |
| `DLL load failed ... An Application Control policy has blocked this file` mentioning SQLAlchemy | Windows Smart App Control blocks compiled `.pyd` files | `setup.ps1` already installs SQLAlchemy without C extensions. If you installed packages manually: `$env:DISABLE_SQLALCHEMY_CEXT=1; backend\.venv\Scripts\python -m pip install --force-reinstall --no-binary sqlalchemy SQLAlchemy==2.1.10` |
| Python crashes silently when importing onnxruntime, or `msvcp140.dll` errors | Old Visual C++ runtime on the PC | The `msvc-runtime` package (installed by setup) provides newer DLLs inside the venv, and the app loads them first. Re-run `setup.ps1`. No system install is needed. |
| `SHA-256 mismatch` during model download | A model file changed upstream or the download was corrupted | Delete the named file under `models\` and re-run `setup.ps1`. If it persists, the upstream file really changed: review it before updating `PINNED_SHA256` in `scripts\download_models.py`. |
| AI Recognition page says models are not ready | Models not downloaded, or `QW_VISION_ENABLED=false` | Run `backend\.venv\Scripts\python.exe scripts\download_models.py`; check System Health → AI models. |
| Upload rejected with "AI recognition is disabled" (HTTP 409) | Settings → Recognition → enabled is off | Turn it back on. Manual check-in, bay buttons and billing keep working while it is off. |
| Upload in *Operational* mode rejected: needs a source | Operational uploads must say which detection point captured them | Pick a source (e.g. CAM-1 entry). Use *Recognition only* to just test the models. |
| Plate read correctly but visit still goes to review | Acceptance policy: needs confidence ≥ 0.85, agreement ≥ 0.6 and either two independent reads or confidence ≥ 0.97 | Expected for single uncorroborated reads; the job page shows the exact reason. Thresholds are in Settings → Recognition. |
| Web page shows "Not Found" at http://127.0.0.1:8000 | Web app not built | Run `setup.ps1` with Node.js installed (or `cd frontend; npm ci; npm run build`). |
| Live indicator shows "Offline – retrying" | WebSocket blocked or server restarted | Refresh; check the server window for errors. Behind a proxy, make sure WebSocket upgrade is allowed. |
| Tablet on Wi-Fi cannot connect | Server bound to 127.0.0.1 | Start with `.\start.ps1 -Lan` and allow the port in Windows Firewall (private network only). |
| `database is locked` errors | Another process (e.g. a DB browser) holds a write lock | Close other tools using `data\queen_wash.db`. The app itself serialises writes. |
| Login says the account is locked | 5 failed attempts | Wait 15 minutes (configurable), or the owner resets the password in Settings → Staff accounts. |
| Annotated video does not play | Very old browser without WebM/VP8 | Use a current Chrome, Edge or Firefox. |
| `RuntimeWarning: Mean of empty slice` in the server log | Comes from inside the OCR stack on some crops | Harmless so far; tracked in KNOWN_LIMITATIONS.md. |
| Start in production fails with configuration problems | `QW_ENVIRONMENT=production` requires `QW_SECRET_KEY`, `QW_ENCRYPTION_KEY`, `QW_COOKIE_SECURE=true` | Set them (DEPLOYMENT.md). |
| Changed `QW_ENCRYPTION_KEY` and camera sources no longer start | Stored stream URLs were encrypted with the old key | Restore the old key, or re-enter the stream URLs on the Sources page. |

Logs: the server window shows the log; the owner can also see recent entries on System Health → Logs.
