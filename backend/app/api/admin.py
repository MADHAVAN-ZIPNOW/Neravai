"""Admin-only controls (every route needs the admin role):

- /api/admin/claude/*   the Claude tokens of different people: add, test, choose the one the whole app uses, remove;
- /api/admin/users/*    sign-ins for the team: create, reset password, disable, delete;
- /api/admin/password   the signed-in admin changes their own password (stored in the database; .env is not edited).

Tokens and passwords are never returned and never logged; the audit line holds who did what, not the secret.
"""
import asyncio
import logging
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.auth import USERS, current_user, require_admin
from app.core import accounts

audit = logging.getLogger("admin.audit")
router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])
TEST_MODEL = "claude-haiku-5-5"
TEST_TIMEOUT_S = 60


class TokenIn(BaseModel):
    label: str = Field(..., min_length=1, max_length=80, description="whose token this is, e.g. the person's name")
    token: str = Field(..., min_length=20, max_length=2000, description="from `claude setup-token`")


class UserIn(BaseModel):
    username: str = Field(..., min_length=1, max_length=accounts.USERNAME_MAX)
    password: str = Field(..., max_length=accounts.PASSWORD_MAX)
    role: str = "uploader"
    email: Optional[str] = Field(None, max_length=accounts.EMAIL_MAX)
    claude_mode: str = "shared"
    claude_token_id: Optional[int] = None


class UserPatch(BaseModel):
    """Any subset; omitted fields stay as they are. `password` resets it."""
    email: Optional[str] = Field(None, max_length=accounts.EMAIL_MAX)
    role: Optional[str] = None
    claude_mode: Optional[str] = None
    claude_token_id: Optional[int] = None
    disabled: Optional[bool] = None
    password: Optional[str] = Field(None, max_length=accounts.PASSWORD_MAX)


class OwnPasswordIn(BaseModel):
    current_password: str = Field(..., max_length=accounts.PASSWORD_MAX)
    new_password: str = Field(..., max_length=accounts.PASSWORD_MAX)


# ---------- Claude tokens ----------

@router.get("/claude", summary="Show Claude token status",
    description=(
        "Lists the saved Claude tokens (never their values), which one is active and whether a server default is set. Admin only."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}})
def claude_status() -> dict:
    tokens = accounts.list_tokens()
    active = next((t for t in tokens if t["active"]), None)
    return {"tokens": tokens, "active_id": active["id"] if active else None,
            "using": active["label"] if active else "Server default (.env)",
            "server_default_set": bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip())}


@router.get("/claude/monitor", summary="Claude account monitor",
    description=(
        "Read-only view of every Claude account the app knows (the saved tokens and the server default): which one is in use, how full its 5-hour and "
        "weekly windows are, a health status, and which account has the most room to move to. It changes nothing; the choice of account is made elsewhere. Admin only."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}})
async def claude_monitor(refresh: bool = False) -> dict:
    from app.core import claude_limits
    tokens = await asyncio.to_thread(accounts.list_tokens)
    rows = []
    default = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip()
    sources = [{"id": t["id"], "label": t["label"], "active": t["active"], "own_users": t["own_users"], "hint": t["hint"], "last_test_ok": t["last_test_ok"],
                "token": await asyncio.to_thread(accounts.token_value, t["id"])} for t in tokens]
    if default:
        sources.append({"id": None, "label": "Server default (.env)", "active": not any(t["active"] for t in tokens), "own_users": 0, "hint": default[-4:],
                        "last_test_ok": None, "token": default})
    results = await asyncio.gather(*(asyncio.to_thread(claude_limits.limits_for, s["token"], refresh) if s["token"] else asyncio.sleep(0, None) for s in sources))
    for source, limits in zip(sources, results):
        status, score = claude_limits.health(limits)
        rows.append({"id": source["id"], "label": source["label"], "active": source["active"], "own_users": source["own_users"], "hint": source["hint"],
                     "status": status, "health": score, "five_hour": (limits or {}).get("five_hour"), "seven_day": (limits or {}).get("seven_day"),
                     "checked_at": (limits or {}).get("checked_at")})
    active = next((r for r in rows if r["active"]), None)
    known = [r for r in rows if r["status"] != "Unknown"]
    room = lambda r: max((r[k] or {}).get("used_percent", 0) for k in ("five_hour", "seven_day"))
    best = min((r for r in known if not r["active"]), key=room, default=None)
    suggestion = None
    if active and active["status"] in ("Warning", "Critical") and best and room(best) < room(active):
        suggestion = f"{active['label']} is getting full. {best['label']} has the most room left."
    return {"accounts": rows, "using": active["label"] if active else None, "suggestion": suggestion, "switch_at_percent": 90}


@router.post("/claude/tokens", status_code=201, summary="Add a Claude token",
    description=(
        "Saves a new labelled Claude token for the team and returns its id. Admin only; the token must be a single string without spaces or newlines (422)."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 422: {"description": "The token must be a single string with no spaces."}})
