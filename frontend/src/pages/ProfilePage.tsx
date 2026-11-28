import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { ErrorState, LoadingState, PendingNotice } from "../components/Feedback";
import { ApiError, api, isPendingFeature } from "../lib/api";
import { useAuth } from "../lib/auth";

export function ProfilePage() {
  const { user } = useAuth();
  const seguridad = useQuery({
    queryKey: ["perfil-seguridad", user?.id_usuario],
    queryFn: ({ signal }) => api.getSeguridadPerfil(signal),
    enabled: Boolean(user),
    retry: false,
    gcTime: 0,
  });
  const metadata = seguridad.data;
  const fields = metadata ? [
    ["Algoritmo de cifrado", metadata.algoritmo_cifrado],
    ["Algoritmo de hash", metadata.algoritmo_hash],
    ["Algoritmo de firma JWT", metadata.algoritmo_firma_jwt],
    ["Huella parcial", metadata.huella_parcial],
  ] : [];

  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6 sm:py-12">
      <h1 className="font-display text-3xl font-bold text-navy-900">Mi perfil</h1>
      <p className="mt-2 text-sm text-slate-600">{user?.nombre} · {user?.correo}</p>
      <section className="card mt-6" aria-labelledby="perfil-seguridad">
        <h2 id="perfil-seguridad" className="font-display text-xl font-bold text-navy-900">
          Seguridad y cifrado
        </h2>
        <p className="mb-4 mt-2 text-sm text-slate-600">
          Solo se muestran metadatos. No se muestran claves, contraseñas ni tokens.
        </p>
        {seguridad.isPending && <LoadingState message="Consultando metadatos de seguridad…" />}
        {seguridad.isError && (
          isPendingFeature(seguridad.error) || (seguridad.error instanceof ApiError && seguridad.error.status === 404)
            ? <PendingNotice message="Los metadatos de seguridad aún no están disponibles. Puedes seguir usando tu cuenta y volver a consultar más tarde." />
            : <ErrorState message="No se pudieron consultar los metadatos de seguridad. Intenta más tarde." />
        )}
        {metadata && !seguridad.isError && (
          <dl className="grid gap-3 sm:grid-cols-2">
            {fields.map(([label, value]) => (
              <div className="rounded-lg bg-surface p-3" key={label}>
                <dt className="text-sm text-slate-600">{label}</dt>
                <dd className="mt-1 break-words font-semibold text-navy-900">{value ?? "No informado"}</dd>
              </div>
            ))}
          </dl>
        )}
      </section>
      <Link className="btn-secondary mt-5" to="/mis-tiquetes">Volver a mis tiquetes</Link>
    </div>
  );
}
