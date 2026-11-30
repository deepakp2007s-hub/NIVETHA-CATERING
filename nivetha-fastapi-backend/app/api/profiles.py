import logging
import re
from datetime import datetime, timezone
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import settings
from app.core.security import decode_access_token
from app.db.mongo import customer_db


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/profile",
    tags=["Profiles"],
)

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/customer/login"
)

customers = customer_db["customers"]
bookings = customer_db["bookings"]


# ---------------------------------------------------------------------------
# SCHEMAS
# ---------------------------------------------------------------------------

class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=100,
    )
    name: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=100,
    )
    phone: Optional[str] = Field(
        default=None,
        min_length=10,
        max_length=20,
    )
    email: Optional[EmailStr] = None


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

        if not user_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid user account",
            )

        if role == "customer" and not ObjectId.is_valid(str(user_id)):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid customer ID",
            )

        return {
            "user_id": str(user_id),
            "role": role,
        }

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication failed",
        )


# ---------------------------------------------------------------------------
# SERIALIZER
# ---------------------------------------------------------------------------

def serialize_profile(profile: dict, role: str = "customer") -> dict:
    if not profile:
        return {}

    created_at = profile.get("created_at")
    updated_at = profile.get("updated_at")

    return {
        "id": str(profile["_id"]),
        "full_name": profile.get("full_name") or profile.get("name", ""),
        "name": profile.get("name") or profile.get("full_name", ""),
        "email": profile.get("email", ""),
        "phone": profile.get("phone", ""),
        "role": role,
        "created_at": (
            created_at.isoformat()
            if isinstance(created_at, datetime)
            else created_at
        ),
        "updated_at": (
            updated_at.isoformat()
            if isinstance(updated_at, datetime)
            else updated_at
        ),
    }


def _staff_profile_payload(role: str, override_name: Optional[str] = None) -> dict:
    email = (
        settings.OWNER_EMAIL.strip().lower()
        if role == "owner"
        else settings.ADMIN_EMAIL.strip().lower()
    )
    default_name = (
        "Nivetha Catering Owner"
        if role == "owner"
        else "Nivetha Catering Admin"
    )
    display_name = (override_name or "").strip() or default_name
    return {
        "id": role,
        "full_name": display_name,
        "name": display_name,
        "email": email,
        "phone": "",
        "role": role,
        "created_at": None,
        "updated_at": None,
    }


# ---------------------------------------------------------------------------
# GET MY PROFILE (COMMON FOR CUSTOMER, OWNER & ADMIN)
# GET /api/v1/profile & GET /api/v1/profile/me
# ---------------------------------------------------------------------------

@router.get("")
@router.get("/")
@router.get("/me")
async def get_my_profile(
    user: dict = Depends(get_current_user),
):
    role = user["role"]

    if role in {"owner", "admin"}:
        return {
            "success": True,
            "profile": _staff_profile_payload(role),
        }

    try:
        profile = await customers.find_one({
            "_id": ObjectId(user["user_id"]),
            "is_deleted": {"$ne": True},
        })

        if not profile:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Profile not found",
            )

        return {
            "success": True,
            "profile": serialize_profile(profile, role="customer"),
        }

    except HTTPException:
        raise
    except PyMongoError:
        logger.exception("Failed to fetch profile")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to fetch profile",
        )


# ---------------------------------------------------------------------------
# UPDATE PROFILE (COMMON FOR CUSTOMER, OWNER & ADMIN)
# PATCH /api/v1/profile, PATCH /api/v1/profile/me, PUT /api/v1/profile/me
# ---------------------------------------------------------------------------

