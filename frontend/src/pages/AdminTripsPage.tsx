import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import { ErrorState, LoadingState, PendingNotice } from "../components/Feedback";
import {
  AlertTriangleIcon,
  PlusIcon,
  SearchIcon,
} from "../components/Icons";
import { StatusBadge } from "../components/StatusBadge";
import { ApiError, api, isPendingFeature } from "../lib/api";
import {
  formatDateTime,
  formatMoney,
  toIsoFromBogotaInput,
  todayInputValue,
} from "../lib/format";
import type { EstadoViaje, Viaje } from "../lib/types";

const viajeSchema = z
  .object({
    id_ruta: z.number().int().positive("Seleccione una ruta"),
    id_bus: z.number().int().positive("Seleccione un bus"),
    id_conductor: z.number().int().positive("Seleccione un conductor"),
    fecha: z.string().min(1, "Indique la fecha"),
    hora_salida: z.string().min(1, "Indique la hora de salida"),
    hora_llegada: z.string().min(1, "Indique la hora de llegada"),
    precio: z.number().positive("Debe ser mayor que 0"),
  })
  .refine(
    (data) =>
      `${data.fecha}T${data.hora_llegada}` > `${data.fecha}T${data.hora_salida}`,
    {
      message: "La llegada debe ser posterior a la salida",
      path: ["hora_llegada"],
    },
  );

type ViajeForm = z.infer<typeof viajeSchema>;

const ESTADOS: EstadoViaje[] = [
  "PROGRAMADO",
  "EN_CURSO",
  "FINALIZADO",
  "CANCELADO",
];

const normalizeCity = (value: string) =>
  value.trim().normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase("es-CO");
const matchesCity = (text: string, name: string) =>
  normalizeCity(name).includes(normalizeCity(text));

function PendingCatalogue({ name, retry, fetching }: {
  name: string;
  retry: () => void;
  fetching: boolean;
}) {
  return (
    <div className="mt-2">
      <div id={`catalogo-${name}-pendiente`}>
        <PendingNotice message={`El catálogo de ${name} aún no está disponible. Puedes conservar los datos del viaje y volver a consultarlo.`} />
      </div>
      <button type="button" className="btn-secondary mt-2" onClick={retry} disabled={fetching}>
        Reintentar consulta de {name}
      </button>
    </div>
  );
}

