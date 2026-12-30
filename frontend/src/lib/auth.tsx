import { useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, use, useEffect, useMemo, useState } from "react";
import { api, handleSignedOut, refreshSession, setSession } from "./api";
import type { Session, User } from "./types";

interface Auth {
  user: User | null;
  ready: boolean;
  signIn: (email: string, password: string) => Promise<User>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const cache = useQueryClient();

  useEffect(() => {
    handleSignedOut(() => {
      setUser(null);
      cache.clear();
    });
    refreshSession()
      .then((session) => setUser(session?.user ?? null))
      .catch(() => {})
      .finally(() => setReady(true));
  }, [cache]);

  const value = useMemo<Auth>(
    () => ({
      user,
      ready,
      async signIn(email, password) {
        const session = await api.post<Session>("/auth/login", { email, password });
        cache.clear();
        setSession(session);
        setUser(session.user);
        return session.user;
      },
      async signOut() {
        await api.post("/auth/logout");
        setSession(null);
        setUser(null);
        cache.clear();
      },
    }),
    [user, ready, cache],
  );
  return <AuthContext value={value}>{children}</AuthContext>;
}

export function useAuth(): Auth {
  const auth = use(AuthContext);
  if (!auth) throw new Error("useAuth needs an AuthProvider");
  return auth;
}

export function useUser(): User {
  const { user } = useAuth();
  if (!user) throw new Error("This page needs a signed-in user");
  return user;
}
