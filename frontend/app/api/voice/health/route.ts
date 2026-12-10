import { NextResponse } from "next/server";

export const runtime = "nodejs";

export async function GET() {
  const apiUrl = process.env.MARS_BACKEND_INTERNAL_URL || process.env.MARS_API_URL;
  if (!apiUrl) return NextResponse.json({ ready: false, error: "API unavailable" }, { status: 503 });
  try {
    const response = await fetch(new URL("/voice/health", apiUrl), { cache: "no-store" });
    const body = await response.json().catch(() => null);
    if (!response.ok || !body) return NextResponse.json({ ready: false }, { status: 503 });
    return NextResponse.json(body, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ ready: false }, { status: 503 });
  }
}