export function AdminTripsPage() {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [origin, setOrigin] = useState("");
  const [destination, setDestination] = useState("");
  const [selectedManifestId, setSelectedManifestId] = useState<number | null>(null);

  const viajesQuery = useQuery({
    queryKey: ["admin-viajes"],
    queryFn: () => api.adminGetViajes(),
  });
  const manifiestoQuery = useQuery({
    queryKey: ["admin-manifiesto", selectedManifestId],
    queryFn: () => api.adminGetManifiesto(selectedManifestId!),
    enabled: selectedManifestId !== null,
  });

  const rutasQuery = useQuery({
    queryKey: ["rutas"],
    queryFn: () => api.getRutas(),
  });
  const busesQuery = useQuery({
    queryKey: ["buses"],
    queryFn: () => api.getBuses(),
  });
  const conductoresQuery = useQuery({
    queryKey: ["conductores"],
    queryFn: () => api.getConductores(),
  });

  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<ViajeForm>({
    resolver: zodResolver(viajeSchema),
    defaultValues: {
      id_ruta: 0,
      id_bus: 0,
      id_conductor: 0,
      fecha: todayInputValue(),
      hora_salida: "",
      hora_llegada: "",
      precio: 0,
    },
  });

  const selectedRouteId = useWatch({ control, name: "id_ruta" });
  const routeOptions = rutasQuery.data?.filter((ruta) =>
    ruta.id_ruta === selectedRouteId || (
      matchesCity(origin, ruta.origen) &&
      matchesCity(destination, ruta.destino)
    ),
  );

  const createMutation = useMutation({
    mutationFn: (data: ViajeForm) =>
      api.adminCreateViaje({
        id_ruta: data.id_ruta,
        id_bus: data.id_bus,
        id_conductor: data.id_conductor,
        fecha_hora_salida: toIsoFromBogotaInput(
          `${data.fecha}T${data.hora_salida}`,
        ),
        fecha_hora_llegada: toIsoFromBogotaInput(
          `${data.fecha}T${data.hora_llegada}`,
        ),
      }),
    onSuccess: () => {
      reset({
        id_ruta: 0,
        id_bus: 0,
        id_conductor: 0,
        fecha: todayInputValue(),
        hora_salida: "",
        hora_llegada: "",
        precio: 0,
      });
      queryClient.invalidateQueries({ queryKey: ["admin-viajes"] });
      queryClient.invalidateQueries({ queryKey: ["viajes"] });
    },
  });

  const statusMutation = useMutation({
    mutationFn: ({ id, estado }: { id: number; estado: EstadoViaje }) =>
      api.adminUpdateViajeEstado(id, estado),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin-viajes"] });
      queryClient.invalidateQueries({ queryKey: ["viajes"] });
    },
  });

  const normalized = search.trim().toLowerCase();
  const filtered =
    viajesQuery.data?.filter((viaje) =>
      `${viaje.origen} ${viaje.destino} ${viaje.placa_bus} ${viaje.nombre_conductor}`
        .toLowerCase()
        .includes(normalized),
    ) ?? [];

  const error = createMutation.error ?? statusMutation.error;
  const isConflict = error instanceof ApiError && error.status === 409;

  return (
    <div>
      <div>
        <h1 className="font-display text-3xl font-bold text-navy-900 sm:text-4xl">
          Programación de Viajes
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          Organiza las salidas y asigna recursos disponibles.
        </p>
      </div>

      <section className="card mt-5">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-display text-2xl font-bold text-navy-900">
            Crear nuevo viaje
          </h2>
          <span className="hidden text-xs text-slate-500 sm:block">
            Hora local de Bogotá (UTC-5)
          </span>
        </div>

        <div role="group" aria-labelledby="filtros-ruta" className="mt-5">
          <p id="filtros-ruta" className="mb-3 text-sm text-slate-600">
            Filtra las rutas por ciudad de origen o destino. Los filtros no cambian una ruta ya seleccionada.
          </p>
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <label htmlFor="filtro-origen" className="label-field">Origen</label>
              <input
                id="filtro-origen"
                type="text"
                className="input-field"
                value={origin}
                onChange={(event) => setOrigin(event.target.value)}
              />
            </div>
            <div>
              <label htmlFor="filtro-destino" className="label-field">Destino</label>
              <input
                id="filtro-destino"
                type="text"
                className="input-field"
                value={destination}
                onChange={(event) => setDestination(event.target.value)}
              />
            </div>
          </div>
          {routeOptions?.length === 0 && (origin.trim() || destination.trim()) && (
            <p className="text-sm text-slate-600" role="status">No hay rutas para estos filtros. Cambia o borra el origen o el destino.</p>
          )}
        </div>

        <form
          className="mt-5 grid gap-4 md:grid-cols-2"
          onSubmit={handleSubmit((data) => createMutation.mutate(data))}
        >
          <div>
            <label htmlFor="viaje_ruta" className="label-field">
              Ruta
            </label>
            <select
              id="viaje_ruta"
              className="input-field"
              aria-describedby={isPendingFeature(rutasQuery.error) ? "catalogo-rutas-pendiente" : undefined}
              {...register("id_ruta", { valueAsNumber: true })}
            >
              <option value={0}>Seleccione una ruta…</option>
              {routeOptions?.map((ruta) => (
                <option key={ruta.id_ruta} value={ruta.id_ruta}>
                  {ruta.origen} → {ruta.destino} ({formatMoney(ruta.tarifa_base)})
                </option>
              ))}
            </select>
            {isPendingFeature(rutasQuery.error) && (
              <PendingCatalogue name="rutas" retry={() => void rutasQuery.refetch()} fetching={rutasQuery.isFetching} />
            )}
            {errors.id_ruta && (
              <p className="field-error">{errors.id_ruta.message}</p>
            )}
          </div>

          <div>
            <label htmlFor="viaje_fecha" className="label-field">
              Fecha
            </label>
            <input
              id="viaje_fecha"
              type="date"
              className="input-field"
              {...register("fecha")}
            />
            {errors.fecha && (
              <p className="field-error">{errors.fecha.message}</p>
            )}
          </div>

          <div>
            <label htmlFor="viaje_salida" className="label-field">
              Hora de salida
            </label>
            <input
              id="viaje_salida"
              type="time"
              className="input-field"
              {...register("hora_salida")}
            />
            {errors.hora_salida && (
              <p className="field-error">{errors.hora_salida.message}</p>
            )}
          </div>

          <div>
            <label htmlFor="viaje_llegada" className="label-field">
              Hora de llegada
            </label>
            <input
              id="viaje_llegada"
              type="time"
              className="input-field"
              {...register("hora_llegada")}
            />
            {errors.hora_llegada && (
              <p className="field-error">{errors.hora_llegada.message}</p>
            )}
          </div>

          <div>
            <label htmlFor="viaje_bus" className="label-field">
              Bus
            </label>
            <select
              id="viaje_bus"
              className="input-field"
              aria-describedby={isPendingFeature(busesQuery.error) ? "catalogo-buses-pendiente" : undefined}
              {...register("id_bus", { valueAsNumber: true })}
            >
              <option value={0}>Seleccione un bus…</option>
              {busesQuery.data?.map((bus) => (
                <option key={bus.id_bus} value={bus.id_bus}>
                  {bus.placa} · {bus.capacidad} sillas
                </option>
              ))}
            </select>
            {isPendingFeature(busesQuery.error) && (
              <PendingCatalogue name="buses" retry={() => void busesQuery.refetch()} fetching={busesQuery.isFetching} />
            )}
            {errors.id_bus && (
              <p className="field-error">{errors.id_bus.message}</p>
            )}
          </div>

          <div>
            <label htmlFor="viaje_conductor" className="label-field">
              Conductor
            </label>
            <select
              id="viaje_conductor"
              className="input-field"
              aria-describedby={isPendingFeature(conductoresQuery.error) ? "catalogo-conductores-pendiente" : undefined}
              {...register("id_conductor", { valueAsNumber: true })}
            >
              <option value={0}>Seleccione un conductor…</option>
              {conductoresQuery.data?.map((conductor) => (
                <option
                  key={conductor.id_conductor}
                  value={conductor.id_conductor}
                >
                  {conductor.nombre} · {conductor.licencia}
                </option>
              ))}
            </select>
            {isPendingFeature(conductoresQuery.error) && (
              <PendingCatalogue name="conductores" retry={() => void conductoresQuery.refetch()} fetching={conductoresQuery.isFetching} />
            )}
            {errors.id_conductor && (
              <p className="field-error">{errors.id_conductor.message}</p>
            )}
          </div>

          <div>
            <label htmlFor="viaje_precio" className="label-field">
              Precio del pasaje (COP)
            </label>
            <input
              id="viaje_precio"
              type="number"
              step="0.01"
              className="input-field"
              {...register("precio", { valueAsNumber: true })}
            />
            {errors.precio && (
              <p className="field-error">{errors.precio.message}</p>
            )}
          </div>

          {createMutation.isError && (
            <div className="md:col-span-2">
              <div className="flex gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
                <AlertTriangleIcon className="mt-0.5 h-5 w-5 shrink-0" />
                <div>
                  <p className="font-bold">
                    {isConflict
                      ? "Conflicto de programación (409)"
                      : "No fue posible programar el viaje"}
                  </p>
                  <p className="mt-1">
                    {createMutation.error instanceof Error
                      ? createMutation.error.message
                      : "Revise los datos e intente de nuevo."}
                  </p>
                </div>
              </div>
            </div>
          )}

          {createMutation.isSuccess && !createMutation.isError && (
            <p className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm font-medium text-emerald-800 md:col-span-2">
              Viaje programado correctamente.
            </p>
          )}

          <div className="flex flex-wrap gap-2 md:col-span-2">
            <button
              type="button"
              className="btn-secondary"
              onClick={() =>
                reset({
                  id_ruta: 0,
                  id_bus: 0,
                  id_conductor: 0,
                  fecha: todayInputValue(),
                  hora_salida: "",
                  hora_llegada: "",
                  precio: 0,
                })
              }
            >
              Cancelar
            </button>
            <button
              type="submit"
              className="btn-primary"
              disabled={createMutation.isPending}
            >
              <PlusIcon className="h-4 w-4" />
              {createMutation.isPending ? "Programando…" : "Programar viaje"}
            </button>
          </div>
        </form>
      </section>

      <section className="card mt-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <h2 className="font-display text-2xl font-bold text-navy-900">
            Viajes programados
          </h2>
          <div className="relative w-full sm:max-w-sm">
            <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
            <input
              className="input-field pl-10"
              placeholder="Buscar por ruta, bus o conductor…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              aria-label="Buscar viajes programados"
            />
          </div>
        </div>

        {statusMutation.isError && (
          <div className="mt-4">
            <ErrorState
              message={
                statusMutation.error instanceof Error
                  ? statusMutation.error.message
                  : "No fue posible cambiar el estado"
              }
            />
          </div>
        )}

        {viajesQuery.isLoading && (
          <div className="mt-4">
            <LoadingState message="Cargando viajes…" />
          </div>
        )}
        {viajesQuery.isError && (
          <div className="mt-4">
            <ErrorState
              message={
                viajesQuery.error instanceof Error
                  ? viajesQuery.error.message
                  : "No fue posible consultar los viajes"
              }
            />
          </div>
        )}

        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[860px] border-collapse">
            <thead>
              <tr>
                <th className="table-head px-4 py-3">Ruta</th>
                <th className="table-head px-4 py-3">Salida</th>
                <th className="table-head px-4 py-3">Bus</th>
                <th className="table-head px-4 py-3">Conductor</th>
                <th className="table-head px-4 py-3">Estado</th>
                <th className="table-head px-4 py-3">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((viaje: Viaje) => (
                <tr key={viaje.id_viaje} className="hover:bg-surface/60">
                  <td className="table-cell font-semibold text-navy-900">
                    {viaje.origen} → {viaje.destino}
                  </td>
                  <td className="table-cell">{formatDateTime(viaje.fecha_hora_salida)}</td>
                  <td className="table-cell">{viaje.placa_bus}</td>
                  <td className="table-cell">{viaje.nombre_conductor}</td>
                  <td className="table-cell">
                    <StatusBadge estado={viaje.estado} />
                  </td>
                  <td className="table-cell">
                    
<div className="flex flex-wrap items-center gap-2">
  <button
    type="button"
    className="btn-secondary whitespace-nowrap text-xs"
    onClick={() => setSelectedManifestId(viaje.id_viaje)}
  >
    Ver pasajeros
  </button>

  <div>
    <label
      className="sr-only"
      htmlFor={`estado-${viaje.id_viaje}`}
    >
      Cambiar estado del viaje {viaje.id_viaje}
    </label>
    <select
      id={`estado-${viaje.id_viaje}`}
      className="rounded-md border border-line bg-white px-2 py-1.5 text-xs font-semibold text-navy-900"
      value={viaje.estado}
      disabled={statusMutation.isPending}
      onChange={(event) =>
        statusMutation.mutate({
          id: viaje.id_viaje,
          estado: event.target.value as EstadoViaje,
        })
      }
    >
      {ESTADOS.map((estado) => (
        <option key={estado} value={estado}>
          {estado.replaceAll("_", " ")}
        </option>
      ))}
    </select>
  </div>
</div>

                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        
        {selectedManifestId !== null && (
          <section className="mt-6 rounded-xl border border-line bg-white p-5">
            <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-display text-xl font-bold text-navy-900">
                Manifiesto de pasajeros
              </h2>

              <button
                type="button"
                className="btn-secondary"
                onClick={() => setSelectedManifestId(null)}
              >
                Cerrar manifiesto
              </button>
            </div>

            {manifiestoQuery.isLoading && (
              <LoadingState message="Consultando pasajeros..." />
            )}

            {manifiestoQuery.isError && (
              <ErrorState
                message={
                  manifiestoQuery.error instanceof Error
                    ? manifiestoQuery.error.message
                    : "No fue posible consultar el manifiesto"
                }
              />
            )}

            {manifiestoQuery.data && (
              <>
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  <div>
                    <p className="text-xs text-slate-500">Ruta</p>
                    <p className="font-semibold text-navy-900">
                      {manifiestoQuery.data.origen} → {manifiestoQuery.data.destino}
                    </p>
                  </div>

                  <div>
                    <p className="text-xs text-slate-500">Salida</p>
                    <p className="font-semibold">
                      {formatDateTime(manifiestoQuery.data.fecha_hora_salida)}
                    </p>
                  </div>

                  <div>
                    <p className="text-xs text-slate-500">Llegada</p>
                    <p className="font-semibold">
                      {formatDateTime(manifiestoQuery.data.fecha_hora_llegada)}
                    </p>
                  </div>

                  <div>
                    <p className="text-xs text-slate-500">Bus / Placa</p>
                    <p className="font-semibold">
                      {manifiestoQuery.data.placa_bus}
                    </p>
                  </div>

                  <div>
                    <p className="text-xs text-slate-500">Conductor</p>
                    <p className="font-semibold">
                      {manifiestoQuery.data.nombre_conductor}
                    </p>
                  </div>

                  <div>
                    <p className="text-xs text-slate-500">Estado</p>
                    <p className="font-semibold">
                      {manifiestoQuery.data.estado}
                    </p>
                  </div>
                </div>

                <div className="mt-5 grid gap-3 sm:grid-cols-3">
                  <div className="rounded-lg bg-surface p-4">
                    <p className="text-sm text-slate-500">Capacidad</p>
                    <p className="text-2xl font-bold">
                      {manifiestoQuery.data.capacidad}
                    </p>
                  </div>

                  <div className="rounded-lg bg-surface p-4">
                    <p className="text-sm text-slate-500">Tiquetes vendidos</p>
                    <p className="text-2xl font-bold">
                      {manifiestoQuery.data.vendidos}
                    </p>
                  </div>

                  <div className="rounded-lg bg-surface p-4">
                    <p className="text-sm text-slate-500">Ocupación</p>
                    <p className="text-2xl font-bold">
                      {manifiestoQuery.data.ocupacion !== null
                        ? `${manifiestoQuery.data.ocupacion}%`
                        : "No disponible"}
                    </p>
                  </div>
                </div>

                {manifiestoQuery.data.inconsistencia && (
                  <p className="mt-3 text-sm text-amber-700">
                    {manifiestoQuery.data.inconsistencia}
                  </p>
                )}

                <h3 className="mb-3 mt-6 font-bold text-navy-900">
                  Lista de pasajeros
                </h3>

                <div className="overflow-x-auto">
                  <table className="w-full min-w-[650px] border-collapse">
                    <thead>
                      <tr>
                        <th className="table-head px-4 py-3">Silla</th>
                        <th className="table-head px-4 py-3">Pasajero</th>
                        <th className="table-head px-4 py-3">Documento</th>
                        <th className="table-head px-4 py-3">Código tiquete</th>
                        <th className="table-head px-4 py-3">Estado</th>
                      </tr>
                    </thead>
                    <tbody>
                      {manifiestoQuery.data.pasajeros.map((pasajero, index) => (
                        <tr key={`${pasajero.codigo_tiquete}-${index}`}>
                          <td className="table-cell">{pasajero.silla}</td>
                          <td className="table-cell font-medium">
                            {pasajero.nombre}
                          </td>
                          <td className="table-cell">{pasajero.documento}</td>
                          <td className="table-cell">
                            {pasajero.codigo_tiquete}
                          </td>
                          <td className="table-cell">{pasajero.estado}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>

                  {manifiestoQuery.data.pasajeros.length === 0 && (
                    <p className="py-5 text-center text-sm text-slate-500">
                      Este viaje todavía no tiene pasajeros vendidos.
                    </p>
                  )}
                </div>
              </>
            )}
          </section>
        )}


        <p className="mt-3 border-t border-line pt-3 text-xs text-slate-500">
          Mostrando {filtered.length} de {viajesQuery.data?.length ?? 0} viajes.
        </p>
      </section>
    </div>
  );
}
