"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import MarkdownText from "../components/markdown-text";

type Mode = "standard" | "dev";
type VoiceStatus = {
  ready: boolean;
  phone_number: string | null;
  phone_number_configured: boolean;
  twilio_auth_token_configured: boolean;
  public_base_url_valid: boolean;
  memory_configured: boolean;
};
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

function PhoneIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.79 19.79 0 0 1 2.12 4.18 2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.12.9.33 1.78.62 2.63a2 2 0 0 1-.45 2.11L8 9.73a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.85.29 1.73.5 2.63.62A2 2 0 0 1 22 16.92z" />
    </svg>
  );
}

type VoiceDialogProps = {
  open: boolean;
  onClose: () => void;
  status: VoiceStatus | null;
  returnFocusRef: React.RefObject<HTMLButtonElement | null>;
};

function VoiceDialog({ open, onClose, status, returnFocusRef }: VoiceDialogProps) {
  const wasOpenRef = useRef(false);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!open) {
      if (wasOpenRef.current) returnFocusRef.current?.focus();
      wasOpenRef.current = false;
      return;
    }
    wasOpenRef.current = true;
    closeButtonRef.current?.focus();
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
        return;
      }
      if (event.key !== "Tab" || !dialogRef.current) return;
      const focusable = Array.from(
        dialogRef.current.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      );
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, onClose, returnFocusRef]);

  if (!open) return null;
  const ready = Boolean(status?.ready && status.phone_number);

  return (
    <div className="voice-dialog-backdrop" role="presentation" onClick={onClose}>
      <section
        ref={dialogRef}
        className="voice-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="voice-dialog-title"
        onClick={(event) => event.stopPropagation()}
      >
        <button
          ref={closeButtonRef}
          className="voice-dialog-close"
          onClick={onClose}
          aria-label="Close voice details"
        >
          ×
        </button>
        <div className="voice-dialog-icon"><PhoneIcon /></div>
        <h2 id="voice-dialog-title">Talk to M.A.R.S.</h2>
        <p>
          Use a real phone call for hands-free research and conversation.
          M.A.R.S. Voice is powered by Twilio Conversation Relay.
        </p>
        {ready && status?.phone_number ? (
          <>
            <div className="voice-number">{status.phone_number}</div>
            <a className="voice-call-link" href={`tel:${status.phone_number}`}>
              Call M.A.R.S. <span>↗</span>
            </a>
            <p className="voice-memory-status">
              {status.memory_configured
                ? "Memory settings are present; database access is not yet verified."
                : "Cross-call memory is not enabled on this service yet."}
            </p>
          </>
        ) : (
          <div className="voice-checklist">
            <div>
              <span className={status?.twilio_auth_token_configured ? "check ok" : "check"}>
                {status?.twilio_auth_token_configured ? "✓" : "·"}
              </span>
              Twilio authentication
            </div>
            <div>
              <span className={status?.public_base_url_valid ? "check ok" : "check"}>
                {status?.public_base_url_valid ? "✓" : "·"}
              </span>
              Public HTTPS voice endpoint
            </div>
            <div>
              <span className={status?.phone_number_configured ? "check ok" : "check"}>
                {status?.phone_number_configured ? "✓" : "·"}
              </span>
              Verified Twilio phone number
            </div>
            <div>
              <span className={status?.memory_configured ? "check ok" : "check"}>
                {status?.memory_configured ? "✓" : "·"}
              </span>
              Caller-approved cross-call memory
            </div>
            <p>
              {status
                ? "Voice calling is not fully configured yet. Complete the missing server settings to enable calls."
                : "Voice status is unavailable. The API may be offline or the status route could not be reached."}
            </p>
          </div>
        )}
        <span className="voice-dialog-footnote">
          Calls use your phone network and may incur carrier charges.
        </span>
      </section>
    </div>
  );
}

