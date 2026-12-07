import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { api, getStoredToken, isPendingFeature, setStoredToken } from "./api";
import type { Usuario } from "./types";

const USER_KEY = "transporte_usuario";

type AuthContextValue = {
  user: Usuario | null;
  token: string | null;
  loading: boolean;
  verificationPending: boolean;
  isAdmin: boolean;
  login: (token: string, user: Usuario) => void;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

function readStoredUser(): Usuario | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as Usuario;
  } catch {
    localStorage.removeItem(USER_KEY);
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => getStoredToken());
  const [user, setUser] = useState<Usuario | null>(() => readStoredUser());
  const [loading, setLoading] = useState(Boolean(getStoredToken()));
  const [verificationPending, setVerificationPending] = useState(false);

  useEffect(() => {
    if (!token) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    api
      .me()
      .then((current) => {
        if (cancelled) return;
        setVerificationPending(false);
        setUser(current);
        localStorage.setItem(USER_KEY, JSON.stringify(current));
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        if (isPendingFeature(error)) {
          setVerificationPending(true);
          return;
        }
        setVerificationPending(false);
        setStoredToken(null);
        localStorage.removeItem(USER_KEY);
        setToken(null);
        setUser(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const login = useCallback((nextToken: string, nextUser: Usuario) => {
    setVerificationPending(false);
    setStoredToken(nextToken);
    localStorage.setItem(USER_KEY, JSON.stringify(nextUser));
    setToken(nextToken);
    setUser(nextUser);
  }, []);


const logout = useCallback(async () => {
  setVerificationPending(false);

  try {
    await api.logout();
  } catch (error) {
    console.error("Error al cerrar sesión en el servidor:", error);
  } finally {
    setStoredToken(null);
    localStorage.removeItem(USER_KEY);
    setToken(null);
    setUser(null);
  }
}, []);


  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      token,
      loading,
      verificationPending,
      isAdmin: user?.rol === "ADMINISTRADOR",
      login,
      logout,
    }),
    [user, token, loading, verificationPending, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth debe usarse dentro de AuthProvider");
  }
  return context;
}
