import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useEffect, useEffectEvent, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";

import { EyeIcon, EyeOffIcon, LockIcon, MailIcon } from "../components/Icons";
import { api, isPendingFeature } from "../lib/api";
import type { TokenResponse } from "../lib/types";
import { useAuth } from "../lib/auth";

const loginSchema = z.object({
  correo: z.email("Ingrese un correo válido"),
  password: z.string().min(1, "Ingrese su contraseña"),
});

type LoginForm = z.infer<typeof loginSchema>;

type GoogleIdentity = {
  initialize: (options: {
    client_id: string;
    callback: (response: { credential?: string }) => void;
    ux_mode: "popup";
  }) => void;
  renderButton: (container: HTMLElement, options: {
    text: "signin_with" | "signup_with";
    size: "large";
    locale: "es";
    width: number;
  }) => void;
};

function googleIdentity() {
  return (window as Window & { google?: { accounts?: { id?: GoogleIdentity } } })
    .google?.accounts?.id;
}

let googleScript: Promise<GoogleIdentity> | undefined;

function loadGoogleIdentity() {
  const provider = googleIdentity();
  if (provider) return Promise.resolve(provider);
  return (googleScript ??= new Promise<GoogleIdentity>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    const finish = (identity?: GoogleIdentity) => {
      window.clearTimeout(timeout);
      if (identity) resolve(identity);
      else {
        script.remove();
        reject(new Error("No se pudo cargar Google"));
      }
    };
    const timeout = window.setTimeout(() => finish(), 10_000);
    script.onload = () => finish(googleIdentity());
    script.onerror = () => finish();
    document.head.append(script);
  }).catch((error: unknown) => {
    googleScript = undefined;
    throw error;
  }));
}

