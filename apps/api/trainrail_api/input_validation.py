import re
import unicodedata
from enum import Enum
from dataclasses import dataclass


# ─────────────────────────────────────────────
#  Input Type Definitions
# ─────────────────────────────────────────────

class InputType(Enum):
    """Define what kind of input you're validating."""
    USERNAME        = "username"        # Letters, numbers, underscore, hyphen
    EMAIL           = "email"           # Standard email format
    NAME            = "name"            # Letters, spaces, hyphens, apostrophes
    PLAIN_TEXT      = "plain_text"      # Letters, numbers, spaces, basic punctuation
    NUMERIC         = "numeric"         # Numbers only (int or float)
    ALPHANUMERIC    = "alphanumeric"    # Letters and numbers only
    PHONE           = "phone"           # Numbers, +, -, spaces, parentheses
    URL             = "url"             # Safe URLs (http/https only)
    DATE            = "date"            # YYYY-MM-DD format
    ADDRESS         = "address"         # Letters, numbers, spaces, commas, dots, hyphens


# ─────────────────────────────────────────────
#  Validation Result
# ─────────────────────────────────────────────

@dataclass
class ValidationResult:
    is_valid: bool
    sanitized_value: str = ""
    error: str = ""

    def __bool__(self):
        return self.is_valid


# ─────────────────────────────────────────────
#  Whitelist Patterns (ONLY these are allowed)
# ─────────────────────────────────────────────

WHITELIST_PATTERNS = {
    InputType.USERNAME:     r'^[a-zA-Z0-9_\-]{3,32}$',
    InputType.EMAIL:        r'^[a-zA-Z0-9._%+\-]{1,64}@[a-zA-Z0-9.\-]{1,255}\.[a-zA-Z]{2,10}$',
    InputType.NAME:         r"^[a-zA-Z\s'\-]{2,64}$",
    InputType.PLAIN_TEXT:   r"^[a-zA-Z0-9\s.,!?'\-@#&()]{1,500}$",
    InputType.NUMERIC:      r'^-?\d+(\.\d+)?$',
    InputType.ALPHANUMERIC: r'^[a-zA-Z0-9]{1,128}$',
    InputType.PHONE:        r'^\+?[\d\s\-()]{7,20}$',
    InputType.URL:          r'^https?://[a-zA-Z0-9\-._~:/?#\[\]@!$&\'()*+,;=%]{1,2048}$',
    InputType.DATE:         r'^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$',
    InputType.ADDRESS:      r'^[a-zA-Z0-9\s.,\-#]{5,200}$',  # Removed / to prevent path traversal
}

# Enforced length limits per type
LENGTH_LIMITS = {
    InputType.USERNAME:     (3,   32),
    InputType.EMAIL:        (6,   254),
    InputType.NAME:         (2,   64),
    InputType.PLAIN_TEXT:   (1,   500),
    InputType.NUMERIC:      (1,   32),
    InputType.ALPHANUMERIC: (1,   128),
    InputType.PHONE:        (7,   20),
    InputType.URL:          (10,  2048),
    InputType.DATE:         (10,  10),
    InputType.ADDRESS:      (5,   200),
}


# ─────────────────────────────────────────────
#  Core Validator
# ─────────────────────────────────────────────

def validate_input(value: str, input_type: InputType) -> ValidationResult:
    """
    Validate input against a strict whitelist.
    Anything not explicitly allowed is rejected.

    Args:
        value:      The raw input string to validate.
        input_type: The expected type of the input (from InputType enum).

    Returns:
        ValidationResult with is_valid, sanitized_value, and error message.
    """

    # ── Step 1: Type check ──
    if not isinstance(value, str):
        return ValidationResult(False, error="Input must be a string.")

    # ── Step 2: Normalize unicode (prevent homoglyph/encoding attacks) ──
    try:
        value = unicodedata.normalize("NFKC", value)
    except Exception:
        return ValidationResult(False, error="Invalid character encoding.")

    # ── Step 3: Strip leading/trailing whitespace ──
    value = value.strip()

    # ── Step 4: Reject empty input ──
    if not value:
        return ValidationResult(False, error="Input cannot be empty.")

    # ── Step 5: Enforce length limits ──
    min_len, max_len = LENGTH_LIMITS[input_type]
    if len(value) < min_len:
        return ValidationResult(False, error=f"Input too short (min {min_len} characters).")
    if len(value) > max_len:
        return ValidationResult(False, error=f"Input too long (max {max_len} characters).")

    # ── Step 6: Reject null bytes ──
    if '\x00' in value:
        return ValidationResult(False, error="Null bytes are not allowed.")

    # ── Step 7: Reject non-printable / control characters ──
    if any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs', 'Co', 'Cn') for c in value):
        return ValidationResult(False, error="Input contains disallowed control characters.")

    # ── Step 8: Whitelist regex match (THE core check) ──
    pattern = WHITELIST_PATTERNS[input_type]
    if not re.fullmatch(pattern, value):
        return ValidationResult(
            False,
            error=f"Input contains characters not allowed for type '{input_type.value}'."
        )

    # ── Step 9: Extra check for URLs — block non-http(s) schemes ──
    if input_type == InputType.URL:
        if not value.lower().startswith(("http://", "https://")):
            return ValidationResult(False, error="Only http:// and https:// URLs are allowed.")
        # Block localhost / internal IPs
        blocked_hosts = ("localhost", "127.", "0.0.0.0", "::1", "169.254.", "10.", "192.168.", "172.")
        lower = value.lower()
        if any(h in lower for h in blocked_hosts):
            return ValidationResult(False, error="Internal/local URLs are not allowed.")

    # ── All checks passed ──
    return ValidationResult(True, sanitized_value=value)


# ─────────────────────────────────────────────
#  Convenience Wrapper
# ─────────────────────────────────────────────

def validate_form(fields: dict[str, tuple[str, InputType]]) -> dict[str, ValidationResult]:
    """
    Validate multiple form fields at once.

    Args:
        fields: { "field_name": (raw_value, InputType) }

    Returns:
        { "field_name": ValidationResult }

    Example:
        results = validate_form({
            "username": (request.form["username"], InputType.USERNAME),
            "email":    (request.form["email"],    InputType.EMAIL),
        })
    """
    return {
        field_name: validate_input(raw_value, input_type)
        for field_name, (raw_value, input_type) in fields.items()
    }


def is_form_valid(results: dict[str, ValidationResult]) -> bool:
    """Returns True only if ALL fields passed validation."""
    return all(r.is_valid for r in results.values())



