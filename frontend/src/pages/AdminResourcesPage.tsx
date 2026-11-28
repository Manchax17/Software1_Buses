import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { ErrorState, LoadingState } from "../components/Feedback";
import { PlusIcon, SearchIcon, XIcon } from "../components/Icons";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import { formatMoney } from "../lib/format";

const ciudadSchema = z.object({
  nombre: z.string().trim().min(2, "Mínimo 2 caracteres").max(100),
  departamento: z.string().trim().min(2, "Mínimo 2 caracteres").max(100),
});

const rutaSchema = z
  .object({
    id_origen: z.number().int().positive("Seleccione el origen"),
    id_destino: z.number().int().positive("Seleccione el destino"),
    distancia_km: z.number().positive("Debe ser mayor que 0"),
    duracion_estimada_min: z
      .number()
      .int()
      .positive("Debe ser mayor que 0"),
    tarifa_base: z.number().positive("Debe ser mayor que 0"),
  })
  .refine((data) => data.id_origen !== data.id_destino, {
    message: "Origen y destino deben ser distintos",
    path: ["id_destino"],
  });

const busSchema = z.object({
  placa: z.string().trim().min(5, "Mínimo 5 caracteres").max(15),
  modelo: z.string().trim().max(80).optional(),
  capacidad: z.number().int().min(1).max(60),
  crear_sillas: z.boolean(),
});

const conductorSchema = z.object({
  documento: z.string().trim().min(5, "Mínimo 5 caracteres").max(30),
  nombre: z.string().trim().min(2, "Mínimo 2 caracteres").max(120),
  licencia: z.string().trim().min(3, "Mínimo 3 caracteres").max(40),
  telefono: z.string().trim().max(30).optional(),
});

type CiudadForm = z.infer<typeof ciudadSchema>;
type RutaForm = z.infer<typeof rutaSchema>;
type BusForm = z.infer<typeof busSchema>;
type ConductorForm = z.infer<typeof conductorSchema>;
type Tab = "ciudad" | "ruta" | "bus" | "conductor";

const TABS: { id: Tab; label: string }[] = [
  { id: "ciudad", label: "Ciudades" },
  { id: "ruta", label: "Rutas" },
  { id: "bus", label: "Buses" },
  { id: "conductor", label: "Conductores" },
];

const NUEVO_LABEL: Record<Tab, string> = {
  ciudad: "Nueva Ciudad",
  ruta: "Nueva Ruta",
  bus: "Nuevo Bus",
  conductor: "Nuevo Conductor",
};

