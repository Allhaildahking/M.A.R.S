# M.A.R.S. Voice — Twilio Conversation Relay

## Architecture

Inbound phone call → Twilio Voice webhook (`POST /voice/incoming`) → TwiML
`<Connect><ConversationRelay>` → secure WebSocket (`/voice/ws`) → existing
M.A.R.S. reasoning engine → Gemini + read-only research tools → Conversation Relay
text message → caller hears the answer.

Conversation Relay owns speech recognition, speech synthesis, and interruption
handling. M.A.R.S. receives completed caller transcripts and returns concise
spoken-language answers. The voice adapter uses the existing `Mars.respond()`
entry point and grants only `ToolPermission.READ`.

## Required server configuration

- `GEMINI_API_KEY`: Gemini API key.
- `TWILIO_AUTH_TOKEN`: Twilio Auth Token, used to validate webhook and WebSocket signatures.
- `MARS_PUBLIC_BASE_URL`: externally reachable HTTPS origin of this FastAPI service,
  with no trailing slash (for example, `https://mars-voice.example.com`).

Do not expose these values in browser code or commit real values.

## Deployment constraint

The Conversation Relay WebSocket requires a persistent ASGI service that supports
WebSockets and a public `wss://` endpoint. Deploy `src/mars/api.py` as a long-running
FastAPI service (for example, the existing Render backend). Do not route the voice
WebSocket through a serverless Vercel function. The existing Vercel dashboard can
remain separate.

The Twilio number's incoming voice webhook must point to:

`https://YOUR-VOICE-HOST/voice/incoming`

Use HTTP POST. Twilio then receives TwiML that connects to:

`wss://YOUR-VOICE-HOST/voice/ws`

## Session behavior

- The Twilio Conversation Relay `sessionId` is used as the M.A.R.S. conversation ID.
- Only final caller prompts (`last: true`) are sent to the reasoning engine.
- Caller interruption events are logged; Twilio itself stops the current TTS playback.
- Each model response is returned as one final text token. Token streaming is a later
  latency improvement, not part of the first working-call milestone.
- Web research remains read-only. No trading, messaging, account changes, or other
  external actions are exposed through the voice interface.
- The adapter enables Twilio automatic WebSocket reconnection. Session continuity
  currently depends on the in-process conversation store and is not durable across
  process restarts or multiple instances.

## Local verification

Install dependencies and run:

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
ruff format --check .
```

Before connecting a live number, verify the service's `/health` endpoint, the
Twilio signature checks, the incoming-call TwiML, and a full live call. Keep the
voice service running during judging.
