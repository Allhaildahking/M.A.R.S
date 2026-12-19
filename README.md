# MARS

MARS — Multifunctional Autonomous Reasoning System.

> **Project provenance:** Copyright (c) 2026 Destiny Growrich.  
> **Provenance marker:** `MARS-DG-2026`  
> **Canonical repository:** github.com/Allhaildahking/M.A.R.S

MARS is a modular personal AI system built to reason, remember, write, code, research, analyze markets, and eventually execute tasks through controlled tools.

Stage: Foundation / v0.1

Core principles:
- Modular over monolithic
- Model-agnostic where practical
- Memory is explicit and controllable
- Tools require defined permissions
- Trading execution is isolated behind risk controls
- Every capability should be independently testable
- Security and observability are part of the foundation

## Implemented capabilities

- Structured model-driven tool loop with permission enforcement
- Bounded short-term conversation sessions (500-session cap, 2-hour idle expiry, least-recently-used eviction, 120-message transcript cap); memory components exist but are not wired into the default API runtime
- Conversation-aware context compaction that preserves recent turns, older topic references, and explicit user corrections (pinned across transcript eviction)
- Browser transcript restoration after backend session loss, with server-side conversation state taking precedence when available
- Shared web/voice reasoning and continuity policy, with bounded voice transcript retention
- Separate browser chat history, new-chat switching, and transcript persistence
- Safe Markdown rendering for assistant replies, including headings, emphasis, lists, links, quotes, and fenced code
- Read-only web search returning normalized, deduplicated, labeled sources
- Combined multi-source research: search, deduplicate, and fetch up to three public pages in one bounded tool call
- Public web-page retrieval with readable text extraction and content limits
- Network safety checks that reject private/local hosts and unsafe redirects
- End-to-end automated tests for search, page retrieval, and source-cited responses
- Validated task-plan drafting with dependency and cycle checks
- Default API capability registry exposes research and task-planning tools to both web and voice
  interfaces under the same read-only permission boundary
- Standalone SQLite task-plan storage supports dependency readiness, explicit approval gates, and step status tracking; these lifecycle operations are not yet exposed by the default API tool registry

## Runtime wiring status

The default FastAPI runtime currently connects the Gemini provider, bounded conversation
state, read-only web research, and task-plan drafting. Conversation state is in memory unless
`MARS_CONVERSATION_DB_PATH` points to a persistent SQLite file.

The following repository components are not yet connected to the default chat runtime:

- `MemoryManager` and the SQLite memory store; durable personal memory is not active by default.
- `TaskPlanStore` lifecycle operations; the registered task tool drafts plans but does not expose
  list, approve, start, or complete operations through chat.
- Supabase Auth and the provisioned Postgres schema; there is no account-based identity,
  cross-device conversation sync, or Supabase-backed persistence yet.
- Multi-provider model selection; the deployed API currently constructs the Gemini provider.
  The Gemini fallback is a model fallback within that provider, not a second provider.

## Chat workspace and conversation continuity

The Next.js workspace keeps the composer anchored while the transcript scrolls independently.
Chat history is stored per conversation in browser storage, with separate new-chat and reopen
behaviour. The UI restores the previous transcript and sends a bounded 80-message history window, prioritizing older user corrections so a
new backend process can rehydrate an otherwise empty session. Existing live backend history is
never overwritten by stale browser content.

The core reasoning boundary applies the same continuity policy to web and voice: recent turns
are retained, older turns are compacted into an extractive summary, and user corrections are
carried forward as active constraints. Conversation storage is bounded to 120 messages per
session; model context is bounded to 40 messages / 28,000 characters before summarization.
Ambiguous references are clarified rather than silently guessed. Assistant text replies are
rendered as safe Markdown; voice responses retain a speech-first instruction set.

### Durable conversation storage (optional)

The API can use `SQLiteConversationStore` instead of process-local conversation memory.
Set `MARS_CONVERSATION_DB_PATH` to a file path on persistent storage, for example:

```dotenv
MARS_CONVERSATION_DB_PATH=/var/data/mars-conversations.db
```

On Render, attach a persistent disk and mount it at `/var/data` before setting this
environment variable. Without the variable, MARS keeps the existing in-memory store.
A database file on an ephemeral container filesystem will still be lost when that
container is replaced.

