#!/usr/bin/env bash
# Queen Wash setup for Linux/macOS (Windows: use setup.ps1). No root required.
set -euo pipefail
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
[ -x backend/.venv/bin/python ] || "$PY" -m venv backend/.venv
VPY=backend/.venv/bin/python
"$VPY" -m pip install --upgrade pip -q
DISABLE_SQLALCHEMY_CEXT=1 "$VPY" -m pip install --no-binary sqlalchemy "SQLAlchemy==2.1.10" -q
"$VPY" -m pip install -r backend/requirements-dev.txt
if [ ! -f .env ]; then
  SECRET=$("$VPY" -c "import secrets; print(secrets.token_urlsafe(48))")
  FERNET=$("$VPY" -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
  sed -e "s|^QW_SECRET_KEY=.*|QW_SECRET_KEY=$SECRET|" -e "s|^QW_ENCRYPTION_KEY=.*|QW_ENCRYPTION_KEY=$FERNET|" .env.example > .env
fi
"$VPY" scripts/download_models.py
"$VPY" scripts/fetch_sample_media.py || echo "WARNING: some sample media failed to download; re-run later"
"$VPY" scripts/make_demo_videos.py
if command -v npm >/dev/null; then (cd frontend && npm ci --no-audit --no-fund && npm run build); else echo "npm not found: web app not built"; fi
echo "Done. Start with ./start.sh and open http://127.0.0.1:8000"