export function AdminResourcesPage() {
  const [tab, setTab] = useState<Tab>("ciudad");
  const [search, setSearch] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [success, setSuccess] = useState<string | null>(null);
  const queryClient = useQueryClient();

  const ciudadesQuery = useQuery({
    queryKey: ["ciudades"],
    queryFn: () => api.getCiudades(),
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

  const ciudadForm = useForm<CiudadForm>({
    resolver: zodResolver(ciudadSchema),
    defaultValues: { nombre: "", departamento: "" },
  });
  const rutaForm = useForm<RutaForm>({
    resolver: zodResolver(rutaSchema),
    defaultValues: {
      id_origen: 0,
      id_destino: 0,
      distancia_km: 0,
      duracion_estimada_min: 0,
      tarifa_base: 0,
    },
  });
  const busForm = useForm<BusForm>({
    resolver: zodResolver(busSchema),
    defaultValues: {
      placa: "",
      modelo: "",
      capacidad: 20,
      crear_sillas: true,
    },
  });
  const conductorForm = useForm<ConductorForm>({
    resolver: zodResolver(conductorSchema),
    defaultValues: {
      documento: "",
      nombre: "",
      licencia: "",
      telefono: "",
    },
  });

  const onSuccess = (message: string) => {
    setShowForm(false);
    setSuccess(message);
  };

  const ciudadMutation = useMutation({
    mutationFn: api.adminCreateCiudad,
    onSuccess: () => {
      ciudadForm.reset();
      queryClient.invalidateQueries({ queryKey: ["ciudades"] });
      onSuccess("Ciudad creada correctamente.");
    },
  });
  const rutaMutation = useMutation({
    mutationFn: (data: RutaForm) =>
      api.adminCreateRuta({
        id_origen: data.id_origen,
        id_destino: data.id_destino,
        distancia_km: data.distancia_km.toFixed(2),
        duracion_estimada_min: data.duracion_estimada_min,
        tarifa_base: data.tarifa_base.toFixed(2),
      }),
    onSuccess: () => {
      rutaForm.reset();
      queryClient.invalidateQueries({ queryKey: ["rutas"] });
      onSuccess("Ruta creada correctamente.");
    },
  });
  const busMutation = useMutation({
    mutationFn: (data: BusForm) =>
      api.adminCreateBus({
        placa: data.placa,
        modelo: data.modelo || undefined,
        capacidad: data.capacidad,
        crear_sillas: data.crear_sillas,
      }),
    onSuccess: () => {
      busForm.reset();
      queryClient.invalidateQueries({ queryKey: ["buses"] });
      onSuccess("Bus creado correctamente.");
    },
  });
  const conductorMutation = useMutation({
    mutationFn: (data: ConductorForm) =>
      api.adminCreateConductor({
        documento: data.documento,
        nombre: data.nombre,
        licencia: data.licencia,
        telefono: data.telefono || undefined,
      }),
    onSuccess: () => {
      conductorForm.reset();
      queryClient.invalidateQueries({ queryKey: ["conductores"] });
      onSuccess("Conductor creado correctamente.");
    },
  });

  const activeMutation =
    tab === "ciudad"
      ? ciudadMutation
      : tab === "ruta"
        ? rutaMutation
        : tab === "bus"
          ? busMutation
          : conductorMutation;

  const changeTab = (next: Tab) => {
    setTab(next);
    setSearch("");
    setShowForm(false);
    setSuccess(null);
  };

  const renderForm = () => {
    if (tab === "ciudad") {
      return (
        <form
          className="grid gap-4 sm:grid-cols-2"
          onSubmit={ciudadForm.handleSubmit((data) => ciudadMutation.mutate(data))}
        >
          <div>
            <label htmlFor="ciudad_nombre" className="label-field">
              Nombre de la ciudad
            </label>
            <input
              id="ciudad_nombre"
              className="input-field"
              placeholder="Ej. Bucaramanga"
              {...ciudadForm.register("nombre")}
            />
            {ciudadForm.formState.errors.nombre && (
              <p className="field-error">
                {ciudadForm.formState.errors.nombre.message}
              </p>
            )}
          </div>
          <div>
            <label htmlFor="ciudad_departamento" className="label-field">
              Departamento
            </label>
            <input
              id="ciudad_departamento"
              className="input-field"
              placeholder="Ej. Santander"
              {...ciudadForm.register("departamento")}
            />
            {ciudadForm.formState.errors.departamento && (
              <p className="field-error">
                {ciudadForm.formState.errors.departamento.message}
              </p>
            )}
          </div>
          <div className="flex gap-2 sm:col-span-2">
            <button type="submit" className="btn-primary" disabled={ciudadMutation.isPending}>
              {ciudadMutation.isPending ? "Guardando…" : "Crear ciudad"}
            </button>
            <button type="button" className="btn-secondary" onClick={() => setShowForm(false)}>
              Cancelar
            </button>
          </div>
        </form>
      );
    }

    if (tab === "ruta") {
      return (
        <form
          className="grid gap-4 sm:grid-cols-2"
          onSubmit={rutaForm.handleSubmit((data) => rutaMutation.mutate(data))}
        >
          <div>
            <label htmlFor="ruta_origen" className="label-field">
              Origen
            </label>
            <select
              id="ruta_origen"
              className="input-field"
              {...rutaForm.register("id_origen", { valueAsNumber: true })}
            >
              <option value={0}>Seleccione…</option>
              {ciudadesQuery.data?.map((ciudad) => (
                <option key={ciudad.id_ciudad} value={ciudad.id_ciudad}>
                  {ciudad.nombre}
                </option>
              ))}
            </select>
            {rutaForm.formState.errors.id_origen && (
              <p className="field-error">
                {rutaForm.formState.errors.id_origen.message}
              </p>
            )}
          </div>
          <div>
            <label htmlFor="ruta_destino" className="label-field">
              Destino
            </label>
            <select
              id="ruta_destino"
              className="input-field"
              {...rutaForm.register("id_destino", { valueAsNumber: true })}
            >
              <option value={0}>Seleccione…</option>
              {ciudadesQuery.data?.map((ciudad) => (
                <option key={ciudad.id_ciudad} value={ciudad.id_ciudad}>
                  {ciudad.nombre}
                </option>
              ))}
            </select>
            {rutaForm.formState.errors.id_destino && (
              <p className="field-error">
                {rutaForm.formState.errors.id_destino.message}
              </p>
            )}
          </div>
          <div>
            <label htmlFor="ruta_distancia" className="label-field">
              Distancia (km)
            </label>
            <input
              id="ruta_distancia"
              type="number"
              step="0.01"
              className="input-field"
              {...rutaForm.register("distancia_km", { valueAsNumber: true })}
            />
            {rutaForm.formState.errors.distancia_km && (
              <p className="field-error">
                {rutaForm.formState.errors.distancia_km.message}
              </p>
            )}
          </div>
          <div>
            <label htmlFor="ruta_duracion" className="label-field">
              Duración (min)
            </label>
            <input
              id="ruta_duracion"
              type="number"
              className="input-field"
              {...rutaForm.register("duracion_estimada_min", {
                valueAsNumber: true,
              })}
            />
            {rutaForm.formState.errors.duracion_estimada_min && (
              <p className="field-error">
                {rutaForm.formState.errors.duracion_estimada_min.message}
              </p>
            )}
          </div>
          <div>
            <label htmlFor="ruta_tarifa" className="label-field">
              Tarifa base (COP)
            </label>
            <input
              id="ruta_tarifa"
              type="number"
              step="0.01"
              className="input-field"
              {...rutaForm.register("tarifa_base", { valueAsNumber: true })}
            />
            {rutaForm.formState.errors.tarifa_base && (
              <p className="field-error">
                {rutaForm.formState.errors.tarifa_base.message}
              </p>
            )}
          </div>
          <div className="flex gap-2 sm:col-span-2">
            <button type="submit" className="btn-primary" disabled={rutaMutation.isPending}>
              {rutaMutation.isPending ? "Guardando…" : "Crear ruta"}
            </button>
            <button type="button" className="btn-secondary" onClick={() => setShowForm(false)}>
              Cancelar
            </button>
          </div>
        </form>
      );
    }

    if (tab === "bus") {
      return (
        <form
          className="grid gap-4 sm:grid-cols-2"
          onSubmit={busForm.handleSubmit((data) => busMutation.mutate(data))}
        >
          <div>
            <label htmlFor="bus_placa" className="label-field">
              Placa
            </label>
            <input
              id="bus_placa"
              className="input-field uppercase"
              placeholder="ABC-123"
              {...busForm.register("placa")}
            />
            {busForm.formState.errors.placa && (
              <p className="field-error">{busForm.formState.errors.placa.message}</p>
            )}
          </div>
          <div>
            <label htmlFor="bus_modelo" className="label-field">
              Modelo (opcional)
            </label>
            <input
              id="bus_modelo"
              className="input-field"
              placeholder="Marcopolo Paradiso"
              {...busForm.register("modelo")}
            />
          </div>
          <div>
            <label htmlFor="bus_capacidad" className="label-field">
              Capacidad
            </label>
            <input
              id="bus_capacidad"
              type="number"
              min={1}
              max={60}
              className="input-field"
              {...busForm.register("capacidad", { valueAsNumber: true })}
            />
            {busForm.formState.errors.capacidad && (
              <p className="field-error">{busForm.formState.errors.capacidad.message}</p>
            )}
          </div>
          <label className="flex items-end gap-2 pb-2 text-sm text-slate-700">
            <input
              type="checkbox"
              className="h-4 w-4 rounded border-slate-300 accent-brand"
              {...busForm.register("crear_sillas")}
            />
            Crear sillas automáticamente
          </label>
          <div className="flex gap-2 sm:col-span-2">
            <button type="submit" className="btn-primary" disabled={busMutation.isPending}>
              {busMutation.isPending ? "Guardando…" : "Crear bus"}
            </button>
            <button type="button" className="btn-secondary" onClick={() => setShowForm(false)}>
              Cancelar
            </button>
          </div>
        </form>
      );
    }

    return (
      <form
        className="grid gap-4 sm:grid-cols-2"
        onSubmit={conductorForm.handleSubmit((data) => conductorMutation.mutate(data))}
      >
        <div>
          <label htmlFor="conductor_documento" className="label-field">
            Documento
          </label>
          <input
            id="conductor_documento"
            className="input-field"
            {...conductorForm.register("documento")}
          />
          {conductorForm.formState.errors.documento && (
            <p className="field-error">
              {conductorForm.formState.errors.documento.message}
            </p>
          )}
        </div>
        <div>
          <label htmlFor="conductor_nombre" className="label-field">
            Nombre
          </label>
          <input
            id="conductor_nombre"
            className="input-field"
            {...conductorForm.register("nombre")}
          />
          {conductorForm.formState.errors.nombre && (
            <p className="field-error">
              {conductorForm.formState.errors.nombre.message}
            </p>
          )}
        </div>
        <div>
          <label htmlFor="conductor_licencia" className="label-field">
            Licencia
          </label>
          <input
            id="conductor_licencia"
            className="input-field"
            {...conductorForm.register("licencia")}
          />
          {conductorForm.formState.errors.licencia && (
            <p className="field-error">
              {conductorForm.formState.errors.licencia.message}
            </p>
          )}
        </div>
        <div>
          <label htmlFor="conductor_telefono" className="label-field">
            Teléfono (opcional)
          </label>
          <input
            id="conductor_telefono"
            className="input-field"
            {...conductorForm.register("telefono")}
          />
        </div>
        <div className="flex gap-2 sm:col-span-2">
          <button
            type="submit"
            className="btn-primary"
            disabled={conductorMutation.isPending}
          >
            {conductorMutation.isPending ? "Guardando…" : "Crear conductor"}
          </button>
          <button type="button" className="btn-secondary" onClick={() => setShowForm(false)}>
            Cancelar
          </button>
        </div>
      </form>
    );
  };

  const normalizedSearch = search.trim().toLowerCase();

  const filteredCiudades =
    ciudadesQuery.data?.filter((ciudad) =>
      `${ciudad.nombre} ${ciudad.departamento}`
        .toLowerCase()
        .includes(normalizedSearch),
    ) ?? [];
  const filteredRutas =
    rutasQuery.data?.filter((ruta) =>
      `${ruta.origen} ${ruta.destino}`
        .toLowerCase()
        .includes(normalizedSearch),
    ) ?? [];
  const filteredBuses =
    busesQuery.data?.filter((bus) =>
      `${bus.placa} ${bus.modelo ?? ""}`.toLowerCase().includes(normalizedSearch),
    ) ?? [];
  const filteredConductores =
    conductoresQuery.data?.filter((conductor) =>
      `${conductor.nombre} ${conductor.documento} ${conductor.licencia}`
        .toLowerCase()
        .includes(normalizedSearch),
    ) ?? [];

  const renderTable = () => {
    if (tab === "ciudad") {
      return (
        <table className="w-full min-w-[560px] border-collapse">
          <thead>
            <tr>
              <th className="table-head px-4 py-3">Ciudad</th>
              <th className="table-head px-4 py-3">Departamento</th>
              <th className="table-head px-4 py-3">Estado</th>
            </tr>
          </thead>
          <tbody>
            {filteredCiudades.map((ciudad) => (
              <tr key={ciudad.id_ciudad} className="hover:bg-surface/60">
                <td className="table-cell font-semibold">{ciudad.nombre}</td>
                <td className="table-cell">{ciudad.departamento}</td>
                <td className="table-cell">
                  <StatusBadge estado={ciudad.estado} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      );
    }

    if (tab === "ruta") {
      return (
        <table className="w-full min-w-[720px] border-collapse">
          <thead>
            <tr>
              <th className="table-head px-4 py-3">Ruta</th>
              <th className="table-head px-4 py-3">Distancia</th>
              <th className="table-head px-4 py-3">Duración</th>
              <th className="table-head px-4 py-3">Tarifa base</th>
              <th className="table-head px-4 py-3">Estado</th>
            </tr>
          </thead>
          <tbody>
            {filteredRutas.map((ruta) => (
              <tr key={ruta.id_ruta} className="hover:bg-surface/60">
                <td className="table-cell font-semibold">
                  {ruta.origen} → {ruta.destino}
                </td>
                <td className="table-cell">{ruta.distancia_km} km</td>
                <td className="table-cell">{ruta.duracion_estimada_min} min</td>
                <td className="table-cell">{formatMoney(ruta.tarifa_base)}</td>
                <td className="table-cell">
                  <StatusBadge estado={ruta.estado} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      );
    }

    if (tab === "bus") {
      return (
        <table className="w-full min-w-[560px] border-collapse">
          <thead>
            <tr>
              <th className="table-head px-4 py-3">Placa</th>
              <th className="table-head px-4 py-3">Capacidad</th>
              <th className="table-head px-4 py-3">Modelo</th>
              <th className="table-head px-4 py-3">Estado</th>
            </tr>
          </thead>
          <tbody>
            {filteredBuses.map((bus) => (
              <tr key={bus.id_bus} className="hover:bg-surface/60">
                <td className="table-cell font-semibold">{bus.placa}</td>
                <td className="table-cell">{bus.capacidad} sillas</td>
                <td className="table-cell">{bus.modelo ?? "—"}</td>
                <td className="table-cell">
                  <StatusBadge estado={bus.estado} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      );
    }

    return (
      <table className="w-full min-w-[720px] border-collapse">
        <thead>
          <tr>
            <th className="table-head px-4 py-3">Nombre</th>
            <th className="table-head px-4 py-3">Documento</th>
            <th className="table-head px-4 py-3">Licencia</th>
            <th className="table-head px-4 py-3">Teléfono</th>
            <th className="table-head px-4 py-3">Estado</th>
          </tr>
        </thead>
        <tbody>
          {filteredConductores.map((conductor) => (
            <tr key={conductor.id_conductor} className="hover:bg-surface/60">
              <td className="table-cell font-semibold">{conductor.nombre}</td>
              <td className="table-cell">{conductor.documento}</td>
              <td className="table-cell">{conductor.licencia}</td>
              <td className="table-cell">{conductor.telefono ?? "—"}</td>
              <td className="table-cell">
                <StatusBadge estado={conductor.estado} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  };

  const count =
    tab === "ciudad"
      ? filteredCiudades.length
      : tab === "ruta"
        ? filteredRutas.length
        : tab === "bus"
          ? filteredBuses.length
          : filteredConductores.length;

  const total =
    tab === "ciudad"
      ? ciudadesQuery.data?.length ?? 0
      : tab === "ruta"
        ? rutasQuery.data?.length ?? 0
        : tab === "bus"
          ? busesQuery.data?.length ?? 0
          : conductoresQuery.data?.length ?? 0;

  return (
    <div>
      <div>
        <h1 className="font-display text-3xl font-bold text-navy-900 sm:text-4xl">
          Gestión de Recursos Operativos
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          Administra ciudades, rutas, buses y conductores de TransPamplona.
        </p>
      </div>

      <div className="mt-6 rounded-xl border border-line bg-white shadow-sm">
        <div className="flex gap-1 overflow-x-auto border-b border-line px-3 pt-2 hide-scrollbar">
          {TABS.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => changeTab(item.id)}
              className={`whitespace-nowrap border-b-[3px] px-4 py-3 text-sm font-semibold transition ${
                tab === item.id
                  ? "border-navy-900 text-navy-900"
                  : "border-transparent text-slate-500 hover:text-navy-900"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative w-full sm:max-w-md">
            <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
            <input
              className="input-field pl-10"
              placeholder={`Buscar ${TABS.find((item) => item.id === tab)?.label.toLowerCase()}…`}
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              aria-label={`Buscar ${TABS.find((item) => item.id === tab)?.label}`}
            />
          </div>
          <button
            type="button"
            className="btn-primary shrink-0"
            onClick={() => {
              setShowForm((value) => !value);
              setSuccess(null);
            }}
          >
            {showForm ? <XIcon className="h-4 w-4" /> : <PlusIcon className="h-4 w-4" />}
            {showForm ? "Cerrar formulario" : NUEVO_LABEL[tab]}
          </button>
        </div>

        {success && (
          <p className="mx-4 mb-2 rounded-lg bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-800">
            {success}
          </p>
        )}

        {activeMutation.isError && (
          <div className="mx-4 mb-4">
            <ErrorState
              message={
                activeMutation.error instanceof Error
                  ? activeMutation.error.message
                  : "No fue posible guardar el recurso"
              }
            />
          </div>
        )}

        {showForm && (
          <div className="border-t border-line bg-surface/60 p-4 sm:p-6">
            <h2 className="mb-4 font-display text-xl font-bold text-navy-900">
              {NUEVO_LABEL[tab]}
            </h2>
            {renderForm()}
          </div>
        )}

        <div className="overflow-x-auto">
          {(tab === "ciudad" && ciudadesQuery.isLoading) ||
          (tab === "ruta" && rutasQuery.isLoading) ||
          (tab === "bus" && busesQuery.isLoading) ||
          (tab === "conductor" && conductoresQuery.isLoading) ? (
            <div className="p-4">
              <LoadingState />
            </div>
          ) : (
            renderTable()
          )}
        </div>

        <div className="flex flex-col gap-1 border-t border-line px-4 py-3 text-xs text-slate-500 sm:flex-row sm:items-center sm:justify-between">
          <span>
            Mostrando {count} de {total} registros.
          </span>
          <span>
            Edición, eliminación y detalle de sillas requieren contratos de API
            que aún no existen.
          </span>
        </div>
      </div>
    </div>
  );
}
