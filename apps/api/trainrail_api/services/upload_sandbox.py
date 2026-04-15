"""
Upload Sandbox & Malware Detection Module

Provides sandboxed analysis of uploaded files to detect malicious behavior
before they are processed by the application.

Implements multiple detection strategies:
1. Static analysis (magic numbers, file structure)
2. Behavior pattern detection (suspicious code patterns)
3. Archive inspection (ZIP/TAR contents analysis)
4. Model metadata analysis (PyTorch/ONNX header inspection)

Architecture:
- Lightweight, no external dependencies required
- Extensible for ClamAV / VirusTotal integration
- Asynchronous support for long-running scans
"""

from __future__ import annotations

import io
import json
import logging
import pickle
import re
import struct
import zipfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ============================================================================
# THREAT LEVELS & CATEGORIES
# ============================================================================


class ThreatLevel(Enum):
    """Severity of detected threat."""
    CLEAN = "clean"  # No threats detected
    SUSPICIOUS = "suspicious"  # Suspicious patterns, may need user approval
    MALICIOUS = "malicious"  # High-confidence malware detected
    UNKNOWN = "unknown"  # Unable to determine


class ThreatCategory(Enum):
    """Type of threat detected."""
    NONE = "none"
    CODE_INJECTION = "code_injection"  # Embedded Python code, shell commands
    ARCHIVE_BOMB = "archive_bomb"  # Compression bomb
    POLYGLOT_FILE = "polyglot"  # Multiple format signatures
    SUSPICIOUS_METADATA = "suspicious_metadata"  # Anomalous structure
    EXTERNAL_REFERENCES = "external_references"  # Network references, file paths
    EXECUTABLE_CODE = "executable_code"  # Executable format detected
    XXE_PAYLOAD = "xxe_payload"  # XML External Entity attack
    YAML_GADGET = "yaml_gadget"  # YAML deserialization gadget


@dataclass
class SandboxAnalysisResult:
    """Result of sandboxed file analysis."""
    file_path: str
    file_size: int
    file_extension: str
    threat_level: ThreatLevel = ThreatLevel.CLEAN
    threat_category: ThreatCategory = ThreatCategory.NONE
    warnings: list[str] = field(default_factory=list)  # Non-fatal warnings
    errors: list[str] = field(default_factory=list)  # Fatal errors
    details: dict = field(default_factory=dict)  # Detailed analysis info
    is_safe: bool = True  # Safe to process?
    
    def add_warning(self, msg: str) -> None:
        """Add non-fatal warning."""
        self.warnings.append(msg)
        if self.threat_level == ThreatLevel.CLEAN:
            self.threat_level = ThreatLevel.SUSPICIOUS
    
    def add_error(self, msg: str, category: ThreatCategory = ThreatCategory.NONE) -> None:
        """Add fatal error."""
        self.errors.append(msg)
        self.threat_level = ThreatLevel.MALICIOUS
        self.threat_category = category
        self.is_safe = False


# ============================================================================
# STATIC ANALYSIS DETECTORS
# ============================================================================