This SQLite option is for a **single backend instance** with a persistent disk. Do not
share the SQLite file across multiple instances; use a managed PostgreSQL database for
multi-instance scaling.

The browser proxy issues a signed, HttpOnly, SameSite=Strict session cookie. The API verifies
the HMAC and expiry, scopes conversation IDs to that browser session, and enforces per-session
and per-IP sliding-window quotas. Limits are 12 requests/minute and 120/day per session, plus
30/minute and 600/day per IP. The limiter is process-local and bounded; use one backend process
until a shared rate-limit store such as Redis is configured. The Vercel frontend supplies its
edge-provided `x-vercel-forwarded-for` value for the IP bucket. If self-hosting, use a trusted
ingress-overwritten client-IP header instead.

These are anonymous browser sessions, not user accounts. They do not provide sign-in,
identity recovery, or cross-device sync. Set the same random `MARS_SESSION_SECRET` (at least
32 random bytes) in the FastAPI and Next.js server environments.

## Identity and response contract

MARS is the product; its underlying model provider is not its creator. The canonical project
creator attribution is **Destiny Growrich**. Creator questions such as "Who created you?" are
answered deterministically by the application boundary, without a model call or tool invocation.
The response contract also instructs the model to answer the exact question first, distinguish
creator from model provider, and avoid generic conversational closings. Regression tests cover
the direct identity path, correction handling, and the API response.

## Run locally

Before making changes, read the [development guide](docs/DEVELOPMENT.md) for the project layout, safety boundaries, and recommended workflow.

Development target: Python 3.12+.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

On Windows, activate the environment with `.venv\\Scripts\\activate`.

Copy `.env.example` to `.env`, then set the values needed for the features you want to use. Never commit real API keys or tokens. Set `GEMINI_API_KEY` for live Gemini responses; optionally add `GEMINI_API_KEY_2` and `GEMINI_API_KEY_3` as finite fallbacks. Tests that do not make live provider calls should run without these keys.

The API reads settings from environment variables. To load the values from the `.env` file you copied, start Uvicorn with `--env-file .env` (the installed `uvicorn[standard]` extra provides dotenv support):

```bash
uvicorn mars.api:app --env-file .env --host 127.0.0.1 --port 8000
```

Alternatively, export `GEMINI_API_KEY`, `MARS_API_TOKEN`, and `MARS_SESSION_SECRET` in your shell before starting Uvicorn. On Windows PowerShell, you can set `$env:GEMINI_API_KEY` and `$env:MARS_API_TOKEN` first, then run the same command without `--env-file .env` if you do not want to load the file.

When running `uvicorn mars.api:app` locally, the health endpoint is `/health` and chat is served at `/v1/chat`. Both require the API token for chat requests as appropriate. On Vercel, the public health endpoint is `/api/health`; the API service also exposes `/v1/chat` so the dashboard proxy can use the same versioned chat path in both environments. Set the same `MARS_SESSION_SECRET` in both the backend and Next.js server environments.
Generate it with `openssl rand -hex 32`. Do not put either secret in a `NEXT_PUBLIC_*`
variable or browser-side code.

### Run tests and inspect coverage

```bash
pytest
pytest --cov=mars --cov-report=term-missing
```

CI enforces a minimum of 80% total line coverage. The measured coverage and test count change as the suite evolves; use the latest successful GitHub Actions run as the source of truth. Do not lower the 80% gate merely to make a failing change pass.

### Run the dashboard locally

```bash
cd frontend
npm install
npm run dev
```

The dashboard's `/api/chat` server route proxies requests to the FastAPI service and adds the bearer token on the server, so the token is not sent to browser code. Create `frontend/.env.local` with the backend base URL and the same token configured for the API:

```dotenv
MARS_API_URL=http://127.0.0.1:8000
MARS_API_TOKEN=a-long-random-secret
```

Keep these variables server-side. Never use a `NEXT_PUBLIC_*` prefix for the token. The API base URL must point directly to the FastAPI service, not back to the Next.js proxy, or requests will loop. The proxy calls the versioned `/v1/chat` endpoint in both local and Vercel environments.

### Run a live research smoke test

This calls the configured Gemini model and the live web search service. It may use API quota and requires an internet connection.

Linux/macOS:

```bash
export GEMINI_API_KEY="your-key"
python scripts/smoke_test_research.py
```

