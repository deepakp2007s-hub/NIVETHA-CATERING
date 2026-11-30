import logging
import re
from datetime import datetime, timezone
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.security import require_roles
from app.db.mongo import customer_db


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/customers", tags=["Customers"])

customers = customer_db["customers"]
bookings = customer_db["bookings"]

owner_or_admin_dep = require_roles("owner", "admin")


# ---------------------------------------------------------------------------
# SCHEMAS
# ---------------------------------------------------------------------------

class CustomerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    phone: Optional[str] = Field(default=None, min_length=10, max_length=20)
    email: Optional[EmailStr] = None


# ---------------------------------------------------------------------------
# SERIALIZER
# ---------------------------------------------------------------------------

def serialize_customer(customer: dict) -> dict:
    if not customer:
        return {}

    return {
        "id": str(customer["_id"]),
        "full_name": customer.get("full_name") or customer.get("name", ""),
        "name": customer.get("name") or customer.get("full_name", ""),
        "email": customer.get("email", ""),
        "phone": customer.get("phone", ""),
        "is_deleted": bool(customer.get("is_deleted", False)),
        "created_at": (
            customer["created_at"].isoformat()
            if isinstance(customer.get("created_at"), datetime)
            else customer.get("created_at")
        ),
        "updated_at": (
            customer["updated_at"].isoformat()
            if isinstance(customer.get("updated_at"), datetime)
            else customer.get("updated_at")
        ),
    }


# ---------------------------------------------------------------------------
# GET ALL CUSTOMERS
# GET /api/v1/customers & GET /api/v1/customers/
# ---------------------------------------------------------------------------

@router.get("")
@router.get("/")
async def get_all_customers(
    search: Optional[str] = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user: dict = Depends(owner_or_admin_dep),
):
    try:
        query: dict = {
            "is_deleted": {"$ne": True}
        }

        if search and search.strip():
            search_text = re.escape(search.strip())
            query["$or"] = [
                {"full_name": {"$regex": search_text, "$options": "i"}},
                {"name": {"$regex": search_text, "$options": "i"}},
                {"email": {"$regex": search_text, "$options": "i"}},
                {"phone": {"$regex": search_text, "$options": "i"}},
            ]

        total = await customers.count_documents(query)

        cursor = (
            customers.find(query)
            .sort("created_at", -1)
            .skip((page - 1) * limit)
            .limit(limit)
        )

        customer_list = [
            serialize_customer(customer)
            async for customer in cursor
        ]

        return {
            "success": True,
            "total": total,
            "page": page,
            "limit": limit,
            "total_pages": (total + limit - 1) // limit,
            "customers": customer_list,
        }

    except PyMongoError:
        logger.exception("Failed to fetch customers")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to fetch customers",
        )


# ---------------------------------------------------------------------------
# GET CUSTOMER STATISTICS
# GET /api/v1/customers/stats
# ---------------------------------------------------------------------------

@router.get("/stats")
async def get_customer_stats(
    user: dict = Depends(owner_or_admin_dep),
):
    try:
        total_customers = await customers.count_documents({
            "is_deleted": {"$ne": True}
        })

        total_bookings = await bookings.count_documents({})

        active_customers = await bookings.distinct("customer_id")

        return {
            "success": True,
            "stats": {
                "total_customers": total_customers,
                "customers_with_bookings": len(active_customers),
                "total_bookings": total_bookings,
            },
        }

    except PyMongoError:
        logger.exception("Failed to fetch customer statistics")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to fetch customer statistics",
        )


# ---------------------------------------------------------------------------
# GET SINGLE CUSTOMER
# GET /api/v1/customers/{customer_id}
# ---------------------------------------------------------------------------

