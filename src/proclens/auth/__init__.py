"""Role-Based Access Control (RBAC) & Signed Token Authentication for ProcLens."""

from proclens.auth.rbac import (
    ROLE_PERMISSIONS,
    AuthenticatedUser,
    authenticate_user,
    create_access_token,
    ensure_auth_seeded,
    list_demo_accounts,
    verify_access_token,
)

__all__ = [
    "AuthenticatedUser",
    "ROLE_PERMISSIONS",
    "ensure_auth_seeded",
    "authenticate_user",
    "create_access_token",
    "verify_access_token",
    "list_demo_accounts",
]
