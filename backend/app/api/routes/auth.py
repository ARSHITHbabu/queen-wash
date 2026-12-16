from __future__ import annotations

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import DB, SESSION_COOKIE, AnyStaff, Owner, client_ip
from app.api.serialize import user_out
from app.core.config import get_settings
from app.services.auth_service import AuthService

router = APIRouter(tags=["auth"])


class LoginIn(BaseModel):
    login: str = Field(min_length=3, max_length=254, description="Email or mobile number")
    password: str = Field(min_length=1, max_length=200)
    return_token: bool = Field(default=False, description="API clients only: also return the session token in the body")


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: DB):
    user, token, sess = AuthService(db).login(body.login, body.password, ip=client_ip(request), user_agent=request.headers.get("user-agent"))
    s = get_settings()
    response.set_cookie(
        SESSION_COOKIE, token, httponly=True, secure=s.cookie_secure, samesite="strict", max_age=s.session_hours * 3600, path="/"
    )
    # The browser app relies on the httpOnly cookie; the token is put in the body only when an API
    # client asks for it, so page scripts cannot read it (audit L7).
    out = {"user": user_out(user), "expires_at": sess.expires_at.isoformat()}
    if body.return_token:
        out["token"] = token
    return out


@router.post("/auth/logout")
def logout(cur: AnyStaff, response: Response, db: DB):
    AuthService(db).logout(cur.session.id)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(cur: AnyStaff):
    return {"user": user_out(cur.user), "expires_at": cur.session.expires_at.isoformat()}


class PasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=200)


@router.post("/auth/password")
def change_password(body: PasswordIn, cur: AnyStaff, db: DB):
    AuthService(db).update_user(cur.actor, cur.user.id, {"password": body.new_password, "current_password": body.current_password}, keep_session_id=cur.session.id)
    db.commit()
    return {"ok": True}


# ----------------------------------------------------------------------------- staff accounts
class UserIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=20)
    role: str
    password: str = Field(min_length=8, max_length=200)


class UserPatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    role: str | None = None
    active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=200)


@router.get("/users")
def list_users(cur: Owner, db: DB):
    return [user_out(u) for u in AuthService(db).list_users(cur.actor.branch_id)]


@router.post("/users", status_code=201)
def create_user(body: UserIn, cur: Owner, db: DB):
    u = AuthService(db).create_user(cur.actor, body.model_dump())
    db.commit()
    return user_out(u)


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, cur: Owner, db: DB):
    u = AuthService(db).update_user(cur.actor, user_id, body.model_dump(exclude_none=True))
    db.commit()
    return user_out(u)
