import os
import secrets
from typing import Dict

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.core import accounts

basic = HTTPBasic(auto_error=False)
DEFAULT_PASSWORDS = ("", "change-me")


def load_users() -> Dict[str, dict]:
    users = {}
    admin_password = os.environ.get("DASHBOARD_PASSWORD", "")
    if admin_password in DEFAULT_PASSWORDS:
        raise RuntimeError("DASHBOARD_PASSWORD must be set to a real value before the API starts")
    users[os.environ.get("DASHBOARD_USER", "admin")] = {"password": admin_password, "role": "admin"}
    for role in ("uploader", "viewer"):
        name, password = os.environ.get(f"{role.upper()}_USER"), os.environ.get(f"{role.upper()}_PASSWORD")
        if name and password and password not in DEFAULT_PASSWORDS:
            users[name] = {"password": password, "role": role}
    return users


USERS = load_users()


def _log_failed_sign_in(credentials, known: bool) -> None:
    """Which name was tried, whether it exists, and how long the password was (never the password): to tell a typo from a mismatch."""
    import logging
    name = credentials.username if credentials else None
    logging.getLogger("auth").warning("sign-in rejected user=%r known=%s password_length=%s", name, known, len(credentials.password) if credentials else None)


def current_user(credentials: HTTPBasicCredentials = Depends(basic)) -> dict:
    # A sign-in the admin created in the app (table app_users) wins over a same-named one in .env: that is how the admin's own password is changed.
    stored = accounts.database_user(credentials.username) if credentials else None
    if stored is not None:
        if stored["disabled"] or not accounts.verify_password(credentials.password, stored["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid credentials")
        return {"username": stored["username"], "role": stored["role"]}
    user = USERS.get(credentials.username) if credentials else None
    if not user or not secrets.compare_digest(user["password"].encode(), credentials.password.encode()):
        # No "WWW-Authenticate: Basic" challenge on purpose: it makes browsers open their own sign-in pop-up over the app's login page.
        # The dashboard and the mobile app send the credentials themselves and show their own sign-in screen on a 401.
        _log_failed_sign_in(credentials, known=user is not None)
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return {"username": credentials.username, "role": user["role"]}


def require_admin(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="This action needs the admin role")
    return user


def require_upload(user: dict = Depends(current_user)) -> dict:
    if user["role"] not in ("admin", "uploader"):
        raise HTTPException(status_code=403, detail="Uploading needs the admin or uploader role")
    return user
