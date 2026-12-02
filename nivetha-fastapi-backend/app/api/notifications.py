import logging
from datetime import datetime, timezone
from typing import Literal, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError

from app.core.security import decode_access_token
from app.db.mongo import customer_db, owner_db


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/notifications",
    tags=["Notifications"],
)

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/customer/login"
)

notifications = customer_db["notifications"]
customers_collection = customer_db["customers"]
owner_tokens_collection = owner_db["fcm_tokens"]


# ---------------------------------------------------------------------------
# SCHEMAS
# ---------------------------------------------------------------------------

class RegisterTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fcm_token: str = Field(min_length=1, max_length=4096)
    platform: Literal["android", "web", "ios"] = "web"

    @field_validator("fcm_token")
    @classmethod
    def normalize_fcm_token(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("FCM token cannot be empty")
        return normalized


# ---------------------------------------------------------------------------
# AUTHENTICATION
# ---------------------------------------------------------------------------

async def get_current_user(
    token: str = Depends(oauth2_scheme),
) -> dict:
    try:
        payload = decode_access_token(token)

        if not payload:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
            )

        role = payload.get("role")
        user_id = payload.get("sub")

        if role not in {"customer", "owner", "admin"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid user role",
            )

        if user_id is None or not str(user_id).strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid user account",
            )

        user_id = str(user_id).strip()

        if role == "customer" and not ObjectId.is_valid(user_id):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid customer ID",
            )

        return {
            "user_id": user_id,
            "role": role,
        }

    except HTTPException:
        raise
    except Exception:
        logger.exception("Notification authentication failed")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication failed",
        )


# ---------------------------------------------------------------------------
# REGISTER DEVICE FCM TOKEN
# POST /api/v1/notifications/register-token
# POST /api/v1/notifications/fcm-token
# ---------------------------------------------------------------------------

@router.post("/register-token")
@router.post("/fcm-token")
async def register_fcm_token(
    payload: RegisterTokenRequest,
    user: dict = Depends(get_current_user),
):
    now = datetime.now(timezone.utc)
    role = user["role"]
    user_id = user["user_id"]
    fcm_token = payload.fcm_token

    try:
        if role == "customer":
            result = await customers_collection.update_one(
                {"_id": ObjectId(user_id)},
                {
                    "$set": {
                        "fcm_token": fcm_token,
                        "fcm_platform": payload.platform,
                        "fcm_updated_at": now,
                    }
                },
            )

            if result.matched_count == 0:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer account not found",
                )

        else:
            # One record per token supports multiple owner/admin devices.
            # Re-registering the same token updates its owner and platform.
            await owner_tokens_collection.update_one(
                {"fcm_token": fcm_token},
                {
                    "$set": {
                        "user_id": user_id,
                        "role": role,
                        "fcm_token": fcm_token,
                        "platform": payload.platform,
                        "updated_at": now,
                    }
                },
                upsert=True,
            )

        return {
            "success": True,
            "message": "FCM token registered successfully",
            "role": role,
            "platform": payload.platform,
        }

    except HTTPException:
        raise
    except PyMongoError:
        logger.exception(
            "Failed to register FCM token for role %s",
            role,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to register notification token",
        )


# ---------------------------------------------------------------------------
# NOTIFICATION OWNERSHIP / QUERY
# ---------------------------------------------------------------------------

def get_notification_filter(
    user: dict,
    notification_id: Optional[str] = None,
) -> dict:
    role = user["role"]
    query: dict = {}

    if notification_id is not None:
        if not ObjectId.is_valid(notification_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid notification ID",
            )
        query["_id"] = ObjectId(notification_id)

    if role == "customer":
        query["recipient_role"] = "customer"

        # New notifications store customer_id as a string. Include ObjectId
        # for compatibility with older notification documents.
        customer_id_values = [user["user_id"]]
        if ObjectId.is_valid(user["user_id"]):
            customer_id_values.append(ObjectId(user["user_id"]))

        query["customer_id"] = {"$in": customer_id_values}

    elif role in {"owner", "admin"}:
        query["recipient_role"] = {"$in": ["owner", "admin"]}

    return query


# ---------------------------------------------------------------------------
# SERIALIZER
# ---------------------------------------------------------------------------

