import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";

import {
  ArrowLeftIcon,
  CheckCircleIcon,
  LockIcon,
  MailIcon,
  ShieldCheckIcon,
} from "../components/Icons";
import { api, ApiError } from "../lib/api";

const recoverSchema = z.object({
  correo: z.email("Ingrese un correo válido"),
});

const tokenSchema = z.string().trim().min(10, "Pegue el token recibido");
const resetSchema = z
  .object({
    token: tokenSchema,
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
type ResetStatus = "idle" | "pending" | "success" | { error: string };

const tokenFragmentPrefix = "#token=";
const emptyReset: ResetForm = { token: "", password: "", confirmar: "" };

function decodeLinkToken(encoded: string): string | null {
  // The email contains one URI-encoded value, not a list of parameters.
  if (/[&#]/.test(encoded)) return null;
  try {
    const token = decodeURIComponent(encoded);
    return token.length <= 200 && !/\s/.test(token) && tokenSchema.safeParse(token).success
      ? token
      : null;
  } catch {
    return null;
  }
}

export function RecoverPage() {
  const { pathname, search, hash, key } = useLocation();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"solicitar" | "restablecer">("solicitar");
  const [fromLink, setFromLink] = useState(false);
  const [resetStatus, setResetStatus] = useState<ResetStatus>("idle");
  const resetAttempt = useRef(0);

  const recoverForm = useForm<RecoverForm>({
    resolver: zodResolver(recoverSchema),
    defaultValues: { correo: "" },
  });

  const resetForm = useForm<ResetForm>({
    resolver: zodResolver(resetSchema),
    defaultValues: emptyReset,
  });
  const { reset } = resetForm;

  useLayoutEffect(() => {
    const previous = document.head.querySelector<HTMLMetaElement>('meta[name="referrer"]');
    const referrer = document.createElement("meta");
    referrer.name = "referrer";
    referrer.content = "no-referrer";
    document.head.append(referrer);
    return () => {
      // Removing the tag alone can leave the policy active in the same SPA document.
      referrer.content = previous?.content || "strict-origin-when-cross-origin";
      referrer.remove();
    };
  }, []);

  useEffect(() => {
    if (!hash.startsWith(tokenFragmentPrefix)) return;

    const token = decodeLinkToken(hash.slice(tokenFragmentPrefix.length));
    navigate({ pathname, search, hash: "" }, { replace: true });
    if (token === null) return;

    resetAttempt.current++;
    reset({ ...emptyReset, token });
    setResetStatus("idle");
    setFromLink(true);
    setMode("restablecer");
  }, [hash, key, navigate, pathname, reset, search]);

  const recoverMutation = useMutation({
    mutationFn: (data: RecoverForm) => api.recover(data.correo),
  });

  function returnToRequest() {
    resetAttempt.current++;
    if (fromLink) reset(emptyReset);
    setFromLink(false);
    setResetStatus("idle");
    setMode("solicitar");
  }

  async function submitReset({ token, password }: ResetForm) {
    const attempt = ++resetAttempt.current;
    setResetStatus("pending");
    // Keep the token and password out of the shared mutation cache.
    try {
      await api.resetPassword(token, password);
    } catch (error) {
      if (attempt !== resetAttempt.current) return;
      setResetStatus({
        error: error instanceof ApiError && error.status === 400
          ? "El token no es válido o ha vencido. Solicita un nuevo enlace."
          : "No fue posible restablecer la contraseña. Inténtalo de nuevo.",
      });
      return;
    }

    if (attempt !== resetAttempt.current) return;
    reset(emptyReset);
    setFromLink(false);
    setResetStatus("success");
    setMode("solicitar");
  }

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
          {fromLink
            ? "Elige una contraseña nueva. El enlace de recuperación vence en 30 minutos."
            : "Pega el token de recuperación y elige una contraseña nueva. El token vence en 30 minutos."}
        </p>

        <form
          className="mt-8 space-y-4"
          onSubmit={resetForm.handleSubmit(submitReset)}
        >
          {!fromLink && (
            <div>
              <label htmlFor="token" className="label-field">
                Token de recuperación
              </label>
              <input
                id="token"
                className="input-field"
                placeholder="Pega aquí el token"
                autoComplete="off"
                {...resetForm.register("token")}
              />
              {resetForm.formState.errors.token && (
                <p className="field-error">
                  {resetForm.formState.errors.token.message}
                </p>
              )}
            </div>
          )}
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

          {typeof resetStatus === "object" && (
            <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm font-medium text-red-700">
              {resetStatus.error}
            </p>
          )}

          <button
            type="submit"
            className="btn-primary w-full"
            disabled={resetStatus === "pending"}
          >
            {resetStatus === "pending" ? "Actualizando…" : "Cambiar contraseña"}
          </button>
        </form>

        <button
          type="button"
          className="mt-5 inline-flex items-center gap-2 text-sm font-semibold text-navy-900 hover:text-brand-dark"
          onClick={returnToRequest}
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
        Solicita un enlace por correo para restablecer tu contraseña.
      </p>
      {resetStatus === "success" && (
        <div role="status" aria-label="Contraseña actualizada" className="mt-4 flex items-start gap-3 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">
          <CheckCircleIcon className="mt-0.5 h-5 w-5 shrink-0" />
          <p>Tu contraseña se actualizó. Ya puedes iniciar sesión.</p>
        </div>
      )}

      <form
        className="mt-8 space-y-5"
        onSubmit={recoverForm.handleSubmit((data) => {
          setResetStatus("idle");
          recoverMutation.mutate(data);
        })}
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
              Si podemos recuperar la cuenta asociada a ese correo, te enviaremos
              un enlace para restablecer tu contraseña.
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
        onClick={() => {
          setResetStatus("idle");
          setMode("restablecer");
        }}
      >
        Ya tengo un token
      </button>

      <div className="mt-6 border-t border-line pt-6 text-center">
        <Link
          to="/ingresar"
          rel="noreferrer"
          className="inline-flex items-center gap-2 text-sm font-semibold text-navy-900 hover:text-brand-dark"
        >
          <ArrowLeftIcon className="h-4 w-4" />
          Volver a iniciar sesión
        </Link>
      </div>
    </div>
  );
}
