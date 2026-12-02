import { NextRequest, NextResponse } from "next/server";

export const runtime = "nodejs";

type ChatHistoryMessage = {
  role: "user" | "assistant";
  content: string;
};

function isChatHistory(value: unknown): value is ChatHistoryMessage[] {
  return (
    Array.isArray(value) &&
    value.length <= 24 &&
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

export async function POST(request: NextRequest) {
  let payload: unknown;

  try {
    payload = await request.json();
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
      { error: "Chat history must contain at most 24 valid user/assistant messages." },
      { status: 400 },
    );
  }

  const apiUrl = process.env.MARS_BACKEND_INTERNAL_URL || process.env.MARS_API_URL;
  const apiToken = process.env.MARS_API_TOKEN;

  if (!apiUrl || !apiToken) {
    return NextResponse.json(
      { error: "MARS API is not configured for this deployment." },
      { status: 503 },
    );
  }

  const mode = body.mode === "dev" ? "dev" : "standard";
  let upstream: Response;
  try {
    upstream = await fetch(new URL("/v1/chat", apiUrl), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${apiToken}`,
      },
      body: JSON.stringify({
        message,
        mode,
        conversation_id:
          typeof body.conversation_id === "string" ? body.conversation_id : null,
        history,
      }),
      cache: "no-store",
    });
  } catch {
    return NextResponse.json(
      { error: "MARS backend could not be reached." },
      { status: 502 },
    );
  }

  const responseBody = await upstream.json().catch(() => null);
  if (!upstream.ok) {
    const detail =
      typeof responseBody?.detail === "string"
        ? responseBody.detail
        : "MARS could not complete the request.";
    return NextResponse.json({ error: detail }, { status: upstream.status });
  }

  const answer =
    typeof responseBody?.answer === "string" ? responseBody.answer : responseBody?.response;
  if (typeof answer !== "string") {
    return NextResponse.json(
      { error: "MARS backend returned an unexpected response." },
      { status: 502 },
    );
  }

  return NextResponse.json({
    answer,
    conversation_id: responseBody.conversation_id ?? null,
    provider: responseBody.provider ?? "unknown",
  });
}
