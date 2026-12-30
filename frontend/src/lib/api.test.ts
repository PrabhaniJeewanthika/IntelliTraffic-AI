import { beforeEach, expect, test, vi } from "vitest";
import { ApiError, api, handleSignedOut, query, setSession } from "./api";
import type { Session } from "./types";

const session = (token: string) => ({ access_token: token }) as Session;
const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

beforeEach(() => {
  vi.stubGlobal("navigator", {});
  setSession(session("old"));
});

test("an expired token is refreshed once for parallel requests", async () => {
  let refreshes = 0;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (url === "/api/auth/refresh") {
      refreshes += 1;
      return reply(200, session("new"));
    }
    const { Authorization } = init.headers as Record<string, string>;
    return Authorization === "Bearer new" ? reply(200, { url }) : reply(401, {});
  });
  const results = await Promise.all([api.get("/a"), api.get("/b"), api.get("/c")]);
  expect(results).toEqual([{ url: "/api/a" }, { url: "/api/b" }, { url: "/api/c" }]);
  expect(refreshes).toBe(1);
});

test("an ended session signs the user out", async () => {
  const signedOut = vi.fn();
  handleSignedOut(signedOut);
  vi.stubGlobal("fetch", async () => reply(401, { error: { message: "Sign in to continue." } }));
  await expect(api.get("/a")).rejects.toThrow("Sign in to continue.");
  expect(signedOut).toHaveBeenCalledOnce();
});

test("field errors are kept", async () => {
  const error = { message: "Check", fields: [{ field: "email", message: "Not valid" }] };
  vi.stubGlobal("fetch", async () => reply(422, { error }));
  const caught: unknown = await api.post("/a", {}).catch((e: unknown) => e);
  expect(caught).toBeInstanceOf(ApiError);
  expect((caught as ApiError).fields).toEqual({ email: "Not valid" });
});

test("a lost connection has a clear message", async () => {
  vi.stubGlobal("fetch", async () => {
    throw new TypeError("Failed to fetch");
  });
  await expect(api.get("/a")).rejects.toThrow("No connection to the server");
});

test("empty filters are left out of the address", () => {
  expect(query({ a: 1, b: "", c: null, d: "x y" })).toBe("?a=1&d=x+y");
  expect(query({ a: undefined })).toBe("");
});
