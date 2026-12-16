import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { clearSession, getStoredUser, getToken, http, setSession } from "./api";
import type { User } from "./types";

interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

interface AuthContextValue {
  user: User | null;
  token: string | null;
  checking: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (name: string, email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(() => getStoredUser<User>());
  const [token, setToken] = useState<string | null>(() => getToken());
  const [checking, setChecking] = useState<boolean>(() => Boolean(getToken()));

  const logout = useCallback(() => {
    clearSession();
    setToken(null);
    setUser(null);
    setChecking(false);
  }, []);

  useEffect(() => {
    const handler = () => logout();
    window.addEventListener("investwise:unauthorized", handler);
    return () => window.removeEventListener("investwise:unauthorized", handler);
  }, [logout]);

  useEffect(() => {
    if (!token) {
      setChecking(false);
      return;
    }
    let active = true;
    http
      .get<User>("/api/auth/me")
      .then((fresh) => {
        if (!active) return;
        setUser(fresh);
        const stored = getToken();
        if (stored) setSession(stored, fresh);
      })
      .catch(() => {
        if (active) logout();
      })
      .finally(() => {
        if (active) setChecking(false);
      });
    return () => {
      active = false;
    };
  }, [token, logout]);

  const login = useCallback(async (email: string, password: string) => {
    const response = await http.post<AuthResponse>("/api/auth/login", { email, password });
    setSession(response.access_token, response.user);
    setToken(response.access_token);
    setUser(response.user);
    setChecking(false);
  }, []);

  const register = useCallback(async (name: string, email: string, password: string) => {
    const response = await http.post<AuthResponse>("/api/auth/register", { name, email, password });
    setSession(response.access_token, response.user);
    setToken(response.access_token);
    setUser(response.user);
    setChecking(false);
  }, []);

  const value = useMemo(
    () => ({ user, token, checking, login, register, logout }),
    [user, token, checking, login, register, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
