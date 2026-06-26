# Voice Patient Bot - Healthcare AI QA Tester

## Overview

Voice Patient Bot is a Python system that simulates patient phone calls to a healthcare AI voice agent. It runs realistic call scenarios, captures the conversation, and generates QA bug reports so agent failures can be found before real patients experience them.

## Architecture

- `main.py` defines patient scenarios and orchestrates each call.
- `call_handler.py` owns Twilio, Flask webhooks, ngrok, and phone-call turn-taking.
- `patient_brain.py` uses Gemini to decide what the simulated patient should say next.
- `twilio_helpers.py` cleans Twilio speech input and prepares text for Twilio speech output.
- `logger.py` saves conversation turns, transcripts, and recordings.
- `analyze.py` reviews transcripts and creates bug reports.

## Setup Instructions

### Prerequisites

- Python 3.11+
- Twilio account with a voice-capable phone number
- Google Gemini API key with billing enabled
- ngrok account

### Installation

```bash
pip install -r requirements.txt
```

### Environment Variables

Copy `.env.example` to `.env` and fill in:

- `TWILIO_ACCOUNT_SID` - Twilio account SID.
- `TWILIO_AUTH_TOKEN` - Twilio auth token.
- `TWILIO_PHONE_NUMBER` - Twilio number used as the caller.
- `GEMINI_API_KEY` - Google Gemini API key.
- `GEMINI_MODEL` - Gemini model name, for example `gemini-2.5-flash`.
- `TARGET_NUMBER` - Healthcare AI agent phone number to call.
- `BASE_URL` - ngrok public URL, usually set at runtime.
- `NGROK_AUTHTOKEN` - ngrok auth token for starting tunnels.

### Run

```bash
python main.py --live
```

## Project Structure

```text
voiceAgent/
  main.py              - Entry point and scenario runner
  call_handler.py      - Twilio, Flask, and ngrok call handling
  patient_brain.py     - Gemini-powered patient response generator
  twilio_helpers.py    - Twilio transcript and speech text helpers
  logger.py            - Transcript and recording saver
  analyze.py           - Transcript bug analyzer
  test_each.py         - Manual pipeline checks
  agents.md           - Developer reference documentation
  requirements.txt    - Python dependencies
  .env.example        - Safe environment variable template
  transcripts/        - Saved call transcripts
  recordings/         - Saved Twilio mp3 recordings
  bug_reports/        - Per-call and combined bug reports
```

## Test Scenarios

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

## Bug Report

The combined bug report is saved to:

```text
bug_reports/bug_report_all.md
```
