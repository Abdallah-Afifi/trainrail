"""
Rate limiting configuration for API endpoints.

Implements per-API-key rate limiting using slowapi library.
Configuration:
- Upload endpoint: 10 uploads/minute per API key
- Rate limit identity: X-API-Key header (falls back to client IP)
- Default: Flexible per-endpoint configuration
"""

from slowapi import Limiter
from slowapi.util import get_remote_address


def _get_rate_limit_key(request) -> str:
    """
    Extract rate limit identity from request.
    
    Priority:
    1. X-API-Key header (if present)
    2. Client IP address (fallback)
    
    This ensures rate limiting is enforced per-API-key rather than per-IP,
    allowing legitimate clients to use multiple IP addresses while blocking
    abusive API keys.
    """
    # Try to extract API key from header
    api_key = request.headers.get("X-API-Key")
    if api_key:
        return f"key_{api_key}"
    
    # Fallback to client IP for anonymous requests
    return get_remote_address(request)


# Global limiter instance with per-API-key rate limiting
limiter = Limiter(key_func=_get_rate_limit_key)
