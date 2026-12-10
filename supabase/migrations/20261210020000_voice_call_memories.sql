-- Caller-consented cross-call memory for M.A.R.S. Voice.
-- Caller phone numbers are never stored. The application stores an HMAC digest only.

create table if not exists public.voice_call_memories (
  caller_hash text primary key
    check (caller_hash ~ '^[0-9a-f]{64}$'),
  memory_text text not null
    check (char_length(memory_text) between 1 and 4000),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  expires_at timestamptz not null default (now() + interval '90 days')
);

alter table public.voice_call_memories enable row level security;
revoke all on table public.voice_call_memories from anon, authenticated;
grant select, insert, update, delete on table public.voice_call_memories to service_role;

comment on table public.voice_call_memories is
  'Caller-approved M.A.R.S. Voice memory. Caller phone numbers are never stored; caller_hash is an HMAC.';

drop policy if exists "Service role manages caller-approved voice memory"
  on public.voice_call_memories;

create policy "Service role manages caller-approved voice memory"
  on public.voice_call_memories
  for all to service_role
  using (true)
  with check (true);

create index if not exists voice_call_memories_expires_at_idx
  on public.voice_call_memories (expires_at);

-- Keep the SECURITY DEFINER rate-limit RPC server-only.
revoke execute on function public.consume_rate_limit(text, integer, integer)
  from authenticated;
