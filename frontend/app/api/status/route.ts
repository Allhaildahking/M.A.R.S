import { NextResponse } from "next/server";

export const runtime = "nodejs";
export const maxDuration = 60;
export const dynamic = "force-dynamic";

export async function GET() {
  const configuredUrl = process.env.MARS_API_URL || process.env.MARS_BACKEND_INTERNAL_URL;
  if (!configuredUrl) {
    return NextResponse.json({ status: "unavailable", service: "mars-api" }, { status: 503, headers: { "Cache-Control": "no-store" } });
  }

  let healthUrl: URL;
  try {
    const base = new URL(configuredUrl);
    if (base.protocol !== "https:" || base.username || base.password) throw new Error("Invalid API URL");
    healthUrl = new URL("/health", base);
  } catch {
    return NextResponse.json({ status: "unavailable", service: "mars-api" }, { status: 503 });
  }

  try {
    const response = await fetch(healthUrl, {
      method: "GET",
      cache: "no-store",
      signal: AbortSignal.timeout(60_000),
    });
    if (!response.ok) throw new Error("API health check failed");
    const payload: unknown = await response.json();
    if (!payload || typeof payload !== "object" || (payload as { status?: unknown }).status !== "ok") {
      throw new Error("Unexpected API health response");
    }
    return NextResponse.json({ status: "ok", service: "mars-api" }, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ status: "unavailable", service: "mars-api" }, { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
