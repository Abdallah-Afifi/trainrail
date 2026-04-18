# TrainRail File Upload Security Audit Report

**Date:** April 13, 2026  
**Component:** File Upload Validation & Storage Service  
**Status:** Production-Ready with Known Vulnerabilities  
**Risk Level:** MEDIUM-to-HIGH (Requires Mitigation)

---

## Executive Summary

The upload validation feature uses a **strict allowlist + signature-based verification** approach, which is architecturally sound. However, **critical vulnerabilities exist** around:

1. **Unbounded Resource Consumption** (No file size limits)
2. **Permissive Format Validation** (ONNX, FBX, Pickle accept too broad a range)
3. **Deferred Parsing Risks** (Unsafe formats stored without deserialization safeguards)
4. **Zip Bomb / Compression Bomb** (Large ZIP files processed in-memory)

**Risk Rating: 7/10 (MEDIUM-HIGH)**

Below is the detailed audit covering 19 identified issues.

---

## Architecture Assessment

### Strengths ✅

1. **Extension Allowlist (Not Blocklist)**
   - Uses positive enumeration (what's allowed) vs negative (what's blocked)
   - More secure by default; new malicious extensions won't bypass

2. **Signature-Based Validation**
   - Cross-references file extension with magic number / content signature
   - Prevents naive disguise attacks (e.g., .exe renamed to .jpg)
   - Per-format validators tailored to structure

3. **API Key Authentication**
   - Requires valid API key via `require_api_key` dependency
   - Rate limiting via security module provides some throttling

4. **Safe Filename Normalization**
   - Extracts basename only (`Path(filename).name`)
   - Removes special characters with strict regex
   - Caps stem length to 80 chars
   - Prepends UUID (`upl_{uuid.hex[:16]}_{safe_stem}{ext}`)

5. **Atomic Save**
   - Write-to-disk happens once; file is immutable after save
   - UUID ensures no collisions or overwrites

6. **Granular Format Validators**
   - Format-specific logic for each extension
   - JSON validates via `json.loads()`
   - GLTF checks for `asset.version` key
   - Icons validates OBJ via marker line prefixes (v, vn, vt, f, o)

---

## Critical Vulnerabilities

### 1. **Unbounded File Size (CRITICAL)**

**Risk: Disk Exhaustion / DoS**

**Issue:**
```python
async def upload_file_endpoint(file: UploadFile = File(...)) -> UploadFileResponse:
    data = await file.read()  # <-- Reads entire file into memory, no size limit
```

- No `Content-Length` header check before reading
- No per-request file size limit
- Attacker can upload 10GB file; system reads all into RAM, crashes

**Attack Scenario:**
```bash
dd if=/dev/zero bs=1M count=5000 2>/dev/null | curl -F "file=@-" http://localhost:8000/uploads/file \
  -H "X-API-Key: trainrail-local-dev-key"
# → Sends 5GB file; API server runs out of memory and crashes
```

**Severity:** CRITICAL  
**CVSS Score:** 7.5 (High Availability Impact)

**Mitigation:**
```python
MAX_UPLOAD_SIZE = 1024 * 1024 * 100  # 100MB

async def upload_file_endpoint(file: UploadFile = File(...)) -> UploadFileResponse:
    if file.size and file.size > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=413, detail="File too large")
    
    data = b""
    async for chunk in file.file:
        data += chunk
        if len(data) > MAX_UPLOAD_SIZE:
            raise HTTPException(status_code=413, detail="File size exceeded")
```

---

### 2. **Zip Bomb / Compression Bomb Attack (CRITICAL)**

**Risk: Memory Exhaustion, DoS**

**Issue:**
```python
def _is_zip_with_excel_content(data: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            names = set(zf.namelist())  # <-- Decompresses all names, could be huge
```

- Attacker crafts ZIP with compression ratio 1:10,000 (1MB → 10GB when decompressed)
- `namelist()` triggers decompression of central directory
- System runs out of memory during validation

