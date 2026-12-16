"""
auth.py — extra feature 1: user registration, login and the user list.
Owner: Member 3

Passwords are NEVER stored. We store scrypt(password + random salt):
    * scrypt is deliberately slow, so guessing passwords is expensive;
    * the salt makes two users with the same password get different hashes.
After a successful login the phone receives a random token. It sends that
token with every request (HTTP header / SSE URL / CHAT/1 AUTH frame).

Endpoints (all JSON):
    POST /api/register   {username, password, display_name?} -> {token, user}
    POST /api/login      {username, password}                -> {token, user}
    POST /api/logout
    GET  /api/me                                              -> user
    GET  /api/users                                           -> [user + online flag]
"""
import hashlib
import hmac
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from server.context import db, sessions

api = APIRouter(prefix="/api", tags=["accounts"])

USERNAME_RE = re.compile(r"^[a-z0-9_]{3,20}$")


# ----------------------------------------------------------------- hashing
def hash_password(password: str, salt_hex: str) -> str:
    digest = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex),
                            n=2 ** 14, r=8, p=1, dklen=32)
    return digest.hex()


def check_password(password: str, user: dict) -> bool:
    expected = hash_password(password, user["salt"])
    return hmac.compare_digest(expected, user["pass_hash"])   # constant-time compare


def public_user(user: dict) -> dict:
    """The fields of a user that are safe to send to phones."""
    return {"id": user["id"], "username": user["username"],
            "display_name": user["display_name"]}


# --------------------------------------------------------- "who is calling?"
def token_from_request(request: Request) -> str | None:
    """Token from 'Authorization: Bearer <token>' or from '?token=<token>'.
    (EventSource cannot send headers, so SSE uses the query string.)"""
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.query_params.get("token")


def current_user(request: Request) -> dict:
    """FastAPI dependency: the logged-in user, or 401 Unauthorized."""
    user = db.get_user_by_token(token_from_request(request))
    if not user:
        raise HTTPException(status_code=401, detail="not logged in")
    return user


# ------------------------------------------------------------------ routes
class RegisterBody(BaseModel):
    username: str
    password: str
    display_name: str | None = None


class LoginBody(BaseModel):
    username: str
    password: str


def _new_session(user: dict) -> dict:
    token = secrets.token_urlsafe(24)
    db.create_session(token, user["id"])
    return {"token": token, "user": public_user(user)}


@api.post("/register", status_code=201)
async def register(body: RegisterBody):
    username = body.username.strip().lower()
    if not USERNAME_RE.match(username):
        raise HTTPException(400, "username: 3-20 characters, only a-z, 0-9 and _")
    if len(body.password) < 4:
        raise HTTPException(400, "password: at least 4 characters")
    if db.get_user_by_username(username):
        raise HTTPException(409, "this username is taken")
    display = (body.display_name or "").strip()[:40] or username
    salt = secrets.token_hex(16)
    user = db.create_user(username, display, hash_password(body.password, salt), salt)
    return _new_session(user)


@api.post("/login")
async def login(body: LoginBody):
    user = db.get_user_by_username(body.username.strip().lower())
    if not user or not check_password(body.password, user):
        raise HTTPException(401, "wrong username or password")
    return _new_session(user)


@api.post("/logout")
async def logout(request: Request, user: dict = Depends(current_user)):
    db.delete_session(token_from_request(request))
    return {"ok": True}


@api.get("/me")
async def me(user: dict = Depends(current_user)):
    return public_user(user)


@api.get("/users")
async def users(user: dict = Depends(current_user)):
    """Everyone except me, with an online flag (for the 'new chat' screen)."""
    result = []
    for u in db.list_users():
        if u["id"] == user["id"]:
            continue
        result.append({**public_user(u), "online": sessions.is_online(u["id"]),
                       "last_seen": u["last_seen"]})
    return result
