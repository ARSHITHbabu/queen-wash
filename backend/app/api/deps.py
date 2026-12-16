"""Request dependencies: DB session, authentication (cookie or bearer), RBAC, CSRF."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db, get_write_db
from app.core.errors import Forbidden, Unauthorized
from app.domain.enums import Role
from app.models import User, UserSession
from app.services.auth_service import AuthService
from app.services.context import Actor

SESSION_COOKIE = "qw_session"
CSRF_HEADER = "x-requested-with"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

DB = Annotated[Session, Depends(get_db)]  # read-only for GET/HEAD, write session otherwise
WriteDB = Annotated[Session, Depends(get_write_db)]  # GET routes that must write (audited exports)


@dataclass
class Current:
    user: User
    session: UserSession
    actor: Actor

    @property
    def role(self) -> Role:
        return Role(self.user.role)


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def token_from_request(request: Request) -> tuple[str | None, bool]:
    """Return (token, via_cookie). Bearer is for scripts/integrations; the web app uses the cookie."""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip(), False
    return request.cookies.get(SESSION_COOKIE), True


def get_current(request: Request, db: DB) -> Current:
    token, via_cookie = token_from_request(request)
    user, sess = AuthService(db).authenticate(token)
    # CSRF defence for cookie sessions: SameSite=Strict cookie + a custom header that a
    # cross-site form cannot set without a CORS preflight.
    if via_cookie and request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != "queen-wash":
        raise Forbidden("Missing request header X-Requested-With: queen-wash", code="csrf")
    return Current(user, sess, Actor(user.branch_id, user.id, user.name, Role(user.role), client_ip(request)))


CurrentDep = Annotated[Current, Depends(get_current)]


def require(*roles: Role):
    allowed = set(roles)

    def _dep(cur: CurrentDep) -> Current:
        if cur.role not in allowed:
            raise Forbidden("Your role does not allow this action")
        return cur

    return Depends(_dep)


ANY_STAFF = require(Role.OWNER, Role.COUNTER, Role.BAY)
COUNTER_UP = require(Role.OWNER, Role.COUNTER)
OWNER = require(Role.OWNER)

AnyStaff = Annotated[Current, ANY_STAFF]
CounterUp = Annotated[Current, COUNTER_UP]
Owner = Annotated[Current, OWNER]

__all__ = ["DB", "Current", "AnyStaff", "CounterUp", "Owner", "Unauthorized", "SESSION_COOKIE", "client_ip"]