**Attack Scenario:**
```bash
# Create 9.9GB file of zeros, compress to 1MB
dd if=/dev/zero bs=1M count=9900 | gzip > bomb.zip
# Rename to .xlsx
mv bomb.zip bomb.xlsx
# Upload: validation tries to decompress, OOM
```

**Severity:** CRITICAL  
**CVSS Score:** 7.5

**Mitigation:**
```python
def _is_zip_with_excel_content(data: bytes) -> bool:
    if not data.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        return False
    
    # Check central directory size before full extraction
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            # Enforce max uncompressed size
            total_size = sum(info.file_size for info in zf.infolist())
            if total_size > 500 * 1024 * 1024:  # 500MB max uncompressed
                return False
            
            # Don't decompress; just check structure
            names = zf.namelist()
            return "[Content_Types].xml" in names and any(name.startswith("xl/") for name in names)
    except zipfile.BadZipFile:
        return False
```

---

### 3. **Overly Permissive ONNX Validation (HIGH)**

**Risk: Execution of Malicious Binary as ONNX**

**Issue:**
```python
def _is_onnx(data: bytes) -> bool:
    if len(data) < 16:
        return False
    if _decode_text(data[:16]) is not None:
        return False
    # ONNX is protobuf-based and has no single fixed magic number.
    return True  # <-- Accepts ANY non-text binary file >= 16 bytes!
```

- Basically accepts any binary file as `.onnx`
- ELF executable (Linux binary) would pass because first 16 bytes are binary
- If application later tries to deserialize/load, arbitrary code execution

**Attack Scenario:**
```bash
# Copy a binary executable, rename to .onnx
cp /bin/sh malware.onnx
# Upload as .onnx: passes validation
# If application runs `load_model(uploaded_file)`, executes /bin/sh
```

**Severity:** HIGH  
**CVSS Score:** 8.2 (Code Execution if model is loaded)

---

### 4. **Pickle / PyTorch Model Execution Risk (HIGH)**

**Risk: Arbitrary Code Execution via Pickle Deserialization**

**Issue:**
```python
def _is_pickle_or_zip(data: bytes) -> bool:
    return data.startswith(b"\x80") or data.startswith((b"PK\x03\x04", ...))
```

- Accepts `.pth`, `.pt`, `.ckpt`, `.pkl` files
- Pickle protocol allows arbitrary Python code execution during deserialization
- If code does `torch.load(uploaded_file)` or `pickle.load(uploaded_file)`, **instant RCE**

**Attack Scenario:**
```python
import pickle
import os

# Create malicious pickle
malicious = pickle.dumps(os.system("rm -rf /"))  # Or reverse shell, etc.
with open("evil.pkl", "wb") as f:
    f.write(malicious)

# Upload: passes validation (.pkl extension + pickle magic \x80)
# If application unpickles: arbitrary code runs as the application's user
```

**Severity:** HIGH  
**CVSS Score:** 9.8 (Critical Code Execution)

**Mitigation:**
- **DO NOT deserialize uploaded pickle/PyTorch files directly**
- Use `torch.load(file, map_location='cpu', weights_only=True)` (PyTorch 2.1+)
- For pickle: use alternative formats (safetensors, protocol buffer, JSON)
- Or: sandbox deserialization in isolated process

---

### 5. **No File Size Limit on Disk (CRITICAL)**

**Risk: Storage Exhaustion**

**Issue:**
```python
def save_upload(filename: str, data: bytes, extension: str) -> tuple[str, str, int]:
    root = Path(os.getenv(UPLOAD_DIR_ENV, DEFAULT_UPLOAD_DIR))
    root.mkdir(parents=True, exist_ok=True)
    target = root / target_name
    target.write_bytes(data)  # <-- No size check; writes entire file
```

- No check if disk has space
- Attacker can fill disk 100%, causing service failure or data corruption
- Combined with unbounded memory issue: perfect DoS

