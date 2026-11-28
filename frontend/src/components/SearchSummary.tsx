import { Link } from "react-router-dom";

import { BusIcon, CalendarIcon, MapPinIcon } from "./Icons";

type SearchSummaryProps = {
  origen: string;
  destino: string;
  fecha?: string | null;
  extra?: string | null;
  modifyTo?: string;
};

export function SearchSummary({
  origen,
  destino,
  fecha,
  extra,
  modifyTo = "/",
}: SearchSummaryProps) {
  return (
    <div className="flex flex-col gap-4 rounded-xl border border-line bg-white px-5 py-4 shadow-sm md:flex-row md:items-center md:justify-between">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <p className="flex items-center gap-2 font-display text-xl font-bold text-navy-900">
          <MapPinIcon className="h-5 w-5 text-brand" />
          {origen || "Origen"}
          <span aria-hidden="true" className="text-brand">
            →
          </span>
          {destino || "Destino"}
        </p>

        {fecha && (
          <span className="flex items-center gap-2 text-sm text-slate-600">
            <CalendarIcon className="h-4 w-4 text-navy-900" />
            {fecha}
          </span>
        )}

        {extra && (
          <span className="flex items-center gap-2 text-sm text-slate-600">
            <BusIcon className="h-4 w-4 text-navy-900" />
            {extra}
          </span>
        )}
      </div>

      <Link
        to={modifyTo}
        className="text-sm font-semibold text-navy-900 underline decoration-brand decoration-2 underline-offset-4 hover:text-brand-dark"
      >
        Modificar búsqueda
      </Link>
    </div>
  );
}
