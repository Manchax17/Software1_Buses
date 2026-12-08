import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useReducer, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../lib/api";
import { formatDateTime, formatMoney } from "../lib/format";
import { PENDING_PURCHASE_KEY } from "../lib/usePendingPurchase";
import type { AbandonoCompra, CompraPendiente } from "../lib/types";
import { ClockIcon } from "./Icons";
import { Modal } from "./Modal";

// La clave vive en el hook compartido y se reexporta para no duplicar el
// literal ni romper a quien ya la importaba desde aquí.
export { PENDING_PURCHASE_KEY };

const EXPIRADA =
  "La reserva venció. Vuelve a seleccionar las sillas para intentarlo de nuevo.";

export function formatRemainingTime(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
    .toString()
    .padStart(2, "0");
  const rest = (seconds % 60).toString().padStart(2, "0");
  return `${minutes}:${rest}`;
}

// El tiempo restante siempre se deriva de fecha_hora_expiracion entregada por
// el backend: el intervalo sólo fuerza el re-render, nunca reinicia la cuenta.
export function useRemainingSeconds(expiration: string | undefined): number {
  const [, tick] = useReducer((count: number) => count + 1, 0);

  useEffect(() => {
    if (!expiration) return;
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [expiration]);

  if (!expiration) return 0;
  return Math.max(0, Math.floor((Date.parse(expiration) - Date.now()) / 1000));
}

// S12: al llegar a cero se consulta una sola vez el estado real y se refresca
// la disponibilidad. El guardia por fecha de expiración evita sondeos.
export function usePurchaseCountdown(
  expiration: string | undefined,
  viajeId: number | undefined,
): number {
  const queryClient = useQueryClient();
  const remaining = useRemainingSeconds(expiration);
  const refreshed = useRef<string | null>(null);

  useEffect(() => {
    if (!expiration || remaining > 0) return;
    if (refreshed.current === expiration) return;
    refreshed.current = expiration;
    void queryClient.invalidateQueries({ queryKey: PENDING_PURCHASE_KEY });
    if (viajeId) {
      void queryClient.invalidateQueries({ queryKey: ["viaje", viajeId] });
    }
  }, [expiration, remaining, viajeId, queryClient]);

  return remaining;
}

type Props = {
  compra: CompraPendiente;
  onContinue: () => void;
  onAbandoned: (abandono: AbandonoCompra) => void;
  // Cerrar la advertencia nunca crea ni abandona nada (S5).
  onDismiss?: () => void;
  // Variante compacta para el panel de la cabecera; mismo contenido y nombre
  // accesible, sólo tipografía más ajustada.
  compacta?: boolean;
};

export function PendingPurchaseNotice({
  compra,
  onContinue,
  onAbandoned,
  onDismiss,
  compacta = false,
}: Props) {
  const queryClient = useQueryClient();
  const tituloId = useId();
  const [confirmando, setConfirmando] = useState(false);
  const remaining = usePurchaseCountdown(compra.fecha_hora_expiracion, compra.id_viaje);
  const expirada = remaining === 0;

  const abandono = useMutation({
    mutationFn: () => api.abandonarCompra(compra.id_compra),
    onSuccess: (resultado) => {
      setConfirmando(false);
      // S11: el estado local de la compra se limpia en la página; aquí se
      // refrescan la compra pendiente, el mapa de sillas y la disponibilidad.
      void queryClient.invalidateQueries({ queryKey: PENDING_PURCHASE_KEY });
      void queryClient.invalidateQueries({ queryKey: ["viaje", compra.id_viaje] });
      onAbandoned(resultado);
    },
  });

  const sillas = compra.reservas
    .map((reserva) => reserva.numero_silla ?? String(reserva.id_silla))
    .join(", ");

  return (
    <section
      className={`rounded-xl border border-amber-200 bg-amber-50 shadow-sm ${
        compacta ? "p-4" : "p-6"
      }`}
      aria-labelledby={tituloId}
    >
      <h2
        id={tituloId}
        className={`font-display font-bold text-navy-900 ${
          compacta ? "text-lg" : "text-2xl"
        }`}
      >
        Tienes una compra pendiente
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-slate-700">
        Se han reservado temporalmente algunas sillas para tu viaje. Puedes
        continuar con el pago o abandonar la compra para seleccionar otras
        sillas.
      </p>

      <dl className="mt-5 grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
        <div>
          <dt className="font-semibold text-navy-900">Ruta</dt>
          <dd className="text-slate-700">
            {compra.origen} → {compra.destino}
          </dd>
        </div>
        <div>
          <dt className="font-semibold text-navy-900">Fecha y hora de salida</dt>
          <dd className="text-slate-700">
            {formatDateTime(compra.fecha_hora_salida)}
          </dd>
        </div>
        <div>
          <dt className="font-semibold text-navy-900">Sillas reservadas</dt>
          <dd className="text-slate-700">{sillas || "—"}</dd>
        </div>
        <div>
          <dt className="font-semibold text-navy-900">Pasajeros</dt>
          <dd className="text-slate-700">{compra.pasajeros.length}</dd>
        </div>
        <div>
          <dt className="font-semibold text-navy-900">Total</dt>
          <dd className="text-slate-700">{formatMoney(compra.total)}</dd>
        </div>
        <div>
          <dt className="font-semibold text-navy-900">Tiempo restante</dt>
          <dd
            className={`flex items-center gap-2 font-bold tabular-nums ${
              expirada ? "text-red-600" : "text-navy-900"
            }`}
            aria-live="polite"
          >
            <ClockIcon
              className={`h-4 w-4 ${expirada ? "text-red-600" : "text-brand"}`}
            />
            {formatRemainingTime(remaining)}
          </dd>
        </div>
      </dl>

      {expirada && (
        <p className="mt-4 text-sm font-medium text-red-600" role="alert">
          {EXPIRADA}
        </p>
      )}

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <button
          type="button"
          className="btn-primary"
          disabled={!compra.puede_continuar || expirada}
          onClick={onContinue}
        >
          Continuar con el pago
        </button>
        <button
          type="button"
          className="btn-secondary"
          disabled={!compra.puede_abandonar}
          onClick={() => setConfirmando(true)}
        >
          Abandonar compra
        </button>
        {onDismiss && (
          <button type="button" className="btn-ghost" onClick={onDismiss}>
            Seguir consultando viajes
          </button>
        )}
      </div>

      {!compra.puede_abandonar && compra.motivo_no_abandonable && (
        <p className="mt-3 text-sm leading-relaxed text-slate-600">
          {compra.motivo_no_abandonable}
        </p>
      )}

      <Modal
        open={confirmando}
        onClose={() => {
          if (!abandono.isPending) setConfirmando(false);
        }}
        title="¿Deseas abandonar esta compra?"
        footer={
          <div className="flex flex-wrap justify-end gap-3">
            <button
              type="button"
              className="btn-secondary"
              disabled={abandono.isPending}
              onClick={() => setConfirmando(false)}
            >
              Cancelar
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={abandono.isPending}
              onClick={() => abandono.mutate()}
            >
              {abandono.isPending ? "Abandonando…" : "Sí, abandonar la compra"}
            </button>
          </div>
        }
      >
        <p className="text-sm leading-relaxed text-slate-700">
          Si continúas, perderás las sillas reservadas y estas volverán a estar
          disponibles para otros pasajeros.
        </p>
        {abandono.isError && (
          <p className="mt-3 text-sm font-medium text-red-600" role="alert">
            {abandono.error instanceof Error
              ? abandono.error.message
              : "No fue posible abandonar la compra"}
          </p>
        )}
      </Modal>
    </section>
  );
}

type ErrorProps = {
  error: Error | null;
  esSesionExpirada: boolean;
  onRetry: () => void;
};

// D5: un fallo de la consulta se muestra y se puede reintentar; nunca se
// presenta como si el usuario no tuviera compras pendientes.
export function PendingPurchaseQueryError({
  error,
  esSesionExpirada,
  onRetry,
}: ErrorProps) {
  if (!error) return null;

  if (esSesionExpirada) {
    return (
      <div
        className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        role="alert"
      >
        <p>Tu sesión expiró. Vuelve a ingresar para consultar tu compra pendiente.</p>
        <Link to="/ingresar" className="btn-primary mt-3 inline-flex">
          Volver a ingresar
        </Link>
      </div>
    );
  }

  return (
    <div
      className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
      role="alert"
    >
      <p>
        No pudimos consultar tu compra pendiente, así que no la damos por
        perdida.
      </p>
      <button type="button" className="btn-secondary mt-3" onClick={onRetry}>
        Reintentar consulta
      </button>
    </div>
  );
}
