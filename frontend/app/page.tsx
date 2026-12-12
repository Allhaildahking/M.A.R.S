"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import MarkdownText from "../components/markdown-text";
import { getSupabaseClient } from "../lib/supabase";
import type { User } from "@supabase/supabase-js";

type Mode = "standard" | "dev";
type Message = { role: "user" | "assistant"; content: string };
type ChatEntry = {
  id: string;
  title: string;
  messages: Message[];
  updatedAt: number;
};

const CHATS_STORAGE_KEY = "mars.chats.v2";
const CURRENT_CHAT_KEY = "mars.currentChatId.v2";
const LEGACY_CHAT_KEY = "mars.currentChat.v1";
const MAX_HISTORY_MESSAGES = 80;
const LEGACY_CONVERSATION_KEY = "mars.conversationId.v1";

const suggestions = [
  "Help me understand something",
  "Research an idea",
  "Help me build an app",
  "Think through a decision",
];

function makeChat(): ChatEntry {
  const id = typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? "mars-" + crypto.randomUUID()
    : "mars-" + Date.now() + "-" + Math.random().toString(36).slice(2, 12);
  return { id, title: "New chat", messages: [], updatedAt: Date.now() };
}

function titleFrom(messages: Message[]): string {
  const first = messages.find((item) => item.role === "user")?.content.trim();
  if (!first) return "New chat";
  return first.length > 42 ? first.slice(0, 39).trimEnd() + "…" : first;
}

function boundHistory(messages: Message[]): Message[] {
  const correctionPattern = /\b(?:no|actually|i meant|i said|i prefer|i want|keep it|please use|not (?:the|that|this|what)|that's wrong|you misunderstood|don't|do not|stop|instead|correction)\b/i;
  const correctionIndexes = messages
    .map((item, index) => ({ item, index }))
    .filter(({ item }) => item.role === "user" && correctionPattern.test(item.content))
    .slice(-6)
    .map(({ index }) => index);
  const priority = new Set(correctionIndexes);
  const selected = new Set<number>(correctionIndexes);
  for (let index = Math.max(0, messages.length - 72); index < messages.length; index += 1) {
    selected.add(index);
  }
  const indexes = [...selected].sort((a, b) => a - b);
  let totalChars = indexes.reduce((sum, index) => sum + messages[index].content.length, 0);
  while (totalChars > 72_000 && indexes.length) {
    let removeAt = indexes.findIndex((index) => !priority.has(index));
    if (removeAt < 0) removeAt = 0;
    const [removedIndex] = indexes.splice(removeAt, 1);
    totalChars -= messages[removedIndex].content.length;
  }
  return indexes.map((index) => messages[index]);
}

function validMessages(value: unknown): value is Message[] {
  return Array.isArray(value) && value.length <= 400 && value.every(
    (item) => item && (item.role === "user" || item.role === "assistant") && typeof item.content === "string",
  );
}

