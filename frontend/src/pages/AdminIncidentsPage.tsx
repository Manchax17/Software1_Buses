import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { EmptyState, ErrorState, LoadingState } from "../components/Feedback";
import { StatusBadge } from "../components/StatusBadge";
import { api, ApiError } from "../lib/api";
import { formatDateTime, formatMoney } from "../lib/format";
import type { ResultadoConciliacionWompi } from "../lib/types";

const COLUMNS = [
  "Compra",
  "Referencia",
  "ID externo",
  "Importe",
  "Fecha",
  "Motivo",
  "Estado",
];

// Cada mensaje describe lo que el servidor reportó; ninguno afirma que el
// administrador aprobó el pago ni que el dinero fue devuelto.
const MENSAJES_CONCILIACION: Record<ResultadoConciliacionWompi, string> = {
  EMITIDO: "Wompi Sandbox confirma el pago y el servidor emitió los tiquetes.",
  REVISION_MANUAL: "El servidor marcó el caso para revisión manual. La incidencia sigue pendiente.",
  COBRO_ADICIONAL:
    "Wompi Sandbox reporta un cobro adicional con la misma referencia. La evidencia se conserva y el caso requiere revisión manual.",
  REPETIDA: "Esta transacción ya había sido conciliada; el servidor no emitió tiquetes adicionales.",
  PENDIENTE: "Wompi Sandbox aún reporta la transacción como pendiente. Vuelve a conciliar más tarde.",
  RECHAZADO: "Wompi Sandbox reporta la transacción como rechazada. No se emitieron tiquetes.",
  ERROR: "El servidor no pudo verificar la transacción con Wompi Sandbox. Intenta de nuevo más tarde.",
  ANULADO: "La transacción fue anulada. No se emitieron tiquetes.",
};

function mensajeConciliacion(resultado: ResultadoConciliacionWompi): string {
  return (
    MENSAJES_CONCILIACION[resultado] ??
    "El servidor no devolvió un resultado reconocido para esta conciliación."
  );
}

export function AdminIncidentsPage() {
  const queryClient = useQueryClient();
  const [idExterno, setIdExterno] = useState("");
  const incidenciasQuery = useQuery({
    queryKey: ["incidencias-financieras"],
    queryFn: api.adminGetIncidenciasFinancieras,
  });
  const conciliacion = useMutation({
    mutationFn: api.conciliarWompi,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["incidencias-financieras"] });
    },
  });

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const valor = idExterno.trim();
    if (!valor || conciliacion.isPending) return;
    conciliacion.reset();
    conciliacion.mutate(valor);
  };

  return (
    <div>
      <div>
        <h1 className="font-display text-3xl font-bold text-navy-900 sm:text-4xl">
          Incidencias Financieras
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          Pagos aprobados sin emisión de tiquetes y casos pendientes de conciliación.
        </p>
      </div>

      <form
        className="mt-6 rounded-xl border border-line bg-white p-4 shadow-sm"
        onSubmit={onSubmit}
      >
        <h2 className="font-display text-lg font-semibold text-navy-900">
          Conciliar transacción de Wompi Sandbox
        </h2>
        <p className="mt-1 text-sm text-slate-600">
          Este formulario solo pide al servidor verificar la transacción con Wompi
          Sandbox; no modifica el dinero ni registra devoluciones.
        </p>
        <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="flex-1">
            <label htmlFor="wompi_id_externo" className="label-field">
              ID externo de Wompi
            </label>
            <input
              id="wompi_id_externo"
              className="input-field"
              value={idExterno}
              onChange={(event) => setIdExterno(event.target.value)}
              placeholder="Ej. 12345-1699999999-12345"
              autoComplete="off"
              disabled={conciliacion.isPending}
            />
          </div>
          <button
            type="submit"
            className="btn-primary"
            disabled={conciliacion.isPending || !idExterno.trim()}
          >
            {conciliacion.isPending ? "Conciliando…" : "Conciliar pago"}
          </button>
        </div>
        {conciliacion.data && (
          <p className="mt-3 rounded-lg border border-sky-200 bg-sky-50 p-3 text-sm text-sky-900" role="status">
            {mensajeConciliacion(conciliacion.data.resultado)}
          </p>
        )}
        {conciliacion.isError && (
          <div className="mt-3">
            <ErrorState
              message={
                conciliacion.error instanceof ApiError
                  ? conciliacion.error.message
                  : "No fue posible solicitar la conciliación"
              }
            />
          </div>
        )}
      </form>

      <div className="mt-6 rounded-xl border border-line bg-white shadow-sm">
        {incidenciasQuery.isLoading ? (
          <div className="p-4">
            <LoadingState message="Consultando incidencias…" />
          </div>
        ) : incidenciasQuery.isError ? (
          <div className="p-4">
            <ErrorState
              message={
                incidenciasQuery.error instanceof Error
                  ? incidenciasQuery.error.message
                  : "No fue posible consultar las incidencias financieras"
              }
            />
          </div>
        ) : !incidenciasQuery.data?.length ? (
          <div className="p-4">
            <EmptyState>
              No hay incidencias financieras registradas. Los pagos aprobados se emiten
              automáticamente.
            </EmptyState>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] border-collapse">
              <thead>
                <tr>
                  {COLUMNS.map((column) => (
                    <th key={column} className="table-head px-4 py-3">
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {incidenciasQuery.data.map((incidencia) => (
                  <tr key={incidencia.id_incidencia} className="hover:bg-surface/60">
                    <td className="table-cell font-semibold">{incidencia.id_compra}</td>
                    <td className="table-cell">{incidencia.referencia}</td>
                    <td className="table-cell">{incidencia.id_externo ?? "—"}</td>
                    <td className="table-cell">{formatMoney(incidencia.monto_centavos / 100)}</td>
                    <td className="table-cell">{formatDateTime(incidencia.creado_en)}</td>
                    <td className="table-cell">{incidencia.motivo}</td>
                    <td className="table-cell">
                      <StatusBadge estado={incidencia.estado} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="flex flex-col gap-1 border-t border-line px-4 py-3 text-xs text-slate-500 sm:flex-row sm:items-center sm:justify-between">
          <span>
            Mostrando {incidenciasQuery.data?.length ?? 0} incidencias registradas.
          </span>
        </div>
      </div>
    </div>
  );
}