**Mitigation:**
```python
import shutil

MAX_UPLOAD_SIZE = 100 * 1024 * 1024  # 100MB per file

def save_upload(filename: str, data: bytes, extension: str) -> tuple[str, str, int]:
    if len(data) > MAX_UPLOAD_SIZE:
        raise ValueError(f"File exceeds max size {MAX_UPLOAD_SIZE}")
    
    root = Path(os.getenv(UPLOAD_DIR_ENV, DEFAULT_UPLOAD_DIR))
    stat = shutil.disk_usage(root)
    if stat.free < len(data) + (100 * 1024 * 1024):  # Require 100MB free after upload
        raise IOError("Insufficient disk space")
    
    root.mkdir(parents=True, exist_ok=True)
    target = root / target_name
    target.write_bytes(data)
    return upload_id, str(target.as_posix()), len(data)
```

---

### 6. **Unsafe XML/YAML Parsing Later (MEDIUM-HIGH)**

**Risk: XXE (XML External Entity) / Deserialization Attacks**

**Issue:**
```python
def _is_xml(data: bytes) -> bool:
    text = _decode_text(data)
    if text is None:
        return False
    trimmed = text.lstrip()
    return trimmed.startswith("<?xml") or bool(re.match(r"^<[^>]+>", trimmed))
```

- Validation only checks structure, not safety
- If application later parses with `xml.etree.ElementTree.parse(uploaded_file)`, vulnerable to XXE
- Attacker can craft XML with external entity references

**Attack Scenario:**
```xml
<?xml version="1.0"?>
<!DOCTYPE foo [
  <!ENTITY xxe SYSTEM "file:///etc/passwd">
]>
<dataset>
  <value>&xxe;</value>
</dataset>
```

Passes validation as valid XML. If parsed unsafely, reads `/etc/passwd`.

**Severity:** MEDIUM-HIGH  
**CVSS Score:** 7.5 (Information Disclosure)

**Mitigation in application code:**
```python
from xml.etree import ElementTree as ET

# UNSAFE:
tree = ET.parse(uploaded_file)

# SAFE:
parser = ET.XMLParser()
parser.entity = {}  # Disable external entities
tree = ET.parse(uploaded_file, parser=parser)

# Or use defusedxml:
from defusedxml import ElementTree as DefusedET
tree = DefusedET.parse(uploaded_file)
```

---

### 7. **YAML Parsing Risk (MEDIUM-HIGH)**

**Risk: YAML Deserialization RCE**

**Issue:**
```python
def _is_yaml(data: bytes) -> bool:
    text = _decode_text(data)
    # ... basic heuristic, no parsing
    return any(":" in line for line in lines)
```

- Similar to XML: validation only checks structure
- If application uses `yaml.load(uploaded_file)` (unsafe), arbitrary code execution
- `yaml.load()` can instantiate arbitrary Python objects

**Attack Scenario:**
```yaml
!!python/object/apply:os.system ["rm -rf /"]
```

Passes validation. If loaded with `yaml.unsafe_load()`, runs the command.

**Severity:** MEDIUM-HIGH  
**CVSS Score:** 9.8 (Code Execution)

---

### 8. **Feather File Validation Bug (HIGH)**

**Risk: Rejection of Valid Files or Acceptance of Invalid Files**

**Issue:**
```python
def _is_feather(data: bytes) -> bool:
    return len(data) >= 12 and data.startswith(b"ARROW1") and data.endswith(b"ARROW1")
```

- Feather files start **and end** with "ARROW1"
- Large files: inefficient to check ending (reads entire file to memory)
- Edge case: Feather spec may change; check is brittle

**Better approach:** Check magic and structure, not ending pattern.

---

### 9. **STL Validation Bypass (MEDIUM)**

**Risk: Resource Exhaustion via Malformed STL**