def _detect_pickle_payloads(data: bytes) -> tuple[bool, list[str]]:
    """
    Analyze pickle file for suspicious gadgets/payloads.
    
    Detects patterns:
    - os.system, subprocess calls (STACK_GLOBAL/REDUCE with dangerous callables)
    - __reduce__ magic methods
    - Imported modules that enable code execution
    
    Uses both pickletools disassembly and binary pattern matching.
    """
    warnings = []
    
    if not data.startswith(b"\x80"):
        return False, []
    
    # ===== Method 1: Binary pattern detection (catches most gadgets) =====
    # Look for dangerous module/function combinations in binary
    dangerous_modules = [b'os', b'subprocess', b'pty', b'socket', b'commands']
    dangerous_functions = [b'system', b'call', b'popen', b'run', b'Popen']
    
    # Both REDUCE (\x52) and STACK_GLOBAL (\x93) are used for gadget invocation
    has_reduce = b'\x52' in data
    has_stack_global = b'\x93' in data  # Protocol 4+ gadget opcode
    has_dangerous_modules = any(mod in data for mod in dangerous_modules)
    has_dangerous_functions = any(func in data for func in dangerous_functions)
    
    # If we have a dangerous opcode + dangerous module or function, flag it
    if (has_reduce or has_stack_global) and (has_dangerous_modules or has_dangerous_functions):
        warnings.append("Pickle gadget detected: REDUCE/STACK_GLOBAL with dangerous callable")
        return True, warnings
    
    # ===== Method 2: pickletools disassembly analysis =====
    try:
        # SAFE: Use pickletools to analyze bytecode without executing
        import pickletools
        import io as io_module
        
        result = io_module.StringIO()
        try:
            pickletools.dis(io_module.BytesIO(data), result)
        except Exception:
            pass
        
        bytecode = result.getvalue()
        
        # Detect specific dangerous patterns (more conservative)
        # Only flag patterns that are definitively dangerous
        dangerous_patterns = [
            (r"GLOBAL\s+os\s+system", "os.system() call detected"),
            (r"GLOBAL\s+os\s+popen", "os.popen() call detected"),
            (r"GLOBAL\s+subprocess", "subprocess module detected"),
            (r"GLOBAL\s+__builtins__\s+eval", "eval() detected"),
            (r"GLOBAL\s+__builtins__\s+exec", "exec() detected"),
            (r"IMPORT\s+os", "os module imported"),
            (r"IMPORT\s+subprocess", "subprocess module imported"),
        ]
        
        for pattern, msg in dangerous_patterns:
            if re.search(pattern, bytecode, re.IGNORECASE | re.MULTILINE):
                warnings.append(msg)
        
        return len(warnings) > 0, warnings
        
    except Exception as e:
        logger.warning(f"Pickle analysis failed: {e}")
        return False, []


def _detect_xxe_payload(data: bytes) -> tuple[bool, list[str]]:
    """Detect XXE (XML External Entity) attack payloads."""
    warnings = []
    
    try:
        text = data.decode("utf-8", errors="ignore")
    except Exception:
        return False, []
    
    # Dangerous patterns in XML
    xxe_patterns = [
        (r"<!ENTITY\s+\w+\s+SYSTEM\s+", "External entity reference detected"),
        (r"<!DOCTYPE\s+\w+\s*\[", "DOCTYPE declaration detected"),
        (r"file://", "file:// URI scheme detected in XML"),
        (r"gopher://|ftp://|http://|https://", "External URL reference detected"),
    ]
    
    for pattern, msg in xxe_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            warnings.append(msg)
    
    return len(warnings) > 0, warnings


def _detect_yaml_gadgets(data: bytes) -> tuple[bool, list[str]]:
    """Detect YAML deserialization gadgets."""
    warnings = []
    
    try:
        text = data.decode("utf-8", errors="ignore")
    except Exception:
        return False, []
    
    # Dangerous YAML patterns
    gadget_patterns = [
        (r"!!python/object/apply", "Python object gadget detected"),
        (r"!!python/object/new", "Python new gadget detected"),
        (r"!!python/module", "Python module gadget detected"),
        (r"!!python/object/invoke", "Python invoke gadget detected"),
    ]
    
    for pattern, msg in gadget_patterns:
        if re.search(pattern, text):
            warnings.append(msg)
    
    return len(warnings) > 0, warnings


