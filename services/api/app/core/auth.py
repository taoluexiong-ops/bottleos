from dataclasses import dataclass

from fastapi import Header, HTTPException

from app.core.config import get_settings
from app.core.entitlements import UserTier


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    tier: UserTier


async def get_current_user(
    authorization: str | None = Header(default=None),
    x_dev_tier: str | None = Header(default=None),
) -> AuthenticatedUser:
    """
    Stage 1 (AUTH_MODE=dev_bypass): Zero-config personal Alpha user (default tier='beta').
    Allows optional X-Dev-Tier header ('free' | 'beta' | 'pro') for testing entitlement boundaries.
    Stage 2 (AUTH_MODE=supabase_jwt): Validates Supabase JWT Bearer token.
    """
    settings = get_settings()

    if settings.auth_mode == "dev_bypass":
        tier: UserTier = "beta"
        if x_dev_tier and x_dev_tier.lower() in ("free", "beta", "pro"):
            tier = x_dev_tier.lower()  # type: ignore[assignment]
        return AuthenticatedUser(user_id="alpha-founder", tier=tier)

    # Supabase JWT validation hook for Stage 2 Public Beta
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    raise HTTPException(
        status_code=501,
        detail="Supabase JWT verification will be activated when SUPABASE_JWT_SECRET is configured",
    )
