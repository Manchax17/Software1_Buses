import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { ErrorState, LoadingState } from "../components/Feedback";
import { ClockIcon, SeatIcon } from "../components/Icons";
import { SearchSummary } from "../components/SearchSummary";
import { SeatMap } from "../components/SeatMap";
import { api } from "../lib/api";
import { formatDateTime, formatMoney } from "../lib/format";
import type { SillaMapa } from "../lib/types";

const MAX_SEATS = 5;

export function TripDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const viajeId = Number(id);
  const [selectedSeats, setSelectedSeats] = useState<SillaMapa[]>([]);

  const viajeQuery = useQuery({
    queryKey: ["viaje", viajeId],
    queryFn: () => api.getViaje(viajeId),
    enabled: Number.isFinite(viajeId) && viajeId > 0,
  });

  if (!Number.isFinite(viajeId) || viajeId <= 0) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
        <ErrorState message="El identificador del viaje no es válido." />
      </div>
    );
  }

  if (viajeQuery.isLoading) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
        <LoadingState message="Cargando detalle del viaje…" />
      </div>
    );
  }

  if (viajeQuery.isError || !viajeQuery.data) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
        <ErrorState
          message={
            viajeQuery.error instanceof Error
              ? viajeQuery.error.message
              : "No se encontró el viaje"
          }
        />
      </div>
    );
  }

  const viaje = viajeQuery.data;
  const puedeComprar = viaje.estado === "PROGRAMADO";
  // TODO (Raúl): calcular el total cuando el backend incluya el precio por pasaje en ViajeOut.
  const total = 0;

  const toggleSeat = (silla: SillaMapa) => {
    if (!puedeComprar) return;
    const exists = selectedSeats.some((item) => item.id_silla === silla.id_silla);
    if (exists) {
      setSelectedSeats((current) =>
        current.filter((item) => item.id_silla !== silla.id_silla),
      );
      return;
    }
    if (selectedSeats.length >= MAX_SEATS) return;
    setSelectedSeats((current) => [...current, silla]);
  };

  const continueToPurchase = () => {
    const sillas = selectedSeats.map((silla) => silla.id_silla).join(",");
    navigate(`/compra?id_viaje=${viaje.id_viaje}&sillas=${sillas}`);
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <SearchSummary
        origen={viaje.origen}
        destino={viaje.destino}
        fecha={formatDateTime(viaje.fecha_hora_salida)}
        extra={`Bus ${viaje.placa_bus} · ${viaje.capacidad_bus} sillas`}
        modifyTo="/viajes"
      />

      <div className="mt-7">
        <h1 className="section-title">Selecciona tus sillas</h1>
        <p className="section-subtitle">
          Elige hasta {MAX_SEATS} sillas para tu viaje.
        </p>
        {!puedeComprar && (
          <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm font-medium text-amber-800">
            Este viaje está en estado {viaje.estado.replaceAll("_", " ")} y no
            admite compras nuevas.
          </p>
        )}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1.45fr)_minmax(300px,0.75fr)]">
        <section className="card">
          <SeatMap
            sillas={viaje.sillas}
            selectedIds={selectedSeats.map((silla) => silla.id_silla)}
            onToggle={puedeComprar ? toggleSeat : undefined}
            maxSelectable={MAX_SEATS}
          />
        </section>

        <aside className="h-fit rounded-xl border border-line bg-white p-6 shadow-sm lg:sticky lg:top-24">
          <h2 className="font-display text-2xl font-bold text-navy-900">
            Resumen de compra
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Sillas seleccionadas: {selectedSeats.length} de {MAX_SEATS} permitidas
          </p>

          <div className="mt-4 space-y-2 border-b border-line pb-4">
            {selectedSeats.length === 0 && (
              <p className="rounded-lg bg-surface p-3 text-sm text-slate-500">
                Aún no has seleccionado sillas.
              </p>
            )}
            {selectedSeats.map((silla, index) => (
              <div
                key={silla.id_silla}
                className="flex items-center justify-between gap-3 text-sm"
              >
                <span className="flex items-center gap-2 font-medium text-navy-900">
                  <span className="flex h-7 w-7 items-center justify-center rounded bg-[#2e8b22] text-xs font-bold text-white">
                    <SeatIcon className="h-4 w-4" />
                  </span>
                  Silla {silla.numero}
                </span>
                <span className="text-slate-600">Pasajero {index + 1}</span>
              </div>
            ))}
          </div>

          <div className="mt-4 flex items-end justify-between">
            <span className="font-display text-lg font-bold text-navy-900">
              Total a pagar
            </span>
            <span className="font-display text-3xl font-bold text-navy-900">
              {formatMoney(total)}
            </span>
          </div>

          <button
            type="button"
            className="btn-primary mt-5 w-full"
            disabled={selectedSeats.length === 0 || !puedeComprar}
            onClick={continueToPurchase}
          >
            Continuar al pago
          </button>

          <p className="mt-4 flex items-start gap-2 text-xs leading-relaxed text-slate-500">
            <ClockIcon className="mt-0.5 h-4 w-4 shrink-0 text-navy-900" />
            La reserva de 10 minutos se activa cuando el servidor confirma la
            compra, no antes.
          </p>
        </aside>
      </div>
    </div>
  );
}
