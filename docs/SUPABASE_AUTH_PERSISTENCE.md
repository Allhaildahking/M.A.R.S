# M.A.R.S. Supabase authentication and chat persistence

Project: `demlosavcxwrkrvlgrdp` (M.A.R.S., `us-west-1`).

## What the integration adds

- Email/password sign-up and sign-in using Supabase Auth.
- Persistent browser sessions with automatic token refresh.
- A server-side chat proxy that verifies the Supabase access token against Auth before calling FastAPI.
- Conversation and message persistence in Postgres.
- RLS ownership policies: users can only read, create, update, and delete their own conversations and messages.
- Sign-out and session restoration after a reload.

The browser uses only the project's publishable key. No service-role or secret key is used in the frontend.

## Environment variables

Set these in the Vercel project for Production, Preview, and Development:

- `NEXT_PUBLIC_SUPABASE_URL=https://demlosavcxwrkrvlgrdp.supabase.co`
- `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=<project publishable key>`

The public URL and publishable key have been added to the connected Vercel project. The same names are listed in `.env.example`.

## Database migration

Apply `supabase/migrations/20261212220000_mars_chat_auth_persistence.sql` to the M.A.R.S. project. It creates:

- `public.chat_conversations`
- `public.chat_messages`

Both tables have RLS enabled and explicit grants for the `authenticated` role. Policies bind conversation ownership to `auth.uid()`; message access is authorized through the parent conversation. Deleting a conversation cascades to its messages.

If the project's Data API has the `public` schema disabled, enable it in **Project Settings → API → Data API**. RLS and explicit grants remain required regardless.

## Auth dashboard settings

In **Authentication → URL Configuration**, add the deployed M.A.R.S. origin(s) to the Site URL / Redirect URLs, including the production domain and the Vercel preview domain(s) used for testing.

Email/password provider must be enabled. If email confirmation is enabled, new users must confirm their email before signing in. Configure SMTP if the project needs reliable custom confirmation email delivery.

## Lifecycle verification

The frontend Playwright suite mocks Supabase Auth and PostgREST so CI can test the complete UI lifecycle deterministically:

1. Sign up or sign in.
2. Create a conversation.
3. Persist user and assistant messages.
4. Reload and restore the session and transcript.
5. Delete a conversation.
6. Verify one account cannot see another account's conversations.

A live database lifecycle test still requires the migration to be applied and the Supabase database connection to be healthy. Never report that as live-verified based on mocked CI alone.
