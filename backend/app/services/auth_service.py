"""Login, sessions and staff management (ADM-01)."""

from __future__ import annotations

import threading
import time
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import get_settings
from app.core.db import read_session_factory
from app.core.errors import Conflict, Forbidden, NotFound, TooManyRequests, Unauthorized, ValidationFailed
from app.core.security import (
    create_session_token,
    decode_session_token,
    hash_password,
    needs_rehash,
    new_id,
    session_expiry,
    validate_password_strength,
    verify_password,
)
from app.domain.enums import Role
from app.domain.phone import normalise_indian_mobile
from app.models import User, UserSession
from app.services import audit_service
from app.services.context import Actor


_DUMMY: str | None = None


def _dummy_hash() -> str:
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password(new_id())
    return _DUMMY


class _FailedLoginThrottle:
    """Per-IP limit on FAILED sign-ins (sliding window, in memory, single process).

    Stops password spraying across accounts from one device. The per-account lock still exists,
    so a LAN attacker can lock one account (documented residual risk; the owner can unlock)."""

    def __init__(self, max_failures: int = 20, window_seconds: int = 900) -> None:
        self.max, self.window = max_failures, window_seconds
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, ip: str, now: float) -> list[float]:
        xs = [t for t in self._fails.get(ip, []) if now - t < self.window]
        self._fails[ip] = xs
        return xs

    def blocked(self, ip: str) -> bool:
        with self._lock:
            return len(self._prune(ip, time.monotonic())) >= self.max

    def fail(self, ip: str | None) -> None:
        if not ip:
            return
        with self._lock:
            self._prune(ip, time.monotonic()).append(time.monotonic())
            if len(self._fails) > 10_000:  # bound memory under a distributed flood
                self._fails.pop(next(iter(self._fails)))

    def success(self, ip: str | None) -> None:
        if ip:
            with self._lock:
                self._fails.pop(ip, None)

    def reset(self) -> None:
        with self._lock:
            self._fails.clear()


_ip_throttle = _FailedLoginThrottle()


