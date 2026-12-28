import { createHmac, randomBytes, timingSafeEqual } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";

export const runtime = "nodejs";
export const maxDuration = 290;

// Allow multi-step research to finish while keeping the request bounded.
const BACKEND_REQUEST_TIMEOUT_MS = 270_000;

type ChatHistoryMessage = {
  role: "user" | "assistant";
  content: string;
};

const SESSION_COOKIE = "mars_session";
const SESSION_MAX_AGE = 60 * 60 * 24 * 30;
const MAX_REQUEST_BODY_BYTES = 512_000;
const MAX_HISTORY_CHARS = 72_000;

function signSession(sessionId: string, secret: string): string {
  const expiresAt = Math.floor(Date.now() / 1000) + SESSION_MAX_AGE;
  const signedValue = `${sessionId}.${expiresAt}`;
  const signature = createHmac("sha256", secret).update(signedValue).digest("hex");
  return `${signedValue}.${signature}`;
}

function isValidSession(value: string | undefined, secret: string): value is string {
  if (!value || value.length > 180) return false;
  const [sessionId, expiryText, signature, extra] = value.split(".");
  if (extra !== undefined || !/^[a-f0-9]{64}$/.test(sessionId || "") ||
      !/^\d{10}$/.test(expiryText || "") || !/^[a-f0-9]{64}$/.test(signature || "")) {
    return false;
  }
  const expiresAt = Number(expiryText);
  const now = Math.floor(Date.now() / 1000);
  if (expiresAt <= now || expiresAt > now + SESSION_MAX_AGE + 60) return false;
  const signedValue = `${sessionId}.${expiryText}`;
  const expected = createHmac("sha256", secret).update(signedValue).digest();
  const supplied = Buffer.from(signature, "hex");
  return supplied.length === expected.length && timingSafeEqual(supplied, expected);
}

function isChatHistory(value: unknown): value is ChatHistoryMessage[] {
  return (
    Array.isArray(value) &&
    value.length <= 80 &&
    value.every(
      (item) =>
        typeof item === "object" &&
        item !== null &&
        ((item as { role?: unknown }).role === "user" ||
          (item as { role?: unknown }).role === "assistant") &&
        typeof (item as { content?: unknown }).content === "string" &&
        (item as { content: string }).content.length >= 1 &&
        (item as { content: string }).content.length <= 12000,
    )
  );
}

function boundHistory(history: ChatHistoryMessage[]): ChatHistoryMessage[] {
  const correctionPattern = /\b(?:no|actually|i meant|i said|i prefer|i want|keep it|please use|not (?:the|that|this|what)|that's wrong|you misunderstood|don't|do not|stop|instead|correction)\b/i;
  const correctionIndexes = history
    .map((item, index) => ({ item, index }))
    .filter(({ item }) => item.role === "user" && correctionPattern.test(item.content))
    .slice(-6)
    .map(({ index }) => index);
  const priority = new Set(correctionIndexes);
  const selected = new Set<number>(correctionIndexes);
  for (let index = Math.max(0, history.length - 72); index < history.length; index += 1) {
    selected.add(index);
  }
  const indexes = [...selected].sort((a, b) => a - b);
  let totalChars = indexes.reduce((sum, index) => sum + history[index].content.length, 0);
  while (totalChars > MAX_HISTORY_CHARS && indexes.length) {
    let removeAt = indexes.findIndex((index) => !priority.has(index));
    if (removeAt < 0) removeAt = 0;
    const [removedIndex] = indexes.splice(removeAt, 1);
    totalChars -= history[removedIndex].content.length;
  }
  return indexes.map((index) => history[index]);
}

function withSessionCookie(response: NextResponse, token: string, isNew: boolean): NextResponse {
  if (!isNew) return response;
  const secure = process.env.NODE_ENV === "production" ? "; Secure" : "";
  response.headers.append(
    "Set-Cookie",
    `${SESSION_COOKIE}=${token}; Path=/; Max-Age=${SESSION_MAX_AGE}; HttpOnly; SameSite=Strict${secure}`,
  );
  return response;
}

