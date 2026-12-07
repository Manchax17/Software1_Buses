import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router-dom";
import { z } from "zod";

import {
  ArrowLeftIcon,
  CheckCircleIcon,
  LockIcon,
  MailIcon,
  ShieldCheckIcon,
} from "../components/Icons";
import { api } from "../lib/api";

const recoverSchema = z.object({
  correo: z.email("Ingrese un correo válido"),
});

const resetSchema = z
  .object({
    token: z.string().trim().min(10, "Pegue el token recibido"),
    password: z
      .string()
      .min(8, "Mínimo 8 caracteres")
      .max(72, "Máximo 72 caracteres"),
    confirmar: z.string().min(1, "Confirme la contraseña"),
  })
  .refine((data) => data.password === data.confirmar, {
    message: "Las contraseñas no coinciden",
    path: ["confirmar"],
  });

type RecoverForm = z.infer<typeof recoverSchema>;
type ResetForm = z.infer<typeof resetSchema>;

export function RecoverPage() {
  const [searchParams] = useSearchParams();
  const tokenFromUrl = searchParams.get("token") ?? "";

  const [mode, setMode] = useState<"solicitar" | "restablecer">(
    tokenFromUrl ? "restablecer" : "solicitar"
  );

  const recoverForm = useForm<RecoverForm>({
    resolver: zodResolver(recoverSchema),
    defaultValues: { correo: "" },
  });

  const resetForm = useForm<ResetForm>({
    resolver: zodResolver(resetSchema),
    defaultValues:  {
  token: tokenFromUrl,
  password: "",
  confirmar: "",
},
  });

  const recoverMutation = useMutation({
    mutationFn: (data: RecoverForm) => api.recover(data.correo),
  });

  const resetMutation = useMutation({
    mutationFn: (data: ResetForm) => api.resetPassword(data.token, data.password),
    onSuccess: () => {
      resetForm.reset();
      setMode("solicitar");
    },
  });

  if (mode === "restablecer") {
    return (
      <div>
        <span className="flex h-16 w-16 items-center justify-center rounded-full bg-sky-100 text-navy-900">
          <ShieldCheckIcon className="h-8 w-8" />
        </span>
        <h1 className="mt-5 font-display text-3xl font-bold text-navy-900 sm:text-4xl">
          Define una nueva contraseña
        </h1>
        <p className="mt-2 text-base text-slate-600">
          Pega el token de recuperación y elige una contraseña nueva. El token
          vence en 30 minutos.
        </p>

        <form
          className="mt-8 space-y-4"
          onSubmit={resetForm.handleSubmit((data) => resetMutation.mutate(data))}
        >
          <div>
            <label htmlFor="token" className="label-field">
              Token de recuperación
            </label>
            <input
              id="token"
              className="input-field"
              placeholder="Pega aquí el token"
              {...resetForm.register("token")}
            />
            {resetForm.formState.errors.token && (
              <p className="field-error">
                {resetForm.formState.errors.token.message}
              </p>
            )}
          </div>
          <div>
            <label htmlFor="nueva" className="label-field">
              Nueva contraseña
            </label>
            <div className="relative">
              <LockIcon className="pointer-events-none absolute left-3.5 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
              <input
                id="nueva"
                type="password"
                className="input-field pl-11"
                {...resetForm.register("password")}
              />
            </div>
            {resetForm.formState.errors.password && (
              <p className="field-error">
                {resetForm.formState.errors.password.message}
              </p>
            )}
          </div>
          <div>
            <label htmlFor="confirmar" className="label-field">
              Confirmar contraseña
            </label>
            <input
              id="confirmar"
              type="password"
              className="input-field"
              {...resetForm.register("confirmar")}
            />
            {resetForm.formState.errors.confirmar && (
              <p className="field-error">
                {resetForm.formState.errors.confirmar.message}
              </p>
            )}
          </div>

          {resetMutation.isError && (
            <p className="rounded-lg bg-red-50 p-3 text-sm font-medium text-red-700">
              {resetMutation.error instanceof Error
                ? resetMutation.error.message
                : "No fue posible restablecer la contraseña"}
            </p>
          )}

          <button
            type="submit"
            className="btn-primary w-full"
            disabled={resetMutation.isPending}
          >
            {resetMutation.isPending ? "Actualizando…" : "Cambiar contraseña"}
          </button>
        </form>

        <button
          type="button"
          className="mt-5 inline-flex items-center gap-2 text-sm font-semibold text-navy-900 hover:text-brand-dark"
          onClick={() => setMode("solicitar")}
        >
          <ArrowLeftIcon className="h-4 w-4" />
          Volver a solicitar un token
        </button>
      </div>
    );
  }

  return (
    <div>
      <span className="flex h-16 w-16 items-center justify-center rounded-full bg-sky-100 text-navy-900">
        <MailIcon className="h-8 w-8" />
      </span>
      <h1 className="mt-5 font-display text-3xl font-bold text-navy-900 sm:text-4xl">
        Recupera tu contraseña
      </h1>
      <p className="mt-2 text-base text-slate-600">
        Solicita un token de recuperación. En esta entrega el envío por correo
        está pendiente; en entorno local el token aparece en el log del backend.
      </p>

      <form
        className="mt-8 space-y-5"
        onSubmit={recoverForm.handleSubmit((data) => recoverMutation.mutate(data))}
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
              className="input-field pl-11"
              placeholder="tu@correo.com"
              {...recoverForm.register("correo")}
            />
          </div>
          {recoverForm.formState.errors.correo && (
            <p className="field-error">
              {recoverForm.formState.errors.correo.message}
            </p>
          )}
        </div>

        {recoverMutation.isSuccess && (
          <div className="flex items-start gap-3 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">
            <CheckCircleIcon className="mt-0.5 h-5 w-5 shrink-0" />
            <p>
              Si el correo existe, se generó un token de recuperación. No se
              envió un correo real en esta entrega.
            </p>
          </div>
        )}
        {recoverMutation.isError && (
          <p className="rounded-lg bg-red-50 p-3 text-sm font-medium text-red-700">
            {recoverMutation.error instanceof Error
              ? recoverMutation.error.message
              : "No fue posible solicitar la recuperación"}
          </p>
        )}

        <button
          type="submit"
          className="btn-primary w-full"
          disabled={recoverMutation.isPending}
        >
          {recoverMutation.isPending
            ? "Solicitando…"
            : "Solicitar token de recuperación"}
        </button>
      </form>

      <button
        type="button"
        className="mt-4 w-full text-center text-sm font-semibold text-navy-900 hover:text-brand-dark"
        onClick={() => setMode("restablecer")}
      >
        Ya tengo un token
      </button>

      <div className="mt-6 border-t border-line pt-6 text-center">
        <Link
          to="/ingresar"
          className="inline-flex items-center gap-2 text-sm font-semibold text-navy-900 hover:text-brand-dark"
        >
          <ArrowLeftIcon className="h-4 w-4" />
          Volver a iniciar sesión
        </Link>
      </div>
    </div>
  );
}