export function GoogleAuthButton({ signup = false, disabled, onPendingChange, onSession }: {
  signup?: boolean;
  disabled: boolean;
  onPendingChange: (pending: boolean) => void;
  onSession: (session: TokenResponse) => void;
}) {
  const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID?.trim();
  const container = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState(false);
  const disabledRef = useRef(false);
  const localOption = signup ? "Puedes crear tu cuenta con el formulario." : "Usa tu correo y contraseña mientras tanto.";

  const exchange = useEffectEvent(async (credential: string, signal: AbortSignal) => {
    if (disabled || disabledRef.current) return;
    disabledRef.current = true;
    setPending(true);
    onPendingChange(true);
    setMessage("");
    try {
      const session = await api.loginGoogle(credential, signal);
      if (!signal.aborted) onSession(session);
    } catch (error) {
      if (!signal.aborted) {
        setMessage(`${isPendingFeature(error)
          ? "El acceso con Google aún no está disponible."
          : "No fue posible continuar con Google."} ${localOption}`);
      }
    } finally {
      disabledRef.current = false;
      if (!signal.aborted) {
        setPending(false);
        onPendingChange(false);
      }
    }
  });

  useEffect(() => {
    const target = container.current;
    if (!clientId || !target) return;
    const controller = new AbortController();
    loadGoogleIdentity().then((identity) => {
      if (controller.signal.aborted) return;
      identity.initialize({
        client_id: clientId,
        ux_mode: "popup",
        callback: ({ credential }) => {
          if (controller.signal.aborted) return;
          if (credential) void exchange(credential, controller.signal);
          else setMessage(`Google no devolvió una credencial. ${localOption}`);
        },
      });
      identity.renderButton(target, {
        text: signup ? "signup_with" : "signin_with",
        size: "large",
        locale: "es",
        width: Math.min(400, target.clientWidth || 240),
      });
      setReady(true);
    }).catch(() => {
      if (!controller.signal.aborted) setMessage(`No se pudo cargar Google. ${localOption}`);
    });
    return () => {
      controller.abort();
      target.replaceChildren();
    };
  }, [clientId, localOption, signup]);

  return (
    <div className="mt-5" aria-busy={pending}>
      {clientId ? (
        <>
          {!ready && !message && <p role="status" className="text-sm text-slate-600">Cargando botón de Google…</p>}
          <div ref={container} inert={disabled || pending} className="max-w-[400px]" />
        </>
      ) : (
        <button
          type="button"
          className="btn-secondary w-full"
          disabled={disabled}
          onClick={() => setMessage(`Google todavía no está configurado. ${localOption}`)}
        >
          {signup ? "Registrarse con Google" : "Iniciar sesión con Google"}
        </button>
      )}
      {pending && <p role="status" className="mt-2 text-sm text-slate-600">Verificando el acceso con Google…</p>}
      {message && <p role="alert" className="mt-2 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{message}</p>}
    </div>
  );
}

export function LoginPage() {
  const { login, user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [showPassword, setShowPassword] = useState(false);
  const [googlePending, setGooglePending] = useState(false);
  const from = (location.state as { from?: string } | null)?.from ?? "/";

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginForm>({
    resolver: zodResolver(loginSchema),
    defaultValues: { correo: "", password: "" },
  });

  const startSession = (data: TokenResponse) => {
    login(data.access_token, data.usuario);
    navigate(from, { replace: true });
  };

  const mutation = useMutation({
    mutationFn: (data: LoginForm) => api.login(data.correo, data.password),
    onSuccess: startSession,
  });

  return (
    <div>
      <h1 className="font-display text-3xl font-bold text-navy-900 sm:text-4xl">
        Bienvenido de nuevo
      </h1>
      <p className="mt-2 text-base text-slate-600">
        Ingresa tus credenciales para continuar.
      </p>

      {user && (
        <p className="mt-5 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
          Ya has iniciado sesión como {user.nombre}.
        </p>
      )}

      <form
        className="mt-8 space-y-5"
        onSubmit={handleSubmit((data) => { if (!googlePending) mutation.mutate(data); })}
      >
        <div>
          <label htmlFor="correo" className="label-field">
            Correo electrónico
          </label>
          <div className="relative">
            <MailIcon className="pointer-events-none absolute left-3.5 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
            <input
              id="correo"
              type="email"
              autoComplete="email"
              placeholder="tu@correo.com"
              className="input-field pl-11"
              {...register("correo")}
            />
          </div>
          {errors.correo && (
            <p className="field-error">{errors.correo.message}</p>
          )}
        </div>

        <div>
          <label htmlFor="password" className="label-field">
            Contraseña
          </label>
          <div className="relative">
            <LockIcon className="pointer-events-none absolute left-3.5 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
            <input
              id="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              placeholder="••••••••"
              className="input-field px-11"
              {...register("password")}
            />
            <button
              type="button"
              className="absolute right-3 top-1/2 -translate-y-1/2 rounded p-1 text-slate-500 hover:text-navy-900"
              aria-label={showPassword ? "Ocultar contraseña" : "Mostrar contraseña"}
              onClick={() => setShowPassword((value) => !value)}
            >
              {showPassword ? (
                <EyeOffIcon className="h-5 w-5" />
              ) : (
                <EyeIcon className="h-5 w-5" />
              )}
            </button>
          </div>
          {errors.password && (
            <p className="field-error">{errors.password.message}</p>
          )}
        </div>

        <div className="flex justify-end">
          <Link
            to="/recuperar"
            className="text-sm font-semibold text-navy-900 hover:text-brand-dark"
          >
            ¿Olvidaste tu contraseña?
          </Link>
        </div>

        {mutation.isError && (
          <p className="rounded-lg bg-red-50 p-3 text-sm font-medium text-red-700">
            {mutation.error instanceof Error
              ? mutation.error.message
              : "No fue posible iniciar sesión"}
          </p>
        )}

        <button
          type="submit"
          className="btn-primary w-full"
          disabled={mutation.isPending || googlePending}
        >
          {mutation.isPending ? "Ingresando…" : "Ingresar"}
        </button>
      </form>

      <GoogleAuthButton disabled={mutation.isPending} onPendingChange={setGooglePending} onSession={startSession} />

      <div className="mt-8 border-t border-line pt-6 text-center text-sm text-slate-600">
        ¿No tienes cuenta?{" "}
        <Link to="/registro" className="font-bold text-navy-900 hover:text-brand-dark">
          Regístrate aquí
        </Link>
      </div>

      <details className="mt-6 rounded-lg bg-surface p-3 text-xs text-slate-600">
        <summary className="cursor-pointer font-semibold text-navy-900">
          Credenciales de demostración
        </summary>
        <p className="mt-2">
          Cliente: <code>cliente@transporte.edu.co</code> / <code>Cliente123*</code>
        </p>
        <p>
          Administrador: <code>admin@transporte.edu.co</code> /{" "}
          <code>Admin123*</code>
        </p>
      </details>
    </div>
  );
}
