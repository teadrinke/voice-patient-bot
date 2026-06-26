"""Twilio, Flask, and ngrok call handling."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import requests
from dotenv import load_dotenv
from flask import Flask, Response, request
from pyngrok import ngrok
from twilio.rest import Client
from twilio.twiml.voice_response import Gather, VoiceResponse

from logger import ConversationLogger
from patient_brain import PatientBrain
from twilio_helpers import normalize_gather_transcript, prepare_twilio_say_text


MonitorLog = Callable[[str, str], None]


@dataclass(frozen=True)
class VoiceBotConfig:
    twilio_account_sid: str
    twilio_auth_token: str
    twilio_phone_number: str
    gemini_api_key: str
    gemini_model: str
    target_number: str
    base_url: str = ""
    ngrok_authtoken: str = ""


def load_config() -> VoiceBotConfig:
    """Load required settings from .env without making API calls."""
    env_path = Path(__file__).with_name(".env")
    load_dotenv(dotenv_path=env_path, encoding="utf-8-sig", override=True)
    return VoiceBotConfig(
        twilio_account_sid=os.getenv("TWILIO_ACCOUNT_SID", "").strip(),
        twilio_auth_token=os.getenv("TWILIO_AUTH_TOKEN", "").strip(),
        twilio_phone_number=os.getenv("TWILIO_PHONE_NUMBER", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        target_number=os.getenv("TARGET_NUMBER", "").strip(),
        base_url=os.getenv("BASE_URL", "").strip(),
        ngrok_authtoken=os.getenv("NGROK_AUTHTOKEN", "").strip(),
    )


def validate_config(config: VoiceBotConfig) -> list[str]:
    missing = []
    required = {
        "TWILIO_ACCOUNT_SID": config.twilio_account_sid,
        "TWILIO_AUTH_TOKEN": config.twilio_auth_token,
        "TWILIO_PHONE_NUMBER": config.twilio_phone_number,
        "GEMINI_API_KEY": config.gemini_api_key,
        "TARGET_NUMBER": config.target_number,
    }
    for key, value in required.items():
        if not value:
            missing.append(key)
    return missing


class TwilioCallHandler:
    """Owns Twilio calls, the local Flask app, and the ngrok tunnel."""

    def __init__(
        self,
        config: VoiceBotConfig,
        *,
        port: int = 5000,
        monitor_log: MonitorLog | None = None,
        analyzer: Any | None = None,
    ) -> None:
        self.config = config
        self.port = port
        self.base_url = config.base_url.rstrip("/")
        self.monitor_log = monitor_log or self._plain_log
        self.analyzer = analyzer
        self.client = Client(config.twilio_account_sid, config.twilio_auth_token)
        self.patient_brain = PatientBrain(
            config.gemini_api_key,
            model_name=config.gemini_model,
        )
        self.conversation_logger = ConversationLogger()
        self._latest_patient_reply = "One moment please."
        self._reply_ready = threading.Event()
        self._call_completed = threading.Event()
        self._current_scenario = None
        self._current_call_sid = ""
        self._conversation_history: list[dict[str, str]] = []
        self._call_should_end = False
        self._lock = threading.Lock()
        self.app = self._create_app()

    def ensure_tunnel(self) -> str:
        """Start or refresh ngrok, then return the public base URL."""
        if self._is_tunnel_healthy():
            return self.base_url

        if self.config.ngrok_authtoken:
            ngrok.set_auth_token(self.config.ngrok_authtoken)
        tunnel = ngrok.connect(self.port, bind_tls=True)
        self.base_url = tunnel.public_url.rstrip("/")
        os.environ["BASE_URL"] = self.base_url
        self.monitor_log("SYS", f"ngrok tunnel refreshed -> {self.base_url}")
        return self.base_url

    def place_call(self, scenario: object | None = None) -> str:
        """Place one outbound call to the target number."""
        self._call_completed.clear()
        self._reply_ready.clear()
        self._conversation_history = []
        self._call_should_end = False
        self._current_scenario = scenario
        self._current_call_sid = ""
        self.conversation_logger.reset()
        self.ensure_tunnel()
        self.monitor_log("TWILIO", f"Creating outbound call to {self.config.target_number}")
        call = self.client.calls.create(
            to=self.config.target_number,
            from_=self.config.twilio_phone_number,
            url=f"{self.base_url}/voice",
            record=True,
            status_callback=f"{self.base_url}/status",
            status_callback_event=["initiated", "ringing", "answered", "completed"],
            status_callback_method="POST",
        )
        self._current_call_sid = call.sid
        return call.sid

    def run_flask(self) -> None:
        """Run the local webhook server."""
        self.app.run(host="127.0.0.1", port=self.port, debug=False, use_reloader=False)

    def _create_app(self) -> Flask:
        app = Flask(__name__)

        @app.get("/")
        def health() -> tuple[str, int]:
            return "voiceAgent webhook server is running", 200

        @app.route("/voice", methods=["GET", "POST"])
        def voice() -> Response:
            response = VoiceResponse()
            # Pause first to let agent play their full opening message.
            response.pause(length=3)
            gather = Gather(
                input="speech",
                action="/gather",
                method="POST",
                timeout=15,
                speech_timeout="auto",
                action_on_empty_result=True,
            )
            response.append(gather)
            return self._twiml(response)

        @app.post("/gather")
        def gather() -> Response:
            transcript = normalize_gather_transcript(request.form.get("SpeechResult", ""))
            self.monitor_log("STT", f"Twilio Gather transcript: {transcript or '[empty]'}")
            self._reply_ready.clear()
            if transcript:
                self._conversation_history.append({"speaker": "agent", "text": transcript})
                self.conversation_logger.log_turn("Agent", transcript)
                self.monitor_log("SYS", f"Agent: {transcript}")

            # If transcript is empty and action_on_empty_result fired,
            # add a small pause before redirecting to play-next.
            if not transcript:
                with self._lock:
                    self._latest_patient_reply = (
                        "I'm sorry, I didn't catch that. Could you please repeat?"
                    )
                    self._call_should_end = False
                self._reply_ready.set()
                response = VoiceResponse()
                response.pause(length=2)
                response.redirect("/play-next", method="POST")
                return self._twiml(response)

            worker = threading.Thread(
                target=self._prepare_patient_reply,
                args=(transcript,),
                daemon=True,
            )
            worker.start()

            response = VoiceResponse()
            response.pause(length=2)
            response.redirect("/play-next", method="POST")
            return self._twiml(response)

        @app.route("/play-next", methods=["GET", "POST"])
        def play_next() -> Response:
            response = VoiceResponse()
            self._reply_ready.wait(timeout=6)
            with self._lock:
                patient_reply = self._latest_patient_reply
                call_should_end = self._call_should_end

            response.say(prepare_twilio_say_text(patient_reply))
            if call_should_end:
                # Wait for agent to finish their closing message before hanging up.
                gather = Gather(
                    input="speech",
                    action="/final-gather",
                    method="POST",
                    timeout=8,
                    speech_timeout="auto",
                )
                response.append(gather)
                response.hangup()
                return self._twiml(response)

            gather = Gather(
                input="speech",
                action="/gather",
                method="POST",
                timeout=12,
                speech_timeout="auto",
                action_on_empty_result=True,
            )
            response.append(gather)
            response.say("Goodbye.")
            return self._twiml(response)

        @app.route("/final-gather", methods=["GET", "POST"])
        def final_gather() -> Response:
            closing = normalize_gather_transcript(request.form.get("SpeechResult", ""))
            if closing:
                self.monitor_log("STT", f"Agent closing: {closing}")
                self.conversation_logger.log_turn("agent", closing)
            response = VoiceResponse()
            response.hangup()
            return self._twiml(response)

        @app.post("/status")
        def status() -> tuple[str, int]:
            call_status = request.form.get("CallStatus", "unknown")
            call_sid = request.form.get("CallSid", self._current_call_sid)
            self.monitor_log("TWILIO", f"Call status: {call_status}")
            if call_status == "completed":
                self._call_completed.set()
                worker = threading.Thread(
                    target=self._finalize_call,
                    args=(call_sid,),
                    daemon=True,
                )
                worker.start()
            return "", 204

        return app

    def _prepare_patient_reply(self, transcript: str) -> None:
        """Ask Gemini for the next patient reply without blocking Twilio."""
        # If transcript is too short, it means Twilio misheard.
        # Don't waste a Gemini call, just ask to repeat.
        if not transcript or len(transcript.split()) < 3:
            with self._lock:
                self._latest_patient_reply = (
                    "I'm sorry, I didn't catch that. Could you please repeat?"
                )
                self._call_should_end = False
            self._reply_ready.set()
            self.monitor_log("STT", "Transcript too short, asking agent to repeat")
            return

        try:
            self.monitor_log("GEMINI", "Preparing patient reply in background")
            result = self.patient_brain.get_patient_response(
                self._current_scenario,
                self._conversation_history,
                transcript,
            )
            reply = result.get("utterance", "").strip()
            is_done = bool(result.get("is_done", False))
            if is_done:
                reply = "Thank you so much, goodbye."
            if not reply:
                reply = "Could you please repeat that?"
            reply = prepare_twilio_say_text(reply)

            self._conversation_history.append({"speaker": "patient", "text": reply})
            self.conversation_logger.log_turn("Patient", reply)
            self.monitor_log("SYS", f"Patient: {reply}")
            with self._lock:
                self._latest_patient_reply = reply
                self._call_should_end = is_done
            self.monitor_log("TTS", "Patient reply ready for Twilio Say")
        except Exception as exc:
            with self._lock:
                self._latest_patient_reply = "Sorry, could you please say that again?"
                self._call_should_end = False
            self.monitor_log("GEMINI", f"Patient reply failed: {exc}")
        finally:
            self._reply_ready.set()

    def _finalize_call(self, call_sid: str) -> None:
        self._reply_ready.wait(timeout=6)
        scenario_number = getattr(self._current_scenario, "number", 0)
        scenario_name = getattr(self._current_scenario, "name", "Unknown scenario")
        transcript_path = self.conversation_logger.save_transcript(
            scenario_number,
            scenario_name,
        )
        self.monitor_log("LOGGER", f"Transcript saved -> {transcript_path}")
        if self.analyzer:
            try:
                self.monitor_log("SYS", f"Analyzing call {scenario_number:02d}...")
                transcript_text = transcript_path.read_text(encoding="utf-8")
                self.analyzer.analyze_transcript(
                    f"call_{scenario_number:02d}.txt",
                    transcript_text,
                    scenario_number,
                )
            except Exception as e:
                self.monitor_log(
                    "SYS",
                    f"Bug analysis failed for call {scenario_number:02d}: {e}",
                )
        if call_sid:
            self.conversation_logger.download_recording(call_sid, scenario_number)

    def _is_tunnel_healthy(self) -> bool:
        if not self.base_url:
            return False
        try:
            response = requests.get(self.base_url, timeout=5)
        except requests.RequestException:
            return False
        return response.status_code in {200, 404}

    @staticmethod
    def _twiml(response: VoiceResponse) -> Response:
        return Response(str(response), mimetype="text/xml")

    @staticmethod
    def _plain_log(tag: str, message: str) -> None:
        print(f"[{tag}] {message}", flush=True)
