"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import MarkdownText from "../components/markdown-text";
import Icon from "../components/icon";

type Mode = "standard" | "dev";
type Message = { role: "user" | "assistant"; content: string };
type ChatEntry = { id: string; title: string; messages: Message[]; updatedAt: number };
type ChatError = { kind: "503" | "429" | "network" | "other"; message: string; retryAt?: number; prompt: string };
type RecognitionResult = { isFinal: boolean; 0: { transcript: string } };
type RecognitionEvent = { resultIndex: number; results: ArrayLike<RecognitionResult> };
type RecognitionErrorEvent = { error: string };
type Recognition = {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: RecognitionErrorEvent) => void) | null;
  onend: (() => void) | null;
  start(): void; stop(): void; abort(): void;
};
type RecognitionWindow = Window & {
  SpeechRecognition?: new () => Recognition;
  webkitSpeechRecognition?: new () => Recognition;
};

const CHATS_STORAGE_KEY = "mars.chats.v2";
const CURRENT_CHAT_KEY = "mars.currentChatId.v2";
const LEGACY_CHAT_KEY = "mars.currentChat.v1";
const LEGACY_CONVERSATION_KEY = "mars.conversationId.v1";
const THEME_KEY = "mars.theme.v1";
const MAX_HISTORY_MESSAGES = 80;
const suggestions = ["Help me understand something", "Research an idea", "Think through a decision", "Work through a problem"];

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
  const correctionIndexes = messages.map((item, index) => ({ item, index }))
    .filter(({ item }) => item.role === "user" && correctionPattern.test(item.content))
    .slice(-6).map(({ index }) => index);
  const priority = new Set(correctionIndexes);
  const selected = new Set<number>(correctionIndexes);
  for (let index = Math.max(0, messages.length - 72); index < messages.length; index += 1) selected.add(index);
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
function retryDelay(value: string | null): number {
  if (!value) return 30;
  const seconds = Number(value);
  if (Number.isFinite(seconds)) return Math.max(1, Math.min(3600, Math.ceil(seconds)));
  const date = Date.parse(value);
  return Number.isFinite(date) ? Math.max(1, Math.min(3600, Math.ceil((date - Date.now()) / 1000))) : 30;
}
function toSpeechText(value: string): string {
  return value
    .replace(/```[\\s\\S]*?```/g, " Code block omitted. ")
    .replace(/\\[([^\\]]+)\\]\\(https?:\\/\\/[^)]+\\)/g, "$1")
    .replace(/`([^\`]+)`/g, "$1")
    .replace(/(^|\\n)\\s{0,3}#{1,6}\\s/g, " ")
    .replace(/[*_~>|]/g, " ")
    .replace(/\\s+/g, " ")
    .trim();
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
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [themeReady, setThemeReady] = useState(false);
  const [chatError, setChatError] = useState<ChatError | null>(null);
  const [retrySeconds, setRetrySeconds] = useState(0);
  const [voiceSupported, setVoiceSupported] = useState(false);
  const [speechSupported, setSpeechSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceReplies, setVoiceReplies] = useState(false);
  const [voiceTranscript, setVoiceTranscript] = useState("");
  const [voiceError, setVoiceError] = useState("");
  const [speaking, setSpeaking] = useState(false);
  const recognitionRef = useRef<Recognition | null>(null);
  const finalTranscriptRef = useRef("");
  const shouldSubmitVoiceRef = useRef(false);
  const composerRef = useRef<HTMLTextAreaElement>(null);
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
      if (Array.isArray(parsed)) restored = parsed.filter((item): item is ChatEntry =>
        item && typeof item.id === "string" && typeof item.title === "string" &&
        validMessages(item.messages) && typeof item.updatedAt === "number",
      ).slice(0, 100);
      selectedId = window.localStorage.getItem(CURRENT_CHAT_KEY) || "";
      if (!restored.length) {
        const legacyRaw = window.localStorage.getItem(LEGACY_CHAT_KEY);
        const legacy: unknown = legacyRaw ? JSON.parse(legacyRaw) : [];
        const initial = makeChat();
        if (validMessages(legacy) && legacy.length) { initial.messages = legacy; initial.title = titleFrom(legacy); }
        const oldId = window.localStorage.getItem(LEGACY_CONVERSATION_KEY);
        if (oldId && oldId.length <= 128) initial.id = oldId;
        restored = [initial]; selectedId = initial.id;
      }
     } catch {
      restored = [makeChat()]; selectedId = restored[0].id;
    }
    if (!restored.some((chat) => chat.id === selectedId)) selectedId = restored[0].id;
    const active = restored.find((chat) => chat.id === selectedId) || restored[0];
    setChats(restored); setCurrentChatId(active.id); setMessages(active.messages); setHistoryReady(true);
  }, []);

  useEffect(() => {
    try {
      const storedTheme = window.localStorage.getItem(THEME_KEY);
      const initialTheme = storedTheme === "light" || storedTheme === "dark"
        ? storedTheme
        : document.documentElement.dataset.theme === "light" ? "light" : "dark";
      document.documentElement.dataset.theme = initialTheme;
      setTheme(initialTheme);
    } catch {
      document.documentElement.dataset.theme = "dark";
    }
    setThemeReady(true);
  }, []);

  useEffect(() => {
    if (!themeReady) return;
    document.documentElement.dataset.theme = theme;
    try { window.localStorage.setItem(THEME_KEY, theme); } catch { /* storage is optional */ }
  }, [theme, themeReady]);

  useEffect(() => {
    if (!historyReady) return;
    try {
      window.localStorage.setItem(CHATS_STORAGE_KEY, JSON.stringify(chats.slice(0, 100)));
      window.localStorage.setItem(CURRENT_CHAT_KEY, currentChatId);
      window.localStorage.setItem(LEGACY_CHAT_KEY, JSON.stringify(messages.slice(-200)));
      window.localStorage.setItem(LEGACY_CONVERSATION_KEY, currentChatId);
    } catch { /* local history is best-effort */ }
  }, [chats, currentChatId, messages, historyReady]);

  useEffect(() => {
    if (!historyReady || !currentChatId) return;
    setChats((current) => current.map((chat) => chat.id === currentChatId
      ? { ...chat, messages, title: titleFrom(messages), updatedAt: Date.now() } : chat));
  }, [messages, currentChatId, historyReady]);

  useEffect(() => {
    let active = true;
    fetch("/api/status", { cache: "no-store" }).then((response) => {
      if (!response.ok) throw new Error("API unavailable");
      return response.json();
    }).then((payload) => { if (active) setApiStatus(payload.status === "ok" ? "connected" : "disconnected"); })
      .catch(() => { if (active) setApiStatus("disconnected"); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const container = conversationRef.current;
    if (container && stickToBottom.current) container.scrollTop = container.scrollHeight;
  }, [messages, sending, currentChatId, chatError]);

  useEffect(() => {
    if (!chatError?.retryAt) { setRetrySeconds(0); return; }
    const update = () => setRetrySeconds(Math.max(0, Math.ceil((chatError.retryAt! - Date.now()) / 1000)));
    update();
    const timer = window.setInterval(update, 250);
    return () => window.clearInterval(timer);
  }, [chatError]);

  useEffect(() => {
    const voiceWindow = window as RecognitionWindow;
    setVoiceSupported(Boolean(voiceWindow.SpeechRecognition || voiceWindow.webkitSpeechRecognition));
    setSpeechSupported("speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined");
    return () => {
      recognitionRef.current?.abort();
      window.speechSynthesis?.cancel();
    };
  }, []);

  function newChat() {
    cancelVoice();
    const next = makeChat();
    setChats((current) => [next, ...current].slice(0, 100));
    setCurrentChatId(next.id); setMessages([]); setPrompt(""); setChatError(null); setVoiceError("");
    setHistoryOpen(false); stickToBottom.current = true;
    window.localStorage.setItem(CURRENT_CHAT_KEY, next.id);
    requestAnimationFrame(() => composerRef.current?.focus());
  }
  function openChat(chat: ChatEntry) {
    cancelVoice();
    setCurrentChatId(chat.id); setMessages(chat.messages); setPrompt(""); setChatError(null); setVoiceError("");
    setHistoryOpen(false); stickToBottom.current = true;
    window.localStorage.setItem(CURRENT_CHAT_KEY, chat.id);
  }
  function deleteChat(chatId: string) {
    const remaining = chats.filter((chat) => chat.id !== chatId);
    if (chatId === currentChatId) {
      cancelVoice();
      const next = remaining[0] || makeChat();
      setChats(remaining.length ? remaining : [next]); setCurrentChatId(next.id); setMessages(next.messages);
      setPrompt(""); setChatError(null); setVoiceError(""); window.localStorage.setItem(CURRENT_CHAT_KEY, next.id);
    } else setChats(remaining);
  }
  function appendToChat(chatId: string, item: Message) {
    setChats((current) => current.map((chat) => chat.id === chatId
      ? { ...chat, messages: [...chat.messages, item], title: titleFrom([...chat.messages, item]), updatedAt: Date.now() } : chat));
    if (activeChatIdRef.current === chatId) setMessages((current) => [...current, item]);
  }

  async function sendPrompt(event?: FormEvent<HTMLFormElement>, suggested?: string, retrying = false, fromVoice = false) {
    event?.preventDefault();
    const value = (suggested ?? prompt).trim();
    if (!value || sending || !currentChatId || (chatError?.kind === "429" && retrySeconds > 0 && !retrying)) return;
    if (!fromVoice && recognitionRef.current) {
      shouldSubmitVoiceRef.current = false;
      recognitionRef.current.abort();
      recognitionRef.current = null;
      setListening(false);
      setVoiceTranscript("");
    }
    if ("speechSynthesis" in window && window.speechSynthesis.speaking) {
      window.speechSynthesis.cancel();
      setSpeaking(false);
    }
    const requestChatId = currentChatId;
    const correctionPattern = /\b(?:no|actually|i meant|i said|i prefer|i want|keep it|please use|not (?:the|that|this|what)|that's wrong|you misunderstood|don't|do not|stop|instead|correction)\b/i;
    const olderCorrections = messages.filter((item) => item.role === "user" && correctionPattern.test(item.content)).slice(-8);
    const selectedHistory = new Set<Message>();
    const outgoingHistory = boundHistory([...olderCorrections, ...messages.slice(-MAX_HISTORY_MESSAGES + 8)]
      .filter((item) => { if (selectedHistory.has(item)) return false; selectedHistory.add(item); return true; })
      .map((item) => ({ ...item, content: item.content.slice(-12000) })));
    stickToBottom.current = true;
    setPrompt(""); setChatError(null); setVoiceError("");
    if (!retrying) appendToChat(requestChatId, { role: "user", content: value });
    setSending(true);
    if (composerRef.current) composerRef.current.style.height = "auto";
    try {
      const response = await fetch("/api/chat", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: value, conversation_id: requestChatId, history: outgoingHistory, mode }),
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        if (response.status === 503) {
          setChatError({ kind: "503", message: "M.A.R.S. is busy right now. Please try again.", prompt: value });
        } else if (response.status === 429) {
          const delay = retryDelay(response.headers.get("Retry-After"));
          setChatError({ kind: "429", message: "Chat rate limit reached. Please wait before sending another message.", retryAt: Date.now() + delay * 1000, prompt: value });
        } else if (response.status === 502) {
          setChatError({ kind: "network", message: "M.A.R.S. couldn't reach the service. Check your connection and try again.", prompt: value });
        } else {
          setChatError({ kind: "other", message: typeof payload?.error === "string" ? payload.error : "M.A.R.S. couldn't complete that request.", prompt: value });
        }
          if (response.status === 502) setApiStatus("disconnected");
        return;
      }
      if (typeof payload?.answer !== "string") {
        setChatError({ kind: "network", message: "M.A.R.S. returned an unreadable response. Please try again.", prompt: value });
        return;
      }
      appendToChat(requestChatId, { role: "assistant", content: payload.answer });
      if (voiceReplies && activeChatIdRef.current === requestChatId && speechSupported && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(toSpeechText(payload.answer));
        utterance.lang = navigator.language || "en-US";
        utterance.rate = 1.02;
        utterance.onstart = () => setSpeaking(true);
        utterance.onend = () => setSpeaking(false);
        utterance.onerror = () => setSpeaking(false);
        window.speechSynthesis.speak(utterance);
      }
      setApiStatus("connected");
    } catch {
      setChatError({ kind: "network", message: "Connection lost. Check your internet and try again.", prompt: value });
      setApiStatus("disconnected");
    } finally { setSending(false); }
  }

  function startListening() {
    const voiceWindow = window as RecognitionWindow;
    const Speech = voiceWindow.SpeechRecognition || voiceWindow.webkitSpeechRecognition;
    if (!Speech) {
      setVoiceError("Voice input isn't supported in this browser. Try Chrome or Edge, or type your message.");
      return;
    }
    window.speechSynthesis?.cancel();
    setSpeaking(false);
    setVoiceError("");
    finalTranscriptRef.current = "";
    shouldSubmitVoiceRef.current = true;
    const recognition = new Speech();
    recognition.lang = "en-NG";
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.onresult = (event) => {
      let interim = "";
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index];
        if (result.isFinal) finalTranscriptRef.current += result[0].transcript + " ";
        else interim += result[0].transcript;
      }
      setVoiceTranscript((finalTranscriptRef.current + interim).trim());
    };
    recognition.onerror = (event) => {
      shouldSubmitVoiceRef.current = false;
      setListening(false);
      setVoiceTranscript("");
      setVoiceError(event.error === "not-allowed"
        ? "Microphone access was blocked. Allow microphone access and try again."
        : "Voice recognition stopped. Please try again.");
    };
    recognition.onend = () => {
      setListening(false);
      const transcript = finalTranscriptRef.current.trim();
      setVoiceTranscript("");
      if (shouldSubmitVoiceRef.current && transcript) void sendPrompt(undefined, transcript, false, true);
      else if (shouldSubmitVoiceRef.current) setVoiceError("I didn't catch that. Try again or type your message.");
      shouldSubmitVoiceRef.current = false;
      recognitionRef.current = null;
    };
    recognitionRef.current = recognition;
    try {
      recognition.start();
      setListening(true);
    } catch {
      shouldSubmitVoiceRef.current = false;
      recognitionRef.current = null;
      setListening(false);
      setVoiceError("The microphone couldn't start. Check browser permissions and try again.");
    }
  }

  function stopListening() {
    shouldSubmitVoiceRef.current = true;
    recognitionRef.current?.stop();
  }

  function cancelVoice() {
    shouldSubmitVoiceRef.current = false;
    recognitionRef.current?.abort();
    recognitionRef.current = null;
    window.speechSynthesis?.cancel();
    setListening(false);
    setSpeaking(false);
    setVoiceTranscript("");
  }

  const recentChats = [...chats].sort((a, b) => b.updatedAt - a.updatedAt);
  const modeDescription = mode === "standard"
    ? "Clear, approachable answers with useful context."
    : "Technical depth for code, architecture, debugging and trade-offs.";
  const modeSuggestions = mode === "standard" ? suggestions : [
    "Help me debug an error", "Review a software architecture",
    "Explain a technical concept", "Compare implementation approaches",
  ];

  return (
    <main className="mars-app" data-theme={theme} data-mode={mode}>
      {historyOpen && <button className="sidebar-scrim" aria-label="Close history" onClick={() => setHistoryOpen(false)} />}
      <aside className={historyOpen ? "sidebar mobile-open" : "sidebar"}>
        <button className="brand" onClick={newChat} aria-label="M.A.R.S. new chat">
          <span className="brand-mark">M</span><span>M.A.R.S.</span>
        </button>
        <button className="new-chat" onClick={newChat}><span aria-hidden="true"><Icon name="plus" /></span> New chat</button>
        <div className="sidebar-section-head"><div className="sidebar-label">YOUR CHATS</div><span className="history-count">{chats.length}</span></div>
        <div className="history-list">
          {recentChats.length ? recentChats.map((chat) => (
            <div className={chat.id === currentChatId ? "history-item active" : "history-item"} key={chat.id}>
              <button className="history-open" onClick={() => openChat(chat)} title={chat.title}>
                <span className="history-icon"><Icon name="clock" /></span><span className="history-title">{chat.title}</span>
              </button>
              <button className="history-delete" onClick={() => deleteChat(chat.id)} aria-label={"Delete " + chat.title} title="Delete chat"><Icon name="trash" /></button>
            </div>
          )) : <p className="sidebar-empty">Your conversations will appear here.</p>}
        </div>
        <div className="sidebar-bottom">
          <div className="region-note"><span className="region-dot" /> A workspace for thinking and research</div>
          <div className="connection"><span className={`connection-dot ${apiStatus}`} />{apiStatus === "checking" ? "Checking connection…" : apiStatus === "connected" ? "API reachable" : "API unavailable"}</div>
        </div>
      </aside>

      <section className="chat-area">
        <header className="topbar">
          <div className="mobile-brand">
            <button className="history-toggle" onClick={() => setHistoryOpen(true)} aria-label="Open chat history"><Icon name="menu" /></button>
            <span className="brand-mark">M</span><span>M.A.R.S.</span>
          </div>
          <div className="topbar-actions">
            <button className="top-new-chat" onClick={newChat}><span aria-hidden="true"><Icon name="plus" /></span><span>New chat</span></button>
            <div className="mode-picker" role="group" aria-label="Choose response mode">
              <button className={mode === "standard" ? "mode-option selected" : "mode-option"} aria-pressed={mode === "standard"} onClick={() => setMode("standard")}>Standard</button>
              <button className={mode === "dev" ? "mode-option selected" : "mode-option"} aria-pressed={mode === "dev"} onClick={() => setMode("dev")}>Dev</button>
            </div>
            <button className="theme-toggle" onClick={() => {
              const next = theme === "dark" ? "light" : "dark";
              document.documentElement.dataset.theme = next;
              setTheme(next);
            }} aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"} title="Change appearance"><span aria-hidden="true"><Icon name={theme === "dark" ? "sun" : "moon"} /></span></button>
          </div>
        </header>
        <div className={`mode-context ${mode}`} aria-live="polite">
          <span className="mode-context-label">{mode === "standard" ? "STANDARD MODE" : "DEV MODE"}</span>
          <span>{modeDescription}</span>
        </div>

        <div ref={conversationRef} className={messages.length ? "conversation has-messages" : "conversation"} onScroll={(event) => {
          const element = event.currentTarget;
          stickToBottom.current = element.scrollHeight - element.scrollTop - element.clientHeight < 100;
        }}>
          {messages.length === 0 ? (
            <div className="welcome">
              <div className="welcome-mark">M</div>
              <p className="eyebrow">{mode === "standard" ? "YOUR THINKING SPACE" : "TECHNICAL WORKSPACE"}</p>
              <h1>{mode === "standard" ? "What’s on your mind?" : "What are you building?"}</h1>
              <p>{mode === "standard"
                ? "Ask a question, explore an idea, or work through something that matters."
                : "Bring a bug, code question or architecture decision. Get a more technical answer with implementation detail."}</p>
              <div className="suggestions">{modeSuggestions.map((item) => <button key={item} onClick={() => sendPrompt(undefined, item)}>{item}<span aria-hidden="true"><Icon name="arrow-up-right" /></span></button>)}</div>
            </div>
          ) : (
            <div className="message-list">
              {messages.map((message, index) => (
                <article className={`message ${message.role}`} key={`${currentChatId}-${index}`}>
                  {message.role === "assistant" && <div className="assistant-mark">M</div>}
                  <div className="message-content">
                    {message.role === "user" && <span className="message-label">You</span>}
                    {message.role === "assistant" ? <MarkdownText content={message.content} /> : <p className="user-text">{message.content}</p>}
                  </div>
                </article>
              ))}
              {sending && <article className="message assistant" role="status" aria-label="M.A.R.S. is thinking"><div className="assistant-mark">M</div><div className="message-content"><p className="thinking">Thinking<span>.</span><span>.</span><span>.</span></p></div></article>}
            </div>
          )}
          {chatError && (
            <div className={`chat-error ${chatError.kind}`} data-kind={chatError.kind} role="alert" data-testid="chat-error">
              <div><strong>{chatError.kind === "503" ? "Service busy" : chatError.kind === "429" ? "Please slow down" : chatError.kind === "network" ? "Connection problem" : "Couldn't send message"}</strong><p>{chatError.message}</p>
                {chatError.kind === "429" && retrySeconds > 0 && <p className="retry-countdown" data-testid="retry-countdown">Try again in {retrySeconds}s</p>}
              </div>
              <button className="retry-button" onClick={() => sendPrompt(undefined, chatError.prompt, true)} disabled={sending || (chatError.kind === "429" && retrySeconds > 0)}>{chatError.kind === "429" && retrySeconds > 0 ? "Wait" : "Retry"}</button>
            </div>
          )}
        </div>

        <div className="composer-wrap">
          <form className="composer" onSubmit={sendPrompt}>
            <label className="sr-only" htmlFor="mars-composer">Message M.A.R.S.</label>
            <textarea ref={composerRef} id="mars-composer" value={prompt} onChange={(event) => {
              setPrompt(event.target.value); event.currentTarget.style.height = "auto";
              event.currentTarget.style.height = Math.min(event.currentTarget.scrollHeight, 180) + "px";
            }} placeholder={mode === "standard" ? "Message M.A.R.S." : "Ask a technical question…"} rows={1} onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); }
            }} />
            {voiceTranscript && <p className="voice-transcript" aria-live="polite">{voiceTranscript}</p>}
            {voiceError && <p className="voice-error" role="alert">{voiceError}</p>}
            <div className="composer-footer">
              <span className="composer-hint">{mode === "standard" ? "Standard · clear answers" : "Dev · technical depth"} · Enter to send</span>
              <div className="composer-actions">
                <button className={voiceReplies ? "voice-replies active" : "voice-replies"} type="button" aria-label={voiceReplies ? "Disable spoken replies" : "Enable spoken replies"} aria-pressed={voiceReplies} disabled={!speechSupported} onClick={() => {
                  if (voiceReplies) { window.speechSynthesis?.cancel(); setSpeaking(false); }
                  setVoiceReplies(!voiceReplies);
                }} title={voiceReplies ? "Turn spoken replies off" : "Read assistant replies aloud"}><Icon name={speaking ? "pause" : "volume"} /><span>{speaking ? "Speaking" : voiceReplies ? "Read on" : "Read"}</span></button>
                <button className={listening ? "voice-input active" : "voice-input"} type="button" aria-label={listening ? "Finish voice input" : "Start voice input"} title={voiceSupported ? "Speak a message" : "Voice input works in supported Chrome or Edge browsers"} disabled={!voiceSupported || sending} onClick={() => listening ? stopListening() : startListening()}><Icon name={listening ? "stop" : "mic"} /></button>
                {listening && <button className="voice-cancel" type="button" onClick={cancelVoice} aria-label="Cancel voice input"><Icon name="x" /></button>}
                <button className="send-button" type="submit" aria-label="Send message" disabled={!prompt.trim() || sending || (chatError?.kind === "429" && retrySeconds > 0)}>{sending ? <span className="send-loading">…</span> : <Icon name="arrow-up" />}</button>
              </div>
            </div>
          </form>
          {!voiceSupported && <p className="voice-support-note">Voice input works in supported Chrome or Edge browsers.</p>}
          {voiceSupported && !speechSupported && <p className="voice-support-note">Spoken replies aren't supported in this browser.</p>}
          <p className="disclaimer">M.A.R.S. can make mistakes. Check important information.</p>
        </div>
      </section>
    </main>
  );
}
