import { Link, Navigate, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "../lib/auth";
import { BrandLogo } from "./BrandLogo";
import { PendingNotice } from "./Feedback";
import { ShieldCheckIcon } from "./Icons";

type Props = {
  adminOnly?: boolean;
};

export function ProtectedRoute({ adminOnly = false }: Props) {
  const { user, isAdmin, loading, verificationPending } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-surface">
        <div className="flex items-center gap-3 rounded-xl border border-line bg-white px-6 py-4 text-sm text-slate-600 shadow-sm">
          <span
            className="h-5 w-5 animate-spin rounded-full border-2 border-line border-t-brand"
            aria-hidden="true"
          />
          Verificando sesión…
        </div>
      </div>
    );
  }

  const sessionNotice = verificationPending && (
    <div className="mx-auto max-w-4xl px-4 pt-4 sm:px-6">
      <PendingNotice message="La verificación de sesión aún no está disponible. Tu sesión se conserva. Intenta recargar más tarde." />
    </div>
  );

  if (!user && verificationPending) return sessionNotice;

  if (!user) {
    return (
      <Navigate
        to="/ingresar"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    );
  }

  if (adminOnly && !isAdmin) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-5 bg-surface px-4 text-center">
        <BrandLogo />
        <span className="flex h-16 w-16 items-center justify-center rounded-full bg-amber-100 text-amber-700">
          <ShieldCheckIcon className="h-8 w-8" />
        </span>
        <div>
          <h1 className="font-display text-2xl font-bold text-navy-900">
            Acceso restringido
          </h1>
          <p className="mt-2 max-w-md text-sm text-slate-600">
            Esta sección requiere el rol de administrador. El servidor vuelve a
            validar el rol en cada petición.
          </p>
        </div>
        <Link to="/" className="btn-navy">
          Volver al inicio
        </Link>
      </div>
    );
  }

  return <>{sessionNotice}<Outlet /></>;
}
