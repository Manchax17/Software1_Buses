import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ErrorState, LoadingState } from "../components/Feedback";
import { ArrowLeftIcon, ArrowRightIcon, BusIcon, SearchIcon } from "../components/Icons";
import { StatusBadge } from "../components/StatusBadge";
import { ApiError, api } from "../lib/api";
import { formatDateOnly, formatTime } from "../lib/format";
import { useAuth } from "../lib/auth";
import type { ManifiestoOut } from "../lib/types";

const PAGE_SIZE = 6;
const COLUMNS = ["Silla", "Nombre completo", "Documento", "Código de tiquete", "Estado"];

function normalizeSearch(value: string) {
  return value.trim().normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase("es-CO");
}

function TripManifest({ trip }: { trip: ManifiestoOut }) {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const { capacidad: capacity, vendidos: sold, ocupacion: occupancy, pasajeros: passengers } = trip;
  const term = normalizeSearch(search);
  const seatNumber = /^\d+$/.test(term) ? Number(term) : null;
  const filtered = passengers.filter(({ nombre, silla }) =>
    seatNumber !== null
      ? /^\d+$/.test(silla) && Number(silla) === seatNumber
      : normalizeSearch(nombre).includes(term) || normalizeSearch(silla).includes(term),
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

      {(trip.inconsistencia || capacity <= 0) && (
        <ErrorState message={trip.inconsistencia || "La capacidad del bus no es válida. No se puede calcular la ocupación."} />
      )}

      <dl className="card grid grid-cols-2 gap-4 p-4 sm:grid-cols-3 sm:p-6">
        <div>
          <dt className="text-sm text-slate-600">Capacidad del bus</dt>
          <dd className="text-2xl font-bold text-navy-900">{capacity}</dd>
        </div>
        <div>
          <dt className="text-sm text-slate-600">Tiquetes vendidos</dt>
          <dd className="text-2xl font-bold text-navy-900">{sold}</dd>
        </div>
        <div className="col-span-2 sm:col-span-1">
          <dt id="ocupacion-comercial" className="text-sm text-slate-600">Ocupación comercial</dt>
          <dd>
            <span className="text-2xl font-bold text-navy-900">{occupancy === null || capacity <= 0 ? "No disponible" : `${occupancy}%`}</span>
            {occupancy !== null && capacity > 0 && <progress
              className="mt-1 block h-2.5 w-full appearance-none overflow-hidden rounded-full bg-surface [&::-moz-progress-bar]:rounded-full [&::-moz-progress-bar]:bg-brand [&::-webkit-progress-bar]:bg-surface [&::-webkit-progress-value]:rounded-full [&::-webkit-progress-value]:bg-brand"
              aria-labelledby="ocupacion-comercial"
              value={occupancy}
              max={100}
            />}
          </dd>
        </div>
      </dl>

      <section className="card min-w-0 p-4 sm:p-6" aria-labelledby="pasajeros-confirmados">
        <h2 id="pasajeros-confirmados" className="sr-only">Pasajeros confirmados</h2>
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
              <table className="w-full min-w-[570px] border-collapse" aria-labelledby="pasajeros-confirmados">
                <thead>
                  <tr>
                    {COLUMNS.map((column) => <th key={column} scope="col" className="table-head px-4 py-3">{column}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {visiblePassengers.map(({ silla: seat, nombre: name, documento: document, codigo_tiquete: code }) => (
                    <tr key={code} className="hover:bg-surface/60">
                      <td className="table-cell font-semibold">{seat}</td>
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
            {sold === 0 ? "Este viaje aún no tiene pasajeros con tiquetes vendidos." : "No hay pasajeros que coincidan con la búsqueda."}
          </p>
        )}
      </section>
    </>
  );
}

export function AdminTripManifestPage() {
  const { viajeId } = useParams();
  const { user } = useAuth();
  const id = Number(viajeId);
  const validId = /^\d+$/.test(viajeId ?? "") && Number.isSafeInteger(id) && id > 0;
  const manifest = useQuery({
    queryKey: ["admin-manifiesto", user?.id_usuario, id],
    queryFn: () => api.adminGetManifiesto(id),
    enabled: validId,
    gcTime: 0,
    retry: (count, error) => !(error instanceof ApiError && [401, 403, 404, 501].includes(error.status)) && count < 1,
  });
  const errorMessage = manifest.error instanceof ApiError ? ({
    401: "Tu sesión venció. Inicia sesión nuevamente para consultar el manifiesto.",
    403: "No tienes permisos para consultar los pasajeros de este viaje.",
    404: "No se encontró el viaje solicitado.",
    501: "El manifiesto aún no está disponible. Inténtalo más tarde.",
  } as Record<number, string>)[manifest.error.status] : undefined;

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

      {!validId ? (
        <ErrorState message="El identificador del viaje no es válido." />
      ) : manifest.isPending ? (
        <LoadingState message="Cargando pasajeros…" />
      ) : manifest.isError ? (
        <div className="space-y-3">
          <ErrorState message={errorMessage ?? "No fue posible consultar el manifiesto. Vuelve a intentarlo."} />
          {manifest.error instanceof ApiError && manifest.error.status === 401 ? (
            <Link to="/ingresar" className="btn-secondary">Iniciar sesión</Link>
          ) : (
            <button type="button" className="btn-secondary" disabled={manifest.isFetching} onClick={() => void manifest.refetch()}>
              Reintentar consulta
            </button>
          )}
        </div>
      ) : (
        <>
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm text-slate-600">Solo tiquetes vendidos. La ocupación comercial no indica personas abordadas.</p>
            <button type="button" className="btn-secondary shrink-0" disabled={manifest.isFetching} onClick={() => void manifest.refetch()}>
              {manifest.isFetching ? "Actualizando…" : "Actualizar"}
            </button>
          </div>
          <TripManifest key={manifest.data.id_viaje} trip={manifest.data} />
        </>
      )}
    </div>
  );
}
