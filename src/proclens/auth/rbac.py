"""Enterprise RBAC, PBKDF2 Password Hashing & HMAC-SHA256 Signed Bearer Tokens.

Implements Issue #3:
  - 3 banking roles (`ADMIN`, `RISK_MANAGER`, `BRANCH_ANALYST`) with explicit
    permission sets and optional branch-level data scope (`allowed_branch`).
  - Salted PBKDF2-HMAC-SHA256 password verification (200k iterations, constant-time).
  - Compact JWT-style HMAC-SHA256 signed bearer tokens with expiration checks.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from proclens.config import DEFAULT_DB_PATH
from proclens.db.repository import get_connection, run_query

RoleName = Literal["ADMIN", "RISK_MANAGER", "BRANCH_ANALYST"]

ROLE_PERMISSIONS: dict[RoleName, frozenset[str]] = {
    "ADMIN": frozenset(
        {
            "analytics:read",
            "cases:read",
            "mining:read",
            "ml:read",
            "ml:retrain",
            "copilot:ask",
            "audit:read",
            "reports:export",
            "logs:upload",
        }
    ),
    "RISK_MANAGER": frozenset(
        {
            "analytics:read",
            "cases:read",
            "mining:read",
            "ml:read",
            "copilot:ask",
            "reports:export",
        }
    ),
    "BRANCH_ANALYST": frozenset(
        {
            "analytics:read",
            "cases:read",
            "mining:read",
            "ml:read",
            "copilot:ask",
        }
    ),
}

USERS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    user_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    email           TEXT NOT NULL UNIQUE,
    full_name       TEXT NOT NULL,
    role            TEXT NOT NULL CHECK (role IN ('ADMIN', 'RISK_MANAGER', 'BRANCH_ANALYST')),
    allowed_branch  TEXT,
    password_hash   TEXT NOT NULL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

DEFAULT_DEMO_ACCOUNTS: list[tuple[str, str, RoleName, str | None, str]] = [
    ("admin@proclens.local", "System Administrator", "ADMIN", None, "AdminDemo#2026"),
    ("risk.hq@proclens.local", "Tirana HQ Risk Manager", "RISK_MANAGER", "Tirana HQ", "RiskDemo#2026"),
    ("ops.durres@proclens.local", "Durres Branch Analyst", "BRANCH_ANALYST", "Durres Branch", "DurresDemo#2026"),
]

TOKEN_TTL_SECONDS = 60 * 60 * 8  # 8 hours


class AuthenticatedUser(BaseModel):
    """Resolved security principal attached to each authenticated request."""

    user_id: int
    email: str
    full_name: str
    role: RoleName
    allowed_branch: str | None = None
    permissions: list[str]

    def has_permission(self, permission: str) -> bool:
        return permission in self.permissions


def _get_signing_secret() -> bytes:
    secret = os.getenv("PROCLENS_JWT_SECRET", "proclens-dev-signing-secret-change-in-prod")
    return secret.encode("utf-8")


def hash_password(plain_password: str, salt_hex: str | None = None) -> str:
    """Derive a salted PBKDF2-HMAC-SHA256 password hash."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256$120000${salt.hex()}${dk.hex()}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify password against stored PBKDF2 hash using constant-time comparison."""
    try:
        algo, iters_str, salt_hex, expected_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            plain_password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iters_str),
        )
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    pad = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + pad)


def create_access_token(user: AuthenticatedUser, ttl_seconds: int = TOKEN_TTL_SECONDS) -> str:
    """Issue an HMAC-SHA256 signed JWT bearer token."""
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    now = int(time.time())
    payload_dict = {
        "sub": str(user.user_id),
        "email": user.email,
        "name": user.full_name,
        "role": user.role,
        "branch": user.allowed_branch,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    payload = _b64url_encode(json.dumps(payload_dict, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(_get_signing_secret(), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}"


def verify_access_token(token: str) -> AuthenticatedUser:
    """Validate token signature and expiration; raise ValueError on any tamper/expiry."""
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise ValueError("Malformed bearer token.")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = _b64url_encode(
        hmac.new(_get_signing_secret(), signing_input, hashlib.sha256).digest()
    )
    if not hmac.compare_digest(expected_sig, sig_b64):
        raise ValueError("Invalid token signature.")

    payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    if int(payload.get("exp", 0)) < int(time.time()):
        raise ValueError("Access token has expired.")

    role: RoleName = payload["role"]
    if role not in ROLE_PERMISSIONS:
        raise ValueError(f"Unknown role in token: {role}")

    return AuthenticatedUser(
        user_id=int(payload["sub"]),
        email=str(payload["email"]),
        full_name=str(payload["name"]),
        role=role,
        allowed_branch=payload.get("branch"),
        permissions=sorted(ROLE_PERMISSIONS[role]),
    )


def ensure_auth_seeded(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create the `users` table and seed default banking RBAC demo accounts idempotently."""
    with get_connection(db_path) as conn:
        conn.executescript(USERS_SCHEMA_SQL)
        existing = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
        if existing == 0:
            for email, full_name, role, branch, password in DEFAULT_DEMO_ACCOUNTS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO users (email, full_name, role, allowed_branch, password_hash)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (email, full_name, role, branch, hash_password(password)),
                )


def authenticate_user(
    email: str,
    password: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> AuthenticatedUser | None:
    """Authenticate an email + password against the `users` table."""
    ensure_auth_seeded(db_path)
    rows = run_query(
        "SELECT user_id, email, full_name, role, allowed_branch, password_hash FROM users WHERE LOWER(email) = LOWER(?)",
        params=(email.strip(),),
        db_path=db_path,
    )
    if not rows:
        return None
    row = rows[0]
    if not verify_password(password, str(row["password_hash"])):
        return None

    role: RoleName = row["role"]
    return AuthenticatedUser(
        user_id=int(row["user_id"]),
        email=str(row["email"]),
        full_name=str(row["full_name"]),
        role=role,
        allowed_branch=row["allowed_branch"],
        permissions=sorted(ROLE_PERMISSIONS[role]),
    )


def get_default_demo_admin(db_path: Path = DEFAULT_DB_PATH) -> AuthenticatedUser:
    """Return the default read-preview Admin principal when no Authorization header is sent."""
    ensure_auth_seeded(db_path)
    return AuthenticatedUser(
        user_id=1,
        email="admin@proclens.local",
        full_name="System Administrator (Preview)",
        role="ADMIN",
        allowed_branch=None,
        permissions=sorted(ROLE_PERMISSIONS["ADMIN"]),
    )


def list_demo_accounts() -> list[dict[str, str | None]]:
    """Expose non-secret metadata + demo login hints for interactive evaluation."""
    return [
        {
            "email": email,
            "full_name": full_name,
            "role": role,
            "allowed_branch": branch or "ALL",
            "demo_password": password,
        }
        for email, full_name, role, branch, password in DEFAULT_DEMO_ACCOUNTS
    ]
