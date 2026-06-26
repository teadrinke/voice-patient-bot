"""Twilio speech pipeline helpers."""

from __future__ import annotations

import re


MAX_TWILIO_SAY_CHARS = 700


def normalize_gather_transcript(transcript: str | None) -> str:
    """Clean Twilio <Gather> speech text before logging or sending to Gemini."""
    if not transcript:
        return ""
    return re.sub(r"\s+", " ", transcript).strip()


def prepare_twilio_say_text(text: str | None) -> str:
    """Clean patient text before placing it inside Twilio <Say>."""
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if not cleaned:
        return "Could you please repeat that?"
    if len(cleaned) <= MAX_TWILIO_SAY_CHARS:
        return cleaned
    return cleaned[:MAX_TWILIO_SAY_CHARS].rsplit(" ", 1)[0].strip() + "."
