"""
FastAPI dependency injection factories.

Every injectable resource is defined here as a callable that FastAPI
resolves at request time. Downstream services never instantiate AWS clients
or read settings directly — they receive them through DI.

Authentication:
  - Development / test mode (no Authorization header): returns stub user.
  - Production: validates Cognito-issued RS256 JWT against cached JWKS.
    JWKS is refreshed every hour via a background cache.
"""

from __future__ import annotations

import functools
import time
from functools import lru_cache
from typing import Annotated

import boto3
from botocore.config import Config
from fastapi import Depends, Header, HTTPException, status

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# ── JWKS Cache ─────────────────────────────────────────────────────────────────

_jwks_cache: dict[str, object] = {"keys": None, "fetched_at": 0.0}
_JWKS_TTL_SECONDS = 3600  # 1 hour


def _jwks_uri(settings: Settings) -> str:
    return (
        f"https://cognito-idp.{settings.cognito_region}.amazonaws.com"
        f"/{settings.cognito_user_pool_id}/.well-known/jwks.json"
    )


def _get_jwks(settings: Settings) -> dict:
    """Return JWKS, refreshing from Cognito if the 1-hour TTL has elapsed."""
    now = time.time()
    if _jwks_cache["keys"] and (now - _jwks_cache["fetched_at"]) < _JWKS_TTL_SECONDS:
        return _jwks_cache["keys"]  # type: ignore[return-value]

    import httpx  # lazy import — not needed in dev/test mode
    try:
        uri = _jwks_uri(settings)
        resp = httpx.get(uri, timeout=10)
        resp.raise_for_status()
        keys = resp.json()
        _jwks_cache["keys"] = keys
        _jwks_cache["fetched_at"] = now
        return keys
    except Exception as exc:
        logger.error("jwks_fetch_failed", error=str(exc))
        if _jwks_cache["keys"]:
            return _jwks_cache["keys"]  # type: ignore[return-value]
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable",
        )

# ── Settings ───────────────────────────────────────────────────────────────────


def settings_dep() -> Settings:
    return get_settings()


SettingsDep = Annotated[Settings, Depends(settings_dep)]


# ── AWS Client Factory Helpers ────────────────────────────────────────────────


def _boto_kwargs(settings: Settings) -> dict:
    """Common boto3 kwargs — points to LocalStack when endpoint_url is set."""
    kwargs: dict = {"region_name": settings.aws_region}
    if settings.aws_endpoint_url:
        kwargs["endpoint_url"] = settings.aws_endpoint_url
    return kwargs


# ── DynamoDB ──────────────────────────────────────────────────────────────────


@lru_cache(maxsize=1)
def _get_dynamodb_resource(endpoint_url: str | None, region: str):
    """Singleton DynamoDB resource — cached for the process lifetime."""
    kwargs = {"region_name": region}
    if endpoint_url:
        kwargs["endpoint_url"] = endpoint_url
    return boto3.resource("dynamodb", **kwargs)


def get_dynamodb_resource(settings: SettingsDep):
    return _get_dynamodb_resource(settings.aws_endpoint_url, settings.aws_region)


DynamoDBDep = Annotated[object, Depends(get_dynamodb_resource)]


# ── S3 ────────────────────────────────────────────────────────────────────────


@lru_cache(maxsize=1)
def _get_s3_client(endpoint_url: str | None, region: str):
    """Singleton S3 client."""
    kwargs = {
        "region_name": region,
        "config": Config(retries={"max_attempts": 3, "mode": "adaptive"}),
    }
    if endpoint_url:
        kwargs["endpoint_url"] = endpoint_url
    return boto3.client("s3", **kwargs)


def get_s3_client(settings: SettingsDep):
    return _get_s3_client(settings.aws_endpoint_url, settings.aws_region)


S3ClientDep = Annotated[object, Depends(get_s3_client)]


# ── SQS ───────────────────────────────────────────────────────────────────────


@lru_cache(maxsize=1)
def _get_sqs_client(endpoint_url: str | None, region: str):
    """Singleton SQS client."""
    kwargs = {"region_name": region}
    if endpoint_url:
        kwargs["endpoint_url"] = endpoint_url
    return boto3.client("sqs", **kwargs)


def get_sqs_client(settings: SettingsDep):
    return _get_sqs_client(settings.aws_endpoint_url, settings.aws_region)


SQSClientDep = Annotated[object, Depends(get_sqs_client)]


# ── Correlation ID ────────────────────────────────────────────────────────────


def get_correlation_id_header(
    x_correlation_id: Annotated[str | None, Header()] = None,
) -> str | None:
    return x_correlation_id


CorrelationIdDep = Annotated[str | None, Depends(get_correlation_id_header)]


# ── Auth (stub — full implementation in Milestone 5) ──────────────────────────


class UserContext:
    """Represents the authenticated user extracted from the JWT."""

    def __init__(
        self,
        user_id: str,
        tenant_id: str,
        roles: list[str],
        email: str,
    ) -> None:
        self.user_id = user_id
        self.tenant_id = tenant_id
        self.roles = roles
        self.email = email

    def has_role(self, *roles: str) -> bool:
        return any(r in self.roles for r in roles)


def _stub_user() -> UserContext:
    return UserContext(
        user_id="dev-user-001",
        tenant_id="dev-tenant-001",
        roles=["admin", "ap_team", "manager", "cfo", "MANAGER", "CFO", "ADMIN"],
        email="dev@invoiceiq.local",
    )


async def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
) -> UserContext:
    """
    Validate a Cognito-issued JWT and return the caller's UserContext.

    Dev / test mode (ENVIRONMENT != production): if no Authorization header
    is present, a stub user is returned so local dev and unit tests work
    without a real Cognito pool.
    """
    from app.core.config import settings

    # Dev / test bypass — no token → return stub user
    if settings.environment in ("development", "test") and not authorization:
        return _stub_user()

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = authorization.removeprefix("Bearer ").strip()

    try:
        from jose import JWTError, jwt

        jwks = _get_jwks(settings)
        issuer = (
            f"https://cognito-idp.{settings.cognito_region}.amazonaws.com"
            f"/{settings.cognito_user_pool_id}"
        )
        claims = jwt.decode(
            token,
            jwks,
            algorithms=["RS256"],
            audience=settings.cognito_client_id or None,
            issuer=issuer if settings.cognito_user_pool_id else None,
            options={
                "verify_aud": bool(settings.cognito_client_id),
                "verify_iss": bool(settings.cognito_user_pool_id),
                "verify_at_hash": False,
            },
        )
    except JWTError as exc:
        logger.warning("jwt_validation_failed", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    tenant_id = claims.get("custom:tenant_id") or claims.get("tenant_id", "")
    roles: list[str] = claims.get("cognito:groups", [])

    return UserContext(
        user_id=claims.get("sub", ""),
        tenant_id=tenant_id,
        roles=roles,
        email=claims.get("email", ""),
    )


def require_roles(*allowed_roles: str) -> Annotated[UserContext, Depends]:
    """
    Dependency factory — raises 403 if caller does not hold any allowed role.

    Usage:
        @router.get("/admin", dependencies=[Depends(require_roles("admin", "ADMIN"))])
    """
    async def _check(user: UserContext = Depends(get_current_user)) -> UserContext:
        if not user.has_role(*allowed_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This endpoint requires one of: {', '.join(allowed_roles)}",
            )
        return user

    return Depends(_check)


CurrentUserDep = Annotated[UserContext, Depends(get_current_user)]
