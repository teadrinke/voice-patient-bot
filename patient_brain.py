"""Gemini-powered simulated patient dialogue."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai


class PatientBrain:
    """Uses Gemini to decide the next simulated patient response."""

    def __init__(self, api_key: str, *, model_name: str = "gemini-2.5-flash") -> None:
        self.client = genai.Client(api_key=api_key)
        self.model_name = model_name

    def get_patient_response(
        self,
        scenario: Any,
        conversation_history: list[dict[str, str]],
        agent_last_response: str,
    ) -> dict[str, Any]:
        prompt = self._build_prompt(scenario, conversation_history, agent_last_response)
        response = self.client.models.generate_content(
            model=self.model_name,
            contents=prompt,
        )
        raw_text = response.text.strip()
        return self._parse_response(raw_text)

    @staticmethod
    def _build_prompt(
        scenario: Any,
        conversation_history: list[dict[str, str]],
        agent_last_response: str,
    ) -> str:
        scenario_name = getattr(scenario, "name", str(scenario or "General patient call"))
        scenario_prompt = getattr(scenario, "prompt", "")
        history_text = "\n".join(
            f"{turn['speaker']}: {turn['text']}" for turn in conversation_history
        )
        return f"""
You are a simulated patient calling a healthcare AI agent.

Scenario name: {scenario_name}
Scenario details: {scenario_prompt}

Conversation so far:
{history_text or "[none]"}

Agent's latest response:
{agent_last_response or "[empty]"}

Reply as the patient in one short, natural sentence.
Return only valid JSON in this exact shape:
{{"utterance": "patient sentence here", "is_done": false}}

Set is_done to true only when the patient's goal is clearly complete.
""".strip()

    @staticmethod
    def _parse_response(raw_text: str) -> dict[str, Any]:
        match = re.search(r"\{.*?\}", raw_text, re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group())
                return {
                    "utterance": str(parsed.get("utterance", "")).strip(),
                    "is_done": bool(parsed.get("is_done", False)),
                }
            except json.JSONDecodeError:
                pass

        return {"utterance": raw_text.strip(), "is_done": False}


if __name__ == "__main__":
    env_path = Path(__file__).with_name(".env")
    load_dotenv(dotenv_path=env_path, encoding="utf-8-sig", override=True)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("FAIL: GEMINI_API_KEY is missing in .env")

    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    brain = PatientBrain(api_key, model_name=model_name)
    try:
        result = brain.get_patient_response(
            scenario="Canceling an appointment",
            conversation_history=[
                {"speaker": "agent", "text": "Hello, how can I help you today?"}
            ],
            agent_last_response="Hello, how can I help you today?",
        )
    except Exception as exc:
        print("FAIL: Gemini request did not complete")
        print(f"Model: {model_name}")
        print(f"Error: {exc}")
        print(
            "Tip: if this says 429 RESOURCE_EXHAUSTED, your Google AI Studio "
            "project has no free quota for this model right now. Wait for quota "
            "to reset, try a different GEMINI_MODEL in .env, or enable billing."
        )
        raise SystemExit(1)

    print("PASS: Gemini patient response")
    print(result)