Windows PowerShell:

```powershell
$env:GEMINI_API_KEY = "your-key"
python scripts/smoke_test_research.py
```

You can provide a custom research question:

```bash
python scripts/smoke_test_research.py "Find a recent official NASA Artemis update"
```

The script never prints the API key. It returns a non-zero exit code if the key is missing, the live request fails, the answer is empty, or the answer contains no source URLs. A passing run verifies a live answer with source links, but does not guarantee that every fact is correct.

## Use task planning

### Draft a validated task plan

The planning tool checks task steps, dependency references, and dependency cycles. It only returns a pending plan. It does not run steps or modify external systems.

```python
from mars.tools import CreateTaskPlanTool

result = CreateTaskPlanTool().execute(
    {
        "goal": "Prepare a portfolio launch",
        "steps": [
            {
                "id": "draft",
                "title": "Draft the launch post",
                "description": "Write the post and include the portfolio URL.",
            },
            {
                "id": "review",
                "title": "Review the post",
                "description": "Check wording and links before publishing.",
                "depends_on": ["draft"],
                "requires_approval": True,
            },
        ],
    }
)
if result.success:
    print(result.output)
```

### Track a task plan safely

`TaskPlanStore` saves plans in SQLite and tracks progress across restarts. It does not execute the work described by a step. Steps with dependencies cannot start until those dependencies are completed, and steps marked `requires_approval` cannot start until explicitly approved.

```python
from mars.tools import TaskPlanStore

with TaskPlanStore("data/mars_tasks.db") as tasks:
    plan = tasks.create_plan({
        "goal": "Prepare a portfolio launch",
        "steps": [
            {
                "id": "draft",
                "title": "Draft the launch post",
                "description": "Write the post.",
            },
            {
                "id": "publish",
                "title": "Publish the post",
                "description": "Publish after explicit approval.",
                "depends_on": ["draft"],
                "requires_approval": True,
            },
        ],
    })

    # Read ready_to_start, blocked_reason, and status for each step.
    print(plan)
    tasks.start_step(plan["id"], "draft")
    plan = tasks.complete_step(plan["id"], "draft")
    tasks.approve_step(plan["id"], "publish")
    plan = tasks.start_step(plan["id"], "publish")
```

Calling `start_step` only changes the tracked status to `in_progress`; it does not publish, send, delete, or otherwise perform the described action. External execution will need its own permission checks and action-specific approval controls.

## Use web research in your own code

```python
from mars.core import Mars
from mars.providers import GeminiProvider
from mars.tools import ToolPermission, ToolRegistry, register_web_research_tools

tools = ToolRegistry()
register_web_research_tools(tools)

mars = Mars(provider=GeminiProvider(), tools=tools)
answer = mars.respond(
    "Research recent developments in battery recycling and compare reliable sources.",
    allowed_permissions={ToolPermission.READ},
)
print(answer)
```

The caller must explicitly grant read permission before MARS can use web tools.

## Verification

Run the backend checks from the repository root:

```bash
python -m pip install -e ".[dev]"
ruff check .
pytest --cov=mars --cov-report=term-missing --cov-fail-under=80
```

Run the dashboard browser tests from `frontend/`:

```bash
npm install
npx playwright install chromium
npm run test:e2e
```

The Playwright suite covers chat creation, persistence across reloads, reopening and deletion,
Markdown rendering, transcript/composer scroll separation, and delayed replies during chat
switching. CI installs Chromium and runs these checks alongside the backend suite, production
build, and dependency audit.

The voice tests use signed Twilio-compatible requests and a local WebSocket test client. They
verify request signatures, TwiML generation, caller prompt handling, reconnect continuity,
interrupt behavior, bounded speech output, and safe cleanup. They do not replace a real phone
call through Twilio; live carrier, number, webhook, and Conversation Relay verification remains
a separate deployment check.

## Planned capabilities

- Writing and document assistance
- Software development tools
- Market analysis
- Controlled trading execution
- Task execution with explicit approvals and independent permission checks
- Task planning and automation
- Telegram/web interfaces
- Scheduled workflows

Licensing must be confirmed before release: `main` currently contains an MIT `LICENSE`, `licensing/controlled-personal-use` contains a separate restricted-use licence, and this deployment branch has no matching licence file. These terms are not interchangeable; do not assume the repository has one consistent licence until the owner resolves the branches.

