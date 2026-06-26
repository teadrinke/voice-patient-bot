# Voice Patient Bot Agents Reference

## 1. Project Overview

This Python project is a voice bot that acts as a simulated patient and calls a real AI healthcare agent at a phone number. The system places outbound calls, listens to the target agent, converts speech to text, uses an LLM to decide the next realistic patient response, speaks that response back into the call, and records the entire interaction.

The primary goal is to simulate realistic patient calls and find bugs in the target AI healthcare agent. Each scenario is designed to test whether the agent can handle normal scheduling tasks, common patient questions, and difficult edge cases such as vague requests, interruptions, and frustrated callers.

End to end, the system:

- Starts with a predefined patient scenario.
- Calls the target AI healthcare agent.
- Captures each agent response.
- Uses Twilio `<Gather>` to convert agent speech to text.
- Generates the next patient utterance with Gemini.
- Uses Twilio `<Say>` to speak the patient utterance back into the call.
- Logs every turn, timestamp, transcript, and call recording.
- Analyzes completed transcripts for bugs and severity.

## 2. System Architecture

The system is organized around the call loop and the supporting modules that power each stage.

At a high level:

- `main.py` defines patient scenarios and orchestrates each call.
- `call_handler.py` owns Twilio, Flask webhooks, ngrok, and phone-call turn-taking.
- `patient_brain.py` uses Gemini to decide what the simulated patient should say next.
- `twilio_helpers.py` contains small helpers for Twilio speech input/output data.
- `logger.py` saves conversation turns, transcripts, and recordings.
- `analyze.py` reviews transcripts and creates the bug report.

Conversation loop flow:

```text
bot initiates call
  -> agent speaks
  -> Twilio <Gather> converts agent speech to text
  -> LLM decides patient response
  -> Twilio <Say> speaks patient text
  -> repeat until the scenario is complete
```

The active runtime pipeline is:

```text
main.py
  -> call_handler.py
    -> Twilio outbound call
    -> Flask webhook receives call events
    -> Twilio <Gather> captures agent speech/input
  -> call_handler.py
    -> Twilio <Gather> returns agent transcript
  -> patient_brain.py
    -> Gemini returns patient response and is_done flag
  -> call_handler.py
    -> Twilio <Say> speaks patient response
  -> logger.py
    -> logs turn, transcript, and recording
  -> analyze.py
    -> creates bug_report.md after calls complete
```

## 3. Modules

### `patient_brain.py`

Uses the Gemini API to generate realistic patient dialogue for the current scenario.

Responsibilities:

- Maintain the simulated patient persona for the active scenario.
- Read the conversation history and the agent's latest response.
- Decide the next natural patient utterance.
- Decide whether the scenario is complete.
- Keep patient behavior realistic, including confusion, frustration, interruptions, or changing intent when the scenario requires it.

Inputs:

- `scenario`
- `conversation_history`
- `agent_last_response`

Returns:

- `next_patient_utterance`
- `is_done` flag

### `call_handler.py`

Uses Twilio to make outbound calls to `+1-805-439-8008` and manages live call turn-taking.

Responsibilities:

- Start a local Flask webhook server.
- Use ngrok to expose the local Flask server to Twilio.
- Place outbound calls through Twilio.
- Configure Twilio webhook URLs.
- Manage Twilio `<Gather>` and `<Say>` verbs for turn-taking.
- Receive call events, speech input, recording callbacks, and status callbacks.
- Hand off captured input to the rest of the pipeline.

Key technologies:

- Twilio Python SDK
- Flask
- ngrok / `pyngrok`
- TwiML verbs such as `<Gather>` and `<Say>`

### `twilio_helpers.py`

Contains small helper functions for speech data passed through Twilio.

Text-to-speech responsibilities:

- Prepare patient text so it is safe to place inside Twilio `<Say>`.
- Keep speech text short enough for natural phone turns.
- Return plain text for Twilio to speak directly.

Speech-to-text responsibilities:

- Read the speech transcript returned by Twilio `<Gather>`.
- Normalize empty or unclear speech results when possible.
- Return a transcript string for the logger and Gemini.

### `logger.py`

Logs each conversation turn and saves durable artifacts for review.

Responsibilities:

- Log each conversation turn with:
  - `speaker`
  - `text`
  - `timestamp`
- Save each full transcript as `.txt` in `/transcripts`.
- Download the Twilio recording for each call.
- Save each recording as `.mp3` in `/recordings`.
- Keep output filenames stable and easy to map back to scenarios.

### `analyze.py`

Reads completed transcripts and sends each transcript to Gemini for bug analysis.

Responsibilities:

- Load all transcript files from `/transcripts`.
- Ask Gemini to identify bugs, confusing responses, failed workflows, unsafe behavior, hallucinations, or poor patient experience.
- Assign severity tags to findings.
- Output a consolidated `bug_report.md`.

Expected severity tags:

- `[CRITICAL]`
- `[HIGH]`
- `[MEDIUM]`
- `[LOW]`

### `main.py`

Entry point for the project.

Responsibilities:

- Define the 10 patient scenarios.
- Start or configure the real-time terminal monitor.
- Start the Flask/ngrok/Twilio call handling flow.
- Run the full call loop across all scenarios.
- Coordinate calls into `patient_brain.py`, `call_handler.py`, `twilio_helpers.py`, and `logger.py`.
- Trigger transcript analysis after all calls complete.