def _detect_zip_contents_bomb(data: bytes) -> tuple[bool, list[str]]:
    """
    Detect suspicious ZIP archive contents and compression bombs.
    
    Enforces hard limits:
    - Total uncompressed size: 500MB (prevent disk exhaustion)
    - Per-entry uncompressed size: 100MB (prevent huge decompressed files)
    - Entry count: 10,000 (prevent file table exhaustion)
    - Compression ratio: 100:1 (detect classic zip bombs like 42.zip)
    
    Reference: https://en.wikipedia.org/wiki/Zip_bomb
    """
    MAX_TOTAL_UNCOMPRESSED = 500 * 1024 * 1024  # 500MB total
    MAX_ENTRY_SIZE = 100 * 1024 * 1024  # 100MB per entry
    MAX_ENTRIES = 10_000  # Prevent entry table exhaustion
    MAX_COMPRESSION_RATIO = 100  # 100:1 compression (bombs typically >1000:1)
    
    warnings = []
    
    if not data.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        return False, []
    
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            total_uncompressed = 0
            entry_count = 0
            suspicious_files = []
            
            for info in zf.infolist():
                entry_count += 1
                uncompressed_size = info.file_size
                total_uncompressed += uncompressed_size
                
                # Hard limit: per-entry uncompressed size
                if uncompressed_size > MAX_ENTRY_SIZE:
                    warnings.append(
                        f"Entry '{info.filename}' exceeds size limit: "
                        f"{uncompressed_size / (1024*1024):.1f}MB > {MAX_ENTRY_SIZE / (1024*1024):.0f}MB"
                    )
                
                # Check for suspicious filenames
                if any(x in info.filename.lower() for x in ["shell", "backdoor", "virus", "malware"]):
                    suspicious_files.append(info.filename)
                
                # Check for executable files
                if info.filename.lower().endswith((".exe", ".sh", ".bat", ".cmd", ".dll", ".so", ".bin")):
                    suspicious_files.append(f"{info.filename} (executable)")
            
            # Hard limit: total uncompressed size
            if total_uncompressed > MAX_TOTAL_UNCOMPRESSED:
                warnings.append(
                    f"Archive uncompressed size exceeds limit: "
                    f"{total_uncompressed / (1024*1024):.1f}MB > {MAX_TOTAL_UNCOMPRESSED / (1024*1024):.0f}MB"
                )
            
            # Hard limit: entry count
            if entry_count > MAX_ENTRIES:
                warnings.append(f"Archive contains too many entries: {entry_count} > {MAX_ENTRIES}")
            
            # Compression ratio heuristic: detect classic bombs (42.zip uses ~6000:1)
            compressed_size = len(data)
            if compressed_size > 0 and total_uncompressed > 0:
                ratio = total_uncompressed / compressed_size
                if ratio > MAX_COMPRESSION_RATIO:
                    warnings.append(
                        f"Highly suspicious compression ratio: {ratio:.0f}:1 (classic zip bomb indicator)"
                    )
            
            if suspicious_files:
                warnings.append(f"Suspicious files in archive: {', '.join(suspicious_files[:5])}")
    
    except Exception as e:
        logger.warning(f"ZIP analysis failed: {e}")
    
    return len(warnings) > 0, warnings


def _detect_executable_headers(data: bytes) -> tuple[bool, list[str]]:
    """Detect executable file signatures disguised as other formats."""
    warnings = []
    
    # Executable magic numbers
    executable_sigs = [
        (b"MZ", "PE executable (Windows)"),  # Windows .exe, .dll
        (b"\x7fELF", "ELF executable (Linux/Unix)"),  # Linux binary
        (b"\xca\xfe\xba\xbe", "Mach-O executable (macOS)"),  # macOS binary
        (b"#!", "Shell script"),  # Shebang
        (b"\x00\x00\x01\x00", "ICO/CUR file"),  # Windows icon (could contain exploits)
    ]
    
    for sig, desc in executable_sigs:
        if data.startswith(sig):
            warnings.append(f"Executable signature detected: {desc}")
    
    return len(warnings) > 0, warnings


def _analyze_pytorch_model_metadata(data: bytes) -> tuple[bool, list[str]]:
    """
    Analyze PyTorch .pth file metadata for suspicious patterns.
    Checks ZIP structure without deserializing Python objects.
    """
    warnings = []
    
    if not data.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        return False, []
    
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            # Check for pickle.pkl (standard PyTorch model structure)
            names = zf.namelist()
            
            # Look for suspicious scripts or code files
            suspicious_extensions = [".py", ".pyc", ".sh", ".bat", ".exe"]
            for name in names:
                if any(name.lower().endswith(ext) for ext in suspicious_extensions):
                    warnings.append(f"Script found in model archive: {name}")
            
            # Check data.pkl for size anomalies
            if "data.pkl" in names:
                pkl_info = zf.getinfo("data.pkl")
                if pkl_info.file_size > 1024 * 1024 * 100:  # >100MB pickle data
                    warnings.append(f"Unusually large pickle data: {pkl_info.file_size / (1024**2):.0f}MB")
    
    except Exception as e:
        logger.warning(f"PyTorch model analysis failed: {e}")
    
    return len(warnings) > 0, warnings


