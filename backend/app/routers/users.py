from fastapi import APIRouter, Depends, HTTPException
from typing import List
from bson import ObjectId
import datetime

from ..database import get_db
from ..schemas import User as UserSchema, UserUpdate
from .auth import require_role
from .patients import find_by_id
from ..services.audit import log_audit

router = APIRouter(prefix="/users", tags=["Users"])


def serialize_user(user: dict) -> dict:
    if user and "_id" in user:
        user["id"] = str(user.pop("_id"))
    return user


@router.get("", response_model=List[UserSchema])
def get_users(db=Depends(get_db), current_user=Depends(require_role(["ADMIN", "DOCTOR"]))):
    """Retrieve all users in the system (Admin/Doctor only)."""
    users = list(db.users.find({}))
    for user in users:
        serialize_user(user)
    return users


@router.put("/{user_id}", response_model=UserSchema)
def update_user_details(
    user_id: str,
    update_data: UserUpdate,
    db=Depends(get_db),
    current_user=Depends(require_role(["ADMIN"]))
):
    """
    Update user location/profile details (Admin only).
    Supports both ObjectId and legacy string IDs (e.g. '1', '2', '3').
    Only updates explicitly provided fields on this user; never modifies other users or clinical records.
    """
    user = find_by_id(db.users, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    raw_user_id = user["_id"]
    provided = update_data.model_dump(exclude_unset=True)
    update_fields = {}

    if "name" in provided and provided["name"]:
        update_fields["name"] = provided["name"]
    if "email" in provided and provided["email"]:
        dup = db.users.find_one({"email": provided["email"], "_id": {"$ne": raw_user_id}})
        if dup:
            raise HTTPException(status_code=400, detail="Email already registered")
        update_fields["email"] = provided["email"]

    for field in ["phone", "district_id", "subdistrict_id", "village_id", "area_id", "clinic_id", "qualification", "is_active"]:
        if field in provided:
            update_fields[field] = provided[field]

    if update_fields:
        update_fields["updated_at"] = datetime.datetime.utcnow()
        db.users.update_one({"_id": raw_user_id}, {"$set": update_fields})
        user.update(update_fields)

    log_audit(db, current_user.get("id"), "UPDATE_USER", "users", str(raw_user_id), f"Updated user {user.get('email')}")
    return serialize_user(user)
