import os
import re
import httpx

FAST2SMS_API_KEY = os.getenv("FAST2SMS_API_KEY", "").strip()
OWNER_PHONE_1 = os.getenv("OWNER_PHONE_1", "9677880164").strip()
OWNER_PHONE_2 = os.getenv("OWNER_PHONE_2", "8807669855").strip()


def _clean_indian_number(phone: str) -> str:
    digits = re.sub(r"\D", "", str(phone or ""))
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 10:
        return digits
    return ""


async def send_sms(numbers: list[str], message: str) -> bool:
    if not FAST2SMS_API_KEY:
        print("SMS skipped: FAST2SMS_API_KEY not configured")
        return False

    cleaned_numbers = []
    for num in numbers:
        clean = _clean_indian_number(num)
        if clean and clean not in cleaned_numbers:
            cleaned_numbers.append(clean)

    if not cleaned_numbers:
        return False

    url = "https://www.fast2sms.com/dev/bulkV2"
    headers = {
        "authorization": FAST2SMS_API_KEY,
        "Content-Type": "application/json",
    }
    payload = {
        "route": "q",
        "message": message,
        "language": "english",
        "flash": 0,
        "numbers": ",".join(cleaned_numbers),
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(url, json=payload, headers=headers)
            print("Fast2SMS response:", response.status_code, response.text)
            return response.status_code == 200
    except Exception as exc:
        print("SMS send failed:", exc)
        return False


async def notify_owners_new_booking(booking: dict) -> bool:
    customer_name = booking.get("customer_name") or booking.get("name") or "Customer"
    customer_phone = booking.get("customer_phone") or booking.get("phone") or "N/A"
    event_type = booking.get("function_type") or booking.get("event_type") or "Function"
    event_date = booking.get("event_date") or booking.get("function_date") or "Not specified"
    persons = booking.get("persons_count") or booking.get("number_of_persons") or 0

    msg = (
        f"Nivetha Catering - New Booking!\n"
        f"Customer: {customer_name} ({customer_phone})\n"
        f"Event: {event_type} on {event_date} | Guests: {persons}"
    )
    return await send_sms([OWNER_PHONE_1, OWNER_PHONE_2], msg)


async def notify_booking_status_update(booking: dict, new_status: str) -> bool:
    customer_name = booking.get("customer_name") or booking.get("name") or "Customer"
    customer_phone = booking.get("customer_phone") or booking.get("phone") or ""
    event_type = booking.get("function_type") or booking.get("event_type") or "Function"
    event_date = booking.get("event_date") or booking.get("function_date") or "Not specified"
    status_upper = new_status.upper()

    # 1. Customer-க்கு SMS
    if customer_phone:
        customer_msg = (
            f"Hi {customer_name}, your Nivetha Catering booking for {event_type} "
            f"({event_date}) is now {status_upper}."
        )
        await send_sms([customer_phone], customer_msg)

    # 2. Anna (9677880164) & Deepak (8807669855) இருவருக்கும் SMS
    owner_msg = (
        f"Nivetha Catering Alert: {customer_name}'s {event_type} booking "
        f"({event_date}) marked as {status_upper}."
    )
    return await send_sms([OWNER_PHONE_1, OWNER_PHONE_2], owner_msg)