class AuthService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # One message for every failure (unknown login, wrong password, locked, disabled), so the
    # response never confirms that an account exists or that a guessed password was right.
    LOGIN_FAILED = "Incorrect login or password, or the account is temporarily locked. Try again later or ask the owner."

    def login(self, identifier: str, password: str, *, ip: str | None, user_agent: str | None) -> tuple[User, str, UserSession]:
        """Login by email or phone + password. Locks the account after repeated failures.

        The user lookup and the (deliberately slow, memory-hard) Argon2 check run in a read-only
        session that holds no database lock; only the outcome is written, in a short write
        transaction. Before this, every login attempt held SQLite's write lock for the whole
        Argon2 verify, so a burst of logins stalled the scheduler, cameras and staff writes."""
        s = get_settings()
        if ip and _ip_throttle.blocked(ip):
            raise TooManyRequests("Too many failed sign-in attempts from this device. Wait a few minutes and try again.")
        ident = (identifier or "").strip().lower()
        phone = normalise_indian_mobile(ident)
        now = utcnow()
        with read_session_factory()() as rdb:
            found = rdb.execute(
                select(User.id, User.password_hash, User.locked_until, User.active).where(or_(User.email == ident, User.phone == (phone or "~")))
            ).first()
        if found is None:
            verify_password(password, _dummy_hash())  # equalise timing so unknown logins are not detectable
            _ip_throttle.fail(ip)
            raise Unauthorized(self.LOGIN_FAILED)
        uid, pw_hash, locked_until, active = found
        if locked_until and locked_until > now:
            verify_password(password, _dummy_hash())
            _ip_throttle.fail(ip)
            raise Unauthorized(self.LOGIN_FAILED)
        ok = verify_password(password, pw_hash)  # no transaction open here
        user = self.db.get(User, uid)
        if user is None:
            raise Unauthorized(self.LOGIN_FAILED)
        if not ok:
            _ip_throttle.fail(ip)
            user.failed_logins += 1
            if user.failed_logins >= s.login_max_failures:
                user.locked_until = now + timedelta(minutes=s.login_lockout_minutes)
                user.failed_logins = 0
                audit_service.record(self.db, Actor(user.branch_id, user.id, user.name, Role(user.role), ip), "user.locked", "user", user.id)
            self.db.commit()
            raise Unauthorized(self.LOGIN_FAILED)
        if not active or not user.active:
            self.db.rollback()
            raise Unauthorized(self.LOGIN_FAILED)
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
        user.failed_logins, user.locked_until, user.last_login_at = 0, None, now
        sess = UserSession(id=new_id(24), user_id=user.id, expires_at=session_expiry(), ip=ip, user_agent=(user_agent or "")[:255])
        self.db.add(sess)
        audit_service.record(self.db, Actor(user.branch_id, user.id, user.name, Role(user.role), ip), "user.login", "user", user.id)
        self.db.commit()
        _ip_throttle.success(ip)
        return user, create_session_token(user.id, sess.id, sess.expires_at), sess

    def authenticate(self, token: str | None) -> tuple[User, UserSession]:
        if not token:
            raise Unauthorized("Not signed in")
        data = decode_session_token(token)
        if not data:
            raise Unauthorized("Session expired; please sign in again")
        sess = self.db.get(UserSession, data.get("sid"))
        if sess is None or sess.revoked_at is not None or sess.expires_at < utcnow():
            raise Unauthorized("Session expired; please sign in again")
        user = self.db.get(User, int(data["sub"]))
        if user is None or not user.active or user.id != sess.user_id:
            raise Unauthorized("Account not available")
        return user, sess

    def logout(self, session_id: str) -> None:
        sess = self.db.get(UserSession, session_id)
        if sess and sess.revoked_at is None:
            sess.revoked_at = utcnow()
            self.db.commit()

    # -------------------------------------------------------------- staff management
    def list_users(self, branch_id: int) -> list[User]:
        return list(self.db.scalars(select(User).where(User.branch_id == branch_id).order_by(User.role, User.name)))

    def create_user(self, actor: Actor, data: dict[str, Any]) -> User:
        if actor.role != Role.OWNER:
            raise Forbidden("Only the owner can manage staff")
        email = (data.get("email") or "").strip().lower() or None
        phone = normalise_indian_mobile(data.get("phone")) if data.get("phone") else None
        if data.get("phone") and not phone:
            raise ValidationFailed("Enter a valid Indian mobile number")
        if not email and not phone:
            raise ValidationFailed("Provide an email or phone number for login")
        if data.get("role") not in Role.__members__:
            raise ValidationFailed("Unknown role")
        problems = validate_password_strength(data.get("password") or "")
        if problems:
            raise ValidationFailed("Password needs " + " and ".join(problems))
        if email and self.db.scalar(select(User.id).where(User.email == email)):
            raise Conflict("Email already in use")
        if phone and self.db.scalar(select(User.id).where(User.phone == phone)):
            raise Conflict("Phone already in use")
        u = User(branch_id=actor.branch_id, name=data["name"].strip(), email=email, phone=phone, role=data["role"], password_hash=hash_password(data["password"]), active=True)
        self.db.add(u)
        self.db.flush()
        audit_service.record(self.db, actor, "user.create", "user", u.id, new={"name": u.name, "role": u.role, "email": email})
        return u

    def update_user(self, actor: Actor, user_id: int, data: dict[str, Any], *, keep_session_id: str | None = None) -> User:
        """Changing a password revokes every session of that user except `keep_session_id` (the caller's own)."""
        if actor.role != Role.OWNER and actor.user_id != user_id:
            raise Forbidden("Only the owner can manage staff")
        u = self.db.get(User, user_id)
        if not u or u.branch_id != actor.branch_id:
            raise NotFound("User not found")
        old, new = {}, {}
        if actor.role == Role.OWNER:
            for k in ("name", "role", "active"):
                if k in data and data[k] is not None and getattr(u, k) != data[k]:
                    if k == "role" and data[k] not in Role.__members__:
                        raise ValidationFailed("Unknown role")
                    if u.id == actor.user_id and k in ("role", "active"):
                        raise ValidationFailed("You cannot change your own role or disable yourself")
                    old[k], new[k] = getattr(u, k), data[k]
                    setattr(u, k, data[k])
        if data.get("password"):
            problems = validate_password_strength(data["password"])
            if problems:
                raise ValidationFailed("Password needs " + " and ".join(problems))
            if actor.user_id == user_id and not verify_password(data.get("current_password") or "", u.password_hash):
                raise ValidationFailed("Current password is incorrect")
            u.password_hash = hash_password(data["password"])
            u.must_change_password = False
            new["password"] = "(changed)"
            if u.locked_until or u.failed_logins:
                # A password reset is also the owner's way to unlock a locked-out account.
                u.locked_until, u.failed_logins = None, 0
                new["unlocked"] = True
            for sess in self.db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))):
                if sess.id != keep_session_id:
                    sess.revoked_at = utcnow()
        if "active" in new and not u.active:
            for sess in self.db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))):
                sess.revoked_at = utcnow()
        if new:
            audit_service.record(self.db, actor, "user.update", "user", u.id, old=old, new=new)
        return u
