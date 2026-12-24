"""Signed login tokens for the three demo users."""

from datetime import datetime, timedelta, timezone

import jwt

from app.config import DEMO_USERS

LIFETIME = timedelta(hours=1)
ALGORITHM = "HS256"


class BadToken(Exception):
    """The token is forged, expired, unsigned or otherwise unusable."""


def make_token(user_id: str, secret: str, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return jwt.encode({"sub": user_id, "exp": now + LIFETIME}, secret, ALGORITHM)


def read_token(token: str, secret: str) -> str:
    """The user ID, but only from a token this server signed."""
    try:
        claims = jwt.decode(
            token,
            secret,
            # Fixed here. Never taken from the token, which an attacker controls.
            algorithms=[ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
    except jwt.InvalidTokenError as error:
        raise BadToken from error
    if claims["sub"] not in DEMO_USERS:
        raise BadToken
    return claims["sub"]
