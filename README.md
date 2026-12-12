# MARS

MARS — Multifunctional Autonomous Reasoning System

> **Project provenance:** Copyright (c) 2026 Destiny Growrich.  
> **Provenance marker:** `MARS-DG-2026`  
> **Canonical repository:** github.com/Allhaildahking/M.A.R.S

M.A.R.S. is a modular AI assistant with web and voice interfaces, hosted model-provider adapters, permission-checked tools, read-only web research, conversation continuity, and approval-gated task-plan drafting. It remains an active development and hackathon project, not a production-ready autonomous agent.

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
- Bounded conversation sessions (500-session cap, 2-hour idle expiry, least-recently-used eviction, 120-message transcript cap); durable personal memory is not yet connected to the default runtime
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

## Current limitations and deployment safety

M.A.R.S. is still a development/hackathon project. Automated tests passing does not mean
that a public multi-user deployment is safe or production-ready.

- **Anonymous browser sessions:** the dashboard issues a signed, HttpOnly, SameSite=Strict
  session cookie. The API verifies the signature and scopes every browser conversation ID to
  that session, preventing another browser session from reading or continuing its transcript
  merely by guessing or copying the conversation ID. This is anonymous session isolation,
  not account authentication; there is no sign-in, identity recovery, or cross-device sync.
- **Chat quotas:** the API enforces per-session and per-client-IP sliding-window limits
  (12 requests/minute and 120/day per session; 30/minute and 600/day per IP). The limiter is
  process-local. The Vercel frontend uses its edge-provided `x-vercel-forwarded-for` value
  for the IP bucket. If self-hosting, replace this with a client-IP header overwritten by a
  trusted ingress; never trust a caller-supplied `X-Real-IP` or leftmost `X-Forwarded-For`.
  Run one backend instance for consistent limits; multi-instance deployments need a shared
  rate-limit store such as Redis and trusted edge-level rate limiting.
- **Deployment safety:** keep the backend private behind the Next.js proxy. Use a strong
  `MARS_API_TOKEN` and the same random `MARS_SESSION_SECRET` (at least 32 random bytes)
  in both server environments. The session secret must never use a `NEXT_PUBLIC_*` variable.
  Anonymous sessions reduce cross-session data exposure but do not replace user accounts,
  distributed abuse controls, monitoring, or a production security review.
- **Research network hardening:** outbound requests pin the validated public IP at connection
  time, preserve TLS hostname verification, and revalidate redirects. Treat retrieved page
  content as untrusted input and never as execution authority.
- **Memory scope:** conversation history and correction carry-forward are implemented;
  durable personal facts/preferences are not yet wired into the default runtime.
- **Task plans:** the API exposes task-plan drafting. Persistent task lifecycle operations are
  available through the Python store API, but are not exposed as default chat tools.
- **Live integrations:** mocked provider tests and local Twilio/WebSocket tests do not prove
  live provider tool calls, carrier delivery, or a production deployment. Verify those
  integrations separately before relying on them.

Do not store secrets in the repository, browser storage, or NEXT_PUBLIC_* variables.
Use server-side environment variables and restrict access to deployed services.

## Chat workspace and conversation continuity

The Next.js workspace keeps the composer anchored while the transcript scrolls independently.
Chat history is stored per conversation in browser storage, with separate new-chat and reopen
behaviour. The UI restores the previous transcript and sends a bounded 80-message history window, prioritizing older user corrections so a
new backend process can rehydrate an otherwise empty session. Existing live backend history is
never overwritten by stale browser content.

The core reasoning boundary applies the same continuity policy to web and voice: recent turns
are retained, older turns are compacted into an extractive summary, and user corrections are
carried forward as active constraints. This is conversation continuity, not a durable personal
memory system: the default runtime does not currently attach the MemoryManager. Conversation storage is bounded to 120 messages per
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
multi-instance scaling. The browser API uses signed anonymous sessions to isolate chat IDs between browser sessions.
This is not account authentication and does not provide cross-device identity. The SQLite
option remains single-instance only; the current in-process rate limiter also requires one
backend process. Multi-instance deployments need shared persistent conversation storage and
a distributed rate-limit service. No sign-in or sign-up is included.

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

