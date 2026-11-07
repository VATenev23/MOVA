"""Login for people (brief §14): passwords, sessions, CSRF.

    POST /api/auth/login    {email, password} -> 200 {user, csrf_token}, sets the cookies
    POST /api/auth/logout   (needs the CSRF header) -> 204, ends the session
    GET  /api/me            -> 200 {user} or 401

How a browser stays logged in:
- `mova_session`: a random token in an HttpOnly cookie, so page scripts
  can't read it. SameSite=Lax; Secure when the site runs on HTTPS.
- `mova_csrf`: a second random token in a readable cookie. Every request
  that changes something must send it back in the `X-CSRF-Token` header.
  Another site can make the browser send our cookies, but it can't read
  them, so it can't set the header (double-submit, brief §14).

The database keeps only the SHA-256 of both tokens, and argon2id hashes of
passwords. A wrong email and a wrong password get the same answer, in about
the same time, so the login can't be used to find out who has an account.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_session

SESSION_COOKIE = "mova_session"
CSRF_COOKIE = "mova_csrf"
CSRF_HEADER = "X-CSRF-Token"

_hasher = PasswordHasher()  # argon2id with the library's current defaults
# Checked when the email is unknown, so that case takes as long as a wrong password.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

router = APIRouter(prefix="/api", tags=["auth"])
SessionDep = Annotated[Session, Depends(get_session)]


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def password_matches(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _sha256(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_email(email: str) -> str:
    return email.strip().lower()


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    email: str
    role: str
    session_id: UUID
    csrf_token_hash: str


def current_user(request: Request, db: SessionDep) -> CurrentUser:
    """The user behind the session cookie, or 401. Expired and logged-out sessions don't count."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not logged in")
    row = db.execute(text("""
        UPDATE sessions s SET last_seen_at = now()
        FROM users u
        WHERE s.token_hash = :h AND s.user_id = u.id
          AND s.revoked_at IS NULL AND s.expires_at > now()
        RETURNING u.id, u.email, u.role, s.id AS session_id, s.csrf_token_hash
    """), {"h": _sha256(token)}).one_or_none()
    db.commit()
    if row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session expired or ended")
    return CurrentUser(row.id, row.email, row.role, row.session_id, row.csrf_token_hash)


UserDep = Annotated[CurrentUser, Depends(current_user)]


def csrf_checked(
    user: UserDep,
    csrf_token: Annotated[str | None, Header(alias=CSRF_HEADER)] = None,
) -> CurrentUser:
    """The current user, for requests that change something: they must echo the CSRF token."""
    if not csrf_token or not hmac.compare_digest(_sha256(csrf_token), user.csrf_token_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"missing or wrong {CSRF_HEADER} header")
    return user


ChangingUserDep = Annotated[CurrentUser, Depends(csrf_checked)]


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


class UserOut(BaseModel):
    id: UUID
    email: str
    role: str


class LoginResponse(BaseModel):
    user: UserOut
    csrf_token: str  # also in the mova_csrf cookie; send it back as X-CSRF-Token


class MeResponse(BaseModel):
    user: UserOut


@router.post("/auth/login", response_model=LoginResponse)
def login(body: LoginRequest, response: Response, db: SessionDep):
    row = db.execute(
        text("SELECT id, email, role, password_hash FROM users WHERE email = :e"),
        {"e": normalize_email(body.email)},
    ).one_or_none()
    # Always check a hash, even for an unknown email, so both cases take as long.
    matches = password_matches(row.password_hash if row else _DUMMY_HASH, body.password)
    if row is None or not matches:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong email or password")

    settings = get_settings()
    token, csrf_token = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    lifetime = timedelta(hours=settings.session_hours)
    db.execute(text("""
        INSERT INTO sessions (user_id, token_hash, csrf_token_hash, expires_at, last_seen_at)
        VALUES (:u, :h, :c, now() + :life, now())
    """), {"u": row.id, "h": _sha256(token), "c": _sha256(csrf_token), "life": lifetime})
    db.commit()

    cookie = {"max_age": int(lifetime.total_seconds()), "path": "/", "samesite": "lax",
              "secure": settings.cookie_secure}
    response.set_cookie(SESSION_COOKIE, token, httponly=True, **cookie)
    response.set_cookie(CSRF_COOKIE, csrf_token, httponly=False, **cookie)
    return LoginResponse(user=UserOut(id=row.id, email=row.email, role=row.role), csrf_token=csrf_token)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(user: ChangingUserDep, db: SessionDep):
    db.execute(text("UPDATE sessions SET revoked_at = now() WHERE id = :s"), {"s": user.session_id})
    db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return response


@router.get("/me", response_model=MeResponse)
def me(user: UserDep):
    return MeResponse(user=UserOut(id=user.id, email=user.email, role=user.role))
