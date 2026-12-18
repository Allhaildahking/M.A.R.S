# M.A.R.S. Studio

A responsive chat workspace for M.A.R.S. (Multifunctional Autonomous Reasoning System).

## Current capabilities

- Connected chat through the Next.js server route to the authenticated M.A.R.S. API.
- Standard and Dev modes with distinct response guidance and composer context.
- Local conversation history, persisted conversation IDs, and chat switching.
- Persistent light/dark themes applied before first paint.
- Browser voice input and optional spoken replies in the same conversation, where the browser supports the Web Speech APIs.
- Visible thinking, rate-limit, service-busy, and retry states.
- Backend status checks against the configured API service; on Render free tier, the first check may wait for a sleeping service to wake. This confirms API reachability, not model-provider readiness.
- The browser never receives the backend bearer token; the server route attaches it when forwarding requests.

Conversation transcripts are stored in the browser's local storage on the current device. They are not synchronized between devices. Clearing browser storage removes local transcripts.

## Requirements

- Node.js 20.9+
- npm

## Run locally

From this directory:

    npm install
    npm run dev

Open http://localhost:3000.

## Required environment

Configure the Next.js server with:

- `MARS_API_URL`: the preferred backend base URL (Render in the hosted deployment). `MARS_BACKEND_INTERNAL_URL` is only a fallback when `MARS_API_URL` is not set.
- `MARS_SESSION_SECRET`: the same random signing secret configured on the backend, at least 32 characters.
- `MARS_API_TOKEN`: the server-side bearer token for the M.A.R.S. API.

Never expose `MARS_API_TOKEN` through a `NEXT_PUBLIC_*` variable or browser code.

## Voice support

Voice input depends on browser speech-recognition support and microphone permission. Chrome and Edge are the recommended browsers. Spoken replies use the browser's speech-synthesis engine. Voice turns use the same conversation ID, history, and mode as typed messages. This is browser voice, not Twilio phone calling.

## Tests

From this directory:

    npm run build
    npm run test:e2e

The Playwright suite covers chat history, Markdown, error and retry states, light/dark theme persistence, Standard/Dev request modes, 360px layout overflow, and mocked browser voice input/output.
