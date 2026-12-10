# M.A.R.S. Voice Operations Runbook

This runbook is for deploying and diagnosing the Twilio Conversation Relay integration.
It deliberately contains no credentials.

## Readiness endpoint

Request:

```http
GET /voice/health
```

A ready response has this shape:

```json
{
  "ok": true,
  "service": "mars-voice",
  "ready": true,
  "twilio_auth_token_configured": true,
  "public_base_url_valid": true
}
```

The endpoint reports configuration presence and URL validity only. It never returns
secret values, token fragments, or environment-variable contents. A response with
`ready: false` identifies which configuration category is missing without exposing
the underlying value.

## Deployment verification sequence

1. Confirm the Render deploy is live on the intended voice branch.
2. Request `GET /health`; expect HTTP 200 and `status: ok`.
3. Request `GET /voice/health`; expect HTTP 200 and `ready: true`.
4. Confirm `POST /voice/incoming` rejects unsigned requests with HTTP 403.
5. Configure the Twilio number's incoming Voice webhook only after the account has
   an active voice-capable number.
6. Place a test call from a destination permitted by the Twilio account.
7. Inspect Render logs for webhook validation, WebSocket setup, prompt, and disconnect
   events. Never log request signatures, Auth Tokens, full environment values, or
   caller transcripts unless the user has explicitly opted into transcript retention.

## Failure triage

| Symptom | Check |
|---|---|
| `/health` fails | Render service state, deploy logs, application startup |
| `/voice/health` says token missing | Render environment variable key is exactly `TWILIO_AUTH_TOKEN` |
| `/voice/health` says URL invalid | Use the public HTTPS origin only, with no path, query, fragment, or credentials |
| Incoming webhook returns 403 | Twilio Auth Token matches the account that sent the request; configured public URL matches the public request URL |
| WebSocket closes immediately | Check Render logs and Twilio's request signature / WebSocket connection details |
| Call connects but no answer | Check final `prompt` event handling, Gemini availability, and read-only research tool errors |
| Call drops during research | Check Render instance restarts, free-instance spin-down, request duration, and provider timeouts |

## Operational limits

- Voice tool permissions remain read-only.
- The current conversation store is in-process, capped at 500 sessions with a 2-hour
  idle expiry and least-recently-used eviction. A Render restart loses active call
  history. Multiple instances do not share conversation state.
- Completed model responses are split into bounded sentence-sized Twilio TTS messages.
  Gemini generation itself is not streamed yet, so first-audio latency still includes
  the full model-generation time.
- A live call is still required to verify Twilio account eligibility, number settings,
  speech recognition, synthesis, interruptions, and end-to-end latency.
- Keep the PR in draft until CI and a real call both pass. Do not merge solely because
  the health endpoints return HTTP 200.


## Voice session lifecycle and resource limits

The Conversation Relay gateway now maintains a bounded in-process registry of active
call sessions. It accepts up to 50 concurrent sessions per application process, refreshes
an existing session when Twilio reconnects, and expires idle session metadata after
30 minutes. The registry stores only session identifiers and monotonic activity times;
it does not store caller phone numbers or transcripts.

Completed calls send an `end` event that clears the corresponding M.A.R.S. conversation
history. Unexpected WebSocket disconnects do not immediately delete history because
Twilio's application reconnect may resume the same call. Abandoned state expires from
the registry after the idle timeout.

Voice context is limited to the most recent 24 messages (12 user/assistant turns) after
each completed response. This bounds model context growth during long calls. These
limits are process-local and are not a substitute for shared session storage in a
multi-instance deployment. Render restarts still discard active call history.


## Shared M.A.R.S. capabilities

The web chat and Conversation Relay adapter both call the same `Mars.respond()`
reasoning boundary and receive the same default tool registry. That registry includes
read-only public web search, public-page retrieval, and dependency-aware task-plan
drafting. The voice interface does not use a separate or reduced reasoning engine.

The `create_task_plan` capability validates a proposed goal, step descriptions,
dependencies, and dependency cycles. It returns a `plan_only` result; it does not
start steps, modify external systems, publish content, trade, or authorize actions.
The model is instructed to use it for complex multi-step requests when a structured
plan improves reliability.

Both interfaces currently grant only `ToolPermission.READ`. Any future write or
execution capability must have a separate permission boundary, explicit approval,
and its own tests. A plan step marked as requiring approval is not itself an
authorization to execute that step.


## Caller-approved memory

When configured, voice memory stores only notes explicitly requested with "remember that" or "remember this:". A caller can delete the saved note by saying "forget my saved memory". Notes expire after 90 days. Caller phone numbers are HMACed with `MARS_SESSION_SECRET`; the raw number and call transcript are not stored in the memory table.

Required server-side variables:
- `MARS_SUPABASE_URL`
- `MARS_SUPABASE_SECRET_KEY (or the legacy MARS_SUPABASE_SERVICE_ROLE_KEY)`

The service-role key is never exposed to the browser. If it is absent, M.A.R.S. disables cross-call memory and continues to handle calls without saving notes.


## Caller-approved memory

When configured, voice memory stores only notes explicitly requested with "remember that" or "remember this:". A caller can delete the saved note by saying "forget my saved memory". Notes expire after 90 days. Caller phone numbers are HMACed with `MARS_SESSION_SECRET`; the raw number and call transcript are not stored in the memory table.

Required server-side variables:
- `MARS_SUPABASE_URL`
- `MARS_SUPABASE_SECRET_KEY (or the legacy MARS_SUPABASE_SERVICE_ROLE_KEY)`

The service-role key is never exposed to the browser. If it is absent, M.A.R.S. disables cross-call memory and continues to handle calls without saving notes.


## Voice latency observability

Each completed turn logs generation time, time to the first Twilio text chunk, total send time,
chunk count, and response character count. These are server-side timings, not measured
caller-perceived audio start. Do not present first-chunk send time as true first-audio latency;
measure the live call audio separately before publishing latency claims. Logs do not include
caller numbers, transcripts, or saved memory content.


Caller number and caller-approved memory are held only in the bounded in-process session
context while a call is active. The registry clears both on call end and idle expiry.
They are never logged. The cross-call note itself is loaded from the private Supabase table
only when the caller's verified Twilio setup event supplies an E.164 caller number.