@router.patch("")
@router.patch("/")
@router.patch("/me")
@router.put("/me")
async def update_my_profile(
    data: ProfileUpdate,
    user: dict = Depends(get_current_user),
):
    update_data = data.model_dump(exclude_unset=True)

    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one field is required",
        )

    if "name" in update_data and "full_name" in update_data:
        if (update_data["name"] or "").strip() != (update_data["full_name"] or "").strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="name and full_name must match when both are provided",
            )

    name = update_data.get("full_name") or update_data.get("name")

    if name is not None:
        name = name.strip()

        if len(name) < 2:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Name must contain at least 2 characters",
            )

        update_data["name"] = name
        update_data["full_name"] = name

    if user["role"] in {"owner", "admin"}:
        return {
            "success": True,
            "message": "Profile updated successfully",
            "profile": _staff_profile_payload(user["role"], override_name=name),
        }

    if "phone" in update_data:
        phone = re.sub(r"[\s()+-]", "", update_data["phone"] or "")

        if not re.fullmatch(r"[0-9]{10,15}", phone):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Enter a valid phone number containing 10 to 15 digits",
            )

        update_data["phone"] = phone

    if "email" in update_data:
        update_data["email"] = str(update_data["email"]).strip().lower()

    try:
        customer_object_id = ObjectId(user["user_id"])

        existing = await customers.find_one({
            "_id": customer_object_id,
            "is_deleted": {"$ne": True},
        })

        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Customer profile not found",
            )

        if "email" in update_data:
            duplicate_email = await customers.find_one({
                "email": update_data["email"],
                "_id": {"$ne": customer_object_id},
                "is_deleted": {"$ne": True},
            })

            if duplicate_email:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email already registered",
                )

        if "phone" in update_data:
            duplicate_phone = await customers.find_one({
                "phone": update_data["phone"],
                "_id": {"$ne": customer_object_id},
                "is_deleted": {"$ne": True},
            })

            if duplicate_phone:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Phone number already registered",
                )

        update_data["updated_at"] = datetime.now(timezone.utc)

        await customers.update_one(
            {
                "_id": customer_object_id,
                "is_deleted": {"$ne": True},
            },
            {"$set": update_data},
        )

        updated_profile = await customers.find_one({
            "_id": customer_object_id,
            "is_deleted": {"$ne": True},
        })

        return {
            "success": True,
            "message": "Profile updated successfully",
            "profile": serialize_profile(updated_profile, role="customer"),
        }

    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or phone number already registered",
        ) from exc
    except HTTPException:
        raise
    except PyMongoError:
        logger.exception("Failed to update customer profile")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to update profile",
        )


# ---------------------------------------------------------------------------
# BOOKING HISTORY (COMMON FOR CUSTOMER & OWNER/ADMIN)
# GET /api/v1/profile/my-bookings & GET /api/v1/profile/bookings
# ---------------------------------------------------------------------------

@router.get("/my-bookings")
@router.get("/bookings")
async def get_booking_history(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user: dict = Depends(get_current_user),
):
    try:
        role = user["role"]
        if role == "customer":
            query: dict = {"customer_id": ObjectId(user["user_id"])}
        else:
            query = {
                "hidden_for_owner": {"$ne": True},
                "status": {"$ne": "deleted"},
            }

        total = await bookings.count_documents(query)

        cursor = (
            bookings.find(query)
            .sort("created_at", -1)
            .skip((page - 1) * limit)
            .limit(limit)
        )

        booking_list = []

        async for booking in cursor:
            created_at = booking.get("created_at")
            updated_at = booking.get("updated_at")
            raw_status = booking.get("status")
            normalized_status = "cancelled" if raw_status == "deleted" else raw_status

            booking_list.append({
                "id": str(booking["_id"]),
                "customer_id": (
                    str(booking["customer_id"])
                    if isinstance(booking.get("customer_id"), ObjectId)
                    else booking.get("customer_id")
                ),
                "customer_name": booking.get("customer_name", ""),
                "function_type": booking.get("function_type"),
                "event_date": booking.get("event_date"),
                "event_time": booking.get("event_time"),
                "location": booking.get("location"),
                "persons_count": booking.get("persons_count"),
                "meal_type": booking.get("meal_type"),
                "food_preference": booking.get("food_preference"),
                "selected_foods": booking.get("selected_foods", []),
                "status": normalized_status,
                "owner_note": booking.get("owner_note"),
                "created_at": (
                    created_at.isoformat()
                    if isinstance(created_at, datetime)
                    else created_at
                ),
                "updated_at": (
                    updated_at.isoformat()
                    if isinstance(updated_at, datetime)
                    else updated_at
                ),
            })

        return {
            "success": True,
            "count": len(booking_list),
            "total": total,
            "page": page,
            "limit": limit,
            "total_pages": (total + limit - 1) // limit if total else 0,
            "bookings": booking_list,
        }

    except HTTPException:
        raise
    except PyMongoError:
        logger.exception("Failed to fetch booking history")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to fetch booking history",
        )