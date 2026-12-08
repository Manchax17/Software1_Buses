import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { EmptyState, ErrorState, LoadingState } from "../components/Feedback";
import {
  AlertTriangleIcon,
  CheckCircleIcon,
  ClockIcon,
  SeatIcon,
} from "../components/Icons";
import { Modal } from "../components/Modal";
import {
  PendingPurchaseNotice,
  PendingPurchaseQueryError,
} from "../components/PendingPurchaseNotice";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import { formatDateTime, formatMoney } from "../lib/format";
import type { Cancelacion, Cotizacion, Tiquete } from "../lib/types";
import { usePendingPurchase } from "../lib/usePendingPurchase";

type TicketGroup = {
  key: string;
  tickets: Tiquete[];
  total: number;
  estado: string;
};

function groupTickets(tickets: Tiquete[]): TicketGroup[] {
  const groups = new Map<string, Tiquete[]>();
  for (const ticket of tickets) {
    const key = `${ticket.id_compra}-${ticket.id_viaje}`;
    const current = groups.get(key) ?? [];
    current.push(ticket);
    groups.set(key, current);
  }

  return [...groups.entries()].map(([key, items]) => ({
    key,
    tickets: items,
    total: items.reduce((sum, item) => sum + Number(item.precio), 0),
    estado: items.some((item) => item.estado === "VENDIDO")
      ? "VENDIDO"
      : "CANCELADO",
  }));
}

function tabClass(activa: boolean): string {
  return [
    "-mb-px rounded-t-md border-b-2 px-4 py-2 text-sm font-semibold transition",
    activa
      ? "border-brand text-brand-dark"
      : "border-transparent text-slate-600 hover:text-navy-900",
  ].join(" ");
}

