import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";
import GoogleButton from "../components/GoogleButton";

import {
  EyeIcon,
  EyeOffIcon,
  LockIcon,
  MailIcon,
  UserIcon,
} from "../components/Icons";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { TokenResponse } from "../lib/types";

const registerSchema = z
  .object({
    nombre: z.string().trim().min(2, "Escriba su nombre").max(120),
    correo: z.email("Ingrese un correo válido"),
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

type RegisterForm = z.infer<typeof registerSchema>;

export function RegisterPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [showPassword, setShowPassword] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<RegisterForm>({
    resolver: zodResolver(registerSchema),
    defaultValues: {
      nombre: "",
      correo: "",
      password: "",
      confirmar: "",
    },
  });

  const startSession = (data: TokenResponse) => {
    login(data.access_token, data.usuario);
    navigate("/", { replace: true });
  };

  const mutation = useMutation({
    mutationFn: async (data: RegisterForm) => {
      await api.register({
        nombre: data.nombre,
        correo: data.correo,
        password: data.password,
      });
      return api.login(data.correo, data.password);
    },
    onSuccess: startSession,
  });

  const googleMutation = useMutation({
  mutationFn: (idToken: string) => api.loginGoogle(idToken),
  onSuccess: startSession,
  });

  return (
    <div>
      <h1 className="font-display text-3xl font-bold text-navy-900 sm:text-4xl">
        Crea tu cuenta
      </h1>
      <p className="mt-2 text-base text-slate-600">
        Regístrate para comprar tus tiquetes en línea.
      </p>

      <form
        className="mt-8 space-y-4"
        onSubmit={handleSubmit((data) => mutation.mutate(data))}
      >
        <div>
          <label htmlFor="nombre" className="label-field">
            Nombre completo
          </label>
          <div className="relative">
            <UserIcon className="pointer-events-none absolute left-3.5 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
            <input
              id="nombre"
              className="input-field pl-11"
              placeholder="Tu nombre completo"
              {...register("nombre")}
            />
          </div>
          {errors.nombre && (
            <p className="field-error">{errors.nombre.message}</p>
          )}
        </div>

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
              className="input-field pl-11"
              placeholder="tu@correo.com"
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
              autoComplete="new-password"
              className="input-field px-11"
              placeholder="Mínimo 8 caracteres"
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

        <div>
          <label htmlFor="confirmar" className="label-field">
            Confirmar contraseña
          </label>
          <div className="relative">
            <LockIcon className="pointer-events-none absolute left-3.5 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
            <input
              id="confirmar"
              type={showPassword ? "text" : "password"}
              autoComplete="new-password"
              className="input-field pl-11"
              placeholder="Repite tu contraseña"
              {...register("confirmar")}
            />
          </div>
          {errors.confirmar && (
            <p className="field-error">{errors.confirmar.message}</p>
          )}
        </div>

        {mutation.isError && (
          <p className="rounded-lg bg-red-50 p-3 text-sm font-medium text-red-700">
            {mutation.error instanceof Error
              ? mutation.error.message
              : "No fue posible registrar la cuenta"}
          </p>
        )}

        <button
          type="submit"
          className="btn-primary w-full"
          disabled={mutation.isPending}
        >
          {mutation.isPending ? "Creando cuenta…" : "Crear cuenta"}
        </button>
      </form>

       <div className="my-6 flex items-center gap-3">
  <div className="h-px flex-1 bg-line" />
  <span className="text-xs text-slate-500">O REGÍSTRATE CON</span>
  <div className="h-px flex-1 bg-line" />
</div>

<GoogleButton
  onCredential={(idToken) => googleMutation.mutate(idToken)}
/>

  {googleMutation.isError && (
  <p className="mt-3 rounded-lg bg-red-50 p-3 text-sm font-medium text-red-700">
    {googleMutation.error instanceof Error
      ? googleMutation.error.message
      : "No fue posible registrarse con Google"}
  </p>
    )}


      <p className="mt-5 text-xs leading-relaxed text-slate-500">
        La aceptación de términos y condiciones no forma parte de esta entrega;
        requiere una decisión de producto y soporte real.
      </p>

      <div className="mt-6 border-t border-line pt-6 text-center text-sm text-slate-600">
        ¿Ya tienes una cuenta?{" "}
        <Link to="/ingresar" className="font-bold text-navy-900 hover:text-brand-dark">
          Inicia sesión aquí
        </Link>
      </div>
    </div>
  );
}