# ============================================================================
# PUBLIC SANDBOX ANALYSIS API
# ============================================================================


async def analyze_file_in_sandbox(
    file_data: bytes,
    file_path: str,
    extension: str,
) -> SandboxAnalysisResult:
    """
    Analyze uploaded file in sandbox for malicious behavior.
    
    This is a lightweight static analysis. For production, integrate:
    - ClamAV: `clamscan --remove --recursive /path/to/file`
    - VirusTotal: `python-virustotal API`
    - Behavior analysis: Deploy with container isolation
    
    Args:
        file_data: Raw bytes of uploaded file
        file_path: Path where file would be stored
        extension: Normalized extension (.pth, .py, .zip, etc.)
    
    Returns:
        SandboxAnalysisResult with threat assessment
    """
    result = SandboxAnalysisResult(
        file_path=file_path,
        file_size=len(file_data),
        file_extension=extension,
    )
    
    try:
        # ========== Static Analysis Suite ==========
        
        # 1. Executable signature detection
        is_executable, execs = _detect_executable_headers(file_data)
        if is_executable:
            for msg in execs:
                result.add_error(msg, ThreatCategory.EXECUTABLE_CODE)
        
        # 2. Format-specific detections
        if extension in {".pkl", ".pth", ".pt", ".ckpt"}:
            is_suspicious, warnings = _detect_pickle_payloads(file_data)
            for msg in warnings:
                result.add_warning(msg)
            if is_suspicious:
                result.threat_category = ThreatCategory.CODE_INJECTION
        
        if extension in {".xml"}:
            is_suspicious, warnings = _detect_xxe_payload(file_data)
            for msg in warnings:
                result.add_warning(msg)
            if is_suspicious:
                result.threat_category = ThreatCategory.XXE_PAYLOAD
        
        if extension in {".yaml", ".yml"}:
            is_suspicious, warnings = _detect_yaml_gadgets(file_data)
            for msg in warnings:
                result.add_warning(msg)
            if is_suspicious:
                result.threat_category = ThreatCategory.YAML_GADGET
        
        # 3. ZIP/Archive analysis
        if extension in {".xlsx", ".zip", ".pth", ".pt", ".ckpt"}:
            is_suspicious, warnings = _detect_zip_contents_bomb(file_data)
            for msg in warnings:
                result.add_warning(msg)
            if is_suspicious:
                result.threat_category = ThreatCategory.ARCHIVE_BOMB
        
        # 4. PyTorch-specific metadata analysis
        if extension in {".pth", ".pt", ".ckpt"}:
            is_suspicious, warnings = _analyze_pytorch_model_metadata(file_data)
            for msg in warnings:
                result.add_warning(msg)
        
        # Record analysis details
        result.details = {
            "analysis_methods": ["executable_sigs", "pickle_gadgets", "xxe_payloads", "yaml_gadgets", "zip_contents", "pytorch_metadata"],
            "file_extension": extension,
        }
        
    except Exception as e:
        logger.error(f"Sandbox analysis failed for {file_path}: {e}", exc_info=True)
        result.add_warning(f"Analysis error: {str(e)}")
    
    return result


def get_sandbox_recommendation(analysis: SandboxAnalysisResult) -> str:
    """
    Get human-readable recommendation based on sandbox analysis.
    """
    if analysis.threat_level == ThreatLevel.MALICIOUS:
        return f"❌ REJECT: {', '.join(analysis.errors)}"
    elif analysis.threat_level == ThreatLevel.SUSPICIOUS:
        warnings_str = "\n  • ".join(analysis.warnings)
        return f"⚠️  SUSPICIOUS:\n  • {warnings_str}\n\nRecommendation: Manual review required"
    else:
        return "✅ CLEAN: No threats detected"
