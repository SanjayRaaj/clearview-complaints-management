import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { ROLES, SUBJECT_RE, sameOrigin, type Role } from "@/lib/bff";

export const dynamic = "force-dynamic";

const COOKIE = "cv_session";

function backendUrl(): string | null {
  return process.env.BACKEND_URL ?? null;
}

/** DEMO sign-in: exchanges a chosen role for the backend's demo token. Not real authentication (DR-14). */
export async function POST(request: Request): Promise<NextResponse> {
  const url = new URL(request.url);
  if (!sameOrigin(request.headers.get("origin"), request.headers.get("host") ?? url.host)) {
    return NextResponse.json({ error: "Invalid request" }, { status: 403 });
  }
  const base = backendUrl();
  if (!base) return NextResponse.json({ error: "Service unavailable" }, { status: 503 });

  let subject = "";
  let role = "";
  try {
    const body: unknown = await request.json();
    if (typeof body === "object" && body !== null) {
      const b = body as Record<string, unknown>;
      subject = typeof b.subject === "string" ? b.subject : "";
      role = typeof b.role === "string" ? b.role : "";
    }
  } catch {
    return NextResponse.json({ error: "Invalid request" }, { status: 422 });
  }
  if (!SUBJECT_RE.test(subject) || !(ROLES as readonly string[]).includes(role)) {
    return NextResponse.json({ error: "Invalid request" }, { status: 422 });
  }

  let upstream: Response;
  try {
    upstream = await fetch(`${base}/auth/demo-token`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ subject, role: role as Role }),
      signal: AbortSignal.timeout(10_000),
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ error: "Service unavailable" }, { status: 503 });
  }
  if (!upstream.ok) return NextResponse.json({ error: "Sign-in failed" }, { status: 401 });

  const data = (await upstream.json()) as { access_token?: unknown; expires_in?: unknown };
  if (typeof data.access_token !== "string" || typeof data.expires_in !== "number") {
    return NextResponse.json({ error: "Sign-in failed" }, { status: 502 });
  }
  const jar = await cookies();
  jar.set(COOKIE, data.access_token, {
    httpOnly: true,
    sameSite: "strict",
    secure: process.env.COOKIE_SECURE === "true",
    path: "/",
    maxAge: data.expires_in,
  });
  return NextResponse.json({ ok: true, label: "DEMO" });
}

export async function DELETE(request: Request): Promise<NextResponse> {
  const url = new URL(request.url);
  if (!sameOrigin(request.headers.get("origin"), request.headers.get("host") ?? url.host)) {
    return NextResponse.json({ error: "Invalid request" }, { status: 403 });
  }
  const jar = await cookies();
  jar.delete(COOKIE);
  return NextResponse.json({ ok: true });
}