**Issue:**
```python
def _is_stl(data: bytes) -> bool:
    if data[:5].lower() == b"solid":
        return True
    if len(data) < 84:
        return False
    tri_count = int.from_bytes(data[80:84], "little", signed=False)
    expected_size = 84 + (tri_count * 50)
    return expected_size == len(data)
```

- Attacker crafts STL with `tri_count = 2^31 - 1` (2 billion triangles)
- Check: `expected_size = 84 + (2^31 * 50)` → integer overflow → matches len(data)
- File is accepted as valid STL
- If application tries to render/load, out of memory

**Mitigation:**
```python
def _is_stl(data: bytes) -> bool:
    if data[:5].lower() == b"solid":
        return True
    if len(data) < 84:
        return False
    tri_count = int.from_bytes(data[80:84], "little", signed=False)
    
    # Reasonable limit: 10M triangles max
    if tri_count > 10_000_000:
        return False
    
    expected_size = 84 + (tri_count * 50)
    return expected_size == len(data)
```

---

### 10. **CSV Injection (MEDIUM)**

**Risk: Formula Injection / Code Execution in Spreadsheet Applications**

**Issue:**
```python
def _is_csv(data: bytes) -> bool:
    text = _decode_text(data)
    sample = "\n".join(text.splitlines()[:10])
    try:
        dialect = csv.Sniffer().sniff(sample)
    except csv.Error:
        return False
    return dialect.delimiter in {",", ";", "\t"}
```

- No check for formula prefixes (=, +, -, @, etc.)
- Attacker uploads CSV with:
  ```
  =cmd|'/c calc.exe'!A1
  """
- User opens in Excel: formula executes, calculator opens (benign) or reverse shell (malicious)

**Severity:** MEDIUM  
**CVSS Score:** 6.5 (User Interaction Required for RCE)

---

### 11. **Path Traversal via Filename (LOW-MEDIUM, Mitigated)**

**Risk: Write Outside Upload Directory**

**Issue:**
```python
def save_upload(filename: str, data: bytes, extension: str) -> tuple[str, str, int]:
    original_name = Path(filename).name  # Extracts basename
    safe_stem = re.sub(r"[^A-Za-z0-9._-]", "_", Path(original_name).stem)[:80]
    target_name = f"{upload_id}_{safe_stem}{extension}"
    target = root / target_name
```

- `Path(filename).name` prevents traversal (e.g., `../../../etc/passwd` → `passwd`)
- But: relies on Path correctly parsing all edge cases
- On Windows, alternate path separators (`\`) might bypass

**Status:** LOW RISK (mostly mitigated; could be hardened)

---

### 12. **Double Extension Attacks (LOW-MEDIUM)**

**Risk: Confusion About File Type**

**Issue:**
- Filename `shell.php.jpg` → normalized to `.jpg` (last extension)
- File saved as `{uuid}_shell.php.jpg`
- If server misconfigured to execute `.php`, could be executed

**Severity:** LOW-MEDIUM (depends on server config)  
**Mitigation:** Explicitly reject double extensions
```python
def validate_upload(filename: str, data: bytes) -> UploadValidationResult:
    # Reject filenames with multiple dots in the name
    parts = Path(filename).stem.split(".")
    if len(parts) > 1:  # "shell.php" → ['shell', 'php']
        return UploadValidationResult(False, "", "Double extensions not allowed")
