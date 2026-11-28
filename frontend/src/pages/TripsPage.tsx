import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { EmptyState, ErrorState, LoadingState } from "../components/Feedback";
import { BusIcon, FilterIcon, SearchIcon } from "../components/Icons";
import { SearchSummary } from "../components/SearchSummary";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import {
  formatDateLabel,
  formatDuration,
  formatMoney,
  formatTime,
  getBogotaHour,
} from "../lib/format";
import type { Viaje } from "../lib/types";

type Periodo = "manana" | "tarde" | "noche";

const PERIODOS: { id: Periodo; label: string }[] = [
  { id: "manana", label: "Mañana" },
  { id: "tarde", label: "Tarde" },
  { id: "noche", label: "Noche" },
];

function inPeriod(hour: number, period: Periodo): boolean {
  if (period === "manana") return hour >= 5 && hour < 12;
  if (period === "tarde") return hour >= 12 && hour < 19;
  return hour >= 19 || hour < 5;
}

function TripCard({ viaje }: { viaje: Viaje }) {
  const disponible = viaje.sillas_disponibles > 0;

  return (
    <article className="flex flex-col gap-4 rounded-xl border border-line bg-white p-5 shadow-sm transition hover:shadow-md sm:flex-row sm:items-center">
      <div className="w-full shrink-0 sm:w-24">
        <p className="font-display text-[1.6rem] font-bold leading-none text-navy-900">
          {formatTime(viaje.fecha_hora_salida)}
        </p>
        <p className="mt-1 text-sm text-slate-600">{viaje.origen}</p>
      </div>

      <div className="min-w-0 flex-1 px-1">
        <div className="flex items-center gap-2 text-xs text-slate-600">
          <span className="whitespace-nowrap font-medium">
            {formatTime(viaje.fecha_hora_salida)}
          </span>
          <span className="relative flex-1 border-t border-dashed border-slate-300">
            <BusIcon className="absolute left-1/2 top-1/2 h-5 w-5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white px-0.5 text-navy-900" />
          </span>
          <span className="whitespace-nowrap font-medium">
            {formatTime(viaje.fecha_hora_llegada)}
          </span>
        </div>
        <p className="mt-1 text-center text-xs text-slate-500">
          {viaje.origen} → {viaje.destino} ·{" "}
          {formatDuration(viaje.fecha_hora_salida, viaje.fecha_hora_llegada)}
        </p>
      </div>

      <div className="flex shrink-0 items-center justify-between gap-5 border-t border-line pt-3 sm:border-l sm:border-t-0 sm:pl-5 sm:pt-0">
        <div>
          <p
            className={`text-sm font-bold ${
              disponible ? "text-emerald-700" : "text-red-600"
            }`}
          >
            {viaje.sillas_disponibles} sillas
          </p>
          <p className="text-xs text-slate-500">disponibles</p>
          <div className="mt-1">
            <StatusBadge estado={viaje.estado} />
          </div>
        </div>

        <div className="text-right">
          <p className="font-display text-xl font-bold text-navy-900">
            {formatMoney(viaje.precio_pasaje)}
          </p>
          <Link
            to={`/viajes/${viaje.id_viaje}`}
            className="btn-primary mt-2 whitespace-nowrap px-4 py-2 text-xs"
          >
            Ver sillas
          </Link>
        </div>
      </div>
    </article>
  );
}

