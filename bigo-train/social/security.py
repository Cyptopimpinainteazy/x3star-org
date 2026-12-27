"""Hashing, tokens, validators and link codes. No I/O."""
import hashlib
import hmac
import re
import secrets

PASSWORD_MIN = 10
PASSWORD_MAX = 128
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
USERNAME_RE = re.compile(r"[a-z0-9_]{3,24}")
BIGO_ID_RE = re.compile(r"[A-Za-z0-9_.]{3,32}")
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${key.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """False for any malformed stored value. Never raises."""
    try:
        scheme, n, r, p, salt_hex, key_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = bytes.fromhex(key_hex)
        candidate = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
        return hmac.compare_digest(candidate, expected)
    except (ValueError, TypeError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def normalize_username(raw: str) -> str:
    return (raw or "").strip().lower()


def validate_username(username: str) -> str | None:
    if not USERNAME_RE.fullmatch(username or ""):
        return "Usernames are 3 to 24 letters, digits or underscores."
    return None


def validate_password(password: str) -> str | None:
    if not PASSWORD_MIN <= len(password or "") <= PASSWORD_MAX:
        return "Passwords are 10 to 128 characters."
    return None


def validate_bigo_id(bigo_id: str) -> str | None:
    if not BIGO_ID_RE.fullmatch(bigo_id or ""):
        return "Bigo IDs are 3 to 32 letters, digits, dots or underscores."
    return None


def new_link_code() -> str:
    return "X3-" + "".join(secrets.choice(CROCKFORD) for _ in range(8))
