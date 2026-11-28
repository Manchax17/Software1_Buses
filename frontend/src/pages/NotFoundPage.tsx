import { Link } from "react-router-dom";

import { ArrowLeftIcon, MapPinIcon } from "../components/Icons";

export function NotFoundPage() {
  return (
    <div className="mx-auto flex max-w-xl flex-col items-center px-4 py-20 text-center">
      <span className="flex h-20 w-20 items-center justify-center rounded-full bg-brand-soft text-brand-dark">
        <MapPinIcon className="h-10 w-10" />
      </span>
      <p className="mt-6 font-display text-6xl font-bold text-navy-900">404</p>
      <h1 className="mt-2 font-display text-2xl font-bold text-navy-900">
        Página no encontrada
      </h1>
      <p className="mt-2 text-sm text-slate-600">
        La ruta solicitada no existe en esta entrega.
      </p>
      <Link to="/" className="btn-primary mt-6">
        <ArrowLeftIcon className="h-4 w-4" />
        Volver al inicio
      </Link>
    </div>
  );
}
