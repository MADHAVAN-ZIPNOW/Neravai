"""Sign-ins and Claude tokens that the admin manages from the dashboard (tables app_users and claude_tokens, migration 0013).

Passwords are stored only as scrypt hashes. Claude tokens are stored encrypted (Fernet); the key comes from APP_SECRET_KEY, or, when that is not
set, from a key file created once next to the data (DATA_ROOT/.app_secret_key, mode 600) so the tokens survive a restart. A token is never
returned by any API: the admin sees a hint (the last four characters) only.
"""
import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

from cryptography.fernet import Fernet, InvalidToken

from app.db.connection import db

log = logging.getLogger("accounts")
ROLES = ("admin", "uploader", "viewer")
USERNAME_MAX, PASSWORD_MIN, PASSWORD_MAX = 64, 8, 200
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1
CACHE_SECONDS = 5.0


# ---------- passwords ----------

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return "scrypt${}${}${}${}${}".format(SCRYPT_N, SCRYPT_R, SCRYPT_P, base64.b64encode(salt).decode(), base64.b64encode(digest).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=len(expected))
        return hmac.compare_digest(actual, expected)
    except Exception:  # noqa: BLE001 - a malformed stored hash simply never matches
        return False


# ---------- users ----------

CLAUDE_MODES = ("shared", "own", "off")
_users_cache: Dict[str, object] = {"at": 0.0, "rows": {}, "emails": {}}
_users_lock = threading.Lock()
EMAIL_MAX = 254
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _load_users() -> Dict[str, dict]:
    with db() as conn:
        rows = conn.execute("SELECT username, password_hash, role, disabled, email, claude_mode, claude_token_id FROM app_users").fetchall()
    return {r["username"]: r for r in rows}


def database_user(name: str) -> Optional[dict]:
    """The app_users row for this sign-in name OR email address (cached for a few seconds), or None. A database that is not migrated yet means no
    database users."""
    with _users_lock:
        if time.monotonic() - float(_users_cache["at"]) > CACHE_SECONDS:
            try:
                rows = _load_users()
            except Exception as error:  # noqa: BLE001
                log.warning("app_users unreadable: %s", type(error).__name__)
                rows = {}
            _users_cache["rows"] = rows
            _users_cache["emails"] = {r["email"].lower(): r for r in rows.values() if r.get("email")}
            _users_cache["at"] = time.monotonic()
        return _users_cache["rows"].get(name) or _users_cache["emails"].get((name or "").lower())  # type: ignore[union-attr]


def _forget_users() -> None:
    with _users_lock:
        _users_cache["at"] = 0.0


def validate_email(email: Optional[str]) -> Optional[str]:
    if email is None or email == "":
        return None
    if len(email) > EMAIL_MAX or not EMAIL_PATTERN.fullmatch(email):
        return "That does not look like an email address"
    return None


def validate_new_login(username: str, password: str, role: str) -> Optional[str]:
    if not username or len(username) > USERNAME_MAX or not all(c.isalnum() or c in "._-@" for c in username):
        return "Username: letters, digits and . _ - @ only (up to 64)"
    if role not in ROLES:
        return "Role must be admin, uploader or viewer"
    return validate_password(password)


def validate_password(password: str) -> Optional[str]:
    if len(password) < PASSWORD_MIN or len(password) > PASSWORD_MAX:
        return f"Password must be {PASSWORD_MIN}-{PASSWORD_MAX} characters"
    if password in ("change-me", "password", "12345678"):
        return "Choose a password that is not a common default"
    return None


def list_users(env_users: Dict[str, dict]) -> List[dict]:
    with db() as conn:
        rows = conn.execute(
            "SELECT u.username, u.role, u.disabled, u.created_by, u.created_at, u.email, u.claude_mode, u.claude_token_id, t.label AS claude_token_label "
            "FROM app_users u LEFT JOIN claude_tokens t ON t.id = u.claude_token_id ORDER BY u.created_at DESC").fetchall()
    shown = {r["username"]: {"username": r["username"], "role": r["role"], "disabled": r["disabled"], "source": "app", "created_by": r["created_by"],
                             "created_at": r["created_at"].isoformat(), "email": r["email"], "claude_mode": r["claude_mode"],
                             "claude_token_id": r["claude_token_id"], "claude_token_label": r["claude_token_label"]} for r in rows}
    for name, info in env_users.items():
        shown.setdefault(name, {"username": name, "role": info["role"], "disabled": False, "source": "server settings", "created_by": None,
                                "created_at": None, "email": None, "claude_mode": "shared", "claude_token_id": None, "claude_token_label": None})
    # newest first; the logins from the server file have no date and go last
    return sorted(shown.values(), key=lambda u: u["created_at"] or "", reverse=True)


def create_user(username: str, password: str, role: str, by: str, email: Optional[str], claude_mode: str, claude_token_id: Optional[int]) -> bool:
    """False when the name is already taken. A taken email or an unknown token id raises (the caller turns it into a message)."""
    with db() as conn:
        created = conn.execute(
            "INSERT INTO app_users (username, password_hash, role, created_by, email, claude_mode, claude_token_id) VALUES (%s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (username) DO NOTHING", (username, hash_password(password), role, by, email or None, claude_mode, claude_token_id)).rowcount
    _forget_users()
    return bool(created)


def set_password(username: str, password: str, role: str, by: str) -> None:
    """Sets a password; creates the row if the login only existed in .env (how the admin changes their own password)."""
    with db() as conn:
        conn.execute("INSERT INTO app_users (username, password_hash, role, created_by) VALUES (%s, %s, %s, %s) "
                     "ON CONFLICT (username) DO UPDATE SET password_hash = EXCLUDED.password_hash, disabled = FALSE, updated_at = now()",
                     (username, hash_password(password), role, by))
    _forget_users()