@router.get("/{customer_id}")
async def get_customer(
    customer_id: str,
    user: dict = Depends(owner_or_admin_dep),
):
    if not ObjectId.is_valid(customer_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid customer ID",
        )

    try:
        customer_object_id = ObjectId(customer_id)

        customer = await customers.find_one({
            "_id": customer_object_id,
            "is_deleted": {"$ne": True},
        })

        if not customer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Customer not found",
            )

        booking_count = await bookings.count_documents({
            "customer_id": customer_object_id,
        })

        result = serialize_customer(customer)
        result["total_bookings"] = booking_count

        return {
            "success": True,
            "customer": result,
        }

    except HTTPException:
        raise
    except PyMongoError:
        logger.exception("Failed to fetch customer details")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to fetch customer details",
        )


# ---------------------------------------------------------------------------
# UPDATE CUSTOMER
# PATCH /api/v1/customers/{customer_id}
# ---------------------------------------------------------------------------

@router.patch("/{customer_id}")
async def update_customer(
    customer_id: str,
    data: CustomerUpdate,
    user: dict = Depends(owner_or_admin_dep),
):
    if not ObjectId.is_valid(customer_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid customer ID",
        )

    update_data = data.model_dump(exclude_unset=True)

    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one field is required",
        )

    if "full_name" in update_data:
        full_name = update_data["full_name"].strip()

        if len(full_name) < 2:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Customer name must contain at least 2 characters",
            )

        update_data["full_name"] = full_name
        update_data["name"] = full_name

    if "phone" in update_data:
        phone = re.sub(r"[\s()+-]", "", update_data["phone"] or "")

        if not phone.isdigit() or not 10 <= len(phone) <= 15:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Phone number must be 10 to 15 digits",
            )

        update_data["phone"] = phone

    if "email" in update_data:
        update_data["email"] = str(update_data["email"]).strip().lower()

    try:
        customer_object_id = ObjectId(customer_id)

        existing = await customers.find_one({
            "_id": customer_object_id,
            "is_deleted": {"$ne": True},
        })

        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Customer not found",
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
                    detail="Email already belongs to another customer",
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
                    detail="Phone number already belongs to another customer",
                )

        update_data["updated_at"] = datetime.now(timezone.utc)

        await customers.update_one(
            {
                "_id": customer_object_id,
                "is_deleted": {"$ne": True},
            },
            {"$set": update_data},
        )

        updated_customer = await customers.find_one({
            "_id": customer_object_id,
            "is_deleted": {"$ne": True},
        })

        if not updated_customer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Customer not found",
            )

        return {
            "success": True,
            "message": "Customer updated successfully",
            "customer": serialize_customer(updated_customer),
        }

    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or phone number already belongs to another customer",
        ) from exc
    except HTTPException:
        raise
    except PyMongoError:
        logger.exception("Failed to update customer")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to update customer",
        )


# ---------------------------------------------------------------------------
# SOFT DELETE CUSTOMER
# DELETE /api/v1/customers/{customer_id}
# ---------------------------------------------------------------------------

@router.delete("/{customer_id}")
async def delete_customer(
    customer_id: str,
    user: dict = Depends(owner_or_admin_dep),
):
    if not ObjectId.is_valid(customer_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid customer ID",
        )

    try:
        customer_object_id = ObjectId(customer_id)
        now = datetime.now(timezone.utc)

        deleted_by = (
            user.get("sub")
            or user.get("id")
            or user.get("email")
            or "owner"
        )

        result = await customers.update_one(
            {
                "_id": customer_object_id,
                "is_deleted": {"$ne": True},
            },
            {
                "$set": {
                    "is_deleted": True,
                    "deleted_at": now,
                    "deleted_by": str(deleted_by),
                    "updated_at": now,
                }
            },
        )

        if result.matched_count == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Customer not found or already deleted",
            )

        logger.info(
            "Customer %s soft deleted by %s",
            customer_id,
            deleted_by,
        )

        return {
            "success": True,
            "message": "Customer deleted successfully",
            "customer_id": customer_id,
            "deleted_at": now.isoformat(),
        }

    except HTTPException:
        raise
    except PyMongoError:
        logger.exception("Failed to delete customer")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to delete customer",
        )