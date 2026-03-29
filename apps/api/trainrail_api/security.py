import ipaddress
import json
import logging
import os
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import Header, HTTPException, Request

logger = logging.getLogger("trainrail.security")

API_KEY_HEADER = "X-API-Key"
DEFAULT_API_KEY = "trainrail-local-dev-key"
DEFAULT_RATE_LIMIT_PER_MIN = 120
_RATE_LIMIT_STATE: dict[str, tuple[float, int]] = {}
_RATE_LIMIT_LOCK = threading.Lock()

TIME_WINDOW = 60       # per 60 seconds


request_counts = defaultdict(list)


def get_expected_api_key() -> str:
    return os.getenv("TRAINRAIL_API_KEY", DEFAULT_API_KEY)


def _rate_limit_per_min() -> int:
    raw = os.getenv("TRAINRAIL_RATE_LIMIT_PER_MIN", str(DEFAULT_RATE_LIMIT_PER_MIN))
    try:
        parsed = int(raw)
    except ValueError:
        return DEFAULT_RATE_LIMIT_PER_MIN
    return max(1, parsed)


def _enforce_rate_limit(identity: str) -> None:
    limit = _rate_limit_per_min()
    now = time.time()
    window_seconds = 60.0

    with _RATE_LIMIT_LOCK:
        window_start, count = _RATE_LIMIT_STATE.get(identity, (now, 0))
        if now - window_start >= window_seconds:
            window_start, count = now, 0

        if count >= limit:
            raise HTTPException(status_code=429, detail="Rate limit exceeded")

        _RATE_LIMIT_STATE[identity] = (window_start, count + 1)


def require_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias=API_KEY_HEADER),
) -> None:
    """Validate API key and enforce rate limits and IP bans."""
    expected = get_expected_api_key()
    if x_api_key != expected:
        raise HTTPException(status_code=401, detail="Unauthorized")

    client_ip = request.client.host if request.client else None
    if client_ip and is_banned_ip(client_ip):
        raise HTTPException(status_code=403, detail="Your IP address is banned")

    identity = f"{x_api_key}:{request.url.path}"
    _enforce_rate_limit(identity)


def reset_rate_limit_state_for_tests() -> None:
    with _RATE_LIMIT_LOCK:
        _RATE_LIMIT_STATE.clear()


# ============================================================================
# IP Banning Functionality (Thread-Safe, Validated, Logged)
# ============================================================================

# Storage for banned IPs: {ip: ban_expiry_timestamp} where None = permanently banned
banned_ips: dict[str, float | None] = {}

# Persistent storage for violation counts
violation_counts: dict[str, int] = {}  # {ip: violation_count}
VIOLATION_THRESHOLD = 5  # Number of violations before auto-banning
DEFAULT_AUTO_BAN_DURATION = 3600  # 1 hour in seconds
MAX_BAN_LIST_SIZE = 10000  # Prevent unbounded growth / memory DoS

BAN_FILE = "banned_ips.json"
VIOLATIONS_FILE = "violations.json"


def _validate_ip(ip: str) -> bool:
    """
    Validate if a string is a valid IPv4 or IPv6 address.
    
    Rejects: empty strings, None, oversized strings, malformed IPs.
    
    Args:
        ip: The IP address string to validate.
    
    Returns:
        True if valid IPv4/IPv6, False otherwise.
    """
    if not ip or not isinstance(ip, str):
        return False
    
    if len(ip) > 255:  # Max length for IP representation
        return False
    
    try:
        ipaddress.ip_address(ip)
        return True
    except ValueError:
        return False


def _log_ban_action(
    ip: str,
    action: str,
    reason: str = "",
    duration: int | None = None,
    actor: str = "system",
) -> None:
    """
    Log security-relevant IP ban actions for audit trail.
    
    Args:
        ip: The IP address affected.
        action: Action type ('ban', 'unban', 'expire').
        reason: Reason for action ('rate_limit_violations', 'manual', etc.).
        duration: Ban duration in seconds (if applicable) None = permanently banned.
        actor: Who/what triggered action ('auto-ban', 'manual', 'system').
    """
    timestamp = datetime.now(timezone.utc).isoformat()
    duration_str = f"{duration}s" if duration else "permanent"
    reason_str = f" [{reason}]" if reason else ""
    logger.info(
        f"IP_BAN_ACTION: {action} ip={ip} duration={duration_str} actor={actor}{reason_str} timestamp={timestamp}"
    )