export function TripsPage() {
  const [searchParams] = useSearchParams();
  const origen = searchParams.get("origen") ?? "";
  const destino = searchParams.get("destino") ?? "";
  const fecha = searchParams.get("fecha") ?? "";
  const [periodos, setPeriodos] = useState<Periodo[]>([]);
  const [page, setPage] = useState(1);

  const viajesQuery = useQuery({
    queryKey: ["viajes", origen, destino, fecha],
    queryFn: () => api.getViajes({ origen, destino, fecha }),
  });

  const filtered = useMemo(() => {
    const viajes = viajesQuery.data ?? [];
    if (periodos.length === 0) return viajes;
    return viajes.filter((viaje) =>
      periodos.some((periodo) =>
        inPeriod(getBogotaHour(viaje.fecha_hora_salida), periodo),
      ),
    );
  }, [viajesQuery.data, periodos]);

  const pageSize = 5;
  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const currentPage = Math.min(page, totalPages);
  const visible = filtered.slice(
    (currentPage - 1) * pageSize,
    currentPage * pageSize,
  );

  const togglePeriodo = (periodo: Periodo) => {
    setPage(1);
    setPeriodos((current) =>
      current.includes(periodo)
        ? current.filter((item) => item !== periodo)
        : [...current, periodo],
    );
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <SearchSummary
        origen={origen || "Todos"}
        destino={destino || "Todos"}
        fecha={fecha ? formatDateLabel(fecha) : null}
      />

      <div className="mt-7">
        <h1 className="section-title">Viajes disponibles</h1>
        <p className="section-subtitle">
          Selecciona el horario que mejor se adapte a ti.
        </p>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[240px_minmax(0,1fr)]">
        <aside className="h-fit rounded-xl border border-line bg-white p-5 shadow-sm">
          <div className="flex items-center gap-2 border-b border-line pb-3">
            <FilterIcon className="h-5 w-5 text-navy-900" />
            <h2 className="font-display text-lg font-bold text-navy-900">
              Filtros
            </h2>
          </div>

          <fieldset className="mt-4">
            <legend className="text-sm font-semibold text-navy-900">
              Horario de salida
            </legend>
            <div className="mt-2 space-y-2">
              {PERIODOS.map((periodo) => (
                <label
                  key={periodo.id}
                  className="flex cursor-pointer items-center gap-2 text-sm text-slate-700"
                >
                  <input
                    type="checkbox"
                    className="h-4 w-4 rounded border-slate-300 accent-brand"
                    checked={periodos.includes(periodo.id)}
                    onChange={() => togglePeriodo(periodo.id)}
                  />
                  {periodo.label}
                </label>
              ))}
            </div>
          </fieldset>

          <fieldset className="mt-5 border-t border-line pt-4">
            <legend className="text-sm font-semibold text-slate-400">
              Tipo de servicio
            </legend>
            <p className="mt-2 text-xs leading-relaxed text-slate-500">
              Ejecutivo y bus cama aún no están disponibles en el modelo de
              datos. No se muestran como filtros activos.
            </p>
          </fieldset>

          {periodos.length > 0 && (
            <button
              type="button"
              className="mt-5 text-xs font-semibold text-brand-dark underline underline-offset-2"
              onClick={() => {
                setPeriodos([]);
                setPage(1);
              }}
            >
              Limpiar filtros
            </button>
          )}
        </aside>

        <section>
          {viajesQuery.isLoading && (
            <LoadingState message="Consultando viajes…" />
          )}
          {viajesQuery.isError && (
            <ErrorState
              message={
                viajesQuery.error instanceof Error
                  ? viajesQuery.error.message
                  : "Error al consultar los viajes"
              }
            />
          )}

          {viajesQuery.data && filtered.length === 0 && (
            <EmptyState>
              No hay viajes que coincidan con los filtros.{" "}
              <Link to="/" className="font-semibold text-brand-dark underline">
                Cambiar búsqueda
              </Link>
            </EmptyState>
          )}

          <div className="space-y-4">
            {visible.map((viaje) => (
              <TripCard key={viaje.id_viaje} viaje={viaje} />
            ))}
          </div>

          {totalPages > 1 && (
            <nav
              className="mt-6 flex flex-wrap items-center justify-center gap-2"
              aria-label="Paginación de viajes"
            >
              <button
                type="button"
                className="btn-secondary px-3 py-2 text-xs"
                disabled={currentPage === 1}
                onClick={() => setPage((value) => Math.max(1, value - 1))}
              >
                Anterior
              </button>
              {Array.from({ length: totalPages }, (_, index) => index + 1).map(
                (number) => (
                  <button
                    key={number}
                    type="button"
                    className={
                      number === currentPage
                        ? "flex h-9 w-9 items-center justify-center rounded-md bg-navy-900 text-sm font-bold text-white"
                        : "flex h-9 w-9 items-center justify-center rounded-md border border-line bg-white text-sm font-semibold text-navy-900 hover:bg-surface"
                    }
                    aria-current={number === currentPage ? "page" : undefined}
                    onClick={() => setPage(number)}
                  >
                    {number}
                  </button>
                ),
              )}
              <button
                type="button"
                className="btn-secondary px-3 py-2 text-xs"
                disabled={currentPage === totalPages}
                onClick={() =>
                  setPage((value) => Math.min(totalPages, value + 1))
                }
              >
                Siguiente
              </button>
            </nav>
          )}

          <p className="mt-4 flex items-center justify-center gap-2 text-xs text-slate-500">
            <SearchIcon className="h-4 w-4" />
            Mostrando {visible.length} de {filtered.length} viajes
          </p>
        </section>
      </div>
    </div>
  );
}
