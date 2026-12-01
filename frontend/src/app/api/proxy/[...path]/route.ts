import { cookies } from "next/headers";
import { NextResponse, type NextRequest } from "next/server";

import { MAX_BODY_BYTES, MAX_QUERY_CHARS, isAllowed, sameOrigin, timeoutMs } from "@/lib/bff";

export const dynamic = "force-dynamic";

const COOKIE = "cv_session";
const generic = (status: number, message: string): NextResponse =>
  NextResponse.json({ error: message }, { status });

async function forward(request: NextRequest, segments: string[]): Promise<NextResponse> {
  const method = request.method;
  const path = "/" + segments.join("/");
  if (!isAllowed(method, path)) return generic(404, "Not found");

  const base = process.env.BACKEND_URL;
  if (!base) return generic(503, "Service unavailable");

  if (method !== "GET") {
    if (!sameOrigin(request.headers.get("origin"), request.headers.get("host"))) {
      return generic(403, "Invalid request");
    }
  }
  const search = request.nextUrl.search;
  if (search.length > MAX_QUERY_CHARS) return generic(414, "Invalid request");

  const token = (await cookies()).get(COOKIE)?.value;
  if (!token) return generic(401, "Unauthorised");

  const headers: Record<string, string> = { authorization: `Bearer ${token}`, accept: "application/json" };
  let body: string | undefined;
  if (method !== "GET") {
    body = await request.text();
    if (body.length > MAX_BODY_BYTES) return generic(413, "Invalid request");
    headers["content-type"] = "application/json";
  }

  let upstream: Response;
  try {
    upstream = await fetch(`${base}${path}${search}`, {
      method,
      headers,
      body,
      signal: AbortSignal.timeout(timeoutMs(path)),
      cache: "no-store",
    });
  } catch {
    return generic(504, "Service unavailable");
  }
  if (upstream.status === 401) (await cookies()).delete(COOKIE);

  const text = await upstream.text();
  return new NextResponse(text, {
    status: upstream.status,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}

type Ctx = { params: Promise<{ path: string[] }> };

export async function GET(request: NextRequest, ctx: Ctx): Promise<NextResponse> {
  return forward(request, (await ctx.params).path);
}
export async function POST(request: NextRequest, ctx: Ctx): Promise<NextResponse> {
  return forward(request, (await ctx.params).path);
}
export async function PUT(request: NextRequest, ctx: Ctx): Promise<NextResponse> {
  return forward(request, (await ctx.params).path);
}