export async function POST(request: NextRequest) {
  const requestStarted = performance.now();
  const host = request.headers.get("host");
  const origin = request.headers.get("origin");
  if (!host || !origin) {
    return NextResponse.json({ error: "A same-origin request is required." }, { status: 403 });
  }
  try {
    if (new URL(origin).host.toLowerCase() !== host.toLowerCase()) {
      return NextResponse.json({ error: "Cross-origin requests are not allowed." }, { status: 403 });
    }
  } catch {
    return NextResponse.json({ error: "Invalid request origin." }, { status: 403 });
  }

  const contentLength = Number(request.headers.get("content-length") || "0");
  if (contentLength > MAX_REQUEST_BODY_BYTES) {
    return NextResponse.json({ error: "Request body is too large." }, { status: 413 });
  }

  let payload: unknown;
  const reader = request.body?.getReader();
  if (!reader) {
    return NextResponse.json({ error: "Request body is required." }, { status: 400 });
  }
  const chunks: Uint8Array[] = [];
  let bodyBytes = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bodyBytes += value.byteLength;
      if (bodyBytes > MAX_REQUEST_BODY_BYTES) {
        await reader.cancel();
        return NextResponse.json({ error: "Request body is too large." }, { status: 413 });
      }
      chunks.push(value);
    }
    payload = JSON.parse(new TextDecoder().decode(Buffer.concat(chunks)));
  } catch {
    return NextResponse.json({ error: "Request body must be valid JSON." }, { status: 400 });
  }

  if (
    typeof payload !== "object" ||
    payload === null ||
    typeof (payload as { message?: unknown }).message !== "string"
  ) {
    return NextResponse.json({ error: "A message is required." }, { status: 400 });
  }

  const message = (payload as { message: string }).message.trim();
  if (!message || message.length > 8000) {
    return NextResponse.json(
      { error: "Message must contain 1 to 8000 characters." },
      { status: 400 },
    );
  }

  const body = payload as {
    conversation_id?: unknown;
    mode?: unknown;
    history?: unknown;
  };
  const history = body.history ?? [];
  if (!isChatHistory(history)) {
    return NextResponse.json(
      { error: "Chat history must contain at most 80 valid user/assistant messages." },
      { status: 400 },
    );
  }

  const boundedHistory = boundHistory(history);
  // Route chat to the configured Render API. The Vercel internal service binding is a separate
  // backend deployment and can have different provider credentials/configuration.
  const apiUrl = process.env.MARS_API_URL;
  const apiToken = process.env.MARS_API_TOKEN;
  const sessionSecret = process.env.MARS_SESSION_SECRET;
  if (!apiUrl || !apiToken || !sessionSecret || sessionSecret.length < 32) {
    return NextResponse.json(
      { error: "MARS API or session security is not configured for this deployment." },
      { status: 503 },
    );
  }

  const existingToken = request.cookies.get(SESSION_COOKIE)?.value;
  const validExistingToken = isValidSession(existingToken, sessionSecret);
  const isNewSession = !validExistingToken;
  const sessionToken = validExistingToken
    ? existingToken
    : signSession(randomBytes(32).toString("hex"), sessionSecret);

  const mode = body.mode === "dev" ? "dev" : "standard";
  // Vercel overwrites this header at the edge; never trust a client-supplied
  // X-Real-IP or leftmost X-Forwarded-For value for abuse-control keys.
  const clientIp = request.headers.get("x-vercel-forwarded-for")?.trim() || "unknown";
  let upstream: Response;
  const upstreamStarted = performance.now();
  try {
    upstream = await fetch(new URL("/v1/chat", apiUrl), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${apiToken}`,
        "X-MARS-Session": sessionToken,
        "X-MARS-Client-IP": clientIp.slice(0, 128),
      },
      body: JSON.stringify({
        message,
        mode,
        conversation_id:
          typeof body.conversation_id === "string" ? body.conversation_id : null,
        history: boundedHistory,
      }),
      cache: "no-store",
      signal: AbortSignal.timeout(BACKEND_REQUEST_TIMEOUT_MS),
    });
  } catch (error) {
    const timedOut = error instanceof Error && error.name === "TimeoutError";
    return withSessionCookie(
      NextResponse.json(
        {
          error: timedOut
            ? "MARS is taking longer than expected. Try a narrower request."
            : "MARS backend could not be reached.",
        },
        { status: timedOut ? 504 : 502 },
      ),
      sessionToken,
      isNewSession,
    );
  }

  const upstreamMs = performance.now() - upstreamStarted;
  const responseBody = await upstream.json().catch(() => null);
  const totalMs = performance.now() - requestStarted;
  console.info("MARS chat timing", JSON.stringify({ upstream_ms: Math.round(upstreamMs), vercel_total_ms: Math.round(totalMs), upstream_status: upstream.status }));
  if (!upstream.ok) {
    const detail =
      typeof responseBody?.detail === "string"
        ? responseBody.detail
        : "MARS could not complete the request.";
    return withSessionCookie(
      NextResponse.json({ error: detail }, { status: upstream.status, headers: {
        ...(upstream.headers.get("retry-after")
          ? { "Retry-After": upstream.headers.get("retry-after")! }
          : {}),
      } }),
      sessionToken,
      isNewSession,
    );
  }

  const answer =
    typeof responseBody?.answer === "string" ? responseBody.answer : responseBody?.response;
  if (typeof answer !== "string") {
    return withSessionCookie(
      NextResponse.json(
        { error: "MARS backend returned an unexpected response." },
        { status: 502 },
      ),
      sessionToken,
      isNewSession,
    );
  }

  return withSessionCookie(
    NextResponse.json({
      answer,
      conversation_id: responseBody.conversation_id ?? null,
      provider: responseBody.provider ?? "unknown",
    }, { headers: { "Server-Timing": `upstream;dur=${upstreamMs.toFixed(1)}, vercel;dur=${totalMs.toFixed(1)}` } }),
    sessionToken,
    isNewSession,
  );
}