Copy `.env.example` to `.env`, then set the values needed for the features you want to use. Never commit real API keys or tokens. The default hosted inference route uses Groq and does not require self-hosting. Set `MARS_MODEL_API_KEY`; change `MARS_MODEL_BASE_URL` and `MARS_MODEL_NAME` to use another OpenAI-compatible host. Gemini remains optional and is selected explicitly with `MARS_MODEL_PROVIDER=gemini`; install its SDK with `pip install -e ".[gemini]"` only if you intend to use it.

The API reads settings from environment variables. To load the values from the `.env` file you copied, start Uvicorn with `--env-file .env` (the installed `uvicorn[standard]` extra provides dotenv support):

```bash
uvicorn mars.api:app --env-file .env --host 127.0.0.1 --port 8000
```

Alternatively, export `MARS_MODEL_API_KEY`, `MARS_API_TOKEN`, and `MARS_SESSION_SECRET` in your shell before starting Uvicorn. On Windows PowerShell, set `$env:MARS_MODEL_API_KEY` and `$env:MARS_API_TOKEN`. `GROQ_API_KEY` is also accepted as a provider-specific fallback.

When running `uvicorn mars.api:app` locally, the health endpoint is `/health` and chat is served at `/v1/chat`. Both require the API token for chat requests as appropriate. On Vercel, the public health endpoint is `/api/health`; the API service also exposes `/v1/chat` so the dashboard proxy can use the same versioned chat path in both environments. Do not put `MARS_API_TOKEN` in a `NEXT_PUBLIC_*` variable or browser-side code.

## Hosted model providers

M.A.R.S. does not run an inference server. Its default backend sends requests to
Groq's hosted OpenAI-compatible API using the model configured in
`MARS_MODEL_NAME`. The current example uses `openai/gpt-oss-20b`, which supports
tool use on Groq. Provider/model availability and free-tier quotas can change.

The provider adapter also works with other OpenAI-compatible hosted services.
Change all three settings together when switching providers:

| Provider | Base URL |
|---|---|
| Groq | `https://api.groq.com/openai/v1` |
| OpenRouter | `https://openrouter.ai/api/v1` |
| Cerebras | `https://api.cerebras.ai/v1` |
| Together | `https://api.together.xyz/v1` |

Set `MARS_MODEL_PROVIDER` to a descriptive provider name, `MARS_MODEL_API_KEY`
to that provider's key, `MARS_MODEL_BASE_URL` to its API base URL, and
`MARS_MODEL_NAME` to a model currently available on that provider. These
services are hosted by their providers; M.A.R.S. does not require a self-hosted
model. Free tiers are subject to provider-specific quotas, availability, and
terms. Gemini remains available as an optional legacy route by setting
`MARS_MODEL_PROVIDER=gemini`, install `mars-ai[gemini]`, and set `GEMINI_API_KEY`.

### Run tests and inspect coverage

```bash
pytest
pytest --cov=mars --cov-report=term-missing
```

CI enforces a minimum of 80% total line coverage. The latest verified PR #34 CI run passed 121 backend tests with 86% coverage. These figures describe that run and may change as the code and test suite evolve.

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
MARS_SESSION_SECRET=the-same-random-secret-used-by-the-backend
```

Generate the session secret with `openssl rand -hex 32`, then set the exact same value
in the FastAPI service environment and the Next.js server environment. The dashboard sets
a signed HttpOnly, SameSite=Strict cookie; JavaScript cannot read the cookie or the signing
secret. Keep these variables server-side. Never use a `NEXT_PUBLIC_*` prefix for the token. The API base URL must point directly to the FastAPI service, not back to the Next.js proxy, or requests will loop. The proxy calls the versioned `/v1/chat` endpoint in both local and Vercel environments.

### Run a live research smoke test

This calls the configured hosted model and live web search service. It uses provider quota and requires an internet connection.

Linux/macOS:

```bash
export MARS_MODEL_API_KEY="your-key"
python scripts/smoke_test_research.py
```

Windows PowerShell:

```powershell
$env:MARS_MODEL_API_KEY = "your-key"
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
    # owner_id must come from your authenticated server-side principal, never request JSON.
    owner_id = authenticated_principal.id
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
    }, owner_id=owner_id)

    # Read ready_to_start, blocked_reason, and status for each step.
    print(plan)
    tasks.start_step(plan["id"], "draft", owner_id=owner_id)
    plan = tasks.complete_step(plan["id"], "draft", owner_id=owner_id)
    tasks.approve_step(plan["id"], "publish", owner_id=owner_id)
    plan = tasks.start_step(plan["id"], "publish", owner_id=owner_id)
