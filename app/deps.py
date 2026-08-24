import logging
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from app.config import settings

logger = logging.getLogger("leaseguard.auth")

_bearer_scheme = HTTPBearer(auto_error=False)

# Verifies tokens against Supabase's public JWT signing key, fetched (and cached) from
# its well-known JWKS endpoint. Asymmetric verification means no shared secret needs
# to live in this service's environment at all.
_jwk_client = PyJWKClient(f"{settings.supabase_url}/auth/v1/.well-known/jwks.json")

_AUTH_ERROR = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid or expired credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user_id(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> str:
    """Verifies the Supabase-issued access token and returns the authenticated user's id.

    Never reveal *why* verification failed to the caller — always the same generic 401.
    """
    if credentials is None:
        raise _AUTH_ERROR

    try:
        signing_key = _jwk_client.get_signing_key_from_jwt(credentials.credentials)
        payload = jwt.decode(
            credentials.credentials,
            signing_key.key,
            algorithms=["ES256", "RS256"],
            audience="authenticated",
        )
    except jwt.PyJWTError:
        logger.warning("JWT verification failed", exc_info=True)
        raise _AUTH_ERROR

    user_id = payload.get("sub")
    if not user_id:
        raise _AUTH_ERROR

    return user_id