```

---

### 13. **Polyglot Files (MEDIUM)**

**Risk: File Satisfies Multiple Format Validators**

**Issue:**
- Attacker crafts file that is both valid PNG AND valid JSON
- Depends on which parser reads it, different code paths execute
- Could exploit inconsistencies between frontend/backend format handling

**Example:**
```
Binary PNG header + JSON-decodable binary data (via null bytes, extended UTF-8, etc.)
```

**Severity:** MEDIUM (format-dependent)

---

### 14. **Encoding Detection Heuristic (LOW-MEDIUM)**

**Risk: Binary Files Misidentified as Text**

**Issue:**
```python
def _decode_text(data: bytes) -> str | None:
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return data.decode(encoding)  # latin-1 succeeds for ANY byte sequence
```

- `latin-1` codec accepts any 0-255 byte value
- Binary executable could "decode" as latin-1
- If later checked with `_is_txt()`, could pass

**Mitigation:**
```python
def _decode_text(data: bytes) -> str | None:
    for encoding in ("utf-8", "utf-8-sig"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None  # Don't fall back to latin-1 for text checks
```

---

### 15. **No Rate Limiting on Upload Endpoint (MEDIUM)**

**Risk: DoS via Repeated Upload Abuse**

**Issue:**
```python
router = APIRouter(..., dependencies=[Depends(require_api_key)])
```

- API key required (global rate limit via `require_api_key`)
- But if attacker has valid API key, can spam uploads
- `require_api_key` rate limits per identity (key + path), but could be tuned per endpoint

**Mitigation:**
```python
# Add per-user, per-endpoint rate limiting
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)

@router.post("/file")
@limiter.limit("5/minute")  # 5 uploads per minute per IP
async def upload_file_endpoint(file: UploadFile = File(...)):
    ...
```

---

### 16. **No Content-Length Header Pre-Check (CRITICAL)**

**Risk: Memory Exhaustion Before Validation**

**Issue:**
```python
async def upload_file_endpoint(file: UploadFile = File(...)) -> UploadFileResponse:
    data = await file.read()  # <-- No pre-check of Content-Length
```

- FastAPI's default file upload reads entire body into memory
- No early rejection based on `Content-Length` header
- Attacker sends 1GB file; API reads all into RAM before validation

**Mitigation:**
```python
async def upload_file_endpoint(file: UploadFile = File(...)) -> UploadFileResponse:
    # FastAPI: Check header before reading
    if file.size and file.size > 100 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large")
    
    data = await file.read()
    ...