export default function HomePage() {
  const [mode, setMode] = useState<Mode>("standard");
  const [prompt, setPrompt] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [chats, setChats] = useState<ChatEntry[]>([]);
  const [currentChatId, setCurrentChatId] = useState("");
  const [historyReady, setHistoryReady] = useState(false);
  const [sending, setSending] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [apiStatus, setApiStatus] = useState<"checking" | "connected" | "disconnected">("checking");
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatus | null>(null);
  const [voicePanelOpen, setVoicePanelOpen] = useState(false);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const voiceTriggerRef = useRef<HTMLButtonElement>(null);
  const conversationRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);
  const activeChatIdRef = useRef("");
  activeChatIdRef.current = currentChatId;

  useEffect(() => {
    let restored: ChatEntry[] = [];
    let selectedId = "";
    try {
      const saved = window.localStorage.getItem(CHATS_STORAGE_KEY);
      const parsed: unknown = saved ? JSON.parse(saved) : [];
      if (Array.isArray(parsed)) {
        restored = parsed.filter((item): item is ChatEntry =>
          item && typeof item.id === "string" && typeof item.title === "string" &&
          validMessages(item.messages) && typeof item.updatedAt === "number",
        ).slice(0, 100);
      }
      selectedId = window.localStorage.getItem(CURRENT_CHAT_KEY) || "";
      if (!restored.length) {
        const legacyRaw = window.localStorage.getItem(LEGACY_CHAT_KEY);
        const legacy: unknown = legacyRaw ? JSON.parse(legacyRaw) : [];
        const initial = makeChat();
        if (validMessages(legacy) && legacy.length) {
          initial.messages = legacy;
          initial.title = titleFrom(legacy);
        }
        const oldId = window.localStorage.getItem(LEGACY_CONVERSATION_KEY);
        if (oldId && oldId.length <= 128) initial.id = oldId;
        restored = [initial];
        selectedId = initial.id;
      }
    } catch {
      restored = [makeChat()];
      selectedId = restored[0].id;
    }
    if (!restored.some((chat) => chat.id === selectedId)) selectedId = restored[0].id;
    const active = restored.find((chat) => chat.id === selectedId) || restored[0];
    setChats(restored);
    setCurrentChatId(active.id);
    setMessages(active.messages);
    setHistoryReady(true);
  }, []);

  useEffect(() => {
    if (!historyReady) return;
    try {
      window.localStorage.setItem(CHATS_STORAGE_KEY, JSON.stringify(chats.slice(0, 100)));
      window.localStorage.setItem(CURRENT_CHAT_KEY, currentChatId);
      window.localStorage.setItem(LEGACY_CHAT_KEY, JSON.stringify(messages.slice(-200)));
      window.localStorage.setItem(LEGACY_CONVERSATION_KEY, currentChatId);
    } catch {
      // Local history is best-effort; the current chat remains usable.
    }
  }, [chats, currentChatId, messages, historyReady]);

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
    let active = true;
    fetch("/api/voice/health", { cache: "no-store" })
      .then((response) => response.json())
      .then((payload) => {
        if (active && payload && typeof payload.ready === "boolean") setVoiceStatus(payload as VoiceStatus);
      })
      .catch(() => { if (active) setVoiceStatus(null); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const container = conversationRef.current;
    if (container && stickToBottom.current) container.scrollTop = container.scrollHeight;
  }, [messages, sending, currentChatId]);

  function newChat() {
    const next = makeChat();
    setChats((current) => [next, ...current].slice(0, 100));
    setCurrentChatId(next.id);
    setMessages([]);
    setPrompt("");
    setHistoryOpen(false);
    stickToBottom.current = true;
    window.localStorage.setItem(CURRENT_CHAT_KEY, next.id);
    requestAnimationFrame(() => composerRef.current?.focus());
  }

  function openChat(chat: ChatEntry) {
    setCurrentChatId(chat.id);
    setMessages(chat.messages);
    setPrompt("");
    setHistoryOpen(false);
    stickToBottom.current = true;
    window.localStorage.setItem(CURRENT_CHAT_KEY, chat.id);
  }

  function deleteChat(chatId: string) {
    const remaining = chats.filter((chat) => chat.id !== chatId);
    if (chatId === currentChatId) {
      const next = remaining[0] || makeChat();
      setChats(remaining.length ? remaining : [next]);
      setCurrentChatId(next.id);
      setMessages(next.messages);
      window.localStorage.setItem(CURRENT_CHAT_KEY, next.id);
    } else {
      setChats(remaining);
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
    if (composerRef.current) composerRef.current.style.height = "auto";

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: value, conversation_id: requestChatId, history: outgoingHistory, mode }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(typeof payload.error === "string" ? payload.error : "M.A.R.S. could not complete the request.");
      if (typeof payload.answer !== "string") throw new Error("The backend returned an unexpected response.");
      appendToChat(requestChatId, { role: "assistant", content: payload.answer });
      setApiStatus("connected");
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : "Could not reach M.A.R.S.";
      appendToChat(requestChatId, { role: "assistant", content: errorMessage });
      setApiStatus("disconnected");
    } finally {
      setSending(false);
    }
  }

  const recentChats = [...chats].sort((a, b) => b.updatedAt - a.updatedAt);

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
          <div className="connection"><span className={`connection-dot ${apiStatus}`} />{apiStatus === "checking" ? "Connecting…" : apiStatus === "connected" ? "Connected" : "Offline"}</div>
        </div>
      </aside>

      <VoiceDialog open={voicePanelOpen} onClose={() => setVoicePanelOpen(false)} status={voiceStatus} returnFocusRef={voiceTriggerRef} />
      <section className="chat-area">
        <header className="topbar">
          <div className="mobile-brand">
            <button className="history-toggle" onClick={() => setHistoryOpen(true)} aria-label="Open chat history">☰</button>
            <span className="brand-mark">M</span> M.A.R.S.
          </div>
          <div className="topbar-actions">
            <button
              ref={voiceTriggerRef}
              className={voiceStatus?.ready && voiceStatus.phone_number ? "call-button ready" : "call-button"}
              onClick={() => setVoicePanelOpen(true)}
              aria-haspopup="dialog"
            >
              <span className="call-button-icon"><PhoneIcon /></span>
              <span>Call</span>
            </button>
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
        </div>
      </section>
    </main>
  );
}
