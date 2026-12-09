import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";

import {
  api,
  getStoredToken,
  isPendingFeature,
  setStoredToken,
  setUnauthorizedHandler,
} from "./api";
import type { Usuario } from "./types";

const USER_KEY = "transporte_usuario";

export const SESSION_EXPIRED_MESSAGE =
  "Tu sesión ya no está activa: pudo vencer o cerrarse desde otro dispositivo. Ingresa de nuevo para continuar.";

type AuthContextValue = {
  user: Usuario | null;
  token: string | null;
  loading: boolean;
  verificationPending: boolean;
  // La sesión guardada dejó de ser válida en el servidor (401 de una petición
  // autenticada), no una salida pedida por la persona.
  sessionExpired: boolean;
  isAdmin: boolean;
  login: (token: string, user: Usuario) => void;
  logout: () => Promise<void>;
  updateUser: (user: Usuario) => void;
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
  const [sessionExpired, setSessionExpired] = useState(false);
  const queryClient = useQueryClient();

  const clearSession = useCallback(() => {
    setVerificationPending(false);
    setStoredToken(null);
    localStorage.removeItem(USER_KEY);
    setToken(null);
    setUser(null);
    // La caché de consultas guarda datos de la cuenta que acaba de salir: si se
    // conserva, otra cuenta en la misma pestaña podría verlos desde /perfil.
    queryClient.clear();
  }, [queryClient]);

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

  // Manejo central de la sesión revocada: cualquier 401 `no_autenticado` de una
  // petición autenticada limpia el estado local una sola vez y deja el aviso
  // para /ingresar. `api.ts` sólo lo dispara si el token sigue siendo el vigente.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      clearSession();
      setSessionExpired(true);
    });
    return () => setUnauthorizedHandler(null);
  }, [clearSession]);

  const login = useCallback((nextToken: string, nextUser: Usuario) => {
    setVerificationPending(false);
    setSessionExpired(false);
    setStoredToken(nextToken);
    localStorage.setItem(USER_KEY, JSON.stringify(nextUser));
    setToken(nextToken);
    setUser(nextUser);
  }, []);

  const updateUser = useCallback((nextUser: Usuario) => {
    // Una respuesta que llega después de cerrar sesión o de cambiar de cuenta no
    // puede restaurar la identidad anterior ni sobrescribir la nueva.
    const guardado = readStoredUser();
    if (!getStoredToken() || guardado?.id_usuario !== nextUser.id_usuario) return;
    localStorage.setItem(USER_KEY, JSON.stringify(nextUser));
    setUser(nextUser);
  }, []);

  const logout = useCallback(async () => {
    // El orden importa: la sesión local se cierra antes de hablar con el
    // backend, así una respuesta lenta o perdida no deja el token en el
    // navegador. El aviso al servidor viaja con el token ya capturado.
    const vigente = getStoredToken();
    setSessionExpired(false);
    clearSession();
    if (!vigente) return;
    try {
      await api.logout(vigente);
    } catch {
      // Si el servidor falla o ya no reconoce la sesión, la local ya está cerrada.
    }
  }, [clearSession]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      token,
      loading,
      verificationPending,
      sessionExpired,
      isAdmin: user?.rol === "ADMINISTRADOR",
      login,
      logout,
      updateUser,
    }),
    [user, token, loading, verificationPending, sessionExpired, login, logout, updateUser],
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

// Lleva a /ingresar cuando la sesión deja de ser válida, incluso si la persona
// estaba en una pantalla pública.
export function SessionExpiredRedirect() {
  const { sessionExpired, user } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    if (!sessionExpired || user) return;
    if (location.pathname === "/ingresar") return;
    navigate("/ingresar", { replace: true });
  }, [sessionExpired, user, location.pathname, navigate]);

  return null;
}

// Aviso que explica por qué se pidió volver a ingresar.
export function SessionExpiredNotice() {
  const { sessionExpired } = useAuth();
  if (!sessionExpired) return null;
  return (
    <p
      role="alert"
      aria-live="assertive"
      className="mb-6 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900"
    >
      {SESSION_EXPIRED_MESSAGE}
    </p>
  );
}
