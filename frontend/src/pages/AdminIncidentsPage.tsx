import { useQuery } from "@tanstack/react-query";

import { EmptyState, ErrorState, LoadingState } from "../components/Feedback";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import { formatDateTime, formatMoney } from "../lib/format";

const COLUMNS = [
  "Compra",
  "Referencia",
  "ID externo",
  "Importe",
  "Fecha",
  "Motivo",
  "Estado",
];

export function AdminIncidentsPage() {
  const incidenciasQuery = useQuery({
    queryKey: ["incidencias-financieras"],
    queryFn: api.adminGetIncidenciasFinancieras,
  });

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
