import { cookies } from "next/headers";
import { NextResponse, type NextRequest } from "next/server";

const PUBLIC = ["/login", "/api/session", "/_next", "/favicon.ico"];

/** Pages need a session cookie (the backend still verifies the token on every call). */
export async function middleware(request: NextRequest): Promise<NextResponse> {
  const { pathname } = request.nextUrl;
  if (PUBLIC.some((p) => pathname === p || pathname.startsWith(`${p}/`))) return NextResponse.next();
  if (pathname.startsWith("/api/")) return NextResponse.next(); // the proxy answers 401 itself
  const has = (await cookies()).get("cv_session")?.value;
  if (!has) return NextResponse.redirect(new URL("/login", request.url));
  return NextResponse.next();
}

export const config = { matcher: ["/((?!_next/static|_next/image).*)"] };