def add_token(body: TokenIn, admin: dict = Depends(current_user)) -> dict:
    token = body.token.strip()
    if " " in token or "\n" in token:
        raise HTTPException(422, "The token must be a single string with no spaces")
    token_id = accounts.add_token(body.label.strip(), token, admin["username"])
    audit.info("admin.claude_token_added by=%s id=%s", admin["username"], token_id)
    return {"id": token_id}


@router.post("/claude/tokens/{token_id}/activate", summary="Activate a Claude token",
    description=(
        "Makes the chosen saved token the one the whole app uses. Admin only; answers 404 if there is no such token."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 404: {"description": "No such token."}})
def activate(token_id: int, admin: dict = Depends(current_user)) -> dict:
    if not accounts.activate_token(token_id):
        raise HTTPException(404, "No such token")
    audit.info("admin.claude_token_activated by=%s id=%s", admin["username"], token_id)
    return {"status": "ok"}


@router.post("/claude/use-default", summary="Use the server default token",
    description=(
        "Switches the app back to the Claude token from the server settings (.env). Admin only."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}})
def use_default(admin: dict = Depends(current_user)) -> dict:
    accounts.use_server_default()
    audit.info("admin.claude_token_default by=%s", admin["username"])
    return {"status": "ok"}


async def _ask_claude(token: str) -> str:
    from claude_agent_sdk import ClaudeAgentOptions, query
    options = ClaudeAgentOptions(model=TEST_MODEL, system_prompt="Reply with one word.", tools=[], allowed_tools=[], setting_sources=[],
                                 permission_mode="dontAsk", max_turns=1, cwd="/tmp",
                                 env={"ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": "", "CLAUDE_CODE_OAUTH_TOKEN": token})
    async for message in query(prompt="hi", options=options):
        if type(message).__name__ == "ResultMessage":
            if getattr(message, "is_error", False):
                raise RuntimeError("claude_error_result")
            return "answered"
    raise RuntimeError("no_result")


@router.post("/claude/tokens/{token_id}/test", summary="Test a saved Claude token",
    description=(
        "Asks Claude a one-word question with the saved token and records whether it answered, within a one minute limit. Admin only; answers 404 if the token does not exist or can no longer be decrypted."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 404: {"description": "No such token, or it cannot be decrypted."}})
def test_token(token_id: int, admin: dict = Depends(current_user)) -> dict:
    token = accounts.token_value(token_id)
    if token is None:
        raise HTTPException(404, "No such token (or it can no longer be decrypted)")
    try:
        asyncio.run(asyncio.wait_for(_ask_claude(token), TEST_TIMEOUT_S))
        ok, note = True, "Claude answered"
    except asyncio.TimeoutError:
        ok, note = False, "No answer within a minute"
    except Exception as error:  # noqa: BLE001 - only the error type is kept; the SDK text can echo request details
        ok, note = False, f"Claude did not answer ({type(error).__name__})"
    accounts.record_test(token_id, ok, note)
    audit.info("admin.claude_token_tested by=%s id=%s ok=%s", admin["username"], token_id, ok)
    return {"ok": ok, "note": note}


@router.delete("/claude/tokens/{token_id}", summary="Delete a Claude token",
    description=(
        "Removes a saved Claude token. Admin only; answers 404 if there is no such token."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 404: {"description": "No such token."}})
def delete_token(token_id: int, admin: dict = Depends(current_user)) -> dict:
    if not accounts.delete_token(token_id):
        raise HTTPException(404, "No such token")
    audit.info("admin.claude_token_deleted by=%s id=%s", admin["username"], token_id)
    return {"status": "ok"}


# ---------- users ----------

@router.get("/users", summary="List team logins",
    description=(
        "Lists the logins for the team, including those from server settings. Admin only."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}})
def users() -> dict:
    return {"items": accounts.list_users(USERS)}


def _check_claude_fields(mode: Optional[str], token_id: Optional[int]) -> Optional[str]:
    if mode is not None and mode not in accounts.CLAUDE_MODES:
        return "Claude access must be shared, own or off"
    if mode == "own" and token_id is None:
        return "Choose which saved token this person uses"
    if token_id is not None and accounts.token_value(token_id) is None:
        return "No such saved token"
    return None


@router.post("/users", status_code=201, summary="Create a team login",
    description=(
        "Creates a login with a username, password, role (default uploader), optional email and Claude access mode. Admin only; invalid fields give 422, and a taken username, server-settings name or email gives 409."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 409: {"description": "Username or email already in use."}, 422: {"description": "Invalid username, password, role, email or Claude settings."}})
