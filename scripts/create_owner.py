"""Create the first OWNER account (needed in production, where development accounts are never created).

Runs the database migrations and the normal bootstrap (branch, prices, templates, virtual sources)
without development users, then creates the owner. The password is read interactively and never
echoed or written to logs.

Usage (from the project root):
  backend\\.venv\\Scripts\\python.exe scripts\\create_owner.py --email owner@example.in --name "Owner Name"
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--email", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--password-stdin", action="store_true", help="read the password from the first line of stdin (automation)")
    a = ap.parse_args()

    from app.bootstrap import bootstrap, ensure_owner
    from app.core.db import dispose_engine, init_engine, session_scope
    from app.core.security import validate_password_strength
    from app.main import migrate_database
    from app.models import User
    from sqlalchemy import select

    pw = sys.stdin.readline().rstrip("\r\n") if a.password_stdin else getpass.getpass("New owner password: ")
    problems = validate_password_strength(pw)
    if len(pw) < 12:
        problems.append("at least 12 characters for an owner account")
    if problems:
        print("Password needs " + " and ".join(problems))
        return 2
    if not a.password_stdin and getpass.getpass("Repeat password: ") != pw:
        print("Passwords do not match")
        return 2

    init_engine()
    migrate_database()
    try:
        with session_scope() as db:
            branch = bootstrap(db, with_dev_users=False)
            existed = db.scalar(select(User.id).where(User.email == a.email.lower())) is not None
            ensure_owner(db, branch.id, a.name, a.email, pw)
        print(f"Owner account ready: {a.email}" + (" (already existed - password NOT changed)" if existed else ""))
    finally:
        dispose_engine()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
