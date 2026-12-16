"""Login, sessions and staff management (ADM-01)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import get_settings
from app.core.errors import Conflict, Forbidden, NotFound, Unauthorized, ValidationFailed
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


class AuthService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def login(self, identifier: str, password: str, *, ip: str | None, user_agent: str | None) -> tuple[User, str, UserSession]:
        """Login by email or phone + password. Locks the account after repeated failures."""
        s = get_settings()
        ident = (identifier or "").strip().lower()
        phone = normalise_indian_mobile(ident)
        user = self.db.scalar(select(User).where(or_(User.email == ident, User.phone == (phone or "~"))))
        now = utcnow()
        if user is None:
            verify_password(password, _dummy_hash())  # equalise timing so unknown logins are not detectable
            raise Unauthorized("Incorrect login or password")
        if user.locked_until and user.locked_until > now:
            raise Unauthorized(f"Account locked after failed attempts. Try again after {int((user.locked_until - now).total_seconds() // 60) + 1} min.")
        if not verify_password(password, user.password_hash):
            user.failed_logins += 1
            if user.failed_logins >= s.login_max_failures:
                user.locked_until = now + timedelta(minutes=s.login_lockout_minutes)
                user.failed_logins = 0
                audit_service.record(self.db, Actor(user.branch_id, user.id, user.name, Role(user.role), ip), "user.locked", "user", user.id)
            self.db.commit()
            raise Unauthorized("Incorrect login or password")
        if not user.active:
            raise Unauthorized("This account is disabled")
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
        user.failed_logins, user.locked_until, user.last_login_at = 0, None, now
        sess = UserSession(id=new_id(24), user_id=user.id, expires_at=session_expiry(), ip=ip, user_agent=(user_agent or "")[:255])
        self.db.add(sess)
        audit_service.record(self.db, Actor(user.branch_id, user.id, user.name, Role(user.role), ip), "user.login", "user", user.id)
        self.db.commit()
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
            for sess in self.db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))):
                if sess.id != keep_session_id:
                    sess.revoked_at = utcnow()
        if "active" in new and not u.active:
            for sess in self.db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))):
                sess.revoked_at = utcnow()
        if new:
            audit_service.record(self.db, actor, "user.update", "user", u.id, old=old, new=new)
        return u
