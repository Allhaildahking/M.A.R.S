"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import "./voice-demo.css";

type Message = { role: "user" | "assistant"; content: string };
type VoiceStage = "idle" | "listening" | "thinking" | "speaking" | "error";
type RecognitionResult = { isFinal: boolean; 0: { transcript: string } };
type RecognitionEvent = { resultIndex: number; results: ArrayLike<RecognitionResult> };
type RecognitionErrorEvent = { error: string };
type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: RecognitionErrorEvent) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
};
type RecognitionWindow = Window & {
  SpeechRecognition?: new () => Recognition;
  webkitSpeechRecognition?: new () => Recognition;
};

const STORAGE_KEY = "mars.voice-demo.v1";
const MAX_MESSAGES = 80;

function newConversationId() {
  return "voice-" + (typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : Math.random().toString(36).slice(2) + Date.now().toString(36));
}

export default function VoiceDemoPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [conversationId, setConversationId] = useState("");
  const [stage, setStage] = useState<VoiceStage>("idle");
  const [interim, setInterim] = useState("");
  const [error, setError] = useState("");
  const [supported, setSupported] = useState(false);
  const [muted, setMuted] = useState(false);
  const recognitionRef = useRef<Recognition | null>(null);
  const finalTranscript = useRef("");
  const shouldSubmit = useRef(false);
  const messagesRef = useRef<Message[]>([]);
  const conversationIdRef = useRef("");
  const busyRef = useRef(false);

  useEffect(() => {
    const Speech = (window as RecognitionWindow).SpeechRecognition ||
      (window as RecognitionWindow).webkitSpeechRecognition;
    setSupported(Boolean(Speech));
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null") as
        { id?: string; messages?: Message[] } | null;
      const id = saved?.id && saved.id.length < 128 ? saved.id : newConversationId();
      const history = Array.isArray(saved?.messages)
        ? saved!.messages.filter((item) =>
            item && (item.role === "user" || item.role === "assistant") &&
            typeof item.content === "string").slice(-MAX_MESSAGES)
        : [];
      setConversationId(id);
      conversationIdRef.current = id;
      setMessages(history);
      messagesRef.current = history;
    } catch {
      const id = newConversationId();
      setConversationId(id);
      conversationIdRef.current = id;
    }
    return () => {
      recognitionRef.current?.abort();
      window.speechSynthesis?.cancel();
    };
  }, []);

  useEffect(() => {
    if (!conversationId) return;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({
        id: conversationId,
        messages: messages.slice(-MAX_MESSAGES),
      }));
    } catch {
      setError("This browser could not save the demo conversation locally.");
    }
  }, [conversationId, messages]);

  const append = useCallback((message: Message) => {
    const next = [...messagesRef.current, message].slice(-MAX_MESSAGES);
    messagesRef.current = next;
    setMessages(next);
  }, []);

  const submitPrompt = useCallback(async (raw: string) => {
    const text = raw.trim();
    if (!text || busyRef.current) return;
    busyRef.current = true;
    setError("");
    append({ role: "user", content: text });
    setInterim("");
    setStage("thinking");
    try {
      const prior = messagesRef.current.slice(0, -1);
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: text,
          conversation_id: conversationIdRef.current,
          history: prior.slice(-MAX_MESSAGES),
          mode: "standard",
        }),
      });
      const payload = await response.json();
      if (!response.ok || typeof payload.answer !== "string") {
        throw new Error(typeof payload.error === "string"
          ? payload.error : "M.A.R.S. couldn't complete that turn.");
      }
      append({ role: "assistant", content: payload.answer });
      if (!muted && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(payload.answer);
        utterance.rate = 1.02;
        utterance.pitch = 1;
        utterance.onstart = () => setStage("speaking");
        utterance.onend = () => setStage("idle");
        utterance.onerror = () => setStage("idle");
        window.speechSynthesis.speak(utterance);
      } else {
        setStage("idle");
      }
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : "The voice request failed.";
      setError(message);
      setStage("error");
    } finally {
      busyRef.current = false;
    }
  }, [append, muted]);

  const startListening = useCallback(() => {
    const Speech = (window as RecognitionWindow).SpeechRecognition ||
      (window as RecognitionWindow).webkitSpeechRecognition;
    if (!Speech) {
      setError("Speech recognition isn't available in this browser. Open the demo in Chrome or use the text fallback.");
      setStage("error");
      return;
    }
    window.speechSynthesis?.cancel();
    setError("");
    finalTranscript.current = "";
    shouldSubmit.current = true;
    let recognition = recognitionRef.current;
    if (!recognition) {
      recognition = new Speech();
      recognition.lang = "en-NG";
      recognition.interimResults = true;
      recognition.continuous = false;
      recognition.onresult = (event) => {
        let live = "";
        for (let index = event.resultIndex; index < event.results.length; index += 1) {
          const result = event.results[index];
          if (result.isFinal) finalTranscript.current += result[0].transcript + " ";
          else live += result[0].transcript;
        }
        setInterim(live || finalTranscript.current);
      };
      recognition.onerror = (event) => {
        shouldSubmit.current = false;
        setError(event.error === "not-allowed"
          ? "Microphone permission was blocked. Allow microphone access and try again."
          : "Microphone recognition stopped. Try again.");
        setStage("error");
      };
      recognition.onend = () => {
        setStage("idle");
        const completed = finalTranscript.current.trim();
        setInterim("");
        if (shouldSubmit.current && completed) void submitPrompt(completed);
        shouldSubmit.current = false;
      };
      recognitionRef.current = recognition;
    }
    try {
      recognition.start();
      setStage("listening");
    } catch {
      setError("The microphone is already active. Stop it before starting again.");
      setStage("error");
    }
  }, [submitPrompt]);

  const stopListening = () => {
    shouldSubmit.current = true;
    recognitionRef.current?.stop();
  };

  const interrupt = () => {
    window.speechSynthesis?.cancel();
    setStage("idle");
    startListening();
  };

  const reset = () => {
    recognitionRef.current?.abort();
    window.speechSynthesis?.cancel();
    const id = newConversationId();
    conversationIdRef.current = id;
    setConversationId(id);
    messagesRef.current = [];
    setMessages([]);
    setInterim("");
    setError("");
    setStage("idle");
    busyRef.current = false;
  };

  const stageLabel: Record<VoiceStage, string> = {
    idle: "Ready when you are",
    listening: "Listening to you",
    thinking: "M.A.R.S. is thinking",
    speaking: "M.A.R.S. is speaking",
    error: "Needs attention",
  };

  return (
    <main className="voice-demo">
      <header className="voice-topbar">
        <a className="voice-brand" href="/" aria-label="M.A.R.S. home">
          <span className="voice-brand-mark">M</span><span>M.A.R.S.</span>
        </a>
        <div className="voice-top-actions">
          <span className="demo-pill"><i /> JUDGE DEMO</span>
          <button className="reset-button" onClick={reset}>New session</button>
        </div>
      </header>

      <section className="voice-shell">
        <div className="voice-intro">
          <div className="eyebrow">VOICE INTERFACE / LIVE DEMO</div>
          <h1>Talk to your<br /><span>thinking partner.</span></h1>
          <p>Ask a question out loud. M.A.R.S. can research, compare information and shape a clear next step, using the same reasoning engine as the chat workspace.</p>
          <div className="capability-row">
            <span><b>01</b> Natural voice input</span>
            <span><b>02</b> Research tools</span>
            <span><b>03</b> Conversation continuity</span>
          </div>
        </div>

        <section className="voice-console" aria-label="Voice conversation">
          <div className="console-head">
            <div><span className="console-kicker">M.A.R.S. VOICE</span><strong>{stageLabel[stage]}</strong></div>
            <span className={"status-indicator " + stage}><i />{stage === "error" ? "Attention" : stage === "thinking" ? "Processing" : stage === "speaking" ? "Speaking" : stage === "listening" ? "Mic active" : "Standby"}</span>
          </div>

          <div className="voice-orb-wrap">
            <div className={"voice-orb " + stage}><span className="orb-core">M</span><i className="orb-ring ring-one" /><i className="orb-ring ring-two" /></div>
            <p className="voice-status-copy">{stage === "listening" ? "Go ahead. I'm listening." : stage === "thinking" ? "Working through your request…" : stage === "speaking" ? "You can interrupt me at any time." : "Tap the microphone and start speaking."}</p>
            {interim && <p className="live-transcript">{interim}</p>}
          </div>

          <div className="voice-controls">
            {stage === "listening" ? (
              <button className="mic-button active" onClick={stopListening} aria-label="Finish speaking"><span>■</span></button>
            ) : (
              <button className="mic-button" onClick={startListening} disabled={stage === "thinking"} aria-label="Start speaking"><span>⌁</span></button>
            )}
            <button className="interrupt-button" onClick={interrupt} disabled={stage === "thinking"}>Interrupt & speak</button>
            <button className="mute-button" onClick={() => { setMuted(!muted); window.speechSynthesis?.cancel(); }} aria-pressed={muted}>{muted ? "Sound off" : "Mute voice"}</button>
          </div>

          <div className="text-fallback">
            <span>Prefer typing?</span>
            <form onSubmit={(event) => {
              event.preventDefault();
              const form = event.currentTarget;
              const field = new FormData(form).get("message");
              if (typeof field === "string") {
                void submitPrompt(field);
                form.reset();
              }
            }}>
              <input name="message" maxLength={8000} placeholder="Ask M.A.R.S. anything…" aria-label="Type a message" />
              <button type="submit" disabled={stage === "thinking"} aria-label="Send message">↑</button>
            </form>
          </div>
        </section>

        <section className="transcript-panel">
          <div className="transcript-head"><div><span className="console-kicker">SESSION TRANSCRIPT</span><strong>Your conversation</strong></div><span>{messages.length} messages</span></div>
          <div className="transcript-list" aria-live="polite">
            {messages.length === 0 ? <div className="transcript-empty"><span>✳</span><p>Your conversation will appear here.</p><small>Try: “Compare two AI models for a small business.”</small></div> :
              messages.map((item, index) => <article className={"transcript-message " + item.role} key={index}>
                <span>{item.role === "user" ? "YOU" : "M.A.R.S."}</span><p>{item.content}</p>
              </article>)}
          </div>
        </section>

        <footer className="voice-footnote">
          <span>Private browser session · Transcript stays in this browser</span>
          <span>{supported ? "Browser speech ready" : "Speech recognition needs Chrome"}</span>
        </footer>
      </section>
      <div className="voice-disclaimer">
        M.A.R.S. can perform read-only research and draft plans. External actions, account changes and transactions are not executed without a separate approval workflow.
        {error && <p role="alert">{error}</p>}
      </div>
    </main>
  );
}
