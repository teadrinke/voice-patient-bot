"""Conversation transcript and recording logging."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class ConversationTurn:
    speaker: str
    text: str
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


class ConversationLogger:
    """Stores turns in memory and writes readable transcript files."""

    def __init__(
        self,
        transcripts_dir: str | Path = "transcripts",
        recordings_dir: str | Path = "recordings",
    ) -> None:
        self.transcripts_dir = Path(transcripts_dir)
        self.recordings_dir = Path(recordings_dir)
        self.transcripts_dir.mkdir(parents=True, exist_ok=True)
        self.recordings_dir.mkdir(parents=True, exist_ok=True)
        self._turns: list[ConversationTurn] = []

    def reset(self) -> None:
        self._turns = []

    def log_turn(self, speaker: str, text: str) -> ConversationTurn:
        turn = ConversationTurn(speaker=speaker, text=text)
        self._turns.append(turn)
        return turn

    def get_turns(self) -> list[ConversationTurn]:
        return list(self._turns)

    def save_transcript(self, call_number: int, scenario_name: str) -> Path:
        path = self.transcripts_dir / f"call_{call_number:02d}.txt"
        lines = [
            f"Call: {call_number:02d}",
            f"Scenario: {scenario_name}",
            f"Saved: {datetime.now().isoformat(timespec='seconds')}",
            "",
        ]
        for turn in self._turns:
            lines.append(f"[{turn.timestamp}] {turn.speaker}: {turn.text}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def download_recording(self, call_sid: str, call_number: int) -> Path | None:
        import requests
        from dotenv import load_dotenv

        env_path = Path(__file__).with_name(".env")
        load_dotenv(dotenv_path=env_path, encoding="utf-8-sig", override=True)
        account_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        auth_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        if not account_sid or not auth_token:
            print("[LOGGER] Warning: missing Twilio credentials for recording download")
            return None

        recordings_url = (
            f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/"
            f"Recordings.json?CallSid={call_sid}"
        )
        deadline = time.monotonic() + 150
        last_error = ""

        while time.monotonic() <= deadline:
            try:
                response = requests.get(
                    recordings_url,
                    auth=(account_sid, auth_token),
                    timeout=10,
                )
                response.raise_for_status()
            except requests.RequestException as exc:
                last_error = str(exc)
                time.sleep(5)
                continue

            recordings = response.json().get("recordings", [])
            if recordings:
                recording_sid = recordings[0]["sid"]
                download_url = (
                    f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/"
                    f"Recordings/{recording_sid}.mp3"
                )
                mp3_response = requests.get(
                    download_url,
                    auth=(account_sid, auth_token),
                    timeout=30,
                )
                if mp3_response.status_code == 404:
                    last_error = "recording mp3 not ready yet"
                    time.sleep(5)
                    continue
                try:
                    mp3_response.raise_for_status()
                except requests.RequestException as exc:
                    last_error = str(exc)
                    time.sleep(5)
                    continue

                self.recordings_dir.mkdir(parents=True, exist_ok=True)
                path = self.recordings_dir / f"call_{call_number:02d}.mp3"
                path.write_bytes(mp3_response.content)
                print(f"[LOGGER] Recording saved \u2192 {path.as_posix()}")
                return path

            time.sleep(5)

        detail = f" Last error: {last_error}" if last_error else ""
        print(
            f"[LOGGER] Warning: no recording mp3 found for call {call_sid} "
            f"after 150 seconds.{detail}"
        )
        return None


if __name__ == "__main__":
    logger = ConversationLogger()
    logger.log_turn("agent", "Hello, how can I help you?")
    logger.log_turn("patient", "I need to cancel my appointment.")
    path = logger.save_transcript(1, "Canceling an appointment")
    print(f"PASS: transcript saved to {path}")
    print(path.read_text())
