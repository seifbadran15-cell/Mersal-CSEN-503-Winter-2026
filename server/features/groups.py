"""
groups.py — extra feature 2: group chat.
Owner: Member 3

A group message is SAVED ONCE (messages.to_group_id) and DELIVERED to every
member that is online. Members that are offline receive it through the normal
sync when they reconnect — no special code needed.

When a group is created we post a 'system' message into it ("Seif created
the group"). That message reaches every member immediately, so their phones
learn about the new group without any extra protocol message.

Endpoints:
    GET  /api/groups                          -> my groups (with members)
    POST /api/groups   {name, members: [...]} -> the new group
    POST /api/groups/{id}/members {username}  -> add someone
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from server.context import db, router
from server.features.auth import current_user

api = APIRouter(prefix="/api/groups", tags=["groups"])


class NewGroup(BaseModel):
    name: str
    members: list[str]     # usernames (the creator is added automatically)


class NewMember(BaseModel):
    username: str


def _public_group(group: dict) -> dict:
    return {"id": group["id"], "name": group["name"], "key": f"g:{group['id']}",
            "created_by": group["created_by"],
            "members": [{"username": m["username"], "display_name": m["display_name"]}
                        for m in group["members"]]}


@api.get("")
async def my_groups(user: dict = Depends(current_user)):
    return [_public_group(g) for g in db.list_groups_for_user(user["id"])]


@api.post("", status_code=201)
async def create_group(body: NewGroup, user: dict = Depends(current_user)):
    name = body.name.strip()[:40]
    if not name:
        raise HTTPException(400, "group name is empty")
    member_ids = []
    for username in body.members:
        member = db.get_user_by_username(username.strip().lower())
        if not member:
            raise HTTPException(404, f"no user called '{username}'")
        member_ids.append(member["id"])
    if not member_ids:
        raise HTTPException(400, "pick at least one other member")
    group = db.create_group(name, user["id"], member_ids)
    router.post_system_message(group, f"{user['display_name']} created the group “{name}”", user)
    return _public_group(group)


@api.post("/{group_id}/members")
async def add_member(group_id: int, body: NewMember, user: dict = Depends(current_user)):
    group = db.get_group(group_id)
    if not group or user["id"] not in [m["id"] for m in group["members"]]:
        raise HTTPException(404, "group not found")
    member = db.get_user_by_username(body.username.strip().lower())
    if not member:
        raise HTTPException(404, f"no user called '{body.username}'")
    db.add_group_member(group_id, member["id"])
    group = db.get_group(group_id)
    router.post_system_message(group, f"{user['display_name']} added {member['display_name']}", user)
    return _public_group(group)
