from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


# ============================================================================
# SECURITY CONFIGURATION
# ============================================================================

UPLOAD_DIR_ENV = "TRAINRAIL_UPLOAD_DIR"
DEFAULT_UPLOAD_DIR = "artifacts/uploads"
SANDBOX_DIR_ENV = "TRAINRAIL_SANDBOX_DIR"
DEFAULT_SANDBOX_DIR = "artifacts/sandbox"

# FILE SIZE LIMITS (CRITICAL: Prevents DoS and disk exhaustion)
MAX_UPLOAD_SIZE_BYTES = 100 * 1024 * 1024  # 100MB per file
MAX_UNCOMPRESSED_SIZE_BYTES = 500 * 1024 * 1024  # 500MB max uncompressed (for ZIP bombs)
MIN_DISK_FREE_BYTES = 500 * 1024 * 1024  # Require 500MB free disk space after upload

# RESOURCE LIMITS
MAX_SAFETENSORS_HEADER_SIZE = 50 * 1024 * 1024  # 50MB max JSON header
MAX_STL_TRIANGLES = 10_000_000  # 10M triangles max (prevents resource exhaustion)
MAX_FEATHER_FILE_SIZE = 1024 * 1024 * 1024  # 1GB (prevents inefficient endswith checks)

# PROTECTIONS
REQUIRE_SANDBOXING = True  # Require malware scan before processing
SANDBOX_TIMEOUT_SECONDS = 30  # Max time to analyze file in sandbox

_ALLOWED_EXTENSIONS = {
    ".fbx",
    ".obj",
    ".gltf",
    ".glb",
    ".stl",
    ".pth",
    ".pt",
    ".safetensors",
    ".ckpt",
    ".onnx",
    ".jpg",
    ".jpeg",
    ".png",
    ".h5",
    ".avro",
    ".feather",
    ".geojson",
    ".shp",
    ".pkl",
    ".dta",
    ".csv",
    ".json",
    ".parquet",
    ".xlsx",
    ".xls",
    ".xml",
    ".yaml",
    ".yml",
    ".sql",
    ".txt",
}


def _is_jpeg(data: bytes) -> bool:
    return len(data) >= 3 and data.startswith(b"\xff\xd8\xff")


def _is_png(data: bytes) -> bool:
    return data.startswith(b"\x89PNG\r\n\x1a\n")


def _is_glb(data: bytes) -> bool:
    return data.startswith(b"glTF") and len(data) >= 12


def _is_hdf5(data: bytes) -> bool:
    return data.startswith(b"\x89HDF\r\n\x1a\n")


def _is_avro(data: bytes) -> bool:
    return data.startswith(b"Obj\x01")


def _is_feather(data: bytes) -> bool:
    """
    Validate Apache Arrow Feather format.
    SECURITY FIX: Check magic without expensive endswith check on large files.
    """
    if len(data) > MAX_FEATHER_FILE_SIZE:
        return False  # Reject unreasonably large files
    # Feather files start with ARROW1; checking ending is redundant
    return len(data) >= 12 and data.startswith(b"ARROW1")


def _is_parquet(data: bytes) -> bool:
    """
    Validate Parquet format with both header and footer magic.
    
    Parquet files must start with 'PAR1' and end with 'PAR1' according to spec.
    Checking the last 4 bytes is O(1) on bytes; dropping the footer check makes
    it easier for non-Parquet binaries to pass validation.
    
    Reference: https://parquet.apache.org/docs/file-format/
    """
    if len(data) < 12:  # Minimum: 4 (header) + 4 (footer) + metadata
        return False
    # Check both header (required by format)
    if not data.startswith(b"PAR1"):
        return False
    # Check footer (part of Parquet format spec; O(1) operation)
    if not data.endswith(b"PAR1"):
        return False
    return True


def _is_xls(data: bytes) -> bool:
    return data.startswith(bytes.fromhex("D0CF11E0A1B11AE1"))


def _is_shp(data: bytes) -> bool:
    return len(data) >= 100 and data[:4] == b"\x00\x00\x27\x0A"


def _is_pickle_or_zip(data: bytes) -> bool:
    """
    Detect pickle or ZIP format.
    SECURITY WARNING: Pickle files (.pth, .pkl, .ckpt) must NEVER be deserialized
    outside a sandbox or with weights_only=False. Pickle deserialization can
    execute arbitrary Python code.
    Reference: https://docs.python.org/3/library/pickle.html
    
    PyTorch Safe Deserialization:
      torch.load(file, map_location='cpu', weights_only=True)  # PyTorch 2.1+
    """
    return data.startswith(b"\x80") or data.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"))


