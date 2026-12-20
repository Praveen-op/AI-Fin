"""Milestone 1: Authentication routes (register, login, me)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.errors import DuplicateKeyError

from app.database import get_db, new_id, serialize_doc
from app.schemas import (
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    UserProfile,
    UserSettingsUpdate,
)
from app.security import create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register_user(payload: RegisterRequest, db: Any = Depends(get_db)) -> dict[str, Any]:
    email = payload.email.strip().lower()
    now = datetime.now(timezone.utc).isoformat()
    user_doc = {
        "_id": new_id(),
        "email": email,
        "name": payload.name.strip(),
        "currency": payload.currency,
        "ai_mode": payload.ai_mode,
        "fab_mode": payload.fab_mode,
        "password_hash": hash_password(payload.password),
        "created_at": now,
    }
    try:
        await db["users"].insert_one(user_doc)
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc

    token = create_access_token(user_id=user_doc["_id"], email=email)
    user_out = serialize_doc(user_doc)
    assert user_out is not None
    user_out.pop("password_hash", None)
    return {"access_token": token, "token_type": "bearer", "user": user_out}


@router.post("/login", response_model=AuthResponse)
async def login_user(payload: LoginRequest, db: Any = Depends(get_db)) -> dict[str, Any]:
    email = payload.email.strip().lower()
    user = await db["users"].find_one({"email": email})
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = create_access_token(user_id=str(user["_id"]), email=email)
    user_out = serialize_doc(user)
    assert user_out is not None
    user_out.pop("password_hash", None)
    user_out.setdefault("currency", "USD")
    user_out.setdefault("ai_mode", "qwen")
    return {"access_token": token, "token_type": "bearer", "user": user_out}


@router.get("/me", response_model=UserProfile)
async def read_current_user(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return current_user


@router.patch("/settings", response_model=UserProfile)
async def update_user_settings(
    payload: UserSettingsUpdate,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if payload.currency is not None:
        updates["currency"] = payload.currency
    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.ai_mode is not None:
        updates["ai_mode"] = payload.ai_mode
    if payload.fab_mode is not None:
        updates["fab_mode"] = payload.fab_mode

    if updates:
        await db["users"].update_one({"_id": current_user["id"]}, {"$set": updates})

    updated = await db["users"].find_one({"_id": current_user["id"]})
    user_out = serialize_doc(updated)
    assert user_out is not None
    user_out.pop("password_hash", None)
    user_out.setdefault("currency", "USD")
    user_out.setdefault("ai_mode", "qwen")
    return user_out
