# Twilio Voice AI Hackathon — M.A.R.S submission plan

## Target track and positioning

**Track 1: The Voice AI Agent.**

**One-line pitch:** M.A.R.S. is a voice-first research operator for creators, independent founders, and small-business operators who need trustworthy research and a usable next-step plan while away from a desk.

**Why someone would call back:** a caller can ask a real question, have M.A.R.S. research public sources, hear a concise answer with source names and uncertainty, interrupt or correct it, and turn the result into a structured plan. Callers can explicitly save a short preference or project fact for a later call and delete it on request. Voice and web chat share the same reasoning boundary.

Do not pitch this as a generic phone chatbot. The demo must show the complete research-to-plan loop and prove that corrections change the next answer.

## Architecture

```mermaid
flowchart LR
    Caller[Caller phone] --> Number[Twilio phone number]
    Number --> Relay[Twilio Conversation Relay]
    Relay --> API[FastAPI voice WebSocket]
    API --> MARS[M.A.R.S reasoning engine]
    MARS --> Gemini[Gemini model]
    MARS --> Research[Read-only research tools]
    MARS --> Plans[Task-plan drafting]
    API <--> Memory[(Supabase caller-approved memory)]
    API --> Relay
    Relay --> Caller
    Browser[Web workspace] --> Next[Next.js server proxy]
    Next --> API
```

The memory path is conditional: it is enabled only when the server-side Supabase secret
and session HMAC secret are configured, and it stores only explicitly requested notes.

## Demo video plan (under 3 minutes)

The official submission video must be publicly available on YouTube and under three minutes. Show a live call working in the first 10–15 seconds. Do not record a mock call, stitched fake transcript, or simulated provider output.

| Time | What the judges see |
|---|---|
| 0:00–0:15 | A real phone call already connected. Caller asks a concrete research question. M.A.R.S. answers aloud. |
| 0:15–0:45 | M.A.R.S. researches the question and gives a concise evidence-led answer with source names. |
| 0:45–1:05 | Caller interrupts and corrects a key assumption. M.A.R.S. changes course instead of repeating the old answer. |
| 1:05–1:30 | Caller explicitly says "remember that ..." and receives a clear confirmation. |
| 1:30–1:50 | A second call demonstrates the saved context, then the caller asks M.A.R.S. to forget it. |
| 1:50–2:20 | Caller asks for a multi-step plan; M.A.R.S. drafts a dependency-aware plan and clearly says it has not executed external actions. |
| 2:20–2:50 | Brief architecture view: Twilio Conversation Relay → FastAPI WebSocket → shared M.A.R.S. reasoning → Gemini and read-only research tools. |

Use one clean call recording with audible speech. Cut setup screens and dead air. Keep the live call footage on screen while the call is happening.

## Judge-criteria map

| Criterion | What must be demonstrated |
|---|---|
| Technological implementation | Real Twilio Conversation Relay call, verified webhook/WebSocket signatures, final-turn transcription, interruptions, reconnect behavior, bounded sessions, live Gemini reasoning, read-only research, and tested TTS chunk framing. |
| Design | Clear greeting, natural spoken answers, concise turn-taking, no markdown/table reading, useful clarification, visible graceful error handling, and a caller-controlled memory policy. |
| Potential impact | Show a concrete research problem for a creator or small-business operator, not a generic "hello" exchange. |
| Innovation | Demonstrate research with evidence, interruption/correction continuity, and a plan produced from the research in one phone conversation. |
| Presentation | A live call in the first 10–15 seconds, a crisp narrative, a clear Twilio architecture explanation, and no unverified claims. |

## Release gates

These are hard gates, not optional polish:

- [ ] Conversation Relay is enabled in Twilio Voice privacy/security settings and the required AI/ML addendum is accepted.
- [ ] A real Voice-capable Twilio phone number is configured and its incoming Voice webhook points to `POST /voice/incoming`.
- [ ] A live call succeeds end to end: speech recognition, Gemini response, audible TTS, interruption, reconnect, and clean call end.
- [ ] A second call proves explicit caller-approved memory works; a forget request deletes it.
- [ ] Render has `MARS_SUPABASE_SECRET_KEY` configured as a server-only secret. The legacy `MARS_SUPABASE_SERVICE_ROLE_KEY` alias is supported but the current secret key is preferred.
- [ ] The public deployment branch has an approved OSI-compatible open-source license at the repository root. The current branches have conflicting license states; do not silently replace the controlled-use license.
- [ ] Public demo URL and phone number/outbound-call trigger are ready for judges.
- [ ] Public YouTube demo is under three minutes.
- [ ] README, setup instructions, architecture diagram, and judge test steps match the deployed build.
- [ ] Run the full CI suite against the final commit and verify Render deploy is live.

## Current blockers

1. **License decision:** the hackathon rules require a public repository with an open-source license visible at the repository root. The repo currently has inconsistent licensing across branches (MIT on main, a controlled-use license branch, and no root license on the deployment branch). A legal license change requires the project owner's explicit approval.
2. **Twilio number:** the current Render environment has no `TWILIO_PHONE_NUMBER`. The Twilio trial account previously had no usable number, so the live call cannot yet be tested.
3. **Supabase secret:** the dedicated table and code are ready, and the project URL is on Render, but the server-only secret key has not been added. Cross-call memory remains disabled until it is.
4. **Live validation and video:** no real call recording or public judge demo video has been produced yet.

## Official requirements

See the [official Twilio Voice AI Hackathon rules](https://twilio.devpost.com/rules) and [project page](https://twilio.devpost.com/). The published submission deadline is January 25, 2027 at 5:00 p.m. Pacific. Requirements include a real interactive Twilio voice agent, public source repository with an open-source license, a public YouTube demo under three minutes, and a phone number or hosted outbound-call trigger for judges.

**No one can guarantee a win.** The only honest route is to pass the eligibility gate, demonstrate a real working call, and make the evidence map directly to all five judging criteria.


## Twilio trial-account access gate

The official rules state that Twilio trial accounts **cannot use Conversation Relay**. A trial account includes limited usage (the rules list 75 voice minutes), but the required voice feature is not enabled by default.

Eligible registered entrants may request one USD $25 Twilio promo code. Requests are first-come, first-served and are not guaranteed. The official request deadline is **January 22, 2027 at 12:00 p.m. Pacific Time**; allow up to three business days for processing. The rules also state that requests are not fulfilled from December 23 through January 4.

Before spending money:
1. Register for the hackathon on Devpost.
2. Submit the official Twilio promo-code request by January 22 at noon Pacific.
3. Redeem the code by upgrading the trial account as instructed by Twilio.
4. Confirm Conversation Relay is enabled, then acquire/configure a Voice-capable number and run the live-call test.

Do not assume a trial account can run the current Conversation Relay integration. Until the feature is enabled, the backend health endpoint can show valid Twilio credentials while the actual voice call remains unavailable.
