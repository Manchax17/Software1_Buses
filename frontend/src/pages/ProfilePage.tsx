import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "../components/Feedback";
import { CheckCircleIcon, ClockIcon } from "../components/Icons";
import { Modal } from "../components/Modal";
import {
  PendingPurchaseNotice,
  PendingPurchaseQueryError,
} from "../components/PendingPurchaseNotice";
import { StatusBadge } from "../components/StatusBadge";
import { api, isPendingFeature } from "../lib/api";
import { useAuth } from "../lib/auth";
import { formatDateTime, formatMoney } from "../lib/format";
import type { Tiquete } from "../lib/types";
import { usePendingPurchase } from "../lib/usePendingPurchase";

// Un viaje agrupa las sillas de una misma compra en un mismo viaje.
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
          {trip.tickets.map((ticket) => ticket.numero_silla).join(", ")}
        </p>
      </div>
      <StatusBadge estado={first.estado} />
    </li>
  );
}

function TripList({
  title,
  trips,
  empty,
}: {
  title: string;
  trips: Trip[];
  empty: string;
}) {
  return (
    <div className="card">
      <h3 className="font-display text-base font-bold text-navy-900">{title}</h3>
      {trips.length === 0 ? (
        <p className="mt-2 text-sm text-slate-600">{empty}</p>
      ) : (
        <ul className="mt-2">
          {trips.map((trip) => (
            <TripRow key={trip.key} trip={trip} />
          ))}
        </ul>
      )}
    </div>
  );
}

