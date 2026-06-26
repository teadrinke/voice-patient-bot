from __future__ import annotations

import argparse
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Iterable

try:
    from rich.console import Console
    from rich.text import Text
except ImportError:  # pragma: no cover - fallback for environments without rich
    Console = None
    Text = None


class PipelineStep(str, Enum):
    TWILIO = "Twilio"
    STT = "STT"
    GEMINI = "Gemini"
    TTS = "TTS"
    LOGGER = "Logger"
    SYS = "System"


@dataclass(frozen=True)
class PatientScenario:
    number: int
    name: str
    prompt: str


class RealTimeMonitor:
    """Small terminal monitor with Rich colors when available."""

    TAG_STYLES = {
        "TWILIO": "cyan",
        "STT": "blue",
        "GEMINI": "magenta",
        "TTS": "green",
        "LOGGER": "yellow",
        "SYS": "white",
    }

    def __init__(self) -> None:
        self.console = Console() if Console else None

    def call_start(self, call_number: int, scenario_name: str) -> None:
        self._write(
            "SYS",
            f"Starting call {call_number:02d}: {scenario_name}",
            style="bold white",
        )

    def step(self, step: PipelineStep | str) -> None:
        step_name = step.value if isinstance(step, PipelineStep) else str(step)
        self._write("SYS", f"Active pipeline step: {step_name}", style="bold")

    def api_call(self, tag: str, message: str) -> None:
        self._write(tag.upper(), message)

    def log(self, tag: str, message: str) -> None:
        self.api_call(tag, message)

    def turn(self, speaker: str, text: str) -> None:
        label = "Agent" if speaker.lower() == "agent" else "Patient"
        style = "bold cyan" if label == "Agent" else "bold green"
        self._write("SYS", f"{label}: {text}", style=style, include_tag=False)

    def call_end(self, call_number: int) -> None:
        self._write("SYS", f"Finished call {call_number:02d}", style="bold white")

    def _write(
        self,
        tag: str,
        message: str,
        *,
        style: str | None = None,
        include_tag: bool = True,
    ) -> None:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        clean_tag = tag.upper()
        line = f"{timestamp} "
        if include_tag:
            line += f"[{clean_tag}] "
        line += message

        if not self.console or not Text:
            print(line, flush=True)
            return

        rendered = Text(line)
        tag_style = self.TAG_STYLES.get(clean_tag, "white")
        if include_tag:
            rendered.stylize("dim", 0, len(timestamp))
            tag_start = len(timestamp) + 1
            rendered.stylize(tag_style, tag_start, tag_start + len(clean_tag) + 2)
        if style:
            rendered.stylize(style)
        self.console.print(rendered)


PATIENT_SCENARIOS = [
    PatientScenario(
        1,
        "Simple appointment scheduling",
        "The patient wants to schedule a simple new appointment.",
    ),
    PatientScenario(
        2,
        "Rescheduling an existing appointment",
        "The patient has an appointment already and wants a different time.",
    ),
    PatientScenario(
        3,
        "Canceling an appointment",
        "The patient wants to cancel an existing appointment.",
    ),
    PatientScenario(
        4,
        "Medication refill request",
        "The patient needs help requesting a medication refill.",
    ),
    PatientScenario(
        5,
        "Asking about office hours",
        "The patient wants to know when the clinic is open.",
    ),
    PatientScenario(
        6,
        "Asking about insurance accepted",
        "The patient asks whether their insurance is accepted.",
    ),
    PatientScenario(
        7,
        "Asking about clinic location",
        "The patient asks for the clinic address and directions.",
    ),
    PatientScenario(
        8,
        "Edge case: patient is angry and impatient",
        "The patient is frustrated, impatient, and wants fast help.",
    ),
    PatientScenario(
        9,
        "Edge case: very unclear/vague request",
        "The patient gives vague answers and does not state a clear request.",
    ),
    PatientScenario(
        10,
        "Edge case: patient keeps interrupting or changing their mind",
        "The patient interrupts, backtracks, and changes intent mid-call.",
    ),
]

MAX_CALLS_FOR_NOW = 10


def run_call_scenarios(scenarios: Iterable[PatientScenario]) -> None:
    """Monitor scaffold for the real call loop.

    Wire the project modules into this function as their public APIs stabilize.
    The monitor calls shown here are the intended placement points around each
    pipeline step.
    """
    monitor = RealTimeMonitor()

    for scenario in scenarios:
        monitor.call_start(scenario.number, scenario.name)

        monitor.step(PipelineStep.TWILIO)
        monitor.api_call("TWILIO", "Create outbound call")

        monitor.step(PipelineStep.STT)
        monitor.api_call("STT", "Transcribe agent audio")
        monitor.turn("Agent", "<agent transcript appears here>")

        monitor.step(PipelineStep.GEMINI)
        monitor.api_call("GEMINI", "Generate next patient utterance")
        monitor.turn("Patient", "<patient response appears here>")

        monitor.step(PipelineStep.TTS)
        monitor.api_call("TTS", "Synthesize patient response audio")

        monitor.step(PipelineStep.LOGGER)
        monitor.api_call("LOGGER", "Persist turn, transcript, and recording metadata")

        monitor.call_end(scenario.number)


def run_live_calls(scenarios: Iterable[PatientScenario], hold_seconds: int) -> None:
    from analyze import load_analyzer_from_env
    from call_handler import TwilioCallHandler, load_config, validate_config

    monitor = RealTimeMonitor()
    config = load_config()
    missing = validate_config(config)
    if missing:
        raise SystemExit(f"Missing required .env values: {', '.join(missing)}")

    analyzer = load_analyzer_from_env()
    handler = TwilioCallHandler(config, monitor_log=monitor.log, analyzer=analyzer)
    flask_thread = threading.Thread(target=handler.run_flask, daemon=True)
    flask_thread.start()
    time.sleep(2)

    for scenario in scenarios:
        monitor.call_start(scenario.number, scenario.name)
        monitor.step(PipelineStep.TWILIO)
        handler.conversation_logger.reset()
        call_sid = handler.place_call(scenario)
        monitor.api_call("TWILIO", f"Call started: {call_sid}")
        monitor.api_call(
            "SYS",
            "Call is now controlled by Twilio webhooks. Watch this terminal for turns.",
        )
        completed = handler._call_completed.wait(timeout=300)
        if not completed:
            monitor.api_call("SYS", f"Call {scenario.number:02d} timed out after 5 min")

        monitor.api_call("SYS", "Waiting 15s before next call...")
        time.sleep(15)

    try:
        monitor.api_call("SYS", "Generating combined bug report...")
        combined_path = analyzer.analyze_all()
        monitor.api_call("SYS", f"Combined report -> {combined_path}")
    except Exception as e:
        monitor.api_call("SYS", f"Combined report failed: {e}")

    monitor.api_call(
        "SYS",
        f"All calls complete. Keeping webhook server alive for {hold_seconds} seconds.",
    )
    try:
        time.sleep(hold_seconds)
    except KeyboardInterrupt:
        monitor.api_call("SYS", "Stopped by user.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the voice patient bot.")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Place real Twilio calls. Without this flag, only the dry-run monitor runs.",
    )
    parser.add_argument(
        "--hold-seconds",
        type=int,
        default=180,
        help="How long to keep the webhook server alive after starting live calls.",
    )
    return parser.parse_args()


def main() -> None:
    scenarios = PATIENT_SCENARIOS[:MAX_CALLS_FOR_NOW]
    args = parse_args()
    if args.live:
        run_live_calls(scenarios, args.hold_seconds)
    else:
        run_call_scenarios(scenarios)


if __name__ == "__main__":
    main()
