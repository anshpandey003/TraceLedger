"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { apiGet, apiPost } from "@/lib/api/client";
import {
  clearAccessToken,
  getAccessToken,
  setAccessToken,
} from "@/lib/auth/session";

type User = {
  id: string;
  email: string;
  is_active: boolean;
};

type AuthContextValue = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    async function synchronizeSession() {
      if (!getAccessToken()) {
        setUser(null);
        setLoading(false);
        return;
      }

      setLoading(true);

      try {
        const currentUser = await apiGet<User>("/auth/me");
        if (!cancelled) setUser(currentUser);
      } catch {
        clearAccessToken();
        if (!cancelled) setUser(null);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    function handleStorage(event: StorageEvent) {
      if (event.key === "traceledger_access_token") {
        void synchronizeSession();
      }
    }

    window.addEventListener("storage", handleStorage);

    return () => {
      cancelled = true;
      window.removeEventListener("storage", handleStorage);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function initializeSession() {
      // Defer initialization until after the effect has started.
      await Promise.resolve();

      if (!getAccessToken()) {
        if (!cancelled) setLoading(false);
        return;
      }

      try {
        const currentUser = await apiGet<User>("/auth/me");
        if (!cancelled) setUser(currentUser);
      } catch {
        clearAccessToken();
        if (!cancelled) setUser(null);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    void initializeSession();

    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const token = await apiPost<
      { access_token: string; token_type: string },
      { email: string; password: string }
    >("/auth/login", { email, password });

    setAccessToken(token.access_token);

    try {
      const currentUser = await apiGet<User>("/auth/me");
      setUser(currentUser);
    } catch (error) {
      clearAccessToken();
      setUser(null);
      throw error;
    }
  }, []);

  const register = useCallback(async (email: string, password: string) => {
    await apiPost<
      User,
      { email: string; password: string }
    >("/auth/register", { email, password });
  }, []);

  const logout = useCallback(() => {
    clearAccessToken();
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({ user, loading, login, register, logout }),
    [user, loading, login, register, logout],
  );

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
