import { useEffect, useReducer } from "react";

import type { Viaje, ViajeDetalle } from "./types";

export const MAX_SEATS = 5;

function departsInFuture(trip: Viaje, now: number): boolean {
  return Date.parse(trip.fecha_hora_salida) > now;
}

export function isCommercialTrip(trip: Viaje, now = Date.now()): boolean {
  return trip.estado === "PROGRAMADO" && departsInFuture(trip, now) && trip.sillas_disponibles > 0;
}

export function tripPurchaseBlock(trip: ViajeDetalle): string | null {
  if (trip.estado !== "PROGRAMADO") {
    return `Este viaje está en estado ${trip.estado.replaceAll("_", " ")} y no admite compras nuevas.`;
  }
  if (!departsInFuture(trip, Date.now())) return "Este viaje ya salió.";
  if (!(trip.sillas_disponibles > 0) || !trip.sillas.some((seat) => seat.estado === "LIBRE")) {
    return "Este viaje no tiene sillas disponibles.";
  }
  return null;
}

export function unavailableSeatIds(trip: ViajeDetalle, ids: number[]): number[] {
  return ids.filter((id) => !trip.sillas.some((seat) => seat.id_silla === id && seat.estado === "LIBRE"));
}

// Update an open detail/checkout at departure. Click handlers still recheck
// the clock, since browser timers can be delayed and this is only a UI guard.
export function useDepartureClock(departure: string | undefined) {
  const [, refresh] = useReducer((tick: number) => tick + 1, 0);
  useEffect(() => {
    const deadline = departure ? Date.parse(departure) : NaN;
    let timer: number | undefined;
    function schedule() {
      const remaining = deadline - Date.now();
      if (remaining > 0) {
        timer = window.setTimeout(() => {
          refresh();
          schedule();
        }, Math.min(remaining, 2_147_483_647));
      }
    }
    schedule();
    return () => window.clearTimeout(timer);
  }, [departure]);
  return refresh;
}

const COP = new Intl.NumberFormat("es-CO", {
  style: "currency",
  currency: "COP",
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
});

export function formatTripAmount(amount: string, count = 1): string | null {
  const value = Number(amount) * count;
  return Number.isFinite(value) && value > 0 ? COP.format(value) : null;
}
