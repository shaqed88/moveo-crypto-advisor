"""Password hashing (bcrypt via passlib) and JWT bearer tokens."""

from __future__ import annotations

import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import get_db
from models import User

logger = logging.getLogger("advisor.auth")

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")

JWT_ALGORITHM = "HS256"
TOKEN_TTL = timedelta(days=7)

_secret = os.getenv("JWT_SECRET")
if not _secret:
    # Fine for local development; tokens just stop working after a restart.
    # Production must set JWT_SECRET (a long random string) in the environment.
    _secret = secrets.token_urlsafe(48)
    logger.warning("JWT_SECRET is not set - using a random per-process secret (dev only).")
JWT_SECRET: str = _secret


def hash_password(password: str) -> str:
    return _pwd.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _pwd.verify(password, password_hash)


def create_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user.id), "username": user.username, "iat": now, "exp": now + TOKEN_TTL}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


_bearer = HTTPBearer(auto_error=False)

_UNAUTHORIZED = HTTPException(
    status.HTTP_401_UNAUTHORIZED, "Not signed in or session expired.", headers={"WWW-Authenticate": "Bearer"}
)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    """FastAPI dependency for protected routes: validates the JWT, loads the user."""
    if creds is None:
        raise _UNAUTHORIZED
    try:
        payload = jwt.decode(creds.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise _UNAUTHORIZED from None
    user = db.get(User, user_id)
    if user is None:
        raise _UNAUTHORIZED
    return user


def find_user(db: Session, identifier: str) -> User | None:
    """Look a user up by email (anything with an @) or by username."""
    key = identifier.strip().lower()
    column = User.email if "@" in key else User.username
    return db.scalar(select(User).where(column == key))


def username_from_email(db: Session, email: str) -> str:
    """Accounts are created with an email; the internal username is derived from it, kept unique."""
    base = re.sub(r"[^a-z0-9_.-]", "", email.split("@")[0].lower())[:24] or "user"
    candidate, n = base, 1
    while db.scalar(select(User.id).where(User.username == candidate)) is not None:
        n += 1
        candidate = f"{base}{n}"
    return candidate