export default function HomePage() {
  const [mode, setMode] = useState<Mode>("standard");
  const [user, setUser] = useState<User | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [authMode, setAuthMode] = useState<"signin" | "signup">("signin");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState("");
  const [prompt, setPrompt] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [chats, setChats] = useState<ChatEntry[]>([]);
  const [currentChatId, setCurrentChatId] = useState("");
  const [historyReady, setHistoryReady] = useState(false);
  const [sending, setSending] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [apiStatus, setApiStatus] = useState<"checking" | "connected" | "disconnected">("checking");
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const conversationRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);
  const activeChatIdRef = useRef("");
  activeChatIdRef.current = currentChatId;

  useEffect(() => {
    let active = true;
    let subscription: { unsubscribe: () => void } | undefined;
    try {
      const client = getSupabaseClient();
      client.auth.getSession().then(({ data, error }) => {
        if (!active) return;
        if (error) setAuthError(error.message);
        setUser(data.session?.user ?? null);
        setAuthReady(true);
      }).catch((error: unknown) => {
        if (active) { setAuthError(error instanceof Error ? error.message : "Could not restore your session."); setAuthReady(true); }
      });
      const auth = client.auth.onAuthStateChange((_event, session) => {
        if (!active) return;
        setUser(session?.user ?? null); setAuthReady(true); setAuthError("");
      });
      subscription = auth.data.subscription;
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Supabase is not configured.");
      setAuthReady(true);
    }
    return () => { active = false; subscription?.unsubscribe(); };
  }, []);

  useEffect(() => {
    if (!authReady || !user) {
      setHistoryReady(false); setChats([]); setMessages([]); setCurrentChatId("");
      return;
    }
    let active = true;
    async function restoreFromDatabase() {
      try {
        const client = getSupabaseClient();
        const { data: rows, error } = await client.from("chat_conversations").select("id,title,updated_at").order("updated_at", { ascending: false }).limit(100);
        if (error) throw error;
        const ids = (rows ?? []).map((row) => row.id as string);
        let messageRows: Array<{ conversation_id: string; role: "user" | "assistant"; content: string }> = [];
        if (ids.length) {
          const result = await client.from("chat_messages").select("conversation_id,role,content").in("conversation_id", ids).order("created_at", { ascending: true });
          if (result.error) throw result.error;
          messageRows = (result.data ?? []) as typeof messageRows;
        }
        if (!active) return;
        let restored: ChatEntry[] = (rows ?? []).map((row) => ({
          id: row.id as string, title: row.title as string,
          messages: messageRows.filter((item) => item.conversation_id === row.id).map(({ role, content }) => ({ role, content })),
          updatedAt: new Date(row.updated_at as string).getTime(),
        }));
        if (!restored.length) {
          const { data: created, error: createError } = await client.from("chat_conversations").insert({ title: "New chat" }).select("id,title,updated_at").single();
          if (createError) throw createError;
          restored = [{ id: created.id, title: created.title, messages: [], updatedAt: new Date(created.updated_at).getTime() }];
        }
        if (!active) return;
        const selected = restored[0];
        setChats(restored); setCurrentChatId(selected.id); setMessages(selected.messages); setHistoryReady(true); setAuthError("");
      } catch (error) {
        if (!active) return;
        setAuthError(error instanceof Error ? error.message : "Could not load saved conversations.");
        setHistoryReady(false);
      }
    }
    void restoreFromDatabase();
    return () => { active = false; };
  }, [authReady, user?.id]);

  useEffect(() => {
    if (!historyReady || !currentChatId) return;
    setChats((current) => current.map((chat) => chat.id === currentChatId
      ? { ...chat, messages, title: titleFrom(messages), updatedAt: Date.now() }
      : chat,
    ));
  }, [messages, currentChatId, historyReady]);

  useEffect(() => {
    let active = true;
    fetch("/api/health", { cache: "no-store" })
      .then((response) => {
        if (!response.ok) throw new Error("API unavailable");
        return response.json();
      })
      .then((payload) => { if (active) setApiStatus(payload.status === "ok" ? "connected" : "disconnected"); })
      .catch(() => { if (active) setApiStatus("disconnected"); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const container = conversationRef.current;
    if (container && stickToBottom.current) container.scrollTop = container.scrollHeight;
  }, [messages, sending, currentChatId]);

  async function newChat() {
    try {
      const { data, error } = await getSupabaseClient()
        .from("chat_conversations")
        .insert({ title: "New chat" })
        .select("id,title,updated_at")
        .single();
      if (error || !data) throw error || new Error("Could not create conversation.");
      const next: ChatEntry = { id: data.id, title: data.title, messages: [], updatedAt: new Date(data.updated_at).getTime() };
      setChats((current) => [next, ...current].slice(0, 100));
      setCurrentChatId(next.id);
      activeChatIdRef.current = next.id;
      setMessages([]);
      setPrompt("");
      setHistoryOpen(false);
      setAuthError("");
      stickToBottom.current = true;
      requestAnimationFrame(() => composerRef.current?.focus());
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Could not create conversation.");
    }
  }

  function openChat(chat: ChatEntry) {
    setCurrentChatId(chat.id);
    setMessages(chat.messages);
    setPrompt("");
    setHistoryOpen(false);
    stickToBottom.current = true;

  }

  async function deleteChat(chatId: string) {
    try {
      const { error } = await getSupabaseClient().from("chat_conversations").delete().eq("id", chatId);
      if (error) throw error;
      const remaining = chats.filter((chat) => chat.id !== chatId);
      if (chatId === currentChatId) {
        if (remaining.length) {
          setChats(remaining);
          setCurrentChatId(remaining[0].id);
          setMessages(remaining[0].messages);
        } else {
          const { data, error: createError } = await getSupabaseClient()
            .from("chat_conversations").insert({ title: "New chat" })
            .select("id,title,updated_at").single();
          if (createError || !data) throw createError || new Error("Could not create a new conversation.");
          const next: ChatEntry = { id: data.id, title: data.title, messages: [], updatedAt: new Date(data.updated_at).getTime() };
          setChats([next]); setCurrentChatId(next.id); activeChatIdRef.current = next.id; setMessages([]);
        }
      } else {
        setChats(remaining);
      }
      setAuthError("");
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Could not delete conversation.");
    }
  }

  function appendToChat(chatId: string, item: Message) {
    setChats((current) => current.map((chat) => chat.id === chatId
      ? { ...chat, messages: [...chat.messages, item], title: titleFrom([...chat.messages, item]), updatedAt: Date.now() }
      : chat,
    ));
    if (activeChatIdRef.current === chatId) setMessages((current) => [...current, item]);
  }

  async function sendPrompt(event?: FormEvent<HTMLFormElement>, suggested?: string) {
    event?.preventDefault();
    const value = (suggested ?? prompt).trim();
    if (!value || sending || !currentChatId) return;

    const requestChatId = currentChatId;
    const correctionPattern = /\b(?:no|actually|i meant|i said|i prefer|i want|keep it|please use|not (?:the|that|this|what)|that's wrong|you misunderstood|don't|do not|stop|instead|correction)\b/i;
    const olderCorrections = messages.filter(
      (item) => item.role === "user" && correctionPattern.test(item.content),
    ).slice(-8);
    const selectedHistory = new Set<Message>();
    const restoredMessages = [...olderCorrections, ...messages.slice(-MAX_HISTORY_MESSAGES + 8)]
      .filter((item) => {
        if (selectedHistory.has(item)) return false;
        selectedHistory.add(item);
        return true;
      });
    const outgoingHistory = boundHistory(restoredMessages.map((item) => ({
      ...item,
      content: item.content.slice(-12000),
    })));
    stickToBottom.current = true;
    setPrompt("");
    appendToChat(requestChatId, { role: "user", content: value });
    setSending(true);
    let userMessageSaved = false;
    if (composerRef.current) composerRef.current.style.height = "auto";

    try {
      const client = getSupabaseClient();
      const { data: sessionData, error: sessionError } = await client.auth.getSession();
      if (sessionError || !sessionData.session) throw new Error("Your session expired. Please sign in again.");
      const { error: saveUserError } = await client.from("chat_messages").insert({ conversation_id: requestChatId, role: "user", content: value });
      if (saveUserError) throw saveUserError;
      userMessageSaved = true;
      await client.from("chat_conversations").update({ title: titleFrom([...messages, { role: "user", content: value }]), updated_at: new Date().toISOString() }).eq("id", requestChatId);
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${sessionData.session.access_token}` },
        body: JSON.stringify({ message: value, conversation_id: requestChatId, history: outgoingHistory, mode }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(typeof payload.error === "string" ? payload.error : "M.A.R.S. could not complete the request.");
      if (typeof payload.answer !== "string") throw new Error("The backend returned an unexpected response.");
      appendToChat(requestChatId, { role: "assistant", content: payload.answer });
      const { error: saveAssistantError } = await client.from("chat_messages").insert({ conversation_id: requestChatId, role: "assistant", content: payload.answer });
      if (saveAssistantError) setAuthError(`Reply received, but could not save it: ${saveAssistantError.message}`);
      setApiStatus("connected");
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : "Could not reach M.A.R.S.";
      appendToChat(requestChatId, { role: "assistant", content: errorMessage });
      if (userMessageSaved) {
        const { data: savedSession } = await getSupabaseClient().auth.getSession();
        if (savedSession.session) await getSupabaseClient().from("chat_messages").insert({ conversation_id: requestChatId, role: "assistant", content: errorMessage });
      }
      setApiStatus("disconnected");
    } finally {
      setSending(false);
    }
  }

  async function submitAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setAuthBusy(true); setAuthError("");
    try {
      const client = getSupabaseClient();
      if (authMode === "signup") {
        const { data, error } = await client.auth.signUp({ email: authEmail.trim(), password: authPassword, options: { emailRedirectTo: window.location.origin } });
        if (error) throw error;
        if (!data.session) setAuthError("Account created. Check your email to confirm it, then sign in.");
      } else {
        const { error } = await client.auth.signInWithPassword({ email: authEmail.trim(), password: authPassword });
        if (error) throw error;
      }
    } catch (error) { setAuthError(error instanceof Error ? error.message : "Authentication failed."); }
    finally { setAuthBusy(false); }
  }

  const recentChats = [...chats].sort((a, b) => b.updatedAt - a.updatedAt);

  if (!authReady) return <main className="auth-screen"><div className="auth-card"><span className="brand-mark">M</span><h1>Opening your workspace</h1><p>Checking your secure session…</p></div></main>;
  if (user && !historyReady) return <main className="auth-screen"><div className="auth-card"><span className="brand-mark">M</span><h1>{authError ? "Workspace unavailable." : "Loading your conversations."}</h1><p className="auth-copy">{authError || "Restoring your saved M.A.R.S. history…"}</p>{authError && <button className="auth-submit" onClick={() => window.location.reload()}>Retry</button>}</div></main>;
  if (!user) return (
    <main className="auth-screen">
      <form className="auth-card" onSubmit={submitAuth}>
        <span className="brand-mark">M</span>
        <p className="auth-eyebrow">MULTIFUNCTIONAL AUTONOMOUS REASONING SYSTEM</p>
        <h1>{authMode === "signin" ? "Welcome back." : "Create your account."}</h1>
        <p className="auth-copy">Sign in to keep your conversations private and synced across devices.</p>
        <label htmlFor="mars-auth-email">Email</label>
        <input id="mars-auth-email" type="email" autoComplete="email" value={authEmail} onChange={(event) => setAuthEmail(event.target.value)} required />
        <label htmlFor="mars-auth-password">Password</label>
        <input id="mars-auth-password" type="password" autoComplete={authMode === "signin" ? "current-password" : "new-password"} minLength={8} value={authPassword} onChange={(event) => setAuthPassword(event.target.value)} required />
        {authError && <p className="auth-error" role="alert">{authError}</p>}
        <button className="auth-submit" type="submit" disabled={authBusy}>{authBusy ? "Please wait…" : authMode === "signin" ? "Sign in" : "Create account"}</button>
        <button className="auth-switch" type="button" onClick={() => { setAuthMode(authMode === "signin" ? "signup" : "signin"); setAuthError(""); }}>{authMode === "signin" ? "New to M.A.R.S.? Create an account" : "Already have an account? Sign in"}</button>
        <p className="auth-footnote">Your chats are stored in your own account, protected by database row-level security.</p>
      </form>
    </main>
  );
  return (
    <main className="mars-app">
      {historyOpen && <button className="sidebar-scrim" aria-label="Close history" onClick={() => setHistoryOpen(false)} />}
      <aside className={historyOpen ? "sidebar mobile-open" : "sidebar"}>
        <button className="brand" onClick={newChat} aria-label="M.A.R.S. new chat">
          <span className="brand-mark">M</span><span>M.A.R.S.</span>
        </button>
        <button className="new-chat" onClick={newChat}><span>＋</span> New chat</button>
        <div className="sidebar-section-head">
          <div className="sidebar-label">YOUR CHATS</div>
          <span className="history-count">{chats.length}</span>
        </div>
        <div className="history-list">
          {recentChats.length ? recentChats.map((chat) => (
            <div className={chat.id === currentChatId ? "history-item active" : "history-item"} key={chat.id}>
              <button className="history-open" onClick={() => openChat(chat)} title={chat.title}>
                <span className="history-icon">◷</span><span className="history-title">{chat.title}</span>
              </button>
              <button className="history-delete" onClick={() => deleteChat(chat.id)} aria-label={"Delete " + chat.title} title="Delete chat">×</button>
            </div>
          )) : <p className="sidebar-empty">Your conversations will appear here.</p>}
        </div>
        <div className="sidebar-bottom">
          <div className="region-note"><span className="region-dot" /> Nigeria-first, globally aware</div>
          <div className="account-note">{user.email}</div>
          <div className="connection"><span className={`connection-dot ${apiStatus}`} />{apiStatus === "checking" ? "Connecting…" : apiStatus === "connected" ? "Connected" : "Offline"}</div>
        </div>
      </aside>

      <section className="chat-area">
        <header className="topbar">
          <div className="mobile-brand">
            <button className="history-toggle" onClick={() => setHistoryOpen(true)} aria-label="Open chat history">☰</button>
            <span className="brand-mark">M</span> M.A.R.S.
          </div>
          <div className="topbar-actions">
            <span className="account-email">{user.email}</span>
            <button className="signout-button" onClick={() => void getSupabaseClient().auth.signOut()}>Sign out</button>
            <button className="top-new-chat" onClick={newChat}>＋ <span>New chat</span></button>
            <div className="mode-picker" aria-label="Choose mode">
              <button className={mode === "standard" ? "mode-option selected" : "mode-option"} onClick={() => setMode("standard")}>Standard</button>
              <button className={mode === "dev" ? "mode-option selected" : "mode-option"} onClick={() => setMode("dev")}>Dev</button>
            </div>
          </div>
        </header>

        <div
          ref={conversationRef}
          className={messages.length ? "conversation has-messages" : "conversation"}
          onScroll={(event) => {
            const element = event.currentTarget;
            stickToBottom.current = element.scrollHeight - element.scrollTop - element.clientHeight < 100;
          }}
        >
          {messages.length === 0 ? (
            <div className="welcome">
              <div className="welcome-mark">M</div>
              <h1>What are we working on?</h1>
              <p>Ask anything. Start with a question, an idea, or a problem you want to solve.</p>
              <div className="suggestions">
                {suggestions.map((item) => <button key={item} onClick={() => sendPrompt(undefined, item)}>{item}<span>↗</span></button>)}
              </div>
            </div>
          ) : (
            <div className="message-list">
              {messages.map((message, index) => (
                <article className={`message ${message.role}`} key={`${currentChatId}-${index}`}>
                  {message.role === "assistant" && <div className="assistant-mark">M</div>}
                  <div className="message-content">
                    {message.role === "user" && <span className="message-label">You</span>}
                    {message.role === "assistant"
                      ? <MarkdownText content={message.content} />
                      : <p className="user-text">{message.content}</p>}
                  </div>
                </article>
              ))}
              {sending && <article className="message assistant"><div className="assistant-mark">M</div><div className="message-content"><p className="thinking">Thinking<span>.</span><span>.</span><span>.</span></p></div></article>}
            </div>
          )}
        </div>

        <div className="composer-wrap">
          <form className="composer" onSubmit={sendPrompt}>
            <label className="sr-only" htmlFor="mars-composer">Message M.A.R.S.</label>
            <textarea
              ref={composerRef}
              id="mars-composer"
              value={prompt}
              onChange={(event) => {
                setPrompt(event.target.value);
                event.currentTarget.style.height = "auto";
                event.currentTarget.style.height = Math.min(event.currentTarget.scrollHeight, 180) + "px";
              }}
              placeholder="Message M.A.R.S."
              rows={1}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
            />
            <div className="composer-footer">
              <span className="composer-hint">{mode === "standard" ? "Standard mode" : "Dev mode"} · Enter to send</span>
              <button className="send-button" type="submit" aria-label="Send message" disabled={!prompt.trim() || sending}>{sending ? "…" : "↑"}</button>
            </div>
          </form>
          <p className="disclaimer">M.A.R.S. can make mistakes. Check important information.</p>
          <p className="ownership-credit">M.A.R.S. — Created and owned by <strong>Destiny Growrich</strong>.</p>
        </div>
      </section>
    </main>
  );
}
