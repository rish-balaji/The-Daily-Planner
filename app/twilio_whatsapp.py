from __future__ import annotations

import os
from typing import Any

import requests


class TwilioWhatsAppError(RuntimeError):
    pass


def _env_required(name: str) -> str:
    v = os.getenv(name, "").strip()
    if not v:
        raise TwilioWhatsAppError(f"Missing required env var: {name}")
    return v


def _normalize_to_phone(to_phone: str) -> str:
    # Twilio expects "whatsapp:+E164"
    raw = to_phone.strip()
    if raw.lower().startswith("whatsapp:"):
        raw = raw.split(":", 1)[1]
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) < 8:
        raise TwilioWhatsAppError("Phone number looks too short. Use country code, e.g. +14155552671")
    return f"+{digits}"


def send_whatsapp_document_via_twilio(*, to_phone: str, media_url: str, filename: str = "daily_planner.pdf") -> dict[str, Any]:
    """
    Send a WhatsApp document using Twilio's Messages API.
    Important: media_url must be publicly accessible (HTTPS) for Twilio to fetch.
    """
    account_sid = _env_required("TWILIO_ACCOUNT_SID")
    auth_token = _env_required("TWILIO_AUTH_TOKEN")
    from_whatsapp = os.getenv("TWILIO_WHATSAPP_FROM", "").strip()
    if not from_whatsapp:
        raise TwilioWhatsAppError("Missing required env var: TWILIO_WHATSAPP_FROM (e.g., whatsapp:+14155238886)")
    if not from_whatsapp.lower().startswith("whatsapp:"):
        raise TwilioWhatsAppError("TWILIO_WHATSAPP_FROM must start with 'whatsapp:' (e.g., whatsapp:+14155238886)")

    to_norm = _normalize_to_phone(to_phone)

    url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
    data = {
        "From": from_whatsapp,
        "To": f"whatsapp:{to_norm}",
        "Body": "Your Daily Planner (PDF)",
        "MediaUrl": media_url,
    }

    resp = requests.post(url, data=data, auth=(account_sid, auth_token), timeout=20)
    if resp.status_code >= 400:
        raise TwilioWhatsAppError(f"Twilio send failed ({resp.status_code}): {resp.text}")
    return resp.json()

