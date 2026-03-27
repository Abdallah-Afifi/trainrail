"""
Tests for IP banning security functionality.
Tests cover: validation, thread safety, persistence, and expiry logic.
"""
import json
import os
import threading
import time
from pathlib import Path

import pytest

from trainrail_api.security import (
    ban_ip,
    unban_ip,
    is_banned_ip,
    _validate_ip,
    _ban_ip,
    _is_banned_ip,
    _unban_ip,
    banned_ips,
    violation_counts,
    load_bans,
    load_violations,
    BAN_FILE,
    VIOLATIONS_FILE,
    _RATE_LIMIT_LOCK,
)


class TestIPValidation:
    """Test IP address validation function."""

    def test_valid_ipv4(self):
        """Test valid IPv4 addresses."""
        assert _validate_ip("192.168.1.1") is True
        assert _validate_ip("127.0.0.1") is True
        assert _validate_ip("0.0.0.0") is True
        assert _validate_ip("255.255.255.255") is True

    def test_valid_ipv6(self):
        """Test valid IPv6 addresses."""
        assert _validate_ip("::1") is True
        assert _validate_ip("2001:db8::1") is True
        assert _validate_ip("fe80::1") is True

    def test_invalid_ips(self):
        """Test invalid IP addresses."""
        assert _validate_ip("") is False
        assert _validate_ip(None) is False
        assert _validate_ip("256.256.256.256") is False
        assert _validate_ip("not.an.ip.address") is False
        assert _validate_ip("192.168.1") is False
        assert _validate_ip("192.168.1.1.1") is False

    def test_oversized_ip_string(self):
        """Test that oversized IP strings are rejected."""
        assert _validate_ip("x" * 256) is False

    def test_invalid_types(self):
        """Test that non-string types are rejected."""
        assert _validate_ip(123) is False
        assert _validate_ip(["192.168.1.1"]) is False
        assert _validate_ip({"ip": "192.168.1.1"}) is False


class TestBanIPFunctionality:
    """Test IP banning core functionality."""

    @pytest.fixture(autouse=True)
    def cleanup_bans(self):
        """Clear bans before each test."""
        with _RATE_LIMIT_LOCK:
            banned_ips.clear()
            violation_counts.clear()
        yield
        with _RATE_LIMIT_LOCK:
            banned_ips.clear()
            violation_counts.clear()

    def test_ban_valid_ip_temporarily(self):
        """Test banning an IP for a limited duration."""
        ip = "192.168.1.1"
        assert ban_ip(ip, duration=10) is True
        assert is_banned_ip(ip) is True

    def test_ban_valid_ip_permanently(self):
        """Test banning an IP permanently."""
        ip = "10.0.0.1"
        assert ban_ip(ip, duration=None) is True
        assert is_banned_ip(ip) is True

    def test_ban_invalid_ip_fails(self):
        """Test that banning invalid IPs returns False and doesn't ban."""
        assert ban_ip("invalid_ip") is False
        assert is_banned_ip("invalid_ip") is False

    def test_unban_ip_success(self):
        """Test unbanning an IP that is currently banned."""
        ip = "172.16.0.1"
        ban_ip(ip, duration=100)
        assert is_banned_ip(ip) is True
        
        assert unban_ip(ip) is True
        assert is_banned_ip(ip) is False

    def test_unban_ip_not_banned(self):
        """Test unbanning an IP that is not banned."""
        ip = "8.8.8.8"
        assert is_banned_ip(ip) is False
        assert unban_ip(ip) is False

    def test_ban_expiry(self):
        """Test that temporary bans expire correctly."""
        ip = "1.1.1.1"
        ban_ip(ip, duration=1)  # Ban for 1 second
        assert is_banned_ip(ip) is True
        
        time.sleep(1.1)  # Wait for ban to expire
        assert is_banned_ip(ip) is False

    def test_permanent_ban_never_expires(self):
        """Test that permanent bans persist indefinitely."""
        ip = "2.2.2.2"
        ban_ip(ip, duration=None)
        assert is_banned_ip(ip) is True
        
        time.sleep(0.5)
        assert is_banned_ip(ip) is True


