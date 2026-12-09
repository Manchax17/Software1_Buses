import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router-dom";

import { EmptyState, ErrorState, LoadingState } from "../components/Feedback";
import { CheckCircleIcon, ClockIcon } from "../components/Icons";
import { Modal } from "../components/Modal";
import { StatusBadge } from "../components/StatusBadge";
import { api, isPendingFeature, setStoredToken } from "../lib/api";
import { formatDateTime, formatMoney } from "../lib/format";
import type { Tiquete } from "../lib/types";

type Trip = { key: string; tickets: Tiquete[] };

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function initials(nombre: string): string {
  const parts = nombre.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase() || "?";
}

function groupTrips(tickets: Tiquete[]): Trip[] {
  const map = new Map<string, Tiquete[]>();
  for (const ticket of tickets) {
    const key = `${ticket.id_compra}-${ticket.id_viaje}`;
    map.set(key, [...(map.get(key) ?? []), ticket]);
  }
  return [...map.entries()].map(([key, items]) => ({ key, tickets: items }));
}

function TripRow({ trip }: { trip: Trip }) {
  const first = trip.tickets[0];
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 border-t border-line py-3 first:border-t-0">
      <div>
        <p className="font-semibold text-navy-900">
          {first.origen} → {first.destino}
        </p>
        <p className="text-sm text-slate-600">
          {formatDateTime(first.fecha_hora_salida)} · Sillas{" "}
          {trip.tickets.map((t) => t.numero_silla).join(", ")}
        </p>
      </div>
      <StatusBadge estado={first.estado} />
    </li>
  );
}

