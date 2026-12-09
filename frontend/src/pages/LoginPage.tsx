import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";

import { EyeIcon, EyeOffIcon, LockIcon, MailIcon } from "../components/Icons";
import { api } from "../lib/api";
import type { TokenResponse } from "../lib/types";
import { useAuth } from "../lib/auth";
import GoogleButton from "../components/GoogleButton";


const loginSchema = z.object({
  correo: z.email("Ingrese un correo válido"),
  password: z.string().min(1, "Ingrese su contraseña"),
});

type LoginForm = z.infer<typeof loginSchema>;

export function LoginPage() {
  const { login, user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [showPassword, setShowPassword] = useState(false);
  const [sessionExpired] = useState(() => {
  const expired =
      sessionStorage.getItem("transporte_sesion_expirada") === "1";

    if (expired) {
      sessionStorage.removeItem("transporte_sesion_expirada");
    }

    return expired;
  });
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

  const googleMutation = useMutation({
  mutationFn: (idToken: string) => api.loginGoogle(idToken),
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

        {sessionExpired && (
        <p
          className="mt-5 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm font-medium text-amber-800"
          role="alert"
        >
          Tu sesión ha expirado por motivos de seguridad. Por favor, inicia
          sesión nuevamente para continuar.
        </p>
      )}

      {user && (
        <p className="mt-5 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
          Ya has iniciado sesión como {user.nombre}.
        </p>
      )}

      <form
        className="mt-8 space-y-5"
        onSubmit={handleSubmit((data) => mutation.mutate(data))}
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
          disabled={mutation.isPending}
        >
          {mutation.isPending ? "Ingresando…" : "Ingresar"}
        </button>
      </form>

      <div className="mt-6 flex flex-col items-center gap-3">
        <p className="text-sm text-slate-500">O continúa con Google</p>

        <GoogleButton
          text="continue_with"
          onCredential={(idToken) => googleMutation.mutate(idToken)}
        />

        {googleMutation.isError && (
          <p className="text-sm font-medium text-red-700">
            {googleMutation.error instanceof Error
              ? googleMutation.error.message
              : "No fue posible iniciar sesión con Google"}
          </p>
        )}
      </div>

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