def create_user(body: UserIn, admin: dict = Depends(current_user)) -> dict:
    username = body.username.strip()
    email = (body.email or "").strip() or None
    problem = accounts.validate_new_login(username, body.password, body.role) or accounts.validate_email(email) or _check_claude_fields(body.claude_mode, body.claude_token_id)
    if problem:
        raise HTTPException(422, problem)
    if username in USERS and accounts.database_user(username) is None:
        raise HTTPException(409, "That name is already used by a server-settings login; pick another")
    try:
        created = accounts.create_user(username, body.password, body.role, admin["username"], email, body.claude_mode, body.claude_token_id if body.claude_mode == "own" else None)
    except Exception:  # noqa: BLE001 - a unique-email clash
        raise HTTPException(409, "That email address is already used by another login") from None
    if not created:
        raise HTTPException(409, "That username is already taken")
    audit.info("admin.user_created by=%s user=%s role=%s claude=%s", admin["username"], username, body.role, body.claude_mode)
    return {"username": username, "role": body.role}


@router.patch("/users/{username}", summary="Update a team login",
    description=(
        "Changes any subset of email, role, Claude access, disabled flag or password (reset) of a login created in the app. Admin only; 404 if the login was not created here, 409 if you disable or demote yourself or the email is used, 422 for invalid values."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 404: {"description": "Only logins created here can be changed here."}, 409: {"description": "Cannot disable or demote your own login, or email already used."}, 422: {"description": "Invalid email, role, password or Claude settings."}})
def update_user(username: str, body: UserPatch, admin: dict = Depends(current_user)) -> dict:
    stored = accounts.database_user(username)
    if stored is None or stored["username"] != username:
        raise HTTPException(404, "Only logins created here can be changed here")
    if username == admin["username"] and (body.disabled or (body.role and body.role != "admin")):
        raise HTTPException(409, "You cannot disable or demote your own login")
    email = body.email.strip() if body.email is not None else None
    problem = (accounts.validate_email(email) if body.email is not None else None) or _check_claude_fields(body.claude_mode, body.claude_token_id)
    if body.role is not None and body.role not in accounts.ROLES:
        problem = "Role must be admin, uploader or viewer"
    if body.password is not None:
        problem = problem or accounts.validate_password(body.password)
    if problem:
        raise HTTPException(422, problem)
    fields = {}
    if body.email is not None:
        fields["email"] = email or None
    if body.role is not None:
        fields["role"] = body.role
    if body.disabled is not None:
        fields["disabled"] = body.disabled
    if body.claude_mode is not None:
        fields["claude_mode"] = body.claude_mode
        fields["claude_token_id"] = body.claude_token_id if body.claude_mode == "own" else None
    try:
        accounts.update_user(username, fields)
    except Exception:  # noqa: BLE001 - a unique-email clash
        raise HTTPException(409, "That email address is already used by another login") from None
    if body.password is not None:
        accounts.set_password(username, body.password, fields.get("role", stored["role"]), admin["username"])
    audit.info("admin.user_updated by=%s user=%s fields=%s password_reset=%s", admin["username"], username, sorted(fields), body.password is not None)
    return {"status": "ok"}


@router.delete("/users/{username}", summary="Delete a team login",
    description=(
        "Deletes a login created in the app. Admin only; answers 409 if you try to delete your own login and 404 if the login was not created here."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The signed-in user is not an admin."}, 404: {"description": "Only logins created here can be deleted here."}, 409: {"description": "You cannot delete your own login."}})
def remove_user(username: str, admin: dict = Depends(current_user)) -> dict:
    if username == admin["username"]:
        raise HTTPException(409, "You cannot delete your own login")
    if not accounts.delete_user(username):
        raise HTTPException(404, "Only logins created here can be deleted here")
    audit.info("admin.user_deleted by=%s user=%s", admin["username"], username)
    return {"status": "ok"}


@router.post("/password", summary="Change own admin password",
    description=(
        "Lets the signed-in admin change their own password; the current password is asked again so a left-open browser cannot change it. Wrong current password gives 403 and a new password that fails the rules gives 422."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 403: {"description": "The current password is not right, or the user is not an admin."}, 422: {"description": "The new password does not meet the rules."}})
def change_own_password(body: OwnPasswordIn, admin: dict = Depends(current_user)) -> dict:
    """The admin's own password. The current one is asked again, so a left-open browser cannot change it."""
    name = admin["username"]
    stored = accounts.database_user(name)
    if stored is not None:
        current_ok = accounts.verify_password(body.current_password, stored["password_hash"])
    else:
        import secrets
        env_user: Optional[dict] = USERS.get(name)
        current_ok = bool(env_user) and secrets.compare_digest(env_user["password"].encode(), body.current_password.encode())
    if not current_ok:
        raise HTTPException(403, "The current password is not right")
    problem = accounts.validate_password(body.new_password)
    if problem:
        raise HTTPException(422, problem)
    accounts.set_password(name, body.new_password, "admin", name)
    audit.info("admin.own_password_changed user=%s", name)
    return {"status": "ok"}
