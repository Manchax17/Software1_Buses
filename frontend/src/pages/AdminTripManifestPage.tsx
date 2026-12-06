import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ErrorState, LoadingState } from "../components/Feedback";
import { ArrowLeftIcon, ArrowRightIcon, BusIcon, SearchIcon } from "../components/Icons";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import { formatDateOnly, formatTime } from "../lib/format";
import type { Viaje } from "../lib/types";

const PAGE_SIZE = 6;
const DEMO_SALES = 28;
const DEMO_PASSENGERS = [
  { name: "Ana Torres Ramírez", document: "****4821" },
  { name: "Luis Pérez Gómez", document: "****9213" },
  { name: "María Gómez Pineda", document: "****6312" },
  { name: "Juan Díaz Castro", document: "****7182" },
  { name: "Pedro López Sánchez", document: "****1923" },
  { name: "Laura Martínez Rojas", document: "****3412" },
];
const COLUMNS = ["Silla", "Nombre completo", "Documento", "Código de tiquete", "Estado"];

function normalizeSearch(value: string) {
  return value.trim().normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase("es-CO");
}

function TripManifest({ trip }: { trip: Viaje }) {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const capacity = Math.max(0, trip.capacidad_bus);
  const sold = Math.min(DEMO_SALES, capacity);
  const occupancy = capacity > 0 ? Math.round((sold / capacity) * 100) : 0;
  const term = normalizeSearch(search);
  const seatNumber = /^\d+$/.test(term) ? Number(term) : null;
  const passengers = Array.from({ length: sold }, (_, index) => {
    const seat = index + 1;
    const demo = DEMO_PASSENGERS[index];
    return {
      seat,
      name: demo?.name ?? `Pasajero de prueba ${seat}`,
      document: demo?.document ?? "********",
      code: `DEMO-${trip.id_viaje}-${String(seat).padStart(4, "0")}`,
    };
  });
  const filtered = passengers.filter(({ name, seat }) =>
    seatNumber === null ? normalizeSearch(name).includes(term) : seat === seatNumber,
  );
  const pageCount = Math.ceil(filtered.length / PAGE_SIZE);
  const currentPage = Math.min(page, Math.max(1, pageCount));
  const start = (currentPage - 1) * PAGE_SIZE;
  const visiblePassengers = filtered.slice(start, start + PAGE_SIZE);

  return (
    <>
      <section className="card grid gap-4 p-4 sm:grid-cols-2 sm:items-center sm:p-6" aria-labelledby="viaje-seleccionado">
        <div className="flex items-start gap-4">
          <span className="rounded-xl bg-sky-50 p-3 text-navy-900">
            <BusIcon className="h-7 w-7" />
          </span>
          <div>
            <h2 id="viaje-seleccionado" className="font-display text-2xl font-bold text-navy-900">
              Viaje #{trip.id_viaje}
            </h2>
            <p className="mb-2 text-lg font-semibold text-navy-900">{trip.origen} → {trip.destino}</p>
            <StatusBadge estado={trip.estado} />
          </div>
        </div>
        <dl className="grid gap-1 border-t border-line pt-4 text-sm text-slate-700 sm:border-l sm:border-t-0 sm:pl-5 sm:pt-0">
          <div><dt className="inline font-semibold">Fecha: </dt><dd className="inline">{formatDateOnly(trip.fecha_hora_salida)}</dd></div>
          <div><dt className="inline font-semibold">Hora de salida: </dt><dd className="inline">{formatTime(trip.fecha_hora_salida)}</dd></div>
          <div><dt className="inline font-semibold">Placa: </dt><dd className="inline">{trip.placa_bus}</dd></div>
          <div><dt className="inline font-semibold">Conductor: </dt><dd className="inline">{trip.nombre_conductor}</dd></div>
        </dl>
      </section>

      <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
        <strong>Datos ficticios:</strong> los pasajeros, los tiquetes vendidos y la ocupación son de ejemplo. No representan ventas ni pasajeros reales.
      </p>

      <dl className="card grid grid-cols-2 gap-4 p-4 sm:grid-cols-3 sm:p-6">
        <div>
          <dt className="text-sm text-slate-600">Capacidad del bus</dt>
          <dd className="text-2xl font-bold text-navy-900">{capacity}</dd>
        </div>
        <div>
          <dt className="text-sm text-slate-600">Tiquetes vendidos de ejemplo</dt>
          <dd className="text-2xl font-bold text-navy-900">{sold}</dd>
        </div>
        <div className="col-span-2 sm:col-span-1">
          <dt id="ocupacion-ejemplo" className="text-sm text-slate-600">Ocupación de ejemplo</dt>
          <dd>
            <span className="text-2xl font-bold text-navy-900">{occupancy}%</span>
            <progress
              className="mt-1 block h-2.5 w-full appearance-none overflow-hidden rounded-full bg-surface [&::-moz-progress-bar]:rounded-full [&::-moz-progress-bar]:bg-brand [&::-webkit-progress-bar]:bg-surface [&::-webkit-progress-value]:rounded-full [&::-webkit-progress-value]:bg-brand"
              aria-labelledby="ocupacion-ejemplo"
              value={occupancy}
              max={100}
            />
          </dd>
        </div>
      </dl>

      <section className="card min-w-0 p-4 sm:p-6" aria-labelledby="pasajeros-ejemplo">
        <h2 id="pasajeros-ejemplo" className="sr-only">Pasajeros confirmados de ejemplo</h2>
        <div className="relative max-w-sm">
          <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            aria-label="Buscar pasajero o silla"
            placeholder="Buscar pasajero o silla…"
            className="input-field pl-10"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(1);
            }}
          />
        </div>
        {filtered.length > 0 ? (
          <>
            <div className="mt-4 overflow-x-auto rounded-md focus-visible:outline-2 focus-visible:outline-navy-700" tabIndex={0}>
              <table className="w-full min-w-[570px] border-collapse" aria-labelledby="pasajeros-ejemplo">
                <thead>
                  <tr>
                    {COLUMNS.map((column) => <th key={column} scope="col" className="table-head px-4 py-3">{column}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {visiblePassengers.map(({ seat, name, document, code }) => (
                    <tr key={seat} className="hover:bg-surface/60">
                      <td className="table-cell font-semibold">{String(seat).padStart(2, "0")}</td>
                      <td className="table-cell">{name}</td>
                      <td className="table-cell">{document}</td>
                      <td className="table-cell whitespace-nowrap">{code}</td>
                      <td className="table-cell"><StatusBadge estado="VENDIDO" /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm text-slate-600" role="status">
                Mostrando {start + 1}–{start + visiblePassengers.length} de {filtered.length} pasajeros
              </p>
              {pageCount > 1 && (
                <nav className="flex flex-wrap gap-1.5" aria-label="Paginación del manifiesto">
                  <button type="button" aria-label="Página anterior" className="btn-secondary p-2" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>
                    <ArrowLeftIcon className="h-4 w-4" />
                  </button>
                  {Array.from({ length: pageCount }, (_, index) => {
                    const number = index + 1;
                    const active = currentPage === number;
                    return (
                      <button
                        key={number}
                        type="button"
                        aria-label={`Página ${number}`}
                        aria-current={active ? "page" : undefined}
                        className={`${active ? "btn-navy" : "btn-secondary"} px-3 py-2`}
                        onClick={() => setPage(number)}
                      >
                        {number}
                      </button>
                    );
                  })}
                  <button type="button" aria-label="Página siguiente" className="btn-secondary p-2" disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}>
                    <ArrowRightIcon className="h-4 w-4" />
                  </button>
                </nav>
              )}
            </div>
          </>
        ) : (
          <p className="mt-4 text-sm text-slate-600" role="status">
            {sold === 0 ? "No hay pasajeros de ejemplo para este viaje." : "No hay pasajeros que coincidan con la búsqueda."}
          </p>
        )}
      </section>
    </>
  );
}

export function AdminTripManifestPage() {
  const { viajeId } = useParams();
  const trips = useQuery({
    queryKey: ["admin-viajes"],
    queryFn: () => api.adminGetViajes(),
  });
  const trip = trips.data?.find(({ id_viaje }) => String(id_viaje) === viajeId);

  return (
    <div className="min-w-0 space-y-4">
      <nav aria-label="Ruta de navegación" className="text-sm text-slate-600">
        <ol className="flex flex-wrap items-center gap-2">
          <li>Administración</li>
          <li aria-hidden="true">/</li>
          <li><Link to="/admin/viajes" className="hover:underline">Viajes</Link></li>
          <li aria-hidden="true">/</li>
          <li aria-current="page" className="font-semibold text-navy-900">Pasajeros</li>
        </ol>
      </nav>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <h1 className="font-display text-3xl font-bold text-navy-900 sm:text-4xl">Manifiesto de pasajeros</h1>
        <Link to="/admin/viajes" className="btn-secondary">
          <ArrowLeftIcon className="h-4 w-4" />
          Volver a viajes
        </Link>
      </header>

      {trips.isPending ? (
        <LoadingState message="Cargando el viaje…" />
      ) : trips.isError ? (
        <ErrorState message="No fue posible consultar los viajes. Vuelve a intentarlo más tarde." />
      ) : trip ? (
        <TripManifest key={trip.id_viaje} trip={trip} />
      ) : (
        <ErrorState message="No se encontró el viaje solicitado." />
      )}
    </div>
  );
}
