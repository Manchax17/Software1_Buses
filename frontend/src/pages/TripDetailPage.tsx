import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { ErrorState, LoadingState } from "../components/Feedback";
import { ClockIcon, SeatIcon } from "../components/Icons";
import {
  PENDING_PURCHASE_KEY,
  PendingPurchaseNotice,
} from "../components/PendingPurchaseNotice";
import { SearchSummary } from "../components/SearchSummary";
import { SeatMap } from "../components/SeatMap";
import { api, getStoredToken } from "../lib/api";
import { formatDateTime } from "../lib/format";
import {
  formatTripAmount,
  MAX_SEATS,
  tripPurchaseBlock,
  unavailableSeatIds,
  useDepartureClock,
} from "../lib/tripAvailability";

export function TripDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const viajeId = Number(id);
  const [selection, setSelection] = useState<{ tripId: number; ids: number[] }>({
    tripId: viajeId,
    ids: [],
  });
  const selectedIds = selection.tripId === viajeId ? selection.ids : [];
  const select = (ids: number[]) => setSelection({ tripId: viajeId, ids });
  const [compraAbandonada, setCompraAbandonada] = useState<number | null>(null);

  const viajeQuery = useQuery({
    queryKey: ["viaje", viajeId],
    queryFn: () => api.getViaje(viajeId),
    enabled: Number.isFinite(viajeId) && viajeId > 0,
  });
  // S9: al volver a la selección de sillas se consulta la compra activa real.
  // Sin sesión no puede existir una compra propia, así que no se consulta.
  const pendienteQuery = useQuery({
    queryKey: PENDING_PURCHASE_KEY,
    queryFn: api.getCompraPendiente,
    enabled: Boolean(getStoredToken()),
  });
  const pendiente =
    pendienteQuery.data && pendienteQuery.data.id_compra !== compraAbandonada
      ? pendienteQuery.data
      : null;
  const refreshClock = useDepartureClock(viajeQuery.data?.fecha_hora_salida);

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

  if (!viajeQuery.data) {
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
  // Las reservas propias sólo se marcan en el mapa del viaje al que pertenecen:
  // los ids de silla son relativos a cada viaje.
  const ownSeatIds =
    pendiente && pendiente.id_viaje === viaje.id_viaje
      ? pendiente.reservas.map((reserva) => reserva.id_silla)
      : [];
  // Una compra activa impide iniciar otra selección (S3, S9).
  const sinNuevaSeleccion = Boolean(pendiente);
  const purchaseBlock = tripPurchaseBlock(viaje) ??
    (viajeQuery.isError ? "No se pudo actualizar la disponibilidad." : null);
  const unavailableIds = unavailableSeatIds(viaje, selectedIds);
  const validIds = selectedIds.filter((id) => !unavailableIds.includes(id));
  const selectedSeats = validIds.map((id) => viaje.sillas.find((silla) => silla.id_silla === id)!);
  const total = formatTripAmount(viaje.tarifa_base, selectedSeats.length);

  const toggleSeat = (id: number) => {
    if (tripPurchaseBlock(viaje) || sinNuevaSeleccion) {
      refreshClock();
      return;
    }
    if (validIds.includes(id)) {
      select(validIds.filter((item) => item !== id));
    } else if (validIds.length < MAX_SEATS) {
      select([...validIds, id]);
    }
  };

  const continueToPurchase = () => {
    if (tripPurchaseBlock(viaje) || sinNuevaSeleccion) {
      refreshClock();
      return;
    }
    if (purchaseBlock || viajeQuery.isFetching || unavailableIds.length || !validIds.length) return;
    navigate(`/compra?id_viaje=${viaje.id_viaje}&sillas=${validIds.join(",")}`);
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

      {pendiente && (
        <div className="mt-7">
          <PendingPurchaseNotice
            compra={pendiente}
            onContinue={() => navigate(`/compra?id_viaje=${pendiente.id_viaje}&continuar=1`)}
            onAbandoned={(abandono) => setCompraAbandonada(abandono.id_compra)}
          />
        </div>
      )}

      <div className="mt-7">
        <h1 className="section-title">Selecciona tus sillas</h1>
        <p className="section-subtitle">
          Elige hasta {MAX_SEATS} sillas para tu viaje.
        </p>
        {purchaseBlock && (
          <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm font-medium text-amber-800" role="status">
            {purchaseBlock}
          </p>
        )}
        {unavailableIds.length > 0 && (
          <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
            <p role="alert">La disponibilidad cambió. Algunas sillas seleccionadas ya no están libres.</p>
            <button type="button" className="mt-2 font-semibold underline" onClick={() => select(validIds)}>
              Quitar sillas no disponibles
            </button>
          </div>
        )}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1.45fr)_minmax(300px,0.75fr)]">
        <section className="card">
          <SeatMap
            sillas={viaje.sillas}
            selectedIds={validIds}
            ownSeatIds={ownSeatIds}
            onToggle={
              purchaseBlock || sinNuevaSeleccion
                ? undefined
                : (silla) => toggleSeat(silla.id_silla)
            }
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
              Total estimado
            </span>
            <span className="font-display text-3xl font-bold text-navy-900">
              {total ?? (selectedSeats.length ? "Tarifa no disponible" : "—")}
            </span>
          </div>

          <button
            type="button"
            className="btn-primary mt-5 w-full"
            disabled={!validIds.length || !!purchaseBlock || viajeQuery.isFetching || unavailableIds.length > 0 || sinNuevaSeleccion}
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