```

Calling `start_step` only changes the tracked status to `in_progress`; it does not publish, send, delete, or otherwise perform the described action. External execution will need its own permission checks and action-specific approval controls.

## Use web research in your own code

```python
from mars.core import Mars
from mars.providers import OpenAICompatibleProvider
from mars.tools import ToolPermission, ToolRegistry, register_web_research_tools

tools = ToolRegistry()
register_web_research_tools(tools)

mars = Mars(provider=OpenAICompatibleProvider(api_key='your-provider-key', base_url='https://api.groq.com/openai/v1', model='openai/gpt-oss-20b'), tools=tools)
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

Original M.A.R.S. project code is distributed under the **MIT License**. Copyright remains with Destiny Growrich, and the MIT copyright and permission notice must be retained in copies or substantial portions. The MIT License permits commercial use, redistribution, and modification of the original project code. Third-party components retain their own licences and obligations; see [LICENSE](LICENSE), [NOTICE](NOTICE), and [docs/LICENSING.md](docs/LICENSING.md).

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
4. Add `MARS_MODEL_API_KEY` as a server-side environment variable on the API service. The default configuration uses Groq; set `MARS_MODEL_PROVIDER`, `MARS_MODEL_BASE_URL`, and `MARS_MODEL_NAME` for the selected compatible host. Never add provider keys to a `NEXT_PUBLIC_*` variable or commit them to Git.
5. Add the same strong, private `MARS_API_TOKEN` to both the API service and the frontend service's server-side environment.
6. Set `MARS_API_URL` on the frontend service to the direct URL of the FastAPI service, not the public frontend URL.
7. Deploy, then check `/api/health` on the public deployment URL and send a test message through the dashboard.

The health endpoint confirms that the API service starts. It does not verify that hosted model credentials, provider selection, or quota work. The model provider is created lazily when the first chat request arrives; without valid provider credentials, chat will fail.

The dashboard's server route proxies chat requests to the FastAPI service and keeps the bearer token out of browser code. Configure `MARS_API_URL` to the direct backend service URL and `MARS_API_TOKEN` as server-side environment variables for the frontend service. The backend must have the same token configured. Do not point `MARS_API_URL` at the public frontend URL, which can create a proxy loop. The Vercel rewrite routes public `/api/chat` through the frontend proxy and other `/api/*` endpoints, including `/api/health`, to FastAPI. The proxy uses the versioned `/v1/chat` route on the backend service.

Vercel Services availability and configuration can change; see the [official Vercel Services guide](https://vercel.com/kb/guide/vercel-services).


### Task-plan ownership

TaskPlanStore now requires a trusted `owner_id` on every create, read, list, approval,
start, and completion operation. Obtain that value from the authenticated server-side
principal (or verified anonymous session), never from a browser-supplied field. Existing
rows created before this migration have no owner and are intentionally inaccessible until
an administrator performs an explicit, verified ownership migration.


## Authentication and conversation persistence

M.A.R.S. uses Supabase Auth for email/password accounts and Postgres for account-scoped chat history. See [Supabase Auth and persistence setup](docs/SUPABASE_AUTH_PERSISTENCE.md) for environment variables, redirect URLs, RLS policies, migration, and verification details.
