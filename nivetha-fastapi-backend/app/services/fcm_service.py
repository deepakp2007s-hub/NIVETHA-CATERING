import json
import logging
import os
from pathlib import Path
from threading import Lock
from typing import Any, Callable, Iterable, Optional
from urllib.parse import urljoin, urlsplit

import firebase_admin
from firebase_admin import credentials, exceptions, messaging


logger = logging.getLogger("nivetha_catering.fcm")
_INITIALIZATION_LOCK = Lock()
DEFAULT_CREDENTIALS_FILENAME = (
    "nivetha-catering-firebase-adminsdk-fbsvc-14ada43752.json"
)
DEFAULT_ANDROID_CHANNEL_ID = "nivetha_catering_alerts"


def _resolve_credentials_path() -> Optional[str]:
    """Find the Firebase service-account file without depending on cwd."""
    backend_root = Path(__file__).resolve().parents[2]
    search_roots = list(dict.fromkeys([Path.cwd(), backend_root]))

    configured_path = (os.getenv("FIREBASE_CREDENTIALS_PATH") or "").strip()
    if configured_path:
        configured = Path(configured_path).expanduser()
        candidates = (
            [configured]
            if configured.is_absolute()
            else [root / configured for root in search_roots]
        )
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate.resolve())

    for root in search_roots:
        exact_candidate = root / DEFAULT_CREDENTIALS_FILENAME
        if exact_candidate.is_file():
            return str(exact_candidate.resolve())

    for root in search_roots:
        for match in sorted(root.glob("*firebase-adminsdk*.json")):
            if match.is_file():
                return str(match.resolve())

    return None


def _build_credential() -> Optional[credentials.Certificate]:
    """Build Firebase certificate from env JSON string first, then file path."""
    raw_json = (os.getenv("FIREBASE_CREDENTIALS_JSON") or "").strip()
    if raw_json:
        try:
            parsed_dict: dict[str, Any] = json.loads(raw_json)
            if isinstance(parsed_dict, dict) and parsed_dict:
                return credentials.Certificate(parsed_dict)
            logger.warning("FIREBASE_CREDENTIALS_JSON is not a valid JSON object.")
        except json.JSONDecodeError:
            logger.exception("Failed to parse FIREBASE_CREDENTIALS_JSON.")

    credential_path = _resolve_credentials_path()
    if credential_path:
        return credentials.Certificate(credential_path)

    return None


def _init_firebase() -> bool:
    """Initialize the default Firebase app once per Python process."""
    if firebase_admin._apps:
        return True

    with _INITIALIZATION_LOCK:
        if firebase_admin._apps:
            return True

        try:
            cert = _build_credential()
            if cert is None:
                logger.warning(
                    "Firebase Admin credentials were not found; push notifications are disabled."
                )
                return False

            firebase_admin.initialize_app(cert)
            logger.info("Firebase Admin initialized successfully.")
            return True
        except Exception:
            logger.exception("Firebase Admin initialization failed.")
            return False


def _owner_app_booking_url(data: dict[str, str]) -> Optional[str]:
    """Build an absolute HTTPS URL for web-push clicks, if configured."""
    base_url = (
        os.getenv("OWNER_URL")
        or os.getenv("FRONTEND_URL")
        or ""
    ).strip()
    if not base_url:
        return None

    parsed = urlsplit(base_url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        logger.warning(
            "OWNER_URL/FRONTEND_URL must be an absolute HTTPS URL; "
            "sending web push without an FCM click link."
        )
        return None

    booking_id = data.get("booking_id") or data.get("bookingId") or ""
    path = (
        f"/bookings/{booking_id}"
        if booking_id
        else "/bookings"
    )
    target_url = urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))

    target_parsed = urlsplit(target_url)
    if target_parsed.scheme.lower() != "https" or not target_parsed.netloc:
        return None

    return target_url


def is_invalid_fcm_token_error(exc: Exception) -> bool:
    """Return True only for errors that clearly indicate an unusable token."""
    if isinstance(exc, messaging.UnregisteredError):
        return True

    if isinstance(exc, exceptions.FirebaseError):
        code = (getattr(exc, "code", "") or "").upper()
        if code in {"UNREGISTERED", "NOT_FOUND"}:
            return True

    message = str(exc).lower()
    return any(
        marker in message
        for marker in (
            "requested entity was not found",
            "registration token is not registered",
            "registration-token-not-registered",
        )
    )


def _invoke_invalid_token_callback(
    on_invalid_token: Optional[Callable[[str], None]],
    token: str,
) -> None:
    if not on_invalid_token:
        return
    try:
        on_invalid_token(token)
    except Exception:
        logger.exception("Failed to clean up invalid FCM token.")


def send_fcm_notification(
    token: Optional[str],
    title: str,
    body: str,
    data: Optional[dict[str, str]] = None,
    on_invalid_token: Optional[Callable[[str], None]] = None,
) -> Optional[str]:
    """Send one Firebase Cloud Messaging notification.

    Returns the Firebase message ID on success, or None when sending fails.
    """
    if not isinstance(token, str) or not token.strip():
        return None

    clean_token = token.strip()

    try:
        if not _init_firebase():
            return None

        string_data = {
            str(key): str(value)
            for key, value in (data or {}).items()
            if value is not None
        }

        webpush_options: dict[str, Any] = {
            "headers": {"Urgency": "high"},
            "notification": messaging.WebpushNotification(
                title=title,
                body=body,
                renotify=True,
            ),
        }

        target_url = _owner_app_booking_url(string_data)
        if target_url:
            webpush_options["fcm_options"] = messaging.WebpushFCMOptions(
                link=target_url
            )

        message = messaging.Message(
            notification=messaging.Notification(
                title=title,
                body=body,
            ),
            data=string_data,
            android=messaging.AndroidConfig(
                priority="high",
                notification=messaging.AndroidNotification(
                    sound="default",
                    channel_id=DEFAULT_ANDROID_CHANNEL_ID,
                ),
            ),
            webpush=messaging.WebpushConfig(**webpush_options),
            token=clean_token,
        )

        message_id = messaging.send(message, app=firebase_admin.get_app())
        logger.info("FCM notification sent successfully.")
        return message_id

    except Exception as exc:
        if is_invalid_fcm_token_error(exc):
            logger.warning(
                "Unregistered FCM token detected; cleaning up stale token."
            )
            _invoke_invalid_token_callback(on_invalid_token, clean_token)
        else:
            logger.exception("Failed to send FCM push notification.")
        return None


def send_fcm_to_tokens(
    tokens: Iterable[Optional[str]],
    title: str,
    body: str,
    data: Optional[dict[str, str]] = None,
    on_invalid_token: Optional[Callable[[str], None]] = None,
) -> int:
    """Send a push notification to unique non-empty tokens and return sent count."""
    sent_count = 0
    seen_tokens: set[str] = set()

    for raw_token in tokens:
        if not isinstance(raw_token, str):
            continue
        token = raw_token.strip()
        if not token or token in seen_tokens:
            continue
        seen_tokens.add(token)

        if send_fcm_notification(
            token=token,
            title=title,
            body=body,
            data=data,
            on_invalid_token=on_invalid_token,
        ):
            sent_count += 1

    return sent_count