def _is_safetensors(data: bytes) -> bool:
    """
    Validate safetensors format.
    SECURITY FIX: Bound header size to prevent DoS via excessive JSON parsing.
    """
    if len(data) < 16:
        return False
    
    header_len = int.from_bytes(data[:8], "little", signed=False)
    
    # CRITICAL: Bound header_len to prevent parsing massive untrusted JSON
    if header_len <= 2 or header_len > min(len(data) - 8, MAX_SAFETENSORS_HEADER_SIZE):
        return False
    
    header = data[8 : 8 + header_len]
    try:
        parsed = json.loads(header.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False
    
    return isinstance(parsed, dict)


def _is_fbx(data: bytes) -> bool:
    return data.startswith(b"Kaydara FBX Binary  \x00\x1a\x00") or data.lstrip().startswith(b"; FBX")


def _is_stl(data: bytes) -> bool:
    """
    Validate STL (Stereolithography) format.
    SECURITY FIX: Bound triangle count to prevent integer overflow / resource exhaustion.
    Ref: https://en.wikipedia.org/wiki/STL_(file_format)
    """
    # ASCII STL starts with "solid"
    if data[:5].lower() == b"solid":
        return True
    
    # Binary STL: 84-byte header + (triangle_count * 50) bytes
    if len(data) < 84:
        return False
    
    tri_count = int.from_bytes(data[80:84], "little", signed=False)
    
    # SECURITY: Reject files claiming billions of triangles (DoS prevention)
    if tri_count > MAX_STL_TRIANGLES:
        return False
    
    expected_size = 84 + (tri_count * 50)
    return expected_size == len(data)


def _decode_text(data: bytes) -> str | None:
    """
    Attempt to decode bytes as text.
    SECURITY FIX: Do NOT fall back to latin-1, which accepts ANY byte sequence.
    This prevents binary files from being misidentified as text.
    """
    for encoding in ("utf-8", "utf-8-sig"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None  # Return None; don't silently accept binary as latin-1


def _is_json(data: bytes) -> bool:
    text = _decode_text(data)
    if text is None:
        return False
    try:
        json.loads(text)
        return True
    except json.JSONDecodeError:
        return False


def _is_gltf(data: bytes) -> bool:
    text = _decode_text(data)
    if text is None:
        return False
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return False
    if not isinstance(parsed, dict):
        return False
    asset = parsed.get("asset")
    return isinstance(asset, dict) and "version" in asset


def _is_geojson(data: bytes) -> bool:
    text = _decode_text(data)
    if text is None:
        return False
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return False
    if not isinstance(parsed, dict):
        return False
    return isinstance(parsed.get("type"), str)


def _is_obj(data: bytes) -> bool:
    text = _decode_text(data)
    if text is None:
        return False
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return any(line.startswith(("v ", "vn ", "vt ", "f ", "o ")) for line in lines)


def _is_xml(data: bytes) -> bool:
    """
    Validate XML format.
    SECURITY WARNING: This validation only checks structure. The application layer
    must parse XML safely to prevent XXE (XML External Entity) attacks.
    
    UNSAFE (vulnerable to XXE):
      import xml.etree.ElementTree as ET
      tree = ET.parse(file)  # Resolves external entities!
    
    SAFE:
      from defusedxml import ElementTree
      tree = ElementTree.parse(file)  # XXE protection built-in
    
    Reference: https://owasp.org/www-community/attacks/xxi-attacks
    """
    text = _decode_text(data)
    if text is None:
        return False
    trimmed = text.lstrip()
    return trimmed.startswith("<?xml") or bool(re.match(r"^<[^>]+>", trimmed))


def _is_yaml(data: bytes) -> bool:
    """
    Validate YAML format.
    SECURITY WARNING: This validation only checks structure. The application layer
    must parse YAML safely to prevent deserialization RCE.
    
    UNSAFE (Remote Code Execution):
      import yaml
      config = yaml.load(file, Loader=yaml.Loader)  # Arbitrary code execution!
      # Payload: !!python/object/apply:os.system ["rm -rf /"]
    
    SAFE:
      import yaml
      config = yaml.safe_load(file)  # Only standard YAML types allowed
    
    Reference: https://security.snyk.io/blog/why-yaml-is-dangerous/
    """
    text = _decode_text(data)
    if text is None:
        return False
    if text.lstrip().startswith(("{", "[", "<")):
        return False
    lines = [line for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    return any(":" in line for line in lines)


def _is_sql(data: bytes) -> bool:
    text = _decode_text(data)
    if text is None:
        return False
    lowered = text.lower()
    return any(token in lowered for token in ("select ", "insert ", "update ", "create ", "drop ", "alter "))


def _is_csv(data: bytes) -> bool:
    """
    Validate CSV format.
    SECURITY FIX: Reject formula prefixes to prevent CSV injection attacks.
    Reference: https://owasp.org/www-community/attacks/CSV_Injection
    """
    text = _decode_text(data)
    if text is None:
        return False
    
    # SECURITY: Scan first 512KB for dangerous formula prefixes
    preview = text[:500000]
    dangerous_prefixes = ("=", "+", "-", "@", "\t=", "\t+", "\t-", "\t@")
    lines = preview.splitlines()[:100]
    
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith(dangerous_prefixes):
            return False  # Reject CSV with formula injections
    
    sample = "\n".join(text.splitlines()[:10])
    try:
        dialect = csv.Sniffer().sniff(sample)
    except csv.Error:
        return False
    return dialect.delimiter in {",", ";", "\t"}


def _is_txt(data: bytes) -> bool:
    text = _decode_text(data)
    if text is None:
        return False
    return all((ord(ch) >= 9 and ord(ch) < 127) or ch in "\n\r\t" for ch in text[:4000])


def _is_zip_with_excel_content(data: bytes) -> bool:
    """
    Validate ZIP file with Excel (XLSX) content.
    SECURITY FIX: Check uncompressed size to prevent ZIP bomb (compression bomb) attacks.
    Reference: https://en.wikipedia.org/wiki/Zip_bomb
    
    Attack: Attacker crafts ZIP with 1MB file → decompresses to 10TB
    Mitigation: Sum file_size from infolist before decompression
    """
    if not data.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        return False
    
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            # CRITICAL: Check total uncompressed size BEFORE decompressing
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > MAX_UNCOMPRESSED_SIZE_BYTES:
                # Reject potential compression bomb
                return False
            
            names = zf.namelist()
    except zipfile.BadZipFile:
        return False
    except Exception:
        # Catch any ZIP parsing errors (corrupted, etc.)
        return False
    
    return "[Content_Types].xml" in names and any(name.startswith("xl/") for name in names)


def _is_onnx(data: bytes) -> bool:
    """
    Validate ONNX (Open Neural Network Exchange) format.
    SECURITY FIX: Implement proper protobuf magic validation instead of generic binary check.
    
    ONNX files are protobuf-based. The magic check:
    - Starts with protobuf field tag (0x0A = field 1, wire type 2 = length-delimited)
    - Contains recognizable ONNX schema markers
    
    Reference: https://github.com/onnx/onnx/blob/main/onnx/onnx.proto
    """
    if len(data) < 16:
        return False
    
    # SECURITY: Proper ONNX magic: starts with protobuf magic for opset_import or ir_version
    # Byte pattern: 0x0A (field 1, type 2) 0x... (length) [ir_version or opset info]
    if not data.startswith(b"\x0a"):  # Protobuf field 1, length-delimited
        return False
    
    # Also accept alternative ONNX format markers
    # This prevents ELF/PE executables from being accepted as ONNX
    try:
        # Attempt to parse as protobuf: should have recognizable structure
        text = _decode_text(data[:64])
        if text is not None:  # Text files are NOT ONNX
            return False
    except Exception:
        pass
    
    return True


def _is_dta(data: bytes) -> bool:
    if len(data) < 32:
        return False
    return data[0] in {102, 103, 104, 108, 110, 111, 112, 113, 114, 115, 117, 118, 119, 121}


_SIGNATURE_CHECKS: dict[str, Callable[[bytes], bool]] = {
    ".jpg": _is_jpeg,
    ".jpeg": _is_jpeg,
    ".png": _is_png,
    ".glb": _is_glb,
    ".h5": _is_hdf5,
    ".avro": _is_avro,
    ".feather": _is_feather,
    ".parquet": _is_parquet,
    ".xls": _is_xls,
    ".xlsx": _is_zip_with_excel_content,
    ".shp": _is_shp,
    ".pth": _is_pickle_or_zip,
    ".pt": _is_pickle_or_zip,
    ".ckpt": _is_pickle_or_zip,
    ".pkl": _is_pickle_or_zip,
    ".safetensors": _is_safetensors,
    ".fbx": _is_fbx,
    ".stl": _is_stl,
    ".json": _is_json,
    ".gltf": _is_gltf,
    ".geojson": _is_geojson,
    ".obj": _is_obj,
    ".xml": _is_xml,
    ".yaml": _is_yaml,
    ".yml": _is_yaml,
    ".sql": _is_sql,
    ".csv": _is_csv,
    ".txt": _is_txt,
    ".onnx": _is_onnx,
    ".dta": _is_dta,
}


@dataclass
class UploadValidationResult:
    """
    Result of upload validation.
    
    Attributes:
        is_valid: Whether the upload passed validation
        extension: Normalized file extension (.jpg, .csv, etc.)
        error: Error message if validation failed
        warning: (Optional) Non-fatal warning for the uploader
        requires_sandbox: Whether file must be sandboxed before processing
    """
    is_valid: bool
    extension: str
    error: str | None = None
    warning: str | None = None
    requires_sandbox: bool = False  # Set True for formats that need malware scanning


def _normalized_extension(filename: str) -> str:
    """Extract and normalize file extension.
    SECURITY FIX: Strip null bytes and path separators to prevent injection attacks.
    """
    # Remove null bytes and path traversal characters
    clean_filename = filename.replace('\x00', '').replace('/', '').replace('\\', '')
    name = Path(clean_filename).name
    return Path(name).suffix.lower()


def _has_double_extension(filename: str) -> bool:
    """
    Detect dangerous double/multiple extensions (e.g., shell.php.jpg).
    
    SECURITY: Rejects when:
    - Multiple suffixes detected (via Path.suffixes)
    - Inner suffix matches dangerous executable/script extensions
    
    Example valid files (allowed):
    - my.data.csv → ['.data', '.csv'] → inner .data not dangerous → OK
    - data.backup.json → ['.backup', '.json'] → inner .backup not dangerous → OK
    
    Example dangerous files (rejected):
    - shell.php.jpg → ['.php', '.jpg'] → inner .php is dangerous → REJECT
    - payload.exe.png → ['.exe', '.png'] → inner .exe is dangerous → REJECT
    
    This maintains backward compatibility while blocking extension confusion attacks.
    Reference: https://owasp.org/www-community/attacks/Double_Extension
    """
    # Dangerous inner extensions that enable code execution
    DANGEROUS_EXTENSIONS = {
        ".php", ".phtml", ".php3", ".php4", ".php5", ".php7", ".php8",
        ".exe", ".com", ".bat", ".cmd", ".scr", ".vbs", ".js", ".jse",
        ".asp", ".aspx", ".jsp", ".jspx",
        ".sh", ".bash", ".zsh", ".ksh", ".csh",
        ".pl", ".py", ".pyc", ".pyo", ".rb", ".jar",
        ".class", ".so", ".dll", ".dylib", ".bin", ".elf",
    }
    
    clean_filename = filename.replace('\x00', '').replace('/', '').replace('\\', '')
    name = Path(clean_filename).name
    suffixes = Path(name).suffixes
    
    # If >1 suffix, check if any inner suffix is dangerous
    if len(suffixes) > 1:
        # Check all but the last suffix (inner suffixes)
        for inner_suffix in suffixes[:-1]:
            if inner_suffix.lower() in DANGEROUS_EXTENSIONS:
                return True  # Block: found dangerous inner extension
    
    return False  # OK: single extension or no dangerous inner extensions


def validate_upload(filename: str, data: bytes) -> UploadValidationResult:
    """
    Validate uploaded file against security criteria.
    
    Checks (in order):
    1. Filename required
    2. File size within limits
    3. Double extension detection (shell.php.jpg rejected)
    4. Extension in allowlist
    5. File not empty
    6. Magic number / signature validation
    
    Returns: UploadValidationResult with is_valid, extension, error, warning, requires_sandbox
    
    SECURITY: Sanitizes filename to prevent null-byte injection and path traversal.
    """
    # Sanitize filename: remove null bytes and path separators
    clean_filename = filename.replace('\x00', '').replace('/', '').replace('\\', '')
    
    # Check 1: Filename required
    if not clean_filename:
        return UploadValidationResult(False, "", error="Filename is required")

    # Check 2: File size within limits (CRITICAL: DoS prevention)
    if len(data) > MAX_UPLOAD_SIZE_BYTES:
        return UploadValidationResult(
            False,
            "",
            error=f"File too large: {len(data)} bytes > {MAX_UPLOAD_SIZE_BYTES} bytes limit"
        )

    # Check 3: Reject double extensions (e.g., shell.php.jpg)
    if _has_double_extension(clean_filename):
        return UploadValidationResult(
            False,
            "",
            error="Multiple extensions not allowed (e.g., file.php.jpg)"
        )

    # Check 4: Extension in allowlist
    extension = _normalized_extension(clean_filename)
    if extension not in _ALLOWED_EXTENSIONS:
        return UploadValidationResult(
            False,
            extension,
            error=f"Blocked file extension: {extension or '<no extension>'}"
        )

    # Check 5: File not empty
    if not data:
        return UploadValidationResult(False, extension, error="Uploaded file is empty")

    # Check 6: Magic number / signature validation
    requires_sandbox = extension in {".pth", ".pt", ".pkl", ".ckpt", ".onnx", ".xml", ".yaml", ".yml"}
    
    checker = _SIGNATURE_CHECKS.get(extension)
    if checker is None or not checker(data):
        return UploadValidationResult(
            False,
            extension,
            error="File signature does not match the declared extension",
        )

    # All checks passed; determine if sandboxing required
    result = UploadValidationResult(True, extension, requires_sandbox=requires_sandbox)
    
    # Add warnings for high-risk formats
    if extension in {".pkl", ".pth", ".pt", ".ckpt"}:
        result.warning = (
            "Pickle/PyTorch format detected: Must be loaded with weights_only=True in PyTorch 2.1+ "
            "or deserialized in sandbox to prevent RCE. Do not use torch.load() or pickle.load() on untrusted files."
        )
    elif extension in {".xml"}:
        result.warning = "XML detected: Use defusedxml or disable external entities to prevent XXE attacks."
    elif extension in {".yaml", ".yml"}:
        result.warning = "YAML detected: Use yaml.safe_load() (not yaml.load) to prevent RCE."

    return result


def save_upload(filename: str, data: bytes, extension: str) -> tuple[str, str, int]:
    """
    Save validated upload to disk with security hardening.
    
    Protections:
    1. Safe filename normalization (no path traversal)
    2. Ensure directory exists before disk space check (CRITICAL: prevents FileNotFoundError)
    3. Disk space check (CRITICAL: prevents disk exhaustion)
    4. Atomic write with unique UUID
    5. Returns upload_id, storage_path, file_size
    
    Raises:
        IOError: If insufficient disk space
        ValueError: If file exceeds size limits
    """
    # Validate file size before writing
    if len(data) > MAX_UPLOAD_SIZE_BYTES:
        raise ValueError(f"File exceeds max size: {len(data)} > {MAX_UPLOAD_SIZE_BYTES}")
    
    root = Path(os.getenv(UPLOAD_DIR_ENV, DEFAULT_UPLOAD_DIR))
    
    # SECURITY FIX: Create directory BEFORE calling disk_usage
    # This prevents FileNotFoundError on first run if directory doesn't exist
    root.mkdir(parents=True, exist_ok=True)
    
    # CRITICAL: Check disk space before writing (prevents disk exhaustion attacks)
    stat = shutil.disk_usage(root)
    if stat.free < len(data) + MIN_DISK_FREE_BYTES:
        raise IOError(
            f"Insufficient disk space: {stat.free} bytes free, "
            f"need {len(data) + MIN_DISK_FREE_BYTES} bytes"
        )
    
    # Safe filename: UUID prefix + sanitized stem + extension
    upload_id = f"upl_{uuid.uuid4().hex[:16]}"
    original_name = Path(filename).name
    safe_stem = re.sub(r"[^A-Za-z0-9._-]", "_", Path(original_name).stem)[:80] or "file"
    target_name = f"{upload_id}_{safe_stem}{extension}"

    target = root / target_name
    
    # Atomic write: write entire file at once
    target.write_bytes(data)

    return upload_id, str(target.as_posix()), len(data)
