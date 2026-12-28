# Voice judge demo and current verification boundary

## Browser demo

Open `/voice-demo` on the deployed Next.js application. The demo uses the browser's
SpeechRecognition API for microphone input and SpeechSynthesis for spoken replies.
It sends the recognized text through the existing same-origin `/api/chat` route, so
the server-side API token and signed HttpOnly browser session remain server-side.

The browser demo restores its conversation ID and bounded transcript from local
browser storage. It therefore preserves continuity in the same browser profile;
it is not a cross-device caller identity system. Use Chrome or another browser that
implements the Web Speech API. Typed input remains available as a fallback.

## Tool execution boundary

The voice gateway and browser demo use the existing `Mars.respond()` reasoning path.
The registered capabilities are public web research and task-plan drafting. Voice
calls currently grant `ToolPermission.READ`; task plans are drafts only. Neither
interface can publish, send messages, trade, modify accounts, or execute external
actions. Any such capability requires a separately scoped permission, a caller-visible
confirmation step, and execution-time authorization.

## Twilio verification status

Automated signed webhook and local WebSocket tests verify TwiML construction,
signature validation, final-prompt handling, reconnect continuity, bounded speech,
and basic interrupt-history correction. They do not prove live carrier delivery,
Twilio Conversation Relay entitlement, speech recognition, speech synthesis, or
production WebSocket availability.

A live Twilio call is still a release gate. Before claiming end-to-end success, verify
the deployed FastAPI service's `/health` and `/voice/health`, the configured number's
POST webhook, a completed caller prompt, a research-tool answer, barge-in during speech,
and reconnect behavior on the real Twilio number.

## Known gaps to close before a judge-facing phone-call claim

- The current WebSocket handler waits for `Mars.respond()` to finish before reading
  another event. It can correct transcript history after an interrupt, but it cannot
  consume an interrupt while a model/tool request is still running or cancel that work.
- Voice session metadata and default conversation storage are process-local unless
  `MARS_CONVERSATION_DB_PATH` is configured on persistent storage. A process restart
  loses in-flight context. A stable, privacy-preserving caller-to-conversation mapping
  across separate calls is not implemented.
- The current gateway returns one final text message per turn rather than streaming
  partial speech chunks.
