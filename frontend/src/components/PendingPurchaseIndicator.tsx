import { useEffect, useId, useState } from "react";
import { useNavigate } from "react-router-dom";

import { usePendingPurchase } from "../lib/usePendingPurchase";
import { ClockIcon } from "./Icons";
import {
  PendingPurchaseNotice,
  formatRemainingTime,
  usePurchaseCountdown,
} from "./PendingPurchaseNotice";

// Indicador global de compra pendiente (S3). Consume la consulta compartida:
// no hace peticiones propias y, sin compra activa, no renderiza nada.
export function PendingPurchaseIndicator() {
  const { compra, aviso } = usePendingPurchase();
  const navigate = useNavigate();
  const [abierto, setAbierto] = useState(false);
  const panelId = useId();

  // La compra puede desaparecer (vencida, pagada o abandonada): el panel se
  // cierra solo en lugar de quedarse mostrando datos que ya no existen.
  useEffect(() => {
    if (!compra) setAbierto(false);
  }, [compra]);

  const remaining = usePurchaseCountdown(
    compra?.fecha_hora_expiracion,
    compra?.id_viaje,
  );

  if (!compra) {
    return aviso ? (
      <p
        className="max-w-[240px] rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium text-slate-600"
        role="status"
      >
        {aviso}
      </p>
    ) : null;
  }

  return (
    <div className="relative">
      <button
        type="button"
        className="flex items-center gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm font-semibold text-amber-900 transition hover:bg-amber-100"
        aria-expanded={abierto}
        aria-controls={panelId}
        onClick={() => setAbierto((valor) => !valor)}
      >
        <ClockIcon className="h-4 w-4" />
        Compra pendiente
        <span
          className={`tabular-nums ${
            remaining === 0 ? "text-red-600" : "text-navy-900"
          }`}
        >
          {formatRemainingTime(remaining)}
        </span>
      </button>

      {abierto && (
        <div
          id={panelId}
          role="region"
          aria-label="Compra pendiente"
          className="absolute right-0 z-40 mt-2 w-[min(24rem,calc(100vw-2rem))]"
        >
          <PendingPurchaseNotice
            compacta
            compra={compra}
            onContinue={() => {
              setAbierto(false);
              navigate(`/compra?id_viaje=${compra.id_viaje}&continuar=1`);
            }}
            onAbandoned={() => setAbierto(false)}
          />
        </div>
      )}
    </div>
  );
}
