from __future__ import annotations

import os
from typing import Any, Optional

import requests


class WhatsAppError(RuntimeError):
    pass


def _env_required(name: str) -> str:
    v = os.getenv(name, "").strip()
    if not v:
        raise WhatsAppError(f"Missing required env var: {name}")
    return v


def _meta_base_url() -> tuple[str, str]:
    version = os.getenv("META_WHATSAPP_API_VERSION", "v21.0").strip() or "v21.0"
    phone_number_id = _env_required("META_WHATSAPP_PHONE_NUMBER_ID")
    return version, phone_number_id


def _auth_headers() -> dict[str, str]:
    token = _env_required("META_WHATSAPP_ACCESS_TOKEN")
    return {"Authorization": f"Bearer {token}"}


def _normalize_to_phone(to_phone: str) -> str:
    # WhatsApp Cloud API expects digits with country code, typically without '+'.
    digits = "".join(ch for ch in to_phone if ch.isdigit())
    if len(digits) < 8:
        raise WhatsAppError("Phone number looks too short. Use country code, e.g. +14155552671")
    return digits


def meta_upload_pdf(pdf_bytes: bytes, filename: str = "daily_planner.pdf") -> str:
    version, phone_number_id = _meta_base_url()
    url = f"https://graph.facebook.com/{version}/{phone_number_id}/media"

    files = {"file": (filename, pdf_bytes, "application/pdf")}
    data = {"messaging_product": "whatsapp", "type": "application/pdf"}

    resp = requests.post(url, headers=_auth_headers(), files=files, data=data, timeout=20)
    if resp.status_code >= 400:
        raise WhatsAppError(f"Media upload failed ({resp.status_code}): {resp.text}")
    payload = resp.json()
    media_id = payload.get("id")
    if not media_id:
        raise WhatsAppError(f"Media upload did not return id: {payload}")
    return str(media_id)


def meta_send_document(to_phone: str, media_id: str, filename: str = "daily_planner.pdf") -> dict[str, Any]:
    version, phone_number_id = _meta_base_url()
    url = f"https://graph.facebook.com/{version}/{phone_number_id}/messages"

    to_norm = _normalize_to_phone(to_phone)
    body = {
        "messaging_product": "whatsapp",
        "to": to_norm,
        "type": "document",
        "document": {"id": media_id, "filename": filename},
    }

    resp = requests.post(url, headers={**_auth_headers(), "Content-Type": "application/json"}, json=body, timeout=20)
    if resp.status_code >= 400:
        raise WhatsAppError(f"Send failed ({resp.status_code}): {resp.text}")
    return resp.json()

