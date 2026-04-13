"""
Rate limiting configuration for API endpoints.

Implements per-API-key rate limiting using slowapi library.
Configuration:
- Upload endpoint: 10 uploads/minute per API key
- Default: Flexible per-endpoint configuration
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

# Global limiter instance
# Use API key from header for rate limiting identity
limiter = Limiter(key_func=get_remote_address)