def _ban_ip(ip: str, duration: int | None = None, reason: str = "", actor: str = "system") -> None:
    """
    Internal: Ban an IP address. MUST be called within _RATE_LIMIT_LOCK.
    
    Validates IP, enforces duration constraints, prevents unbounded growth.
    
    Args:
        ip: The IP address to ban.
        duration: Ban duration in seconds. None = permanent ban.
        reason: Reason for banning (logged).
        actor: Who/what triggered the ban (logged).
    """
    if not _validate_ip(ip):
        logger.warning(f"Attempted to ban invalid IP: {ip}")
        return
    
    if duration is not None and duration < 1:
        logger.warning(f"Attempted to ban IP {ip} with invalid duration: {duration}")
        return
    
    if duration:
        banned_ips[ip] = time.time() + duration
    else:
        banned_ips[ip] = None
    
    # Prevent unbounded growth of ban list
    if len(banned_ips) > MAX_BAN_LIST_SIZE:
        _evict_oldest_non_permanent_ban()
    
    _log_ban_action(ip, "ban", reason, duration, actor)
    _save_bans()  # Persist the ban


def _unban_ip(ip: str, actor: str = "system") -> bool:
    """
    Internal: Unban an IP address. MUST be called within _RATE_LIMIT_LOCK.
    
    Args:
        ip: The IP address to unban.
        actor: Who/what triggered the unban (logged).
    
    Returns:
        True if IP was banned and is now unbanned, False otherwise.
    """
    if not _validate_ip(ip):
        logger.warning(f"Attempted to unban invalid IP: {ip}")
        return False
    
    if ip in banned_ips:
        del banned_ips[ip]
        _log_ban_action(ip, "unban", actor=actor)
        _save_bans()  # Persist the unban
        return True
    
    logger.debug(f"Attempted to unban IP that is not banned: {ip}")
    return False


def _is_banned_ip(ip: str) -> bool:
    """
    Internal: Check if IP is banned. MUST be called within _RATE_LIMIT_LOCK.
    
    Thread-safe: Handles expiry cleanup atomically to prevent race conditions.
    
    Args:
        ip: The IP address to check.
    
    Returns:
        True if currently banned, False otherwise.
    """
    if not _validate_ip(ip):
        return False
    
    if ip not in banned_ips:
        return False
    
    expiry = banned_ips[ip]
    
    if expiry is None:
        return True  # Permanently banned
    
    # Check if ban has expired (atomic under lock)
    if time.time() > expiry:
        del banned_ips[ip]
        _log_ban_action(ip, "expire")
        _save_bans()  # Persist the expiry
        return False
    
    return True


def _evict_oldest_non_permanent_ban() -> None:
    """
    Remove the oldest temporary ban when ban list exceeds MAX_BAN_LIST_SIZE.
    MUST be called within _RATE_LIMIT_LOCK.
    """
    oldest_ip = None
    oldest_expiry = float('inf')
    
    for ip, expiry in banned_ips.items():
        if expiry is not None and expiry < oldest_expiry:
            oldest_expiry = expiry
            oldest_ip = ip
    
    if oldest_ip:
        del banned_ips[oldest_ip]
        logger.warning(f"Evicted oldest ban due to max size reached: {oldest_ip}")


def ban_ip(ip: str, duration: int | None = None, reason: str = "", actor: str = "system") -> bool:
    """
    PUBLIC: Thread-safe ban an IP address with validation and audit logging.
    
    Args:
        ip: The IP address to ban.
        duration: Ban duration in seconds. None = permanent ban.
        reason: Reason for banning (logged in audit trail).
        actor: Who/what triggered the ban (default: 'system').
    
    Returns:
        True if ban successful, False if IP invalid.
    """
    if not _validate_ip(ip):
        logger.warning(f"Attempted to ban invalid IP: {ip}")
        return False
    
    with _RATE_LIMIT_LOCK:
        _ban_ip(ip, duration, reason, actor)
    return True


def unban_ip(ip: str, actor: str = "system") -> bool:
    """
    PUBLIC: Thread-safe unban an IP address with audit logging.
    
    Args:
        ip: The IP address to unban.
        actor: Who/what triggered the unban (default: 'system').
    
    Returns:
        True if IP was unbanned, False if IP was not banned.
    """
    if not _validate_ip(ip):
        logger.warning(f"Attempted to unban invalid IP: {ip}")
        return False
    
    with _RATE_LIMIT_LOCK:
        return _unban_ip(ip, actor)


def is_banned_ip(ip: str) -> bool:
    """
    PUBLIC: Thread-safe check if an IP is currently banned.
    
    Handles expiry cleanup automatically.
    
    Args:
        ip: The IP address to check.
    
    Returns:
        True if banned, False otherwise.
    """
    if not _validate_ip(ip):
        return False
    
    with _RATE_LIMIT_LOCK:
        return _is_banned_ip(ip)


