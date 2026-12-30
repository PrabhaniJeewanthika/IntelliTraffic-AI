import type { Session } from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

// Kept in memory only: a script injected into the page cannot find it in storage.
let accessToken: string | null = null;
let onSignedOut: () => void = () => {};

export function setSession(session: Session | null) {
  accessToken = session?.access_token ?? null;
}

export function handleSignedOut(callback: () => void) {
  onSignedOut = callback;
}

let refreshing: Promise<Session | null> | null = null;

/** Get a new access token from the session cookie, or null when signed out. */
export function refreshSession(): Promise<Session | null> {
  const run = async (): Promise<Session | null> => {
    const reply = await fetch("/api/auth/refresh", { method: "POST" });
    if (reply.status === 401) {
      setSession(null);
      return null;
    }
    if (!reply.ok) throw await toError(reply);
    const session = (await reply.json()) as Session;
    setSession(session);
    return session;
  };
  // Each refresh token works once, so tabs must not refresh at the same time.
  refreshing ??= ("locks" in navigator
    ? navigator.locks.request("intellitraffic-refresh", run)
    : run()
  ).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function toError(reply: Response): Promise<ApiError> {
  try {
    const { error } = await reply.json();
    const fields = Object.fromEntries(
      (error.fields ?? []).map((f: { field: string; message: string }) => [f.field, f.message]),
    );
    return new ApiError(reply.status, error.message, fields);
  } catch {
    return new ApiError(reply.status, "The server is not responding. Try again in a moment.");
  }
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const isForm = body instanceof FormData;
  const attempt = () => {
    const headers: Record<string, string> = {};
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
    if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
    return fetch(`/api${path}`, {
      method,
      headers,
      body: isForm ? body : body === undefined ? undefined : JSON.stringify(body),
    });
  };
  let reply: Response;
  try {
    reply = await attempt();
    if (reply.status === 401 && accessToken) {
      if (await refreshSession()) reply = await attempt();
      else onSignedOut();
    }
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(0, "No connection to the server. Check your internet and try again.");
  }
  if (!reply.ok) throw await toError(reply);
  return reply;
}

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  const reply = await send(method, path, body);
  return reply.status === 204 ? (undefined as T) : ((await reply.json()) as T);
}

export const api = {
  get: <T>(path: string) => json<T>("GET", path),
  post: <T>(path: string, body?: unknown) => json<T>("POST", path, body),
  put: <T>(path: string, body: unknown) => json<T>("PUT", path, body),
  patch: <T>(path: string, body: unknown) => json<T>("PATCH", path, body),
  blob: async (path: string) => (await send("GET", path)).blob(),
};

export function query(params: Record<string, string | number | null | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text && `?${text}`;
}

export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}
