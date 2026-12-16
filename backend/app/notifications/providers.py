"""Notification delivery providers. Business rules live in NotificationService; providers only deliver.

* MockProvider – default for local use. Never contacts anyone. Every record it
  produces is flagged ``is_simulated`` and the UI labels it SIMULATED.
* WhatsAppCloudProvider – Meta WhatsApp Business Platform (Cloud API) template
  messages. Activated with QW_NOTIFICATION_PROVIDER=whatsapp_cloud plus credentials.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import Settings, get_settings

log = logging.getLogger(__name__)


@dataclass
class SendResult:
    ok: bool
    message_id: str | None = None
    status: str = "SENT"  # SENT on accept; DELIVERED/READ come later via webhook
    error: str | None = None
    permanent: bool = False  # permanent errors are not retried
    simulated_delivery: bool = False  # mock only: provider "delivers" immediately
    # The request may have reached the provider (e.g. read timeout): it may or may not have been
    # sent. Such messages are NOT retried automatically - staff decide (avoids duplicates).
    ambiguous: bool = False


class NotificationProvider(Protocol):
    name: str
    is_simulated: bool

    def send_template(self, *, to_e164: str, template_name: str, language: str, params: list[str], preview: str) -> SendResult: ...

    def health(self) -> dict: ...


class MockProvider:
    """Stores realistic records without sending. Phones ending in ``fail_suffix`` fail (retry testing)."""

    name = "mock"
    is_simulated = True

    def __init__(self, fail_suffix: str | None = None) -> None:
        self.fail_suffix = fail_suffix
        self.sent: list[dict] = []

    def send_template(self, *, to_e164: str, template_name: str, language: str, params: list[str], preview: str) -> SendResult:
        if self.fail_suffix and to_e164.endswith(self.fail_suffix):
            return SendResult(ok=False, error="Simulated provider failure (mock: phone matches failure suffix)")
        msg_id = f"mock-{uuid.uuid4().hex}"
        self.sent.append({"to": to_e164, "template": template_name, "params": params, "id": msg_id})
        log.info("MOCK WhatsApp %s -> %s (%s)", template_name, to_e164[:6] + "****", msg_id)
        return SendResult(ok=True, message_id=msg_id, simulated_delivery=True)

    def health(self) -> dict:
        return {"provider": self.name, "simulated": True, "configured": True, "detail": "Mock provider: messages are NOT delivered"}


class WhatsAppCloudProvider:
    name = "whatsapp_cloud"
    is_simulated = False
    # Meta error codes that will not succeed on retry (invalid recipient, template issues, policy).
    PERMANENT_CODES = {131026, 131047, 131051, 132000, 132001, 132005, 132007, 132012, 132015, 132016, 100, 190}

    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.base = f"https://graph.facebook.com/{settings.whatsapp_api_version}/{settings.whatsapp_phone_number_id}/messages"

    @property
    def configured(self) -> bool:
        return bool(self.s.whatsapp_phone_number_id and self.s.whatsapp_access_token)

    def send_template(self, *, to_e164: str, template_name: str, language: str, params: list[str], preview: str) -> SendResult:
        if not self.configured:
            return SendResult(ok=False, error="WhatsApp Cloud API credentials are not configured", permanent=True)
        body = {
            "messaging_product": "whatsapp",
            "to": to_e164.lstrip("+"),
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": "en" if language == "en" else language},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}] if params else [],
            },
        }
        try:
            r = httpx.post(self.base, json=body, headers={"Authorization": f"Bearer {self.s.whatsapp_access_token}"}, timeout=15)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
            # The connection was never established: nothing reached WhatsApp, safe to retry.
            return SendResult(ok=False, error=f"network error (not sent): {e}")
        except httpx.HTTPError as e:
            # Request may have been received (read/write timeout, dropped connection): outcome unknown.
            return SendResult(ok=False, error=f"network error, outcome unknown: {e}", ambiguous=True)
        if r.status_code >= 500:
            # WhatsApp may have accepted the message before failing; do not risk a duplicate.
            return SendResult(ok=False, error=f"{r.status_code} provider error, outcome unknown: {r.text[:200]}", ambiguous=True)
        if r.status_code == 200:
            data = r.json()
            mid = (data.get("messages") or [{}])[0].get("id")
            return SendResult(ok=True, message_id=mid)
        try:
            err = r.json().get("error", {})
        except ValueError:
            err = {}
        code = err.get("code")
        permanent = code in self.PERMANENT_CODES or r.status_code in (400, 401, 403) and code is not None
        return SendResult(ok=False, error=f"{r.status_code} {code}: {err.get('message', r.text[:200])}", permanent=bool(permanent))

    def verify_signature(self, raw_body: bytes, signature_header: str | None) -> bool:
        if not self.s.whatsapp_app_secret or not signature_header or not signature_header.startswith("sha256="):
            return False
        expected = hmac.new(self.s.whatsapp_app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature_header.split("=", 1)[1])

    def health(self) -> dict:
        return {
            "provider": self.name,
            "simulated": False,
            "configured": self.configured,
            "detail": "Meta WhatsApp Cloud API" + ("" if self.configured else " (credentials missing)"),
        }


_provider: NotificationProvider | None = None


def get_provider() -> NotificationProvider:
    global _provider
    if _provider is None:
        s = get_settings()
        _provider = WhatsAppCloudProvider(s) if s.notification_provider == "whatsapp_cloud" else MockProvider()
    return _provider


def set_provider(p: NotificationProvider | None) -> None:
    global _provider
    _provider = p
