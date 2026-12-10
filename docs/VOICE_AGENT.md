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

### Twilio number configuration

After the voice service is deployed and its `/health` endpoint responds:

1. In Twilio Console, open **Phone Numbers → Manage → Active numbers**.
2. Select the voice-enabled number.
3. Under **Voice configuration**, set **A call comes in** to **Webhook**.
4. Enter `https://YOUR-VOICE-HOST/voice/incoming` and choose **HTTP POST**.
5. Save the number configuration.
6. Call the Twilio number from a verified caller ID on the trial account.

For a trial account, Twilio may play a trial announcement and restrict calls to verified destinations. This is separate from the M.A.R.S. greeting.

## First-call acceptance checklist

- [ ] `GET /health` returns HTTP 200.
- [ ] Render logs show the inbound webhook request without signature errors.
- [ ] Twilio connects to `/voice/ws` and sends a `setup` event.
- [ ] The caller hears the M.A.R.S. welcome greeting.
- [ ] A simple question receives a spoken answer.
- [ ] A current-events question uses read-only research tools and mentions source names.
- [ ] Interrupting M.A.R.S. stops playback and the next answer uses the corrected conversation history.
- [ ] A failed Gemini request produces a short spoken fallback, not a dropped call.

Do not move the PR out of draft until the automated checks pass and this checklist has been completed at least once.

## Session behavior

- The Twilio Conversation Relay `sessionId` is used as the M.A.R.S. conversation ID.
- Only final caller prompts (`last: true`) are sent to the reasoning engine.
- Caller interruption events stop Twilio TTS playback, and the heard prefix from `utteranceUntilInterrupt` is retained in conversation context so M.A.R.S. does not assume the caller heard the rest.
- Completed model responses are split into bounded sentence-sized Twilio TTS messages so
  playback can begin in chunks. Gemini generation itself is not streamed yet; measure
  first-audio latency before claiming token-level streaming.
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


## Caller-consented cross-call memory

When Supabase voice memory is configured, callers can explicitly say **remember that ...** or **remember this: ...** to save a short note for later calls. M.A.R.S. does not retain call transcripts or infer permission to remember facts. Callers can say **forget my saved memory** to delete the note. Memory expires after 90 days.

The Twilio setup event provides the caller's `from` number. M.A.R.S. validates its E.164 format, derives an HMAC-SHA256 identity using `MARS_SESSION_SECRET`, and stores only that digest with the caller-approved note. The raw phone number is never written to the database. If caller ID is withheld or storage is not configured, cross-call memory is unavailable.

Configure `MARS_SUPABASE_URL` and `MARS_SUPABASE_SECRET_KEY (or the legacy MARS_SUPABASE_SERVICE_ROLE_KEY)` on the FastAPI service. The service-role key must remain server-side; never add it to a `NEXT_PUBLIC_*` variable, frontend bundle, repository, or client request. The dedicated `voice_call_memories` table has RLS enabled and grants no access to `anon` or `authenticated`.


## Caller-consented cross-call memory

When Supabase voice memory is configured, callers can explicitly say **remember that ...** or **remember this: ...** to save a short note for later calls. M.A.R.S. does not retain call transcripts or infer permission to remember facts. Callers can say **forget my saved memory** to delete the note. Memory expires after 90 days.

The Twilio setup event provides the caller's `from` number. M.A.R.S. validates its E.164 format, derives an HMAC-SHA256 identity using `MARS_SESSION_SECRET`, and stores only that digest with the caller-approved note. The raw phone number is never written to the database. If caller ID is withheld or storage is not configured, cross-call memory is unavailable.

Configure `MARS_SUPABASE_URL` and `MARS_SUPABASE_SECRET_KEY (or the legacy MARS_SUPABASE_SERVICE_ROLE_KEY)` on the FastAPI service. The service-role key must remain server-side; never add it to a `NEXT_PUBLIC_*` variable, frontend bundle, repository, or client request. The dedicated `voice_call_memories` table has RLS enabled and grants no access to `anon` or `authenticated`.


**Privacy boundary:** caller ID is a convenience association, not strong authentication. A shared or spoofed caller ID could expose the saved note to another caller. Never store passwords, access codes, financial account details, health records, or other sensitive information. The keyword filter is a guardrail, not a complete sensitive-data detector. This feature must never be used for access control or account recovery.