export function MyTicketsPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [selectedTicket, setSelectedTicket] = useState<Tiquete | null>(null);
  const [quote, setQuote] = useState<Cotizacion | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // Sin elección explícita se abre la sección de la compra pendiente cuando
  // existe, y la de tiquetes en cualquier otro caso.
  const [seleccion, setSeleccion] = useState<"pendientes" | "tiquetes" | null>(null);

  const tiquetesQuery = useQuery({
    queryKey: ["tiquetes"],
    queryFn: api.getMisTiquetes,
  });

  const {
    compra: pendiente,
    isLoading: pendienteCargando,
    error: pendienteError,
    refetch: refetchPendiente,
    esSesionExpirada: pendienteSesionExpirada,
  } = usePendingPurchase();
  const activa = seleccion ?? (pendiente ? "pendientes" : "tiquetes");

  const cotizacionMutation = useMutation({
    mutationFn: (tiqueteId: number) => api.getCotizacion(tiqueteId),
    onSuccess: (data) => setQuote(data),
  });

  const cancelarMutation = useMutation({
    mutationFn: (tiqueteId: number) => api.cancelarTiquete(tiqueteId),
    onSuccess: (data: Cancelacion) => {
      setNotice(
        `Tiquete cancelado. Reembolso simulado: ${formatMoney(
          data.monto_reembolso,
        )} (${data.porcentaje_reembolso} %).`,
      );
      setSelectedTicket(null);
      setQuote(null);
      queryClient.invalidateQueries({ queryKey: ["tiquetes"] });
    },
  });

  const groups = useMemo(
    () => groupTickets(tiquetesQuery.data ?? []),
    [tiquetesQuery.data],
  );

  const openQuote = (ticket: Tiquete) => {
    setSelectedTicket(ticket);
    setQuote(null);
    cotizacionMutation.mutate(ticket.id_tiquete);
  };

  const closeModal = () => {
    setSelectedTicket(null);
    setQuote(null);
    cancelarMutation.reset();
  };

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <div>
        <h1 className="section-title">Mis Tiquetes</h1>
        <p className="section-subtitle">
          Gestiona tus viajes y solicita cancelaciones.
        </p>
      </div>

      {notice && (
        <div className="mt-5 flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
          <CheckCircleIcon className="mt-0.5 h-5 w-5 shrink-0" />
          <p>{notice}</p>
        </div>
      )}

      {/* Un fallo de consulta nunca equivale a "no hay compras pendientes". */}
      {pendienteError && activa !== "pendientes" && (
        <div className="mt-5">
          <PendingPurchaseQueryError
            error={pendienteError}
            esSesionExpirada={pendienteSesionExpirada}
            onRetry={() => void refetchPendiente()}
          />
        </div>
      )}

      <div
        className="mt-6 flex flex-wrap gap-2 border-b border-line"
        role="tablist"
        aria-label="Compras y tiquetes"
      >
        <button
          id="tab-pendientes"
          type="button"
          role="tab"
          aria-selected={activa === "pendientes"}
          aria-controls="panel-pendientes"
          className={tabClass(activa === "pendientes")}
          onClick={() => setSeleccion("pendientes")}
        >
          Compras pendientes{pendiente ? " (1)" : ""}
        </button>
        <button
          id="tab-tiquetes"
          type="button"
          role="tab"
          aria-selected={activa === "tiquetes"}
          aria-controls="panel-tiquetes"
          className={tabClass(activa === "tiquetes")}
          onClick={() => setSeleccion("tiquetes")}
        >
          Tiquetes adquiridos
        </button>
      </div>

      {activa === "pendientes" ? (
        <div
          id="panel-pendientes"
          role="tabpanel"
          aria-labelledby="tab-pendientes"
          className="mt-6"
        >
          {pendienteCargando && (
            <LoadingState message="Consultando tu compra pendiente…" />
          )}
          <PendingPurchaseQueryError
            error={pendienteError}
            esSesionExpirada={pendienteSesionExpirada}
            onRetry={() => void refetchPendiente()}
          />
          {!pendienteCargando && !pendienteError && pendiente && (
            <PendingPurchaseNotice
              compra={pendiente}
              onContinue={() =>
                navigate(`/compra?id_viaje=${pendiente.id_viaje}&continuar=1`)
              }
              onAbandoned={() => undefined}
            />
          )}
          {!pendienteCargando && !pendienteError && !pendiente && (
            <EmptyState>
              No tienes compras pendientes.{" "}
              <Link to="/viajes" className="font-semibold text-brand-dark underline">
                Buscar viajes
              </Link>
            </EmptyState>
          )}
        </div>
      ) : (
        <div
          id="panel-tiquetes"
          role="tabpanel"
          aria-labelledby="tab-tiquetes"
          className="mt-6"
        >

          {tiquetesQuery.isLoading && (
            <div>
              <LoadingState message="Cargando tiquetes…" />
            </div>
          )}
          {tiquetesQuery.isError && (
            <div>
              <ErrorState
                message={
                  tiquetesQuery.error instanceof Error
                    ? tiquetesQuery.error.message
                    : "No fue posible consultar los tiquetes"
                }
              />
            </div>
          )}

          {tiquetesQuery.data && tiquetesQuery.data.length === 0 && (
            <div>
              <EmptyState>
                Aún no tienes tiquetes.{" "}
                <Link to="/viajes" className="font-semibold text-brand-dark underline">
                  Buscar viajes
                </Link>
              </EmptyState>
            </div>
          )}

          <div className="space-y-4">
            {groups.map((group) => {
              const first = group.tickets[0];
              return (
                <article key={group.key} className="card">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="font-display text-xl font-bold text-navy-900">
                        {first.origen} → {first.destino}
                      </h2>
                      <p className="mt-1 text-sm text-slate-600">
                        Fecha: {formatDateTime(first.fecha_hora_salida)}
                      </p>
                      <p className="text-sm text-slate-600">
                        Sillas:{" "}
                        {group.tickets.map((ticket) => ticket.numero_silla).join(", ")}
                      </p>
                      <p className="mt-1 text-sm font-semibold text-navy-900">
                        Total pagado: {formatMoney(group.total)}
                      </p>
                    </div>
                    <StatusBadge estado={group.estado} />
                  </div>

                  <div className="mt-4 flex flex-wrap gap-2 border-t border-line pt-4">
                    {group.tickets.map((ticket) =>
                      ticket.estado === "VENDIDO" ? (
                        <button
                          key={ticket.id_tiquete}
                          type="button"
                          className="inline-flex items-center gap-2 rounded-md border border-brand px-3.5 py-2 text-sm font-semibold text-brand-dark transition hover:bg-brand-soft"
                          onClick={() => openQuote(ticket)}
                        >
                          <SeatIcon className="h-4 w-4" />
                          Solicitar cancelación · Silla {ticket.numero_silla}
                        </button>
                      ) : (
                        <span
                          key={ticket.id_tiquete}
                          className="inline-flex flex-wrap items-center gap-2 rounded-md bg-surface px-3.5 py-2 text-sm font-medium text-slate-500"
                        >
                          Silla {ticket.numero_silla} · cancelada
                          {ticket.porcentaje_reembolso != null &&
                            ticket.monto_reembolso != null && (
                              <span className="text-slate-600">
                                · Reembolso {ticket.porcentaje_reembolso} % (
                                {formatMoney(ticket.monto_reembolso)})
                              </span>
                            )}
                        </span>
                      ),
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        </div>
      )}

      <Modal
        open={selectedTicket !== null}
        onClose={closeModal}
        title="Previsualización de Reembolso"
        footer={
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <button type="button" className="btn-secondary" onClick={closeModal}>
              Cancelar
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={!quote || cancelarMutation.isPending}
              onClick={() => {
                if (selectedTicket) {
                  cancelarMutation.mutate(selectedTicket.id_tiquete);
                }
              }}
            >
              {cancelarMutation.isPending
                ? "Procesando…"
                : "Confirmar Reembolso"}
            </button>
          </div>
        }
      >
        {selectedTicket && (
          <div>
            <p className="text-sm text-slate-600">
              Estás a punto de cancelar el tiquete de la Silla{" "}
              <strong className="text-navy-900">{selectedTicket.numero_silla}</strong>.
            </p>

            {cotizacionMutation.isPending && (
              <div className="mt-4">
                <LoadingState message="Calculando reembolso…" />
              </div>
            )}

            {cotizacionMutation.isError && (
              <div className="mt-4">
                <ErrorState
                  message={
                    cotizacionMutation.error instanceof Error
                      ? cotizacionMutation.error.message
                      : "No fue posible calcular el reembolso"
                  }
                />
              </div>
            )}

            {quote && (
              <>
                <dl className="mt-4 rounded-xl bg-surface p-4 text-sm">
                  <div className="flex items-center justify-between py-1">
                    <dt className="text-slate-600">Anticipación del viaje</dt>
                    <dd className="font-semibold text-navy-900">
                      {quote.anticipacion_horas} horas
                    </dd>
                  </div>
                  <div className="flex items-center justify-between py-1">
                    <dt className="text-slate-600">Porcentaje aplicado</dt>
                    <dd className="font-semibold text-navy-900">
                      {quote.porcentaje_reembolso} %
                    </dd>
                  </div>
                  <div className="mt-2 flex items-end justify-between border-t border-line pt-3">
                    <dt className="font-display text-base font-bold text-navy-900">
                      Monto a devolver
                    </dt>
                    <dd className="font-display text-2xl font-bold text-navy-900">
                      {formatMoney(quote.monto_reembolso)}
                    </dd>
                  </div>
                </dl>

                <p className="mt-4 flex items-start gap-2 text-xs leading-relaxed text-slate-500">
                  <AlertTriangleIcon className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                  La silla quedará disponible para otros usuarios. El monto es
                  calculado por el servidor; esta interfaz no lo modifica.
                </p>
              </>
            )}

            {cancelarMutation.isError && (
              <p className="mt-3 text-sm font-medium text-red-600" role="alert">
                {cancelarMutation.error instanceof Error
                  ? cancelarMutation.error.message
                  : "No fue posible cancelar el tiquete"}
              </p>
            )}

            <p className="mt-4 flex items-center gap-2 text-xs text-slate-500">
              <ClockIcon className="h-4 w-4" />
              La cotización se actualiza al abrir este diálogo.
            </p>
          </div>
        )}
      </Modal>
    </div>
  );
}