class TestThreadSafety:
    """Test thread-safe operations on ban functions."""

    @pytest.fixture(autouse=True)
    def cleanup_bans(self):
        """Clear bans before each test."""
        with _RATE_LIMIT_LOCK:
            banned_ips.clear()
        yield
        with _RATE_LIMIT_LOCK:
            banned_ips.clear()

    def test_concurrent_bans(self):
        """Test concurrent ban operations."""
        ips = [f"192.168.1.{i}" for i in range(1, 11)]
        
        def ban_many():
            for ip in ips:
                ban_ip(ip, duration=60)
        
        threads = [threading.Thread(target=ban_many) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        # All IPs should be banned once
        for ip in ips:
            assert is_banned_ip(ip) is True

    def test_concurrent_ban_check_unban(self):
        """Test concurrent ban/check/unban operations."""
        ip = "10.10.10.10"
        ban_ip(ip, duration=60)
        
        results = {"banned": 0, "unbanned": 0}
        
        def mixed_ops():
            if is_banned_ip(ip):
                results["banned"] += 1
            unban_ip(ip)
            results["unbanned"] += 1
        
        threads = [threading.Thread(target=mixed_ops) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        # After concurrent unbans, IP should not be banned
        assert is_banned_ip(ip) is False


class TestPersistence:
    """Test persistence of bans to JSON files."""

    @pytest.fixture(autouse=True)
    def cleanup_files(self):
        """Clean up test files before and after each test."""
        for file in [BAN_FILE, VIOLATIONS_FILE]:
            if os.path.exists(file):
                os.remove(file)
        yield
        for file in [BAN_FILE, VIOLATIONS_FILE]:
            if os.path.exists(file):
                os.remove(file)

    @pytest.fixture(autouse=True)
    def cleanup_bans(self):
        """Clear bans before each test."""
        with _RATE_LIMIT_LOCK:
            banned_ips.clear()
            violation_counts.clear()
        yield
        with _RATE_LIMIT_LOCK:
            banned_ips.clear()
            violation_counts.clear()

    def test_save_and_load_bans(self):
        """Test that bans are persisted and reloaded correctly."""
        ip1, ip2 = "192.168.0.1", "10.0.0.1"
        
        # Ban some IPs and save
        ban_ip(ip1, duration=3600)
        ban_ip(ip2, duration=None)
        
        assert is_banned_ip(ip1) is True
        assert is_banned_ip(ip2) is True
        
        # Check that file exists
        assert os.path.exists(BAN_FILE)
        
        # Load from file and verify
        with _RATE_LIMIT_LOCK:
            banned_ips.clear()
        
        load_bans()
        
        assert is_banned_ip(ip1) is True
        assert is_banned_ip(ip2) is True

    def test_invalid_ips_filtered_on_load(self):
        """Test that invalid IPs in JSON are filtered out on load."""
        # Create a ban file with some invalid IPs and future expiry
        future_expiry = time.time() + 3600  # Ban expires in 1 hour
        test_bans = {
            "192.168.1.1": future_expiry,
            "invalid_ip": None,
            "10.0.0.1": None,
        }
        
        with open(BAN_FILE, "w") as f:
            json.dump(test_bans, f)
        
        with _RATE_LIMIT_LOCK:
            banned_ips.clear()
        
        load_bans()
        
        # Valid IPs should be loaded, invalid ones filtered
        assert is_banned_ip("192.168.1.1") is True
        assert is_banned_ip("10.0.0.1") is True
        assert is_banned_ip("invalid_ip") is False  # Never validated, so not in banned_ips

    def test_missing_ban_file_handled(self):
        """Test that missing ban file doesn't cause errors."""
        assert not os.path.exists(BAN_FILE)
        
        load_bans()  # Should not raise an exception
        
        # Ban list should be empty but functional
        assert is_banned_ip("1.1.1.1") is False


class TestIntegration:
    """Integration tests combining multiple features."""

    @pytest.fixture(autouse=True)
    def cleanup(self):
        """Clean up state before and after each test."""
        with _RATE_LIMIT_LOCK:
            banned_ips.clear()
            violation_counts.clear()
        for file in [BAN_FILE, VIOLATIONS_FILE]:
            if os.path.exists(file):
                os.remove(file)
        yield
        with _RATE_LIMIT_LOCK:
            banned_ips.clear()
            violation_counts.clear()
        for file in [BAN_FILE, VIOLATIONS_FILE]:
            if os.path.exists(file):
                os.remove(file)

    def test_ban_persist_expire_sequence(self):
        """Test complete sequence: ban, persist, expire, reload."""
        ip = "203.0.113.1"
        
        # Ban for a short duration
        ban_ip(ip, duration=2)
        assert is_banned_ip(ip) is True
        
        # Simulate persistence
        with open(BAN_FILE, "w") as f:
            json.dump(dict(banned_ips), f)
        
        # Wait for expiry
        time.sleep(2.1)
        
        # Ban should have expired
        assert is_banned_ip(ip) is False
        
        # Reload from file (should not bring back expired ban)
        with _RATE_LIMIT_LOCK:
            banned_ips.clear()
        load_bans()
        
        # IP should no longer be banned since expiry time has passed
        assert is_banned_ip(ip) is False