def serialize_notification(notification: dict) -> dict:
    created_at = notification.get("created_at")
    customer_id = notification.get("customer_id")

    if isinstance(customer_id, ObjectId):
        customer_id = str(customer_id)

    if isinstance(created_at, datetime):
        created_at = created_at.isoformat()

    return {
        "id": str(notification.get("_id", "")),
        "recipient_role": notification.get("recipient_role"),
        "customer_id": customer_id,
        "booking_id": (
            str(notification["booking_id"])
            if isinstance(notification.get("booking_id"), ObjectId)
            else notification.get("booking_id")
        ),
        "title": notification.get("title", ""),
        "message": notification.get("message", ""),
        "is_read": bool(notification.get("is_read", False)),
        "created_at": created_at,
        "read_at": (
            notification["read_at"].isoformat()
            if isinstance(notification.get("read_at"), datetime)
            else notification.get("read_at")
        ),
    }


# ---------------------------------------------------------------------------
# GET MY NOTIFICATIONS
# GET /api/v1/notifications
# GET /api/v1/notifications/my-notifications
# ---------------------------------------------------------------------------

@router.get("")
@router.get("/")
@router.get("/my-notifications")
@router.get("/owner")
async def get_my_notifications(
    unread_only: bool = False,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user: dict = Depends(get_current_user),
):
    try:
        query = get_notification_filter(user)

        if unread_only:
            query["is_read"] = False

        total = await notifications.count_documents(query)
        cursor = (
            notifications.find(query)
            .sort("created_at", -1)
            .skip((page - 1) * limit)
            .limit(limit)
        )

        notification_list = [
            serialize_notification(item)
            async for item in cursor
        ]

        return {
            "success": True,
            "total": total,
            "page": page,
            "limit": limit,
            "total_pages": (total + limit - 1) // limit,
            "notifications": notification_list,
        }

    except PyMongoError:
        logger.exception("Failed to fetch notifications")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to fetch notifications",
        )


# ---------------------------------------------------------------------------
# GET UNREAD NOTIFICATION COUNT
# GET /api/v1/notifications/unread-count
# ---------------------------------------------------------------------------

@router.get("/unread-count")
async def get_unread_count(
    user: dict = Depends(get_current_user),
):
    try:
        query = get_notification_filter(user)
        query["is_read"] = False

        count = await notifications.count_documents(query)

        return {
            "success": True,
            "unread_count": count,
        }

    except PyMongoError:
        logger.exception("Failed to count unread notifications")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to get unread notification count",
        )


# ---------------------------------------------------------------------------
# MARK ALL NOTIFICATIONS AS READ
# PATCH /api/v1/notifications/read-all
# ---------------------------------------------------------------------------

@router.patch("/read-all")
async def mark_all_notifications_as_read(
    user: dict = Depends(get_current_user),
):
    try:
        query = get_notification_filter(user)
        query["is_read"] = False

        result = await notifications.update_many(
            query,
            {
                "$set": {
                    "is_read": True,
                    "read_at": datetime.now(timezone.utc),
                }
            },
        )

        return {
            "success": True,
            "message": "All notifications marked as read",
            "updated_count": result.modified_count,
        }

    except PyMongoError:
        logger.exception("Failed to mark all notifications as read")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to update notifications",
        )


# ---------------------------------------------------------------------------
# MARK ONE NOTIFICATION AS READ
# PATCH /api/v1/notifications/{notification_id}/read
# ---------------------------------------------------------------------------

@router.patch("/{notification_id}/read")
async def mark_notification_as_read(
    notification_id: str,
    user: dict = Depends(get_current_user),
):
    try:
        query = get_notification_filter(user, notification_id)

        updated = await notifications.find_one_and_update(
            query,
            {
                "$set": {
                    "is_read": True,
                    "read_at": datetime.now(timezone.utc),
                }
            },
            return_document=ReturnDocument.AFTER,
        )

        if not updated:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Notification not found",
            )

        return {
            "success": True,
            "message": "Notification marked as read",
            "notification": serialize_notification(updated),
        }

    except HTTPException:
        raise
    except PyMongoError:
        logger.exception("Failed to mark notification as read")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to update notification",
        )


# ---------------------------------------------------------------------------
# DELETE ONE NOTIFICATION
# DELETE /api/v1/notifications/{notification_id}
# ---------------------------------------------------------------------------

@router.delete("/{notification_id}")
async def delete_notification(
    notification_id: str,
    user: dict = Depends(get_current_user),
):
    try:
        query = get_notification_filter(user, notification_id)
        result = await notifications.delete_one(query)

        if result.deleted_count == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Notification not found",
            )

        return {
            "success": True,
            "message": "Notification deleted successfully",
        }

    except HTTPException:
        raise
    except PyMongoError:
        logger.exception("Failed to delete notification")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to delete notification",
        )