export function ProfilePage() {
  const { user: authUser, updateUser, logout } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);

  const [editingName, setEditingName] = useState(false);
  const [nombre, setNombre] = useState("");

  const [passwordOpen, setPasswordOpen] = useState(false);
  const [actual, setActual] = useState("");
  const [nueva, setNueva] = useState("");
  const [confirmar, setConfirmar] = useState("");
  const [passwordError, setPasswordError] = useState<string | null>(null);

  const cuentaId = useId();
  const seguridadId = useId();
  const actividadId = useId();
  const sesionesId = useId();
  const compraId = useId();

  // Las claves llevan el identificador de la cuenta: la caché de un usuario no
  // puede servirse a otro que use el mismo navegador.
  const usuarioId = authUser?.id_usuario;
  const perfilQuery = useQuery({
    queryKey: ["perfil", usuarioId],
    queryFn: api.me,
  });
  const tiquetesQuery = useQuery({
    queryKey: ["tiquetes", usuarioId],
    queryFn: api.getMisTiquetes,
  });
  const sesionesQuery = useQuery({
    queryKey: ["sesiones", usuarioId],
    queryFn: api.getSesiones,
  });

  // La compra pendiente se lee del hook compartido: ni una consulta propia ni
  // una copia del estado que ya administra la cabecera.
  const {
    compra: pendiente,
    isLoading: pendienteCargando,
    error: pendienteError,
    refetch: refetchPendiente,
    esSesionExpirada: pendienteSesionExpirada,
  } = usePendingPurchase();

  // El usuario verificado en la sesión evita el parpadeo mientras se refresca
  // el perfil desde el servidor.
  const user = perfilQuery.data ?? authUser;

  const nombreMutation = useMutation({
    mutationFn: (value: string) => api.updateMe({ nombre: value }),
    onSuccess: (actualizado) => {
      setEditingName(false);
      setNotice("Nombre actualizado.");
      queryClient.setQueryData(["perfil", usuarioId], actualizado);
      // El encabezado comparte el usuario autenticado: se actualiza sin re-login.
      updateUser(actualizado);
    },
  });

  const passwordMutation = useMutation({
    mutationFn: () => api.changePassword(actual, nueva),
    onSuccess: (data) => {
      closePassword();
      setNotice(data.detail);
      // Cambiar la contraseña cierra las demás sesiones en el servidor.
      void queryClient.invalidateQueries({ queryKey: ["sesiones"] });
    },
  });

  const cerrarOtrasMutation = useMutation({
    mutationFn: api.cerrarOtrasSesiones,
    onSuccess: (data) => {
      const plural = data.cerradas === 1 ? "sesión" : "sesiones";
      setNotice(
        data.cerradas === 0
          ? "No había otras sesiones activas."
          : `Se cerraron ${data.cerradas} ${plural} en otros dispositivos.`,
      );
      void queryClient.invalidateQueries({ queryKey: ["sesiones"] });
    },
  });

  function closePassword() {
    setPasswordOpen(false);
    setActual("");
    setNueva("");
    setConfirmar("");
    setPasswordError(null);
    passwordMutation.reset();
  }

  function submitPassword(event: FormEvent) {
    event.preventDefault();
    if (nueva.length < 8) {
      setPasswordError("La nueva contraseña debe tener al menos 8 caracteres.");
      return;
    }
    if (nueva.length > 72) {
      setPasswordError("La nueva contraseña admite máximo 72 caracteres.");
      return;
    }
    if (nueva !== confirmar) {
      setPasswordError("La confirmación no coincide.");
      return;
    }
    if (nueva === actual) {
      setPasswordError("La nueva contraseña debe ser distinta de la actual.");
      return;
    }
    setPasswordError(null);
    passwordMutation.mutate();
  }

  async function closeCurrentSession() {
    await logout();
    navigate("/ingresar", { replace: true });
  }

  // S9: la actividad se deriva de los tiquetes emitidos, sin consultas extra.
  const activity = useMemo(() => {
    const todos = tiquetesQuery.data ?? [];
    const vigentes = todos.filter((ticket) => ticket.estado === "VENDIDO");
    const ahora = Date.now();
    const viajes = groupTrips(vigentes);
    const porSalida = (a: Trip, b: Trip) =>
      a.tickets[0].fecha_hora_salida.localeCompare(b.tickets[0].fecha_hora_salida);

    const proximos = viajes
      .filter((trip) => new Date(trip.tickets[0].fecha_hora_salida).getTime() > ahora)
      .sort(porSalida);
    const anteriores = viajes
      .filter((trip) => new Date(trip.tickets[0].fecha_hora_salida).getTime() <= ahora)
      .sort((a, b) => porSalida(b, a));
    const cancelados = groupTrips(
      todos.filter((ticket) => ticket.estado === "CANCELADO"),
    ).sort((a, b) => porSalida(b, a));

    // Importe de los tiquetes vigentes (emitidos y no cancelados). No es un
    // balance ni un gasto neto: los tiquetes cancelados quedan fuera.
    const importeVigente = vigentes.reduce(
      (sum, ticket) => sum + Number(ticket.precio),
      0,
    );

    const conteo = new Map<string, number>();
    for (const trip of viajes) {
      const destino = trip.tickets[0].destino;
      conteo.set(destino, (conteo.get(destino) ?? 0) + 1);
    }
    const destinoFrecuente =
      [...conteo.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;

    return {
      viajes: viajes.length,
      importeVigente,
      destinoFrecuente,
      proximos,
      anteriores,
      cancelados,
    };
  }, [tiquetesQuery.data]);

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <h1 className="section-title">Mi perfil</h1>
      <p className="section-subtitle">
        Tus datos, tu actividad y la seguridad de tu cuenta.
      </p>

      {notice && (
        <div
          className="mt-5 flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900"
          role="status"
        >
          <CheckCircleIcon className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <p>{notice}</p>
        </div>
      )}

      {user && (
        <>
          <section className="card mt-6" aria-labelledby={cuentaId}>
            <h2 id={cuentaId} className="font-display text-lg font-bold text-navy-900">
              Cuenta
            </h2>
            <div className="mt-4 flex flex-wrap items-center gap-4">
              <div
                className="flex h-16 w-16 items-center justify-center rounded-full bg-navy-900 font-display text-xl font-bold text-white"
                aria-hidden="true"
              >
                {initials(user.nombre)}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate font-display text-xl font-bold text-navy-900">
                  {user.nombre}
                </p>
                <p className="truncate text-sm text-slate-600">{user.correo}</p>
              </div>
              <StatusBadge estado={user.estado} />
            </div>

            <dl className="mt-6 divide-y divide-line border-t border-line text-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 py-4">
                <dt className="font-semibold text-navy-900">Nombre</dt>
                <dd className="flex-1 sm:text-right">
                  {editingName ? (
                    <form
                      className="flex flex-wrap items-center gap-2 sm:justify-end"
                      onSubmit={(event) => {
                        event.preventDefault();
                        nombreMutation.mutate(nombre.trim());
                      }}
                    >
                      <label className="sr-only" htmlFor="perfil-nombre">
                        Nombre
                      </label>
                      <input
                        id="perfil-nombre"
                        className="input-field max-w-xs"
                        value={nombre}
                        minLength={2}
                        maxLength={120}
                        required
                        onChange={(event) => setNombre(event.target.value)}
                      />
                      <button
                        type="submit"
                        className="btn-primary"
                        disabled={nombreMutation.isPending || nombre.trim().length < 2}
                      >
                        {nombreMutation.isPending ? "Guardando…" : "Guardar"}
                      </button>
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => {
                          setEditingName(false);
                          nombreMutation.reset();
                        }}
                      >
                        Cancelar
                      </button>
                    </form>
                  ) : (
                    <span className="flex items-center gap-3 sm:justify-end">
                      <span className="text-ink">{user.nombre}</span>
                      <button
                        type="button"
                        className="btn-ghost"
                        onClick={() => {
                          setNombre(user.nombre);
                          setEditingName(true);
                        }}
                      >
                        Editar
                      </button>
                    </span>
                  )}
                  {nombreMutation.isError && (
                    <p className="field-error" role="alert">
                      {errorText(
                        nombreMutation.error,
                        "No se pudo actualizar el nombre",
                      )}
                    </p>
                  )}
                </dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 py-4">
                <dt className="font-semibold text-navy-900">Correo electrónico</dt>
                <dd className="text-ink">
                  {user.correo}
                  <span className="ml-2 text-xs text-muted">Solo lectura</span>
                </dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 py-4">
                <dt className="font-semibold text-navy-900">Rol</dt>
                <dd className="text-ink">
                  {user.rol === "ADMINISTRADOR" ? "Administrador" : "Cliente"}
                </dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 py-4">
                <dt className="font-semibold text-navy-900">Estado</dt>
                <dd>
                  <StatusBadge estado={user.estado} />
                </dd>
              </div>
            </dl>
          </section>

          <section className="card mt-6" aria-labelledby={seguridadId}>
            <h2 id={seguridadId} className="font-display text-lg font-bold text-navy-900">
              Seguridad
            </h2>
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm">
              <div>
                <p className="font-semibold text-navy-900">Contraseña</p>
                <p className="mt-1 tracking-widest text-ink">
                  <span aria-hidden="true">••••••••</span>
                  <span className="sr-only">Contraseña no visible</span>
                </p>
              </div>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setPasswordOpen(true)}
              >
                Cambiar contraseña
              </button>
            </div>
            <p className="mt-3 text-xs text-muted">
              Por seguridad la contraseña no se puede mostrar. Si entraste con
              Google y quieres crear una, usa{" "}
              <Link to="/recuperar" className="font-semibold text-brand-dark underline">
                “Olvidé mi contraseña”
              </Link>
              .
            </p>
          </section>

          <section className="mt-6" aria-labelledby={actividadId}>
            <h2 id={actividadId} className="font-display text-lg font-bold text-navy-900">
              Mi actividad
            </h2>

            {tiquetesQuery.isLoading && (
              <div className="mt-3">
                <LoadingState message="Cargando actividad…" />
              </div>
            )}

            {tiquetesQuery.isError && (
              <div className="mt-3">
                {isPendingFeature(tiquetesQuery.error) ? (
                  <EmptyState>
                    Tu historial de viajes estará disponible cuando el módulo de
                    ventas esté listo.
                  </EmptyState>
                ) : (
                  <ErrorState
                    message={errorText(
                      tiquetesQuery.error,
                      "No fue posible consultar tus viajes",
                    )}
                  />
                )}
              </div>
            )}

            {tiquetesQuery.data && (
              <>
                <dl className="mt-3 grid gap-4 sm:grid-cols-3">
                  <div className="card">
                    <dt className="text-sm text-muted">Viajes registrados</dt>
                    <dd className="mt-1 font-display text-2xl font-bold text-navy-900">
                      {activity.viajes}
                    </dd>
                  </div>
                  <div className="card">
                    <dt className="text-sm text-muted">Importe de tiquetes vigentes</dt>
                    <dd className="mt-1 font-display text-2xl font-bold text-navy-900">
                      {formatMoney(activity.importeVigente)}
                    </dd>
                  </div>
                  <div className="card">
                    <dt className="text-sm text-muted">Destino más frecuente</dt>
                    <dd className="mt-1 font-display text-2xl font-bold text-navy-900">
                      {activity.destinoFrecuente ?? "—"}
                    </dd>
                  </div>
                </dl>

                <div className="mt-4 grid gap-4 lg:grid-cols-2">
                  <TripList
                    title="Próximos viajes"
                    trips={activity.proximos}
                    empty="No tienes viajes próximos."
                  />
                  <TripList
                    title="Viajes anteriores"
                    trips={activity.anteriores}
                    empty="Aún no tienes viajes anteriores."
                  />
                </div>

                <div className="mt-4">
                  <TripList
                    title="Viajes cancelados"
                    trips={activity.cancelados}
                    empty="No tienes viajes cancelados."
                  />
                </div>

                <p className="mt-3 text-sm">
                  <Link
                    to="/mis-tiquetes"
                    className="font-semibold text-brand-dark underline"
                  >
                    Ver todos mis tiquetes y solicitar cancelaciones
                  </Link>
                </p>
              </>
            )}
          </section>

          {(pendienteCargando || pendienteError || pendiente) && (
            <section className="mt-6" aria-labelledby={compraId}>
              <h2 id={compraId} className="font-display text-lg font-bold text-navy-900">
                Compra pendiente
              </h2>
              <div className="mt-3 space-y-3">
                {pendienteCargando && !pendienteError && (
                  <LoadingState message="Consultando tu compra pendiente…" />
                )}
                <PendingPurchaseQueryError
                  error={pendienteError}
                  esSesionExpirada={pendienteSesionExpirada}
                  onRetry={() => void refetchPendiente()}
                />
                {pendiente && (
                  <PendingPurchaseNotice
                    compra={pendiente}
                    compacta
                    onContinue={() =>
                      navigate(`/compra?id_viaje=${pendiente.id_viaje}&continuar=1`)
                    }
                    onAbandoned={() => undefined}
                  />
                )}
              </div>
            </section>
          )}

          <section className="card mt-6" aria-labelledby={sesionesId}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 id={sesionesId} className="font-display text-lg font-bold text-navy-900">
                  Sesiones activas
                </h2>
                <p className="mt-1 text-sm text-slate-600">
                  Dispositivos o navegadores donde tu cuenta está abierta.
                </p>
              </div>
              <button
                type="button"
                className="btn-secondary"
                disabled={
                  cerrarOtrasMutation.isPending ||
                  (sesionesQuery.data?.length ?? 0) <= 1
                }
                onClick={() => cerrarOtrasMutation.mutate()}
              >
                {cerrarOtrasMutation.isPending
                  ? "Cerrando…"
                  : "Cerrar las demás sesiones"}
              </button>
            </div>

            {sesionesQuery.isLoading && (
              <div className="mt-3">
                <LoadingState message="Cargando sesiones…" />
              </div>
            )}
            {sesionesQuery.isError && (
              <div className="mt-3">
                <ErrorState
                  message={errorText(
                    sesionesQuery.error,
                    "No fue posible consultar las sesiones",
                  )}
                />
              </div>
            )}

            <ul className="mt-3">
              {sesionesQuery.data?.map((sesion) => (
                // El contrato no expone `id_sesion`: `creada_en` identifica cada
                // elemento de la lista.
                <li
                  key={sesion.creada_en}
                  className="flex flex-wrap items-center justify-between gap-2 border-t border-line py-3 text-sm first:border-t-0"
                >
                  <span className="flex items-center gap-2 text-ink">
                    <ClockIcon className="h-4 w-4 text-slate-500" aria-hidden="true" />
                    Iniciada el {formatDateTime(sesion.creada_en)}
                  </span>
                  <span className="flex flex-wrap items-center gap-3 text-slate-600">
                    Vence {formatDateTime(sesion.fecha_expiracion)}
                    {sesion.actual && (
                      <span className="status-pill bg-emerald-100 text-emerald-800">
                        Esta sesión
                      </span>
                    )}
                  </span>
                </li>
              ))}
            </ul>

            {cerrarOtrasMutation.isError && (
              <p className="field-error" role="alert">
                {errorText(
                  cerrarOtrasMutation.error,
                  "No se pudieron cerrar las sesiones",
                )}
              </p>
            )}

            <div className="mt-4 flex justify-end border-t border-line pt-4">
              <button type="button" className="btn-navy" onClick={() => void closeCurrentSession()}>
                Cerrar sesión
              </button>
            </div>
          </section>
        </>
      )}

      <Modal
        open={passwordOpen}
        onClose={closePassword}
        title="Cambiar contraseña"
        footer={
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <button type="button" className="btn-secondary" onClick={closePassword}>
              Cancelar
            </button>
            <button
              type="submit"
              form="form-cambiar-password"
              className="btn-primary"
              disabled={passwordMutation.isPending}
            >
              {passwordMutation.isPending ? "Guardando…" : "Guardar contraseña"}
            </button>
          </div>
        }
      >
        <form
          id="form-cambiar-password"
          onSubmit={submitPassword}
          className="space-y-4"
          noValidate
        >
          <div>
            <label className="label-field" htmlFor="pwd-actual">
              Contraseña actual
            </label>
            <input
              id="pwd-actual"
              type="password"
              autoComplete="current-password"
              className="input-field"
              value={actual}
              onChange={(event) => setActual(event.target.value)}
              required
            />
          </div>
          <div>
            <label className="label-field" htmlFor="pwd-nueva">
              Nueva contraseña
            </label>
            <input
              id="pwd-nueva"
              type="password"
              autoComplete="new-password"
              className="input-field"
              value={nueva}
              onChange={(event) => setNueva(event.target.value)}
              required
            />
            <p className="mt-1 text-xs text-muted">Mínimo 8 caracteres.</p>
          </div>
          <div>
            <label className="label-field" htmlFor="pwd-confirmar">
              Confirmar nueva contraseña
            </label>
            <input
              id="pwd-confirmar"
              type="password"
              autoComplete="new-password"
              className="input-field"
              value={confirmar}
              onChange={(event) => setConfirmar(event.target.value)}
              required
            />
          </div>
          {(passwordError || passwordMutation.isError) && (
            <p className="field-error" role="alert">
              {passwordError ??
                errorText(
                  passwordMutation.error,
                  "No se pudo cambiar la contraseña",
                )}
            </p>
          )}
          <p className="text-xs text-muted">
            Al cambiarla, las demás sesiones se cerrarán; esta seguirá abierta.
          </p>
        </form>
      </Modal>
    </div>
  );
}