def update_user(username: str, fields: Dict[str, object]) -> bool:
    allowed = {"email", "role", "claude_mode", "claude_token_id", "disabled"}
    chosen = {k: v for k, v in fields.items() if k in allowed}
    if not chosen:
        return database_user(username) is not None
    sets = ", ".join(f"{k} = %s" for k in chosen)
    with db() as conn:
        updated = conn.execute(f"UPDATE app_users SET {sets}, updated_at = now() WHERE username = %s", (*chosen.values(), username)).rowcount
    _forget_users()
    return bool(updated)


def delete_user(username: str) -> bool:
    with db() as conn:
        deleted = conn.execute("DELETE FROM app_users WHERE username = %s", (username,)).rowcount
    _forget_users()
    return bool(deleted)


# ---------- Claude tokens ----------

def _key_file() -> Path:
    return Path(os.environ.get("DATA_ROOT", "/data")) / ".app_secret_key"


def _fernet() -> Fernet:
    configured = os.environ.get("APP_SECRET_KEY", "").strip()
    if configured:
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(configured.encode()).digest()))
    path = _key_file()
    if not path.exists():
        path.write_bytes(Fernet.generate_key())
        try:
            path.chmod(0o600)
        except OSError:
            pass
    return Fernet(path.read_bytes().strip())


def list_tokens() -> List[dict]:
    with db() as conn:
        rows = conn.execute("SELECT t.id, t.label, t.hint, t.active, t.added_by, t.created_at, t.last_test_at, t.last_test_ok, t.last_test_note, "
                            "(SELECT count(*) FROM app_users u WHERE u.claude_token_id = t.id AND u.claude_mode = 'own') AS own_users "
                            "FROM claude_tokens t ORDER BY t.created_at").fetchall()
    return [{"id": r["id"], "label": r["label"], "hint": r["hint"], "active": r["active"], "added_by": r["added_by"],
             "created_at": r["created_at"].isoformat(), "last_test_at": r["last_test_at"].isoformat() if r["last_test_at"] else None,
             "last_test_ok": r["last_test_ok"], "last_test_note": r["last_test_note"], "own_users": r["own_users"]} for r in rows]


def add_token(label: str, token: str, by: str) -> int:
    with db() as conn:
        return conn.execute("INSERT INTO claude_tokens (label, token_encrypted, hint, added_by) VALUES (%s, %s, %s, %s) RETURNING id",
                            (label, _fernet().encrypt(token.encode()).decode(), token[-4:], by)).fetchone()["id"]


def token_value(token_id: int) -> Optional[str]:
    with db() as conn:
        row = conn.execute("SELECT token_encrypted FROM claude_tokens WHERE id = %s", (token_id,)).fetchone()
    if not row:
        return None
    try:
        return _fernet().decrypt(row["token_encrypted"].encode()).decode()
    except InvalidToken:
        return None


def activate_token(token_id: int) -> bool:
    with db() as conn:
        if not conn.execute("SELECT 1 FROM claude_tokens WHERE id = %s", (token_id,)).fetchone():
            return False
        conn.execute("UPDATE claude_tokens SET active = FALSE WHERE active")
        conn.execute("UPDATE claude_tokens SET active = TRUE WHERE id = %s", (token_id,))
    _forget_active()
    return True


def use_server_default() -> None:
    with db() as conn:
        conn.execute("UPDATE claude_tokens SET active = FALSE WHERE active")
    _forget_active()


def delete_token(token_id: int) -> bool:
    with db() as conn:
        deleted = conn.execute("DELETE FROM claude_tokens WHERE id = %s", (token_id,)).rowcount
    _forget_active()
    return bool(deleted)


def record_test(token_id: int, ok: bool, note: str) -> None:
    with db() as conn:
        conn.execute("UPDATE claude_tokens SET last_test_at = now(), last_test_ok = %s, last_test_note = %s WHERE id = %s", (ok, note[:200], token_id))


_active_cache: Dict[str, object] = {"at": 0.0, "value": None}
_active_lock = threading.Lock()


def _forget_active() -> None:
    with _active_lock:
        _active_cache["at"] = 0.0


def active_claude_token() -> Optional[str]:
    """The token of the person the admin selected, or None (then the server's CLAUDE_CODE_OAUTH_TOKEN from .env is used). Cached a few seconds."""
    with _active_lock:
        if time.monotonic() - float(_active_cache["at"]) > CACHE_SECONDS:
            value = None
            try:
                with db() as conn:
                    row = conn.execute("SELECT id FROM claude_tokens WHERE active").fetchone()
                value = token_value(row["id"]) if row else None
            except Exception as error:  # noqa: BLE001 - not migrated or unreadable: fall back to .env
                log.warning("active claude token unreadable: %s", type(error).__name__)
            _active_cache["value"], _active_cache["at"] = value, time.monotonic()
        return _active_cache["value"]  # type: ignore[return-value]


def effective_claude_token() -> str:
    """What the current Claude call uses. For a signed-in app user: 'off' means none (empty), 'own' means their own saved token, otherwise the token
    the admin selected for everyone, else the server .env token. Calls made by the system itself (no user) use the shared one."""
    from app.core.request_context import current_username
    name = current_username.get()
    row = database_user(name) if name else None
    if row is not None:
        if row.get("claude_mode") == "off":
            return ""
        if row.get("claude_mode") == "own" and row.get("claude_token_id"):
            own = token_value(row["claude_token_id"])
            if own:
                return own
    return active_claude_token() or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip()