export function ProfilePage() {
  const queryClient = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);

  const perfilQuery = useQuery({ queryKey: ["perfil"], queryFn: api.me });
  const tiquetesQuery = useQuery({ queryKey: ["tiquetes"], queryFn: api.getMisTiquetes });
  const sesionesQuery = useQuery({ queryKey: ["sesiones"], queryFn: api.getSesiones });

  // ---- editar nombre
  const [editingName, setEditingName] = useState(false);
  const [nombre, setNombre] = useState("");
  const nombreMutation = useMutation({
    mutationFn: (value: string) => api.updateMe({ nombre: value }),
    onSuccess: () => {
      setEditingName(false);
      setNotice("Nombre actualizado.");
      queryClient.invalidateQueries({ queryKey: ["perfil"] });
    },
  });

  // ---- cambiar contraseña
  const [pwdOpen, setPwdOpen] = useState(false);
  const [actual, setActual] = useState("");
  const [nueva, setNueva] = useState("");
  const [confirmar, setConfirmar] = useState("");
  const [pwdError, setPwdError] = useState<string | null>(null);
  const pwdMutation = useMutation({
    mutationFn: () => api.changePassword(actual, nueva),
    onSuccess: () => {
      closePwdModal();
      setNotice("Contraseña actualizada. Las demás sesiones se cerraron.");
      queryClient.invalidateQueries({ queryKey: ["sesiones"] });
    },
  });

  function closePwdModal() {
    setPwdOpen(false);
    setActual("");
    setNueva("");
    setConfirmar("");
    setPwdError(null);
    pwdMutation.reset();
  }

  function submitPassword(event: FormEvent) {
    event.preventDefault();
    if (nueva.length < 8) return setPwdError("La nueva contraseña debe tener al menos 8 caracteres.");
    if (nueva.length > 72) return setPwdError("La nueva contraseña admite máximo 72 caracteres.");
    if (nueva !== confirmar) return setPwdError("La confirmación no coincide.");
    if (nueva === actual) return setPwdError("La nueva contraseña debe ser distinta de la actual.");
    setPwdError(null);
    pwdMutation.mutate();
  }

  // ---- sesiones
  const cerrarOtrasMutation = useMutation({
    mutationFn: api.cerrarOtrasSesiones,
    onSuccess: (data) => {
      setNotice(data.detail);
      queryClient.invalidateQueries({ queryKey: ["sesiones"] });
    },
  });

  async function logout() {
    try {
      await api.logout();
    } catch {
      // si la sesión ya venció igual se limpia el token local
    }
    setStoredToken(null);
    window.location.assign("/ingresar");
  }

  // ---- actividad (se calcula con los tiquetes)
  const activity = useMemo(() => {
    const all = tiquetesQuery.data ?? [];
    const sold = all.filter((t) => t.estado === "VENDIDO");
    const now = Date.now();
    const trips = groupTrips(sold);
    const upcoming = trips
      .filter((t) => new Date(t.tickets[0].fecha_hora_salida).getTime() > now)
      .sort((a, b) => a.tickets[0].fecha_hora_salida.localeCompare(b.tickets[0].fecha_hora_salida));
    const past = trips
      .filter((t) => new Date(t.tickets[0].fecha_hora_salida).getTime() <= now)
      .sort((a, b) => b.tickets[0].fecha_hora_salida.localeCompare(a.tickets[0].fecha_hora_salida));
    const cancelled = groupTrips(all.filter((t) => t.estado === "CANCELADO"));
    const spent = sold.reduce((sum, t) => sum + Number(t.precio), 0);
    const counts = new Map<string, number>();
    for (const t of trips) {
      const destino = t.tickets[0].destino;
      counts.set(destino, (counts.get(destino) ?? 0) + 1);
    }
    const top = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
    return { trips: trips.length, spent, top, upcoming, past, cancelled };
  }, [tiquetesQuery.data]);

  const user = perfilQuery.data;

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <h1 className="section-title">Mi perfil</h1>
      <p className="section-subtitle">Tus datos, tu actividad y la seguridad de tu cuenta.</p>

      {notice && (
        <div className="mt-5 flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900" role="status">
          <CheckCircleIcon className="mt-0.5 h-5 w-5 shrink-0" />
          <p>{notice}</p>
        </div>
      )}

      {perfilQuery.isLoading && <div className="mt-6"><LoadingState message="Cargando perfil…" /></div>}
      {perfilQuery.isError && (
        <div className="mt-6"><ErrorState message={errorText(perfilQuery.error, "No fue posible cargar tu perfil")} /></div>
      )}

      {user && (
        <>
          {/* ---- Cuenta */}
          <section className="card mt-6">
            <div className="flex flex-wrap items-center gap-4">
              <div className="flex h-16 w-16 items-center justify-center rounded-full bg-navy-900 font-display text-xl font-bold text-white" aria-hidden="true">
                {initials(user.nombre)}
              </div>
              <div className="min-w-0 flex-1">
                <h2 className="truncate font-display text-xl font-bold text-navy-900">{user.nombre}</h2>
                <p className="truncate text-sm text-slate-600">{user.correo}</p>
              </div>
              <div className="flex items-center gap-2">
                <span className="status-pill bg-brand-soft text-brand-dark">{user.rol === "ADMINISTRADOR" ? "Administrador" : "Cliente"}</span>
                <StatusBadge estado={user.estado} />
              </div>
            </div>

            <dl className="mt-6 divide-y divide-line border-t border-line text-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 py-4">
                <dt className="font-semibold text-navy-900">Nombre</dt>
                <dd className="flex-1 sm:text-right">
                  {editingName ? (
                    <form
                      className="flex flex-wrap items-center gap-2 sm:justify-end"
                      onSubmit={(e) => {
                        e.preventDefault();
                        nombreMutation.mutate(nombre.trim());
                      }}
                    >
                      <label className="sr-only" htmlFor="perfil-nombre">Nombre</label>
                      <input id="perfil-nombre" className="input-field max-w-xs" value={nombre} minLength={2} maxLength={120} onChange={(e) => setNombre(e.target.value)} required />
                      <button type="submit" className="btn-primary" disabled={nombreMutation.isPending || nombre.trim().length < 2}>
                        {nombreMutation.isPending ? "Guardando…" : "Guardar"}
                      </button>
                      <button type="button" className="btn-secondary" onClick={() => { setEditingName(false); nombreMutation.reset(); }}>Cancelar</button>
                    </form>
                  ) : (
                    <span className="flex items-center gap-3 sm:justify-end">
                      <span className="text-ink">{user.nombre}</span>
                      <button type="button" className="btn-ghost" onClick={() => { setNombre(user.nombre); setEditingName(true); }}>Editar</button>
                    </span>
                  )}
                  {nombreMutation.isError && <p className="field-error" role="alert">{errorText(nombreMutation.error, "No se pudo actualizar el nombre")}</p>}
                </dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 py-4">
                <dt className="font-semibold text-navy-900">Correo electrónico</dt>
                <dd className="text-ink">{user.correo}</dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 py-4">
                <dt className="font-semibold text-navy-900">Contraseña</dt>
                <dd className="flex items-center gap-3">
                  <span className="tracking-widest text-ink" aria-label="Contraseña oculta">••••••••</span>
                  <button type="button" className="btn-ghost" onClick={() => setPwdOpen(true)}>Cambiar contraseña</button>
                </dd>
              </div>
            </dl>
            <p className="mt-2 text-xs text-muted">
              Por seguridad la contraseña no se puede mostrar. ¿Entraste con Google y quieres crear una?{" "}
              <Link to="/recuperar" className="font-semibold text-brand-dark underline">Usa “Olvidé mi contraseña”</Link>.
            </p>
          </section>

          {/* ---- Actividad */}
          <section className="mt-6">
            <h2 className="font-display text-lg font-bold text-navy-900">Mi actividad</h2>
            {tiquetesQuery.isLoading && <div className="mt-3"><LoadingState message="Cargando actividad…" /></div>}
            {tiquetesQuery.isError && (
              <div className="mt-3">
                {isPendingFeature(tiquetesQuery.error)
                  ? <EmptyState>Tu historial de viajes estará disponible cuando el módulo de ventas esté listo.</EmptyState>
                  : <ErrorState message={errorText(tiquetesQuery.error, "No fue posible consultar tus viajes")} />}
              </div>
            )}
            {tiquetesQuery.data && (
              <>
                <div className="mt-3 grid gap-4 sm:grid-cols-3">
                  <div className="card"><p className="text-sm text-muted">Viajes realizados y por realizar</p><p className="mt-1 font-display text-2xl font-bold text-navy-900">{activity.trips}</p></div>
                  <div className="card"><p className="text-sm text-muted">Total invertido</p><p className="mt-1 font-display text-2xl font-bold text-navy-900">{formatMoney(activity.spent)}</p></div>
                  <div className="card"><p className="text-sm text-muted">Destino más frecuente</p><p className="mt-1 font-display text-2xl font-bold text-navy-900">{activity.top ?? "—"}</p></div>
                </div>

                <div className="mt-4 grid gap-4 lg:grid-cols-2">
                  <div className="card">
                    <h3 className="font-display text-base font-bold text-navy-900">Próximos viajes</h3>
                    {activity.upcoming.length === 0
                      ? <p className="mt-2 text-sm text-slate-600">No tienes viajes próximos. <Link to="/viajes" className="font-semibold text-brand-dark underline">Buscar viajes</Link></p>
                      : <ul className="mt-2">{activity.upcoming.map((t) => <TripRow key={t.key} trip={t} />)}</ul>}
                  </div>
                  <div className="card">
                    <h3 className="font-display text-base font-bold text-navy-900">Historial</h3>
                    {activity.past.length === 0
                      ? <p className="mt-2 text-sm text-slate-600">Aún no tienes viajes anteriores.</p>
                      : <ul className="mt-2">{activity.past.slice(0, 5).map((t) => <TripRow key={t.key} trip={t} />)}</ul>}
                    {activity.cancelled.length > 0 && (
                      <p className="mt-3 text-xs text-muted">Viajes cancelados: {activity.cancelled.length}</p>
                    )}
                  </div>
                </div>
                <p className="mt-3 text-sm">
                  <Link to="/mis-tiquetes" className="font-semibold text-brand-dark underline">Ver todos mis tiquetes y solicitar cancelaciones</Link>
                </p>
              </>
            )}
          </section>

          {/* ---- Sesiones */}
          <section className="card mt-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="font-display text-lg font-bold text-navy-900">Sesiones activas</h2>
                <p className="mt-1 text-sm text-slate-600">Dispositivos o navegadores donde tu cuenta está abierta. Cada sesión dura 30 minutos.</p>
              </div>
              <button
                type="button"
                className="btn-secondary"
                disabled={cerrarOtrasMutation.isPending || (sesionesQuery.data?.length ?? 0) <= 1}
                onClick={() => cerrarOtrasMutation.mutate()}
              >
                {cerrarOtrasMutation.isPending ? "Cerrando…" : "Cerrar las demás sesiones"}
              </button>
            </div>
            {sesionesQuery.isLoading && <div className="mt-3"><LoadingState message="Cargando sesiones…" /></div>}
            {sesionesQuery.isError && <div className="mt-3"><ErrorState message={errorText(sesionesQuery.error, "No fue posible consultar las sesiones")} /></div>}
            <ul className="mt-3">
              {sesionesQuery.data?.map((s) => (
                <li key={s.id_sesion} className="flex flex-wrap items-center justify-between gap-2 border-t border-line py-3 text-sm first:border-t-0">
                  <span className="flex items-center gap-2 text-ink">
                    <ClockIcon className="h-4 w-4 text-slate-500" />
                    Iniciada el {formatDateTime(s.creada_en)}
                  </span>
                  <span className="flex items-center gap-3 text-slate-600">
                    Vence {formatDateTime(s.fecha_expiracion)}
                    {s.actual && <span className="status-pill bg-emerald-100 text-emerald-800">Esta sesión</span>}
                  </span>
                </li>
              ))}
            </ul>
            {cerrarOtrasMutation.isError && <p className="field-error" role="alert">{errorText(cerrarOtrasMutation.error, "No se pudieron cerrar las sesiones")}</p>}
          </section>

          <div className="mt-6 flex justify-end">
            <button type="button" className="btn-navy" onClick={logout}>Cerrar sesión</button>
          </div>
        </>
      )}

      {/* ---- Modal cambiar contraseña */}
      <Modal
        open={pwdOpen}
        onClose={closePwdModal}
        title="Cambiar contraseña"
        footer={
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <button type="button" className="btn-secondary" onClick={closePwdModal}>Cancelar</button>
            <button type="submit" form="form-cambiar-password" className="btn-primary" disabled={pwdMutation.isPending}>
              {pwdMutation.isPending ? "Guardando…" : "Guardar contraseña"}
            </button>
          </div>
        }
      >
        <form id="form-cambiar-password" onSubmit={submitPassword} className="space-y-4" noValidate>
          <div>
            <label className="label-field" htmlFor="pwd-actual">Contraseña actual</label>
            <input id="pwd-actual" type="password" autoComplete="current-password" className="input-field" value={actual} onChange={(e) => setActual(e.target.value)} required />
          </div>
          <div>
            <label className="label-field" htmlFor="pwd-nueva">Nueva contraseña</label>
            <input id="pwd-nueva" type="password" autoComplete="new-password" className="input-field" value={nueva} onChange={(e) => setNueva(e.target.value)} required />
            <p className="mt-1 text-xs text-muted">Mínimo 8 caracteres.</p>
          </div>
          <div>
            <label className="label-field" htmlFor="pwd-confirmar">Confirmar nueva contraseña</label>
            <input id="pwd-confirmar" type="password" autoComplete="new-password" className="input-field" value={confirmar} onChange={(e) => setConfirmar(e.target.value)} required />
          </div>
          {(pwdError || pwdMutation.isError) && (
            <p className="field-error" role="alert">{pwdError ?? errorText(pwdMutation.error, "No se pudo cambiar la contraseña")}</p>
          )}
          <p className="text-xs text-muted">Al cambiarla se cerrarán tus otras sesiones; esta seguirá abierta.</p>
        </form>
      </Modal>
    </div>
  );
}