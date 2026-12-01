import { describe, expect, it } from "vitest";

import { MAX_BODY_BYTES, isAllowed, roleFromToken, sameOrigin, timeoutMs } from "@/lib/bff";

const ID = "CMP-0001";
const UUID = "0b9f3a52-6f0e-4c1b-8d57-2f3a9c1e7d10";

describe("proxy allowlist", () => {
  it.each([
    ["GET", "/complaints"],
    ["GET", `/complaints/${ID}`],
    ["GET", `/runs/${UUID}/handoffs`],
    ["GET", "/audit/verify"],
    ["POST", `/cases/${ID}/decision`],
    ["POST", `/cases/${ID}/redress-override`],
    ["PUT", `/cases/${ID}/letter`],
    ["POST", "/runs/batch"],
  ])("allows %s %s", (method, path) => {
    expect(isAllowed(method, path)).toBe(true);
  });

  it.each([
    ["GET", "/auth/demo-token"],
    ["POST", "/auth/demo-token"],
    ["GET", "/healthz"],
    ["DELETE", `/complaints/${ID}`],
    ["PUT", `/cases/${ID}/decision`],
    ["GET", `/complaints/${ID}/../audit`],
    ["GET", "/complaints/CMP-1"],
    ["GET", "/complaints/CMP-00011"],
    ["GET", "/runs/not-a-uuid"],
    ["GET", "//evil.example/complaints"],
    ["GET", "/complaints/"],
    ["POST", "/complaints"],
    ["GET", "/docs"],
    ["GET", "/openapi.json"],
  ])("rejects %s %s", (method, path) => {
    expect(isAllowed(method, path)).toBe(false);
  });
});

describe("same-origin check", () => {
  it("accepts a matching origin", () => {
    expect(sameOrigin("http://127.0.0.1:3000", "127.0.0.1:3000")).toBe(true);
  });
  it("rejects a missing, foreign or malformed origin", () => {
    expect(sameOrigin(null, "127.0.0.1:3000")).toBe(false);
    expect(sameOrigin("http://evil.example", "127.0.0.1:3000")).toBe(false);
    expect(sameOrigin("not a url", "127.0.0.1:3000")).toBe(false);
    expect(sameOrigin("http://127.0.0.1:3000", null)).toBe(false);
  });
});

describe("limits", () => {
  it("gives only the batch call a long timeout", () => {
    expect(timeoutMs("/runs/batch")).toBeGreaterThan(timeoutMs("/complaints"));
  });
  it("caps request bodies", () => {
    expect(MAX_BODY_BYTES).toBe(65536);
  });
});

describe("role display", () => {
  const b64 = (o: object): string => Buffer.from(JSON.stringify(o)).toString("base64url");
  it("reads sub and role from a token body", () => {
    expect(roleFromToken(`x.${b64({ sub: "demo.user", role: "lead" })}.y`)).toBe("demo.user|lead");
  });
  it("returns null for junk", () => {
    expect(roleFromToken(undefined)).toBeNull();
    expect(roleFromToken("abc")).toBeNull();
    expect(roleFromToken("a.!!!.c")).toBeNull();
    expect(roleFromToken(`x.${b64({ sub: 1 })}.y`)).toBeNull();
  });
});
