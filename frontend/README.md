# M.A.R.S. Studio

A responsive chat workspace for M.A.R.S. (Multifunctional Autonomous Reasoning System).

## Current capabilities

- Connected chat through the Next.js server route to the authenticated M.A.R.S. API.
- Standard and developer modes.
- Local transcript persistence and a persisted conversation ID, so a reload does not silently start a new backend conversation.
- Starter prompts, keyboard submission, responsive layout, and explicit backend connection status.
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