# Legacy function: kept for backwards compatibility
def is_banned_safe(ip: str) -> bool:
    """
    Deprecated: Use is_banned_ip() instead (now thread-safe by default).
    """
    return is_banned_ip(ip)


# ============================================================================
# Persistence Functions
# ============================================================================

def _save_bans() -> None:
    """
    Persist bans to JSON file. MUST be called within _RATE_LIMIT_LOCK.
    """
    try:
        with open(BAN_FILE, "w") as f:
            json.dump(banned_ips, f)
    except Exception as e:
        logger.error(f"Failed to save bans to {BAN_FILE}: {e}")


def _save_violations() -> None:
    """
    Persist violation counts to JSON file. MUST be called within _RATE_LIMIT_LOCK.
    """
    try:
        with open(VIOLATIONS_FILE, "w") as f:
            json.dump(violation_counts, f)
    except Exception as e:
        logger.error(f"Failed to save violations to {VIOLATIONS_FILE}: {e}")


def load_bans() -> None:
    """
    Load persisted bans from file (called on startup).
    Filters out invalid IPs to prevent corruption from loading.
    """
    global banned_ips
    try:
        with open(BAN_FILE, "r") as f:
            data = json.load(f)
            # Validate loaded data: filter invalid IPs
            banned_ips = {ip: expiry for ip, expiry in data.items() if _validate_ip(ip)}
            logger.info(f"Loaded {len(banned_ips)} bans from {BAN_FILE}")
    except FileNotFoundError:
        logger.info(f"No existing ban file at {BAN_FILE}. Starting with empty bans.")
        banned_ips = {}
    except Exception as e:
        logger.error(f"Failed to load bans from {BAN_FILE}: {e}")
        banned_ips = {}


def load_violations() -> None:
    """
    Load persisted violation counts from file (called on startup).
    Filters out invalid IPs.
    """
    global violation_counts
    try:
        with open(VIOLATIONS_FILE, "r") as f:
            data = json.load(f)
            # Validate loaded data and filter invalid IPs
            violation_counts = {ip: count for ip, count in data.items() if _validate_ip(ip)}
            logger.info(f"Loaded violation counts from {VIOLATIONS_FILE}")
    except FileNotFoundError:
        logger.debug(f"No existing violations file at {VIOLATIONS_FILE}. Starting fresh.")
        violation_counts = {}
    except Exception as e:
        logger.error(f"Failed to load violations from {VIOLATIONS_FILE}: {e}")
        violation_counts = {}


def handle_request(ip: str) -> str:
    """
    Handle incoming request from IP: check ban status and rate limit.
    
    Thread-safe with comprehensive validation and logging.
    
    Args:
        ip: The client IP address.
    
    Returns:
        Response status message (formatted for HTTP status).
    """
    # Validate IP first
    if not _validate_ip(ip):
        logger.warning(f"Request from invalid IP: {ip}")
        return "400 Bad Request: Invalid IP address."
    
    # Check if IP is banned (thread-safe)
    if is_banned_ip(ip):
        logger.warning(f"Request blocked: IP is banned: {ip}")
        return f"403 Forbidden: Your IP {ip} is banned."
    
    now = time.time()
    
    with _RATE_LIMIT_LOCK:
        # Clean old requests outside the time window
        request_counts[ip] = [t for t in request_counts[ip] if now - t < TIME_WINDOW]
        
        # Check rate limit
        if len(request_counts[ip]) >= _rate_limit_per_min():
            violation_counts[ip] = violation_counts.get(ip, 0) + 1
            current_violations = violation_counts[ip]
            
            logger.warning(
                f"Rate limit exceeded for IP {ip}: violations={current_violations}/{VIOLATION_THRESHOLD}"
            )
            
            # Auto-ban if too many violations
            if current_violations >= VIOLATION_THRESHOLD:
                _ban_ip(ip, duration=DEFAULT_AUTO_BAN_DURATION, reason="rate_limit_violations", actor="auto-ban")
                _save_violations()
                return f"403 Forbidden: Your IP {ip} has been banned due to repeated rate limit violations."
            
            _save_violations()
            return f"429 Too Many Requests: Rate limit exceeded. Violation count: {current_violations}/{VIOLATION_THRESHOLD}"
        
        # Log the request
        request_counts[ip].append(now)
    
    return "200 OK: Request successful."


# ============================================================================
# Initialization Function (call from FastAPI startup event)
# ============================================================================

def initialize_security() -> None:
    """
    Initialize security subsystem by loading persisted bans and violations.
    MUST be called during application startup (e.g., in FastAPI lifespan/startup event).
    Do NOT call at module import time to avoid side effects with relative paths.
    """
    load_bans()
    load_violations()
    logger.info("Security subsystem initialized")