import { Link, Outlet } from "react-router-dom";

import { BrandLogo } from "./BrandLogo";
import { ArrowLeftIcon, ShieldCheckIcon, SeatIcon } from "./Icons";

export function AuthLayout() {
  return (
    <div className="min-h-screen bg-white lg:grid lg:grid-cols-2">
      <aside className="relative hidden overflow-hidden bg-navy-950 lg:block">
        <img
          src="/images/auth-pamplona.webp"
          alt="Parque principal de Pamplona, Norte de Santander"
          className="absolute inset-0 h-full w-full object-cover"
        />
        <div className="absolute inset-0 bg-gradient-to-b from-navy-950/85 via-navy-950/70 to-navy-950/90" />
        <div className="relative flex h-full flex-col justify-between px-12 py-10 text-white">
          <Link to="/" aria-label="Volver al inicio">
            <BrandLogo variant="white" />
          </Link>

          <div>
            <h1 className="font-display text-4xl font-bold leading-tight text-white">
              Tu viaje comienza
              <br />
              con un clic
            </h1>
            <p className="mt-4 max-w-sm text-base leading-relaxed text-slate-200">
              Compra tiquetes, elige tu silla y viaja por el oriente colombiano
              con TransPamplona.
            </p>

            <ul className="mt-8 space-y-4 text-sm text-slate-100">
              <li className="flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-full bg-white/10">
                  <SeatIcon className="h-5 w-5" />
                </span>
                Elige hasta cinco sillas y reserva por 10 minutos.
              </li>
              <li className="flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-full bg-white/10">
                  <ShieldCheckIcon className="h-5 w-5" />
                </span>
                Pago simulado para esta entrega académica.
              </li>
            </ul>
          </div>

          <p className="text-xs text-slate-300">
            Fotografía: Victor Leonardo Cordero · Parque Águeda Gallardo,
            Pamplona · Wikimedia Commons (CC BY-SA 3.0)
          </p>
        </div>
      </aside>

      <div className="flex min-h-screen flex-col">
        <div className="flex items-center justify-between border-b border-line px-5 py-4 lg:hidden">
          <Link to="/" aria-label="Volver al inicio">
            <BrandLogo />
          </Link>
          <Link
            to="/"
            className="flex items-center gap-1 text-sm font-semibold text-navy-900"
          >
            <ArrowLeftIcon className="h-4 w-4" />
            Inicio
          </Link>
        </div>

        <div className="flex flex-1 items-center justify-center px-5 py-10 sm:px-8">
          <div className="w-full max-w-md">
            <Outlet />
          </div>
        </div>
      </div>
    </div>
  );
}