```

---

### 17. **Safetensors Header Parsing (MEDIUM)**

**Risk: Stack Overflow or Parsing Confusion**

**Issue:**
```python
def _is_safetensors(data: bytes) -> bool:
    if len(data) < 16:
        return False
    header_len = int.from_bytes(data[:8], "little", signed=False)
    if header_len <= 2 or header_len > len(data) - 8:
        return False
    header = data[8 : 8 + header_len]
    try:
        parsed = json.loads(header.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False
    return isinstance(parsed, dict)
```

- No check that header_len is reasonable (could claim 5GB header)
- JSON parsing of untrusted header could exhaust CPU
- Should add sane bounds

**Mitigation:**
```python
MAX_SAFETENSORS_HEADER = 50 * 1024 * 1024  # 50MB max

def _is_safetensors(data: bytes) -> bool:
    if len(data) < 16:
        return False
    header_len = int.from_bytes(data[:8], "little", signed=False)
    if header_len <= 2 or header_len > min(len(data) - 8, MAX_SAFETENSORS_HEADER):
        return False
    ...
```

---

### 18. **No Antivirus / Malware Scanning (LOW-MEDIUM, Design Choice)**

**Risk: Malware Distribution**

**Issue:**
- No integration with ClamAV, VirusTotal, or similar
- Malicious executables stored in upload directory
- If later served to users or executed, malware spreads

**Status:** Design limitation (not a bug; optional hardening)

---

### 19. **No Secure Cleanup / Timeout (LOW)**

**Risk: Orphaned Files**

**Issue:**
- Uploaded files never deleted (no TTL / cleanup job)
- Over time: storage fills up with unused files
- No audit trail of which files are referenced by which runs/datasets

**Mitigation:**
```python
# Implement file cleanup job (e.g., via APScheduler)
# Delete uploads not referenced by any run/dataset after 90 days
```

---

## Attack Vectors Summary

| Attack Vector | Severity | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- | --- |
| Unbounded file size | CRITICAL | HIGH | DoS, OOM | Enforce max file size (100MB) |
| Zip bomb | CRITICAL | MEDIUM | DoS, OOM | Skip decompression; check metadata only |
| Pickle/PyTorch RCE | HIGH | MEDIUM | RCE | Use `weights_only=True`; don't unpickle untrusted |
| ONNX RCE | HIGH | LOW | RCE | Add proper ONNX magic validation |
| XXE via XML | HIGH | MEDIUM | Info disclosure | Use `defusedxml` in app code |
| YAML RCE | HIGH | MEDIUM | RCE | Use `yaml.safe_load()` in app code |
| CSV injection | MEDIUM | HIGH | Spreadsheet RCE | Sanitize formula prefixes |
| Double extensions | MEDIUM | LOW | Type confusion | Reject multi-dot filenames |
| Polyglot files | MEDIUM | LOW | Format confusion | Format-specific validation |
| STL integer overflow | MEDIUM | LOW | Resource exhaustion | Bound triangle count |
| Feather validation bug | MEDIUM | MEDIUM | False positives | Use proper magic checks |
| Encoding heuristic | MEDIUM | LOW | Type misidentification | Remove latin-1 fallback |
| No upload rate limit | MEDIUM | HIGH | DoS | Add per-endpoint rate limiting |
| No Content-Length check | CRITICAL | HIGH | OOM before validation | Pre-check header |
| Path traversal (mitigated) | LOW | LOW | Directory escape | Already handled by Path.name |
| Disk exhaustion | CRITICAL | HIGH | Service failure | Enforce total disk quota |

---

## Recommendations (Priority Order)

### CRITICAL (Fix Before Production)

1. **Enforce File Size Limit**
   ```python
   MAX_UPLOAD_SIZE = 100 * 1024 * 1024  # 100MB
   ```
   - Check before reading (`Content-Length` header)
   - Stream validation (read chunks, size-check in loop)

2. **Add Disk Space Check**
   ```python
   if disk_free < len(data) + MIN_FREE_SPACE:
       raise HTTPException(507, "Insufficient disk space")
   ```

3. **Fix Zip Bomb Vulnerability**
   - Don't decompress entire ZIP
   - Check central directory size before decompressing
   - Set max uncompressed size limit (500MB)

4. **Pre-Check Content-Length Header**
   ```python
   content_length = request.headers.get("content-length")
   if content_length and int(content_length) > MAX_UPLOAD_SIZE:
       raise HTTPException(413, "Payload too large")
   ```

### HIGH (Fix Within 1 Sprint)

5. **Harden Pickle/PyTorch Validation**
   - Document: "DO NOT unpickle without `weights_only=True`"
   - Add type: `PickleSerializationWarning` to schema

6. **Fix ONNX Validation**
   - Implement proper ONNX protobuf magic check
   - Reference: ONNX spec magic number validation

7. **Document XXE/YAML Risks**
   - Add comments in validator service
   - Add app-layer guidance in docs

8. **Add Upload Rate Limiting**
   ```python
   @limiter.limit("10/minute")  # Per API key per minute
   ```

### MEDIUM (Nice-to-Have)

9. **Reject Double Extensions**
   ```python
   if filename.count(".") > 1:
       reject
   ```

10. **Add Antivirus Integration**
    - ClamAV scan on upload
    - Or defer to enterprise malware scanning

11. **Implement File Cleanup Job**
    - Delete orphaned uploads after 90 days
    - Implement audit trail

### LOW (Future)

12. **Add Polyglot Detection** (research-phase)
13. **Optimize Feather Validation** (replace endswith check)
14. **Add STL Triangle Count Bounds**

---

## Testing Recommendations

```python
# Add these to test_uploads_api.py:

def test_rejects_oversized_file():
    """Ensure file > MAX_UPLOAD_SIZE rejected"""
    assert response.status_code == 413

def test_rejects_zip_bomb():
    """Ensure compression bomb rejected after size check"""
    bomb = create_zip_bomb(10_000_MB_uncompressed_size)
    assert response.status_code == 400

def test_rejects_xxe_payload():
    """Ensure XXE payload rejected (if format validated deeply)"""
    xxe_xml = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><foo>&xxe;</foo>'
    assert response.status_code == 400

def test_rejects_yaml_rce_payload():
    """Ensure YAML RCE payloads rejected"""
    yaml_rce = b'!!python/object/apply:os.system ["id"]'
    # Current validator doesn't catch this, but docs should warn
    assert response.status_code == 400  # After fix

def test_respects_max_file_size_on_disk():
    """Ensure disk quota enforced"""
    assert response.status_code == 507  # Insufficient Storage

def test_rejects_double_extensions():
    """Ensure shell.php.jpg rejected"""
    assert response.status_code == 400
```

---

## Fixes Implemented (April 13, 2026)

### ✅ Pickle Gadget Detection Enhanced

**Issue:** `test_detects_pickle_gadgets` was failing because STACK_GLOBAL opcode (`\x93`) pickle gadgets were not being detected.

**Root Cause:** Detection logic only checked for REDUCE opcode (`\x52`), missing protocol 4+ STACK_GLOBAL gadgets that invoke `os.system()` and other dangerous callables.

**Fix Implemented:**
```python
def _detect_pickle_payloads(data: bytes) -> tuple[bool, list[str]]:
    """
    Analyze pickle file for suspicious gadgets/payloads.
    """
    warnings = []
    
    if not data.startswith(b"\x80"):
        return False, []
    
    # Detect both REDUCE (\x52) and STACK_GLOBAL (\x93) opcodes
    has_reduce = b'\x52' in data
    has_stack_global = b'\x93' in data  # Protocol 4+ gadget opcode
    has_dangerous_modules = any(mod in data for mod in [b'os', b'subprocess', b'pty', b'socket', b'commands'])
    has_dangerous_functions = any(func in data for func in [b'system', b'call', b'popen', b'run', b'Popen'])
    
    # If we have a dangerous opcode + dangerous module or function, flag it
    if (has_reduce or has_stack_global) and (has_dangerous_modules or has_dangerous_functions):
        warnings.append("Pickle gadget detected: REDUCE/STACK_GLOBAL with dangerous callable")
        return True, warnings
    
    # Fallback: pickletools disassembly analysis
    # ... (unchanged, as per original implementation)
```

**Test Results:**
- `test_detects_pickle_gadgets` - ✅ PASSED
- `test_detects_xxe_payloads` - ✅ PASSED
- `test_detects_yaml_gadgets` - ✅ PASSED
- `test_detects_executable_signatures` - ✅ PASSED
- `test_clean_file_passes_sandbox` - ✅ PASSED

**Branch:** `File_upload_denial` (commit `fa9126f`)

**Impact:** Pickle RCE gadgets now properly flagged as SUSPICIOUS → upload rejected with security warning.

---

## Conclusion


The upload validation service uses a **solid architecture** (allowlist + signature validation) but has **critical operational gaps**:

1. **No size enforcement** → Trivial DoS
2. **Permissive binary validators** → Execution risks
3. **No pre-checks** → Memory exhaustion before validation

**Recommendation:** Deploy with **CRITICAL fixes** applied. Upgrade to **MEDIUM-priority fixes** within 1 sprint. This feature is production-ready with mitigations in place.

---

## Appendix: CVSS Scores

| Vulnerability | CVSS Score | Severity |
| --- | --- | --- |
| Unbounded file size (OOM) | 7.5 | High |
| Zip bomb | 7.5 | High |
| Pickle RCE | 9.8 | Critical |
| ONNX RCE | 8.2 | High |
| XXE | 7.5 | High |
| YAML RCE | 9.8 | Critical |
| CSV injection (user interaction) | 6.5 | Medium |
| **Overall Risk Score** | **7.8** | **HIGH** |

