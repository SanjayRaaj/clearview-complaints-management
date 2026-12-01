/**
 * Pure helpers for the server-side proxy (BFF). The browser never sees the API token: it lives in an
 * httpOnly cookie and is attached here. Only an explicit allowlist of backend routes is reachable.
 */

const CASE = "CMP-\\d{4}";
const UUID = "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}";

type Method = "GET" | "POST" | "PUT";

const ALLOWED: ReadonlyArray<readonly [Method, RegExp]> = [
  ["GET", /^\/complaints$/],
  ["GET", new RegExp(`^/complaints/${CASE}$`)],
  ["GET", new RegExp(`^/complaints/${CASE}/runs$`)],
  ["GET", new RegExp(`^/runs/${UUID}$`)],
  ["GET", new RegExp(`^/runs/${UUID}/handoffs$`)],
  ["GET", new RegExp(`^/runs/${UUID}/mcp-calls$`)],
  ["GET", /^\/audit$/],
  ["GET", /^\/audit\/verify$/],
  ["GET", new RegExp(`^/cases/${CASE}/review$`)],
  ["GET", /^\/exceptions$/],
  ["GET", /^\/alerts$/],
  ["GET", /^\/kpis$/],
  ["GET", /^\/monitor\/agents$/],
  ["POST", new RegExp(`^/complaints/${CASE}/runs$`)],
  ["POST", /^\/runs\/batch$/],
  ["POST", new RegExp(`^/cases/${CASE}/decision$`)],
  ["POST", new RegExp(`^/cases/${CASE}/redress-override$`)],
  ["POST", new RegExp(`^/cases/${CASE}/acknowledge-reasons$`)],
  ["POST", new RegExp(`^/exceptions/${UUID}/return-to-review$`)],
  ["POST", new RegExp(`^/alerts/${UUID}/acknowledge$`)],
  ["PUT", new RegExp(`^/cases/${CASE}/letter$`)],
];

export const MAX_BODY_BYTES = 64 * 1024;
export const MAX_QUERY_CHARS = 512;

export function isAllowed(method: string, path: string): boolean {
  return ALLOWED.some(([m, re]) => m === method && re.test(path));
}

/** Longer budget only for the batch trigger; everything else is a short interactive call. */
export function timeoutMs(path: string): number {
  return path === "/runs/batch" ? 120_000 : 20_000;
}

/**
 * CSRF defence for state-changing calls, on top of the SameSite=Strict cookie: the Origin header must be
 * present and name the same host the request was addressed to.
 */
export function sameOrigin(origin: string | null, host: string | null): boolean {
  if (!origin || !host) return false;
  try {
    return new URL(origin).host === host;
  } catch {
    return false;
  }
}

/** Display-only decode of the role claim. The backend verifies the token on every request. */
export function roleFromToken(token: string | undefined): string | null {
  if (!token) return null;
  const part = token.split(".")[1];
  if (!part) return null;
  try {
    const json = Buffer.from(part.replace(/-/g, "+").replace(/_/g, "/"), "base64").toString("utf8");
    const claims: unknown = JSON.parse(json);
    if (typeof claims === "object" && claims !== null) {
      const { role, sub } = claims as Record<string, unknown>;
      if (typeof role === "string" && typeof sub === "string") return `${sub}|${role}`;
    }
  } catch {
    return null;
  }
  return null;
}

export const ROLES = ["analyst", "lead", "manager", "supervisor"] as const;
export type Role = (typeof ROLES)[number];
export const SUBJECT_RE = /^[a-z0-9][a-z0-9._-]{2,39}$/;
