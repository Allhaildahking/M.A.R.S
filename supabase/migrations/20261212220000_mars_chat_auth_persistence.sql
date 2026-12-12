-- M.A.R.S. authenticated chat persistence. Separate names avoid altering existing tables.
create table if not exists public.chat_conversations (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title text not null default 'New chat' check (char_length(title) between 1 and 160),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create table if not exists public.chat_messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.chat_conversations(id) on delete cascade,
  role text not null check (role in ('user', 'assistant')),
  content text not null check (char_length(content) between 1 and 12000),
  created_at timestamptz not null default now()
);
create index if not exists chat_conversations_owner_updated_idx on public.chat_conversations (owner_id, updated_at desc);
create index if not exists chat_messages_conversation_created_idx on public.chat_messages (conversation_id, created_at asc, id asc);
grant usage on schema public to authenticated;
alter table public.chat_conversations enable row level security;
alter table public.chat_messages enable row level security;
grant select, insert, update, delete on public.chat_conversations to authenticated;
grant select, insert, delete on public.chat_messages to authenticated;
drop policy if exists "Users read their own chat conversations" on public.chat_conversations;
create policy "Users read their own chat conversations" on public.chat_conversations for select to authenticated using ((select auth.uid()) = owner_id);
drop policy if exists "Users create their own chat conversations" on public.chat_conversations;
create policy "Users create their own chat conversations" on public.chat_conversations for insert to authenticated with check ((select auth.uid()) = owner_id);
drop policy if exists "Users update their own chat conversations" on public.chat_conversations;
create policy "Users update their own chat conversations" on public.chat_conversations for update to authenticated using ((select auth.uid()) = owner_id) with check ((select auth.uid()) = owner_id);
drop policy if exists "Users delete their own chat conversations" on public.chat_conversations;
create policy "Users delete their own chat conversations" on public.chat_conversations for delete to authenticated using ((select auth.uid()) = owner_id);
drop policy if exists "Users read messages in their own conversations" on public.chat_messages;
create policy "Users read messages in their own conversations" on public.chat_messages for select to authenticated using (exists (select 1 from public.chat_conversations c where c.id = conversation_id and c.owner_id = (select auth.uid())));
drop policy if exists "Users add messages to their own conversations" on public.chat_messages;
create policy "Users add messages to their own conversations" on public.chat_messages for insert to authenticated with check (exists (select 1 from public.chat_conversations c where c.id = conversation_id and c.owner_id = (select auth.uid())));
drop policy if exists "Users delete messages in their own conversations" on public.chat_messages;
create policy "Users delete messages in their own conversations" on public.chat_messages for delete to authenticated using (exists (select 1 from public.chat_conversations c where c.id = conversation_id and c.owner_id = (select auth.uid())));
