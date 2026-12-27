import hashlib
import re

from social import security as s


def test_password_hash_is_salted_scrypt_and_verifies():
    a = s.hash_password("correct horse 1")
    b = s.hash_password("correct horse 1")
    assert a != b
    assert a.startswith("scrypt$16384$8$1$")
    assert s.verify_password("correct horse 1", a) is True
    assert s.verify_password("correct horse 2", a) is False


def test_verify_password_rejects_malformed_values():
    assert s.verify_password("anything", "not-a-hash") is False


def test_tokens_are_long_unique_and_hashed_with_sha256():
    t1, t2 = s.new_session_token(), s.new_session_token()
    assert t1 != t2 and len(t1) >= 43
    assert s.hash_token("abc") == hashlib.sha256(b"abc").hexdigest()


def test_username_rules():
    assert s.normalize_username("  Ada_Lovelace ") == "ada_lovelace"
    assert s.validate_username("ada_lovelace") is None
    assert s.validate_username("ab") is not None
    assert s.validate_username("a" * 25) is not None
    assert s.validate_username("bad name") is not None
    assert s.validate_username("ａｄａ") is not None  # fullwidth lookalike


def test_password_length_bounds():
    assert s.validate_password("x" * 9) is not None
    assert s.validate_password("x" * 10) is None
    assert s.validate_password("x" * 128) is None
    assert s.validate_password("x" * 129) is not None


def test_bigo_id_rules():
    assert s.validate_bigo_id("ab") is not None
    assert s.validate_bigo_id("bigo.user_01") is None
    assert s.validate_bigo_id("bad id") is not None


def test_link_code_uses_crockford_alphabet():
    assert re.fullmatch(r"X3-[0-9A-HJKMNP-TV-Z]{8}", s.new_link_code())
