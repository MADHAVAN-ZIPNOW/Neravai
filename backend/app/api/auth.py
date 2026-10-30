import os
import secrets
from typing import Dict

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials

basic = HTTPBasic(auto_error=False)
DEFAULT_PASSWORDS = ("", "change-me")


def load_users() -> Dict[str, dict]:
    users = {}
    admin_password = os.environ.get("DASHBOARD_PASSWORD", "")
    if admin_password in DEFAULT_PASSWORDS:
        raise RuntimeError("DASHBOARD_PASSWORD must be set to a real value before the API starts")
    users[os.environ.get("DASHBOARD_USER", "admin")] = {"password": admin_password, "role": "admin"}
    viewer_user, viewer_password = os.environ.get("VIEWER_USER"), os.environ.get("VIEWER_PASSWORD")
    if viewer_user and viewer_password and viewer_password not in DEFAULT_PASSWORDS:
        users[viewer_user] = {"password": viewer_password, "role": "viewer"}
    return users


USERS = load_users()


def current_user(credentials: HTTPBasicCredentials = Depends(basic)) -> dict:
    user = USERS.get(credentials.username) if credentials else None
    if not user or not secrets.compare_digest(user["password"].encode(), credentials.password.encode()):
        raise HTTPException(status_code=401, detail="Invalid credentials",
                            headers={"WWW-Authenticate": "Basic"})
    return {"username": credentials.username, "role": user["role"]}


def require_admin(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="This action needs the admin role")
    return user
