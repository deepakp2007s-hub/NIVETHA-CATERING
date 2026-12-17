import hashlib
import json
import logging
import os
from pathlib import Path
from threading import Lock
from typing import Any, Callable, Iterable, Optional

import firebase_admin
from firebase_admin import credentials, exceptions, messaging


logger = logging.getLogger("nivetha_catering.fcm")
_INITIALIZATION_LOCK = Lock()

DEFAULT_CREDENTIALS_FILENAME = "nivetha-catering-85df2701cf28.json"
DEFAULT_ANDROID_CHANNEL_ID = "nivetha_catering_alerts"
DEFAULT_FRONTEND_URL = "https://nivetha-catering.vercel.app"
EXPECTED_PROJECT_ID = "nivetha-catering"


def _token_hint(token: str) -> str:
    """Return a short non-sensitive fingerprint for structured logs."""
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:10]
    return f"tok_{digest}"


def _resolve_frontend_base_url() -> str:
    raw = (os.getenv("FRONTEND_URL") or "").strip().rstrip("/")
    if raw.startswith("https://"):
        return raw
    if raw.startswith("http://"):
        logger.warning(
            "FRONTEND_URL uses http:// instead of https://; falling back to %s for WebpushFCMOptions",
            DEFAULT_FRONTEND_URL,
        )
    return DEFAULT_FRONTEND_URL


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
        logger.warning(
            "Configured FIREBASE_CREDENTIALS_PATH not found at %s",
            configured_path,
        )

    for root in search_roots:
        exact_candidate = root / DEFAULT_CREDENTIALS_FILENAME
        if exact_candidate.is_file():
            return str(exact_candidate.resolve())

    for root in search_roots:
        for match in sorted(root.glob("*firebase-adminsdk*.json")):
            if match.is_file():
                return str(match.resolve())

    return None


def _validate_project_id(cert_dict: dict[str, Any]) -> None:
    proj = (cert_dict.get("project_id") or "").strip()
    if proj and proj != EXPECTED_PROJECT_ID:
        logger.warning(
            "Firebase credential project_id '%s' differs from expected '%s'",
            proj,
            EXPECTED_PROJECT_ID,
        )


def _build_credential() -> Optional[credentials.Certificate]:
    """Build Firebase certificate from env JSON first, then file path."""
    raw_json = (os.getenv("FIREBASE_CREDENTIALS_JSON") or "").strip()
    if raw_json:
        try:
            parsed_dict: dict[str, Any] = json.loads(raw_json)
            if isinstance(parsed_dict, dict) and parsed_dict.get("private_key"):
                _validate_project_id(parsed_dict)
                return credentials.Certificate(parsed_dict)
            logger.warning("FIREBASE_CREDENTIALS_JSON missing valid structure.")
        except Exception:
            logger.exception("Failed to parse FIREBASE_CREDENTIALS_JSON.")

    credential_path = _resolve_credentials_path()
    if credential_path:
        try:
            with open(credential_path, "r", encoding="utf-8") as fh:
                parsed_file = json.load(fh)
            if isinstance(parsed_file, dict):
                _validate_project_id(parsed_file)
        except Exception:
            logger.warning(
                "Could not inspect project_id from credentials file %s",
                credential_path,
            )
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
                    "fcm_init_skipped reason=missing_credentials project_id=%s",
                    EXPECTED_PROJECT_ID,
                )
                return False

            firebase_admin.initialize_app(cert)
            app = firebase_admin.get_app()
            logger.info(
                "fcm_init_success project_id=%s",
                getattr(app, "project_id", EXPECTED_PROJECT_ID),
            )
            return True
        except Exception as exc:
            logger.exception(
                "fcm_init_failed project_id=%s error_type=%s",
                EXPECTED_PROJECT_ID,
                type(exc).__name__,
            )
            return False


def is_confirmed_unregistered_token_error(exc: Exception) -> bool:
    """Return True ONLY when FCM explicitly confirms the token is UNREGISTERED.

    Never returns True for PermissionDeniedError (403), third-party webpush
    auth/VAPID errors, IAM errors, invalid arguments, or network failures.
    """
    if isinstance(exc, exceptions.PermissionDeniedError):
        return False

    if isinstance(exc, messaging.UnregisteredError):
        return True

    if isinstance(exc, exceptions.FirebaseError):
        code = (getattr(exc, "code", "") or "").upper()
        if code == "UNREGISTERED":
            return True

    message = str(exc).lower()
    if "permission denied" in message or "third party webpush" in message:
        return False

    return "requested entity was not found" in message or (
        "registration token is not registered" in message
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
        logger.exception(
            "fcm_stale_token_cleanup_failed token_hint=%s",
            _token_hint(token),
        )


def send_fcm_notification(
    token: Optional[str],
    title: str,
    body: str,
    data: Optional[dict[str, str]] = None,
    on_invalid_token: Optional[Callable[[str], None]] = None,
) -> Optional[str]:
    """Send one FCM notification and return message ID on success, or None."""
    if not isinstance(token, str) or not token.strip():
        return None

    clean_token = token.strip()
    hint = _token_hint(clean_token)

    try:
        if not _init_firebase():
            logger.warning(
                "fcm_send_skipped reason=firebase_not_initialized token_hint=%s",
                hint,
            )
            return None

        string_data = {
            str(key): str(value)
            for key, value in (data or {}).items()
            if value is not None
        }

        frontend_base = _resolve_frontend_base_url()
        booking_id = string_data.get("booking_id", "").strip()
        target_link = (
            f"{frontend_base}/bookings/{booking_id}"
            if booking_id
            else f"{frontend_base}/bookings"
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
            webpush=messaging.WebpushConfig(
                headers={"Urgency": "high"},
                notification=messaging.WebpushNotification(
                    title=title,
                    body=body,
                    renotify=True,
                ),
                fcm_options=messaging.WebpushFCMOptions(
                    link=target_link,
                ),
            ),
            token=clean_token,
        )

        message_id = messaging.send(message, app=firebase_admin.get_app())
        logger.info(
            "fcm_send_success token_hint=%s booking_id=%s",
            hint,
            booking_id or "none",
        )
        return message_id

    except Exception as exc:
        err_code = getattr(exc, "code", None) or type(exc).__name__
        if is_confirmed_unregistered_token_error(exc):
            logger.warning(
                "fcm_token_unregistered token_hint=%s error=%s; cleaning up token",
                hint,
                err_code,
            )
            _invoke_invalid_token_callback(on_invalid_token, clean_token)
        elif isinstance(exc, exceptions.PermissionDeniedError):
            logger.error(
                "fcm_permission_denied token_hint=%s error=%s detail=%s (retaining token; check VAPID/WebPush/IAM)",
                hint,
                err_code,
                str(exc),
            )
        else:
            logger.exception(
                "fcm_send_failed token_hint=%s error=%s",
                hint,
                err_code,
            )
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

    logger.info(
        "fcm_multicast_summary unique_tokens=%d sent=%d",
        len(seen_tokens),
        sent_count,
    )
    return sent_count