## Deploy the web dashboard and API on Vercel

The repository includes a multi-service Vercel configuration:

- `frontend`: Next.js dashboard.
- `app`: Python FastAPI service, entered through `api/index.py`.
- `/api/chat` routes to the Next.js server proxy, which adds the bearer token and forwards to the FastAPI service's `/v1/chat` endpoint.
- Other `/api/*` routes, including `/api/health`, route to FastAPI; all other paths route to the dashboard.

### Vercel setup

1. Import this repository into Vercel.
2. In **Project Settings → Build and Deployment**, select **Services** as the framework.
3. Keep the repository root as the project root so Vercel can read the root `vercel.json` and `requirements.txt`.
4. Add `GEMINI_API_KEY` as a server-side environment variable on the API service; it is required for live chat responses. Never add it to a `NEXT_PUBLIC_*` variable or commit it to Git.
5. Add the same strong, private `MARS_API_TOKEN` to both the API service and the frontend service's server-side environment.
6. Set `MARS_API_URL` on the frontend service to the direct URL of the FastAPI service, not the public frontend URL.
7. Deploy, then check `/api/health` on the public deployment URL and send a test message through the dashboard.

The health endpoint confirms that the API service starts; it does not verify that model credentials work. `GEMINI_API_KEY` is required for live chat responses. If it is missing, the chat endpoint returns a configuration error rather than silently substituting a fake model response.

The dashboard's server route proxies chat requests to the FastAPI service and keeps the bearer token out of browser code. Configure `MARS_API_URL` to the direct backend service URL and `MARS_API_TOKEN` as server-side environment variables for the frontend service. The backend must have the same token configured. Do not point `MARS_API_URL` at the public frontend URL, which can create a proxy loop. The Vercel rewrite routes public `/api/chat` through the frontend proxy and other `/api/*` endpoints, including `/api/health`, to FastAPI. The proxy uses the versioned `/v1/chat` route on the backend service.

Vercel Services availability and configuration can change; see the [official Vercel Services guide](https://vercel.com/kb/guide/vercel-services).


## Twilio phone calling

M.A.R.S. Voice uses Twilio Conversation Relay for real-time phone conversations. Configure
these values on the FastAPI service (never in browser-visible variables):

- `TWILIO_AUTH_TOKEN`: the Twilio account auth token used to verify signed webhooks and
  Conversation Relay WebSocket requests.
- `MARS_PUBLIC_BASE_URL`: the public HTTPS origin of the FastAPI service, with no path,
  query, or trailing route (for example `https://mars-api.example.com`).
- `TWILIO_PHONE_NUMBER`: the Twilio phone number in E.164 format (for example
  `+14155550123`).

Set the Twilio number's Voice webhook to `POST https://<your-api-origin>/voice/incoming`.
The web workspace reads `/api/voice/health` and only exposes the phone dialler link when all
three calling settings are valid. The Call panel remains available to show missing setup
items and cross-call memory readiness. The action opens the phone dialler; carrier charges may apply.
The `/voice/health` endpoint returns configuration booleans and the configured public
phone number only; it never returns credentials.

A configured number and a green readiness response do not prove a live call. Before
announcing a working voice demo, place an inbound test call and verify speech, interruption,
reconnection, and call-end cleanup against the deployed Twilio number.


Voice memory is opt-in per fact: callers must say "remember that ..." or "remember this: ...". They can say "forget my saved memory" to delete the note. M.A.R.S. stores no call transcript or raw caller phone number; it stores a keyed HMAC identity and the caller-approved note, which expires after 90 days. The dedicated table is protected by RLS and is only accessible through the FastAPI service role.


Voice memory is opt-in per fact: callers must say "remember that ..." or "remember this: ...". They can say "forget my saved memory" to delete the note. M.A.R.S. stores no call transcript or raw caller phone number; it stores a keyed HMAC identity and the caller-approved note, which expires after 90 days. The dedicated table is protected by RLS and is only accessible through the FastAPI service role.


## Hackathon submission

The Twilio Voice AI Hackathon track, demo run-of-show, judging criteria, release gates, and current blockers are tracked in [docs/HACKATHON_SUBMISSION.md](docs/HACKATHON_SUBMISSION.md).
