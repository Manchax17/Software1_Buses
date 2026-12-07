import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ErrorState, LoadingState } from "../components/Feedback";
import {
  AlertTriangleIcon,
  CheckCircleIcon,
  ClockIcon,
} from "../components/Icons";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import type { WompiEstado } from "../lib/types";

// Reintentos acotados: el retorno del navegador no confirma nada, así que se
// consulta al servidor con espera creciente y se abandona a los 30 segundos.
const POLL_DELAYS_MS = [500, 750, 1000, 1500, 2000, 2500, 3000, 3000, 3000, 3000, 3000, 3000];
const POLL_BUDGET_MS = 30_000;

function isTerminal(estado: WompiEstado): boolean {
  return estado.estado_operativo === "EMITIDO" || estado.estado_operativo === "REVISION_MANUAL";
}

const HEADINGS: Record<WompiEstado["estado_operativo"], string> = {
  EMITIDO: "Pago aprobado y tiquetes emitidos",
  REVISION_MANUAL: "Tu pago está en revisión",
  PENDIENTE: "Estamos confirmando tu pago",
};

export function PurchaseResultPage() {
  const { idCompra } = useParams();
  const compraId = idCompra && /^\d+$/.test(idCompra) ? Number(idCompra) : null;

  const [estado, setEstado] = useState<WompiEstado | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [consultando, setConsultando] = useState(false);
  const [agotado, setAgotado] = useState(false);
  const [intento, setIntento] = useState(0);

  useEffect(() => {
    if (compraId === null) return;
    let cancelled = false;
    let timer: number | undefined;
    let step = 0;
    const startedAt = Date.now();

    const programar = () => {
      const restante = POLL_BUDGET_MS - (Date.now() - startedAt);
      if (restante <= 0) {
        setConsultando(false);
        setAgotado(true);
        return;
      }
      const espera = Math.min(POLL_DELAYS_MS[Math.min(step, POLL_DELAYS_MS.length - 1)], restante);
      step += 1;
      timer = window.setTimeout(consultar, espera);
    };

    async function consultar() {
      if (cancelled) return;
      setConsultando(true);
      try {
        const data = await api.getEstadoPagoWompi(compraId as number);
        if (cancelled) return;
        setEstado(data);
        setError(null);
        setAgotado(false);
        if (isTerminal(data)) {
          setConsultando(false);
          return;
        }
        programar();
      } catch (failure) {
        if (cancelled) return;
        setError(
          failure instanceof Error
            ? failure.message
            : "No fue posible consultar el estado del pago",
        );
        programar();
      }
    }

    consultar();

    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [compraId, intento]);

  if (compraId === null) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
        <ErrorState message="No encontramos el identificador de la compra en el enlace. Abre el enlace de retorno de la pasarela o revisa tus compras." />
        <Link
          to="/mis-tiquetes"
          className="mt-4 inline-flex font-semibold text-navy-900 underline decoration-brand decoration-2 underline-offset-4"
        >
          Ir a mis tiquetes
        </Link>
      </div>
    );
  }

  const terminal = estado !== null && isTerminal(estado);
  const emitido = estado?.estado_operativo === "EMITIDO";
  const revision = estado?.estado_operativo === "REVISION_MANUAL";

  return (
    <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
      <h1 className="section-title">Estado de tu compra</h1>
      <p className="section-subtitle">
        Compra {compraId}
        {estado ? ` · Referencia ${estado.referencia}` : ""}
      </p>

      <div className="mt-6 space-y-4">
        {!estado && !error && <LoadingState message="Consultando el estado de tu pago…" />}

        {!estado && error && (
          <ErrorState message={`${error}. Vuelve a intentarlo en unos segundos.`} />
        )}

        {estado && (
          <section
            className={`card ${
              emitido
                ? "border-emerald-200 bg-emerald-50"
                : revision
                  ? "border-amber-200 bg-amber-50"
                  : undefined
            }`}
            aria-live="polite"
            aria-busy={consultando}
          >
            <div className="flex items-start gap-3">
              {emitido ? (
                <CheckCircleIcon className="h-8 w-8 shrink-0 text-emerald-700" />
              ) : revision ? (
                <AlertTriangleIcon className="h-8 w-8 shrink-0 text-amber-600" />
              ) : (
                <ClockIcon className="h-8 w-8 shrink-0 text-brand" />
              )}
              <div className="space-y-3">
                <h2 className="font-display text-2xl font-bold text-navy-900">
                  {HEADINGS[estado.estado_operativo]}
                </h2>
                <p className="text-sm text-slate-700">{estado.mensaje}</p>

                <dl className="flex flex-wrap gap-x-8 gap-y-2 text-sm">
                  <div>
                    <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      Estado del pago
                    </dt>
                    <dd className="mt-1">
                      <StatusBadge estado={estado.estado_financiero} />
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      Estado de la compra
                    </dt>
                    <dd className="mt-1">
                      <StatusBadge estado={estado.estado_operativo} />
                    </dd>
                  </div>
                </dl>

                {consultando && !terminal && (
                  <p className="flex items-center gap-2 text-sm text-slate-600" role="status">
                    <span
                      className="h-4 w-4 animate-spin rounded-full border-2 border-line border-t-brand"
                      aria-hidden="true"
                    />
                    Consultando el estado…
                  </p>
                )}

                {agotado && !terminal && (
                  <div className="rounded-lg border border-line bg-white p-3 text-sm text-slate-700">
                    <p>Seguimos esperando la confirmación del pago. No cierres la reserva.</p>
                    <button
                      type="button"
                      className="btn-secondary mt-3"
                      onClick={() => {
                        setAgotado(false);
                        setIntento((value) => value + 1);
                      }}
                    >
                      Volver a consultar
                    </button>
                  </div>
                )}

                {emitido && (
                  <p className="text-sm font-semibold text-navy-900">
                    Tiquetes emitidos: {estado.tickets.length}
                  </p>
                )}

                {emitido && (
                  <Link
                    to="/mis-tiquetes"
                    className="inline-flex font-semibold text-navy-900 underline decoration-brand decoration-2 underline-offset-4"
                  >
                    Ver mis tiquetes
                  </Link>
                )}
              </div>
            </div>
          </section>
        )}

        <p className="text-xs leading-relaxed text-slate-500">
          La confirmación proviene del servidor: volver desde la pasarela no confirma el pago.
        </p>
      </div>
    </div>
  );
}
