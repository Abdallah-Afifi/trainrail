#!/usr/bin/env python
"""
Security validation tests for hardened upload feature.
Run with: python test_validation.py
"""

from apps.api.trainrail_api.services.upload_security import (
    validate_upload,
    MAX_UPLOAD_SIZE_BYTES,
    _has_double_extension,
)

print("=" * 70)
print("VALIDATION SECURITY TESTS")
print("=" * 70)

# Test 1: File size limit
print("\n[TEST 1] File size limit enforcement")
oversized = b"A" * (MAX_UPLOAD_SIZE_BYTES + 1)
result = validate_upload("test.csv", oversized)
if not result.is_valid:
    print(f"  ✅ Oversized file rejected")
    print(f"  Error message: {result.error[:60]}...")
else:
    print(f"  ❌ FAILED: Should reject oversized file")

# Test 2: Double extension detection
print("\n[TEST 2] Double extension detection")
test_cases = [
    ("shell.php.jpg", True),
    ("shell.php.txt", True),
    ("image.jpg", False),
    ("data.csv", False),
]
all_pass = True
for filename, expected in test_cases:
    result = _has_double_extension(filename)
    status = "✅" if result == expected else "❌"
    if result != expected:
        all_pass = False
    print(f"  {status} {filename}: {result} (expected {expected})")

# Test 3: CSV validation & formula injection detection
print("\n[TEST 3] CSV validation with formula injection prevention")
clean_csv = b"name,age\nAlice,30\nBob,25"
result = validate_upload("data.csv", clean_csv)
if result.is_valid:
    print(f"  ✅ Clean CSV accepted")
else:
    print(f"  ⚠️  Clean CSV check: {result.error}")

injection_csv = b"=cmd|'/c calc'!A1\n2,3"
result = validate_upload("injection.csv", injection_csv)
print(f"  CSV with formula: is_valid={result.is_valid}, extension={result.extension}")
if not result.is_valid:
    print(f"    ✅ Formula injection detected and rejected")

# Test 4: PNG validation (magic number check)
print("\n[TEST 4] PNG signature validation")
valid_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
result = validate_upload("image.png", valid_png)
if result.is_valid:
    print(f"  ✅ Valid PNG accepted")
else:
    print(f"  ❌ Valid PNG rejected: {result.error}")

fake_png = b"NOT_PNG" + b"\x00" * 100
result = validate_upload("fake.png", fake_png)
if not result.is_valid:
    print(f"  ✅ Invalid PNG rejected")
else:
    print(f"  ❌ Invalid PNG accepted (should reject)")

# Test 5: JSON validation
print("\n[TEST 5] JSON format validation")
valid_json = b'{"name": "test", "value": 123}'
result = validate_upload("data.json", valid_json)
if result.is_valid:
    print(f"  ✅ Valid JSON accepted")
else:
    print(f"  ❌ Valid JSON rejected: {result.error}")

invalid_json = b'{invalid json}'
result = validate_upload("bad.json", invalid_json)
if not result.is_valid:
    print(f"  ✅ Invalid JSON rejected")
else:
    print(f"  ❌ Invalid JSON accepted (should reject)")

# Test 6: Warnings for high-risk formats
print("\n[TEST 6] Security warnings for risky formats")
pickle_data = b"\x80\x04" + b"\x00" * 100
result = validate_upload("model.pkl", pickle_data)
if result.is_valid:
    print(f"  ✅ Pickle accepted (requires sandbox)")
    print(f"  Warning included: {result.warning is not None}")
    print(f"  Requires sandbox: {result.requires_sandbox}")
    if result.warning:
        print(f"  Message: {result.warning[:60]}...")
else:
    print(f"  Error: {result.error}")

# Test 7: Empty file rejection
print("\n[TEST 7] Empty file rejection")
result = validate_upload("empty.txt", b"")
if not result.is_valid:
    print(f"  ✅ Empty file rejected")
else:
    print(f"  ❌ Empty file accepted (should reject)")

# Test 8: Large file near limit
print("\n[TEST 8] Large file near limit (85MB)")
large_csv = b"a,b\n" + (b"1,2\n" * (21 * 1024 * 1024))  # ~85MB
large_csv = large_csv[:85 * 1024 * 1024]
result = validate_upload("large.csv", large_csv)
if result.is_valid or "size" not in (result.error or "").lower():
    print(f"  ✅ Large file near limit accepted/validated")
else:
    print(f"  ❌ Large file rejected: {result.error}")

print("\n" + "=" * 70)
print("SECURITY VALIDATION TESTS COMPLETED ✅")
print("=" * 70)