## 4. Tech Stack

- Language: Python 3.11+
- Telephony: Twilio for outbound calls, recording, `<Gather>` speech input, and `<Say>` speech output
- LLM: Google Gemini API through the `google-generativeai` library
- TTS: Twilio `<Say>`
- STT: Twilio `<Gather input="speech">`
- Webhook server: Flask
- Tunnel: ngrok through the `pyngrok` library
- HTTP: `requests`
- Environment variables: `python-dotenv`

## 5. Environment Variables

```env
# Twilio account identifier.
TWILIO_ACCOUNT_SID=

# Twilio auth token used by the Twilio Python SDK.
TWILIO_AUTH_TOKEN=

# Twilio-owned phone number used as the outbound caller ID.
TWILIO_PHONE_NUMBER=

# Gemini API key used by patient_brain.py and analyze.py.
GEMINI_API_KEY=

# Real AI healthcare agent phone number to call.
TARGET_NUMBER=

# Public ngrok URL used by Twilio to reach local Flask webhooks.
# This is set at runtime after ngrok starts.
BASE_URL=
```

## 6. Patient Scenarios

1. Simple appointment scheduling
2. Rescheduling an existing appointment
3. Canceling an appointment
4. Medication refill request
5. Asking about office hours
6. Asking about insurance accepted
7. Asking about clinic location
8. Edge case: patient is angry and impatient
9. Edge case: very unclear/vague request
10. Edge case: patient keeps interrupting or changing their mind

## 7. Call Flow

1. `main.py` starts.
2. Environment variables are loaded from `.env`.
3. The 10 patient scenarios are initialized.
4. The local Flask webhook server starts through `call_handler.py`.
5. ngrok starts and exposes the Flask server to a public HTTPS URL.
6. `BASE_URL` is set to the ngrok public URL for the current run.
7. `main.py` starts call 1 with the first patient scenario.
8. `call_handler.py` uses Twilio to place an outbound call to `TARGET_NUMBER`.
9. Twilio connects the call to the real AI healthcare agent.
10. The target agent speaks first or responds to the initial prompt.
11. Twilio captures the agent's spoken response through `<Gather input="speech">`.
12. Twilio returns the agent transcript string in the webhook request.
13. `twilio_helpers.py` normalizes the transcript string.
14. `logger.py` logs the agent turn with speaker, text, and timestamp.
15. `patient_brain.py` receives the scenario, conversation history, and agent's last response.
16. Gemini returns the next patient utterance and an `is_done` flag.
17. `logger.py` logs the patient turn with speaker, text, and timestamp.
18. `twilio_helpers.py` prepares the patient utterance for Twilio `<Say>`.
19. `call_handler.py` returns TwiML that uses `<Say>` to speak the patient response.
20. Twilio speaks the patient response directly into the call.
21. Steps 10 through 20 repeat until `is_done` is true or the call reaches a configured stop condition.
22. `logger.py` saves the full transcript to `/transcripts/call_01.txt`.
23. `logger.py` downloads the Twilio recording and saves it to `/recordings/call_01.mp3`.
24. `main.py` moves to the next scenario and repeats the process through call 10.
25. After all calls complete, `analyze.py` reads all transcripts.
26. `analyze.py` sends each transcript to Gemini for bug analysis.
27. `analyze.py` writes the final consolidated `/bug_report.md`.

## 8. Output Files

Expected generated files:

- `/transcripts/call_01.txt`
- `/transcripts/call_02.txt`
- `/transcripts/call_03.txt`
- `/transcripts/call_04.txt`
- `/transcripts/call_05.txt`
- `/transcripts/call_06.txt`
- `/transcripts/call_07.txt`
- `/transcripts/call_08.txt`
- `/transcripts/call_09.txt`
- `/transcripts/call_10.txt`
- `/recordings/call_01.mp3`
- `/recordings/call_02.mp3`
- `/recordings/call_03.mp3`
- `/recordings/call_04.mp3`
- `/recordings/call_05.mp3`
- `/recordings/call_06.mp3`
- `/recordings/call_07.mp3`
- `/recordings/call_08.mp3`
- `/recordings/call_09.mp3`
- `/recordings/call_10.mp3`
- `/bug_report.md`

## 9. Key Design Decisions

- Twilio is used because it provides free trial credit, reliable outbound calling, straightforward recording support, and an easy Python SDK.
- Gemini is used over OpenAI because it has a free tier and does not require a credit card for basic usage.
- Flask plus ngrok is used because it is the simplest local development setup for receiving Twilio webhooks without deploying a public server.
- Twilio `<Gather>` and `<Say>` are used instead of Google STT/TTS to keep the first version cheaper and simpler.

## 10. Folder Structure

```text
voiceAgent/
  agents.md
  main.py
  patient_brain.py
  call_handler.py
  twilio_helpers.py
  logger.py
  analyze.py
  requirements.txt
  .env
  .env.example
  transcripts/
    call_01.txt
    call_02.txt
    call_03.txt
    call_04.txt
    call_05.txt
    call_06.txt
    call_07.txt
    call_08.txt
    call_09.txt
    call_10.txt
  recordings/
    call_01.mp3
    call_02.mp3
    call_03.mp3
    call_04.mp3
    call_05.mp3
    call_06.mp3
    call_07.mp3
    call_08.mp3
    call_09.mp3
    call_10.mp3
  bug_report.md
```
