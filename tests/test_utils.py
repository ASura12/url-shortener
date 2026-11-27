from datetime import datetime, timezone

import pytest

from app.security import hash_password, verify_password
from app.utils import BASE62, as_utc, detect_country, detect_device, generate_code


def test_generate_code_length_and_alphabet():
    code = generate_code(10)
    assert len(code) == 10
    assert set(code) <= set(BASE62)


def test_generate_code_is_not_constant():
    assert len({generate_code() for _ in range(50)}) > 40


@pytest.mark.parametrize(
    "ua, expected",
    [
        (None, "unknown"),
        ("", "unknown"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148", "mobile"),
        ("Mozilla/5.0 (Linux; Android 14; Pixel 8) Mobile Safari/537.36", "mobile"),
        ("Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X)", "tablet"),
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0", "desktop"),
        ("Googlebot/2.1 (+http://www.google.com/bot.html)", "bot"),
        ("curl/8.4.0", "bot"),
    ],
)
def test_detect_device(ua, expected):
    assert detect_device(ua) == expected


def test_detect_country_prefers_cf_header():
    assert detect_country({"cf-ipcountry": "in", "x-country-code": "US"}) == "IN"
    assert detect_country({"x-country-code": "us"}) == "US"
    assert detect_country({}) == "XX"
    assert detect_country({"cf-ipcountry": "INDIA"}) == "XX"


def test_as_utc_handles_naive_and_aware():
    naive = datetime(2026, 1, 1, 12, 0)
    assert as_utc(naive).tzinfo == timezone.utc
    aware = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    assert as_utc(aware) == aware
    assert as_utc(None) is None


def test_password_hash_roundtrip():
    stored = hash_password("correct horse")
    assert stored != "correct horse"
    assert verify_password("correct horse", stored)
    assert not verify_password("wrong horse", stored)
    # Different salt each time.
    assert hash_password("correct horse") != stored


def test_verify_password_rejects_malformed_hash():
    assert verify_password("x", "not-a-valid-hash") is False
