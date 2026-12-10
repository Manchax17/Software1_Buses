import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { assistantEnabled } from "../lib/assistant";
import { useAuth } from "../lib/auth";
import { usePendingPurchaseSessionSync } from "../lib/usePendingPurchase";
import { BrandLogo } from "./BrandLogo";
import { LogOutIcon, MenuIcon, XIcon } from "./Icons";
import { PendingPurchaseIndicator } from "./PendingPurchaseIndicator";

const API_DOCS_URL =
  import.meta.env.VITE_API_DOCS_URL ?? "http://localhost:8003/docs";

function navClass({ isActive }: { isActive: boolean }): string {
  return [
    "rounded-md px-3 py-2 text-sm font-semibold transition",
    isActive
      ? "bg-brand-soft text-brand-dark"
      : "text-navy-900/75 hover:bg-surface hover:text-navy-900",
  ].join(" ");
}

export function PublicLayout() {
  const { user, isAdmin, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);
  // La limpieza de la compra cacheada se monta siempre: al cerrar sesión el
  // indicador se desmonta y no podría descartarla por sí solo (D4).
  usePendingPurchaseSessionSync();

  const closeMobile = () => setMobileOpen(false);

  return (
    <div className="flex min-h-screen flex-col bg-white">
      <header className="sticky top-0 z-30 border-b border-line bg-white">
        <div className="mx-auto flex h-[72px] w-full max-w-7xl items-center justify-between gap-4 px-4 sm:px-6">
          <Link to="/" aria-label="TransPamplona, ir al inicio" onClick={closeMobile}>
            <BrandLogo />
          </Link>

          <nav className="hidden items-center gap-1 md:flex" aria-label="Navegación principal">
            <NavLink to="/" className={navClass} end>
              Inicio
            </NavLink>
            <NavLink to="/viajes" className={navClass}>
              Viajes
            </NavLink>
            {assistantEnabled && <NavLink to="/asistente" className={navClass}>Asistente</NavLink>}
            {user && (
              <NavLink to="/mis-tiquetes" className={navClass}>
                Mis tiquetes
              </NavLink>
            )}
            {isAdmin && (
              <NavLink to="/admin/recursos" className={navClass}>
                Administración
              </NavLink>
            )}
          </nav>

          <div className="hidden items-center gap-3 md:flex">
            {user ? (
              <>
                <PendingPurchaseIndicator />
                <Link
                  to="/perfil"
                  className="flex items-center gap-2 rounded-md px-1 py-1 text-sm font-medium text-navy-900 transition hover:bg-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-navy-700"
                  aria-label={`Mi perfil: ${user.nombre}`}
                >
                  <span
                    className="flex h-9 w-9 items-center justify-center rounded-full bg-surface text-sm font-bold text-navy-900"
                    aria-hidden="true"
                  >
                    {user.nombre.charAt(0).toUpperCase()}
                  </span>
                  <span className="max-w-[130px] truncate">{user.nombre}</span>
                </Link>
                <button
                  type="button"
                  className="btn-ghost"
                  onClick={() => {
                    void logout();
                    navigate("/");
                  }}
                >
                  <LogOutIcon className="h-4 w-4" />
                  Salir
                </button>
              </>
            ) : (
              <>
                <Link
                  to="/ingresar"
                  className="px-2 py-2 text-sm font-semibold text-navy-900 hover:text-brand-dark"
                >
                  Iniciar sesión
                </Link>
                <Link to="/registro" className="btn-navy px-5 py-2.5 text-sm">
                  Registrarse
                </Link>
              </>
            )}
          </div>

          <button
            type="button"
            className="rounded-md p-2 text-navy-900 hover:bg-surface md:hidden"
            aria-label={mobileOpen ? "Cerrar menú" : "Abrir menú"}
            aria-expanded={mobileOpen}
            onClick={() => setMobileOpen((open) => !open)}
          >
            {mobileOpen ? <XIcon className="h-6 w-6" /> : <MenuIcon className="h-6 w-6" />}
          </button>
        </div>

        {mobileOpen && (
          <div className="border-t border-line bg-white px-4 pb-5 pt-3 md:hidden">
            <nav className="flex flex-col gap-1" aria-label="Navegación móvil">
              <NavLink to="/" className={navClass} end onClick={closeMobile}>
                Inicio
              </NavLink>
              <NavLink to="/viajes" className={navClass} onClick={closeMobile}>
                Viajes
              </NavLink>
              {assistantEnabled && <NavLink to="/asistente" className={navClass} onClick={closeMobile}>Asistente</NavLink>}
              {user && (
                <NavLink to="/mis-tiquetes" className={navClass} onClick={closeMobile}>
                  Mis tiquetes
                </NavLink>
              )}
              {user && (
                <NavLink to="/perfil" className={navClass} onClick={closeMobile}>
                  Mi perfil
                </NavLink>
              )}
              {isAdmin && (
                <NavLink
                  to="/admin/recursos"
                  className={navClass}
                  onClick={closeMobile}
                >
                  Administración
                </NavLink>
              )}
            </nav>
            {user && (
              <div className="mt-4 flex justify-end">
                <PendingPurchaseIndicator />
              </div>
            )}
            <div className="mt-4 flex flex-col gap-2 border-t border-line pt-4">
              {user ? (
                <button
                  type="button"
                  className="btn-secondary w-full"
                  onClick={() => {
                    void logout();
                    closeMobile();
                    navigate("/");
                  }}
                >
                  Cerrar sesión
                </button>
              ) : (
                <>
                  <Link
                    to="/ingresar"
                    className="btn-secondary w-full"
                    onClick={closeMobile}
                  >
                    Iniciar sesión
                  </Link>
                  <Link
                    to="/registro"
                    className="btn-navy w-full"
                    onClick={closeMobile}
                  >
                    Registrarse
                  </Link>
                </>
              )}
            </div>
          </div>
        )}
      </header>

      <main className="flex-1">
        <Outlet />
      </main>

      <footer className="bg-navy-900 text-white">
        <div className="mx-auto grid max-w-7xl gap-10 px-4 py-12 sm:px-6 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
          <div>
            <BrandLogo variant="white" />
            <p className="mt-4 max-w-xs text-sm leading-relaxed text-slate-300">
              Conectamos el oriente colombiano con viajes seguros, cómodos y
              confiables.
            </p>
            <p className="mt-3 text-xs text-slate-400">
              Proyecto académico · Pagos simulados
            </p>
          </div>

          <div>
            <h2 className="font-display text-sm font-semibold text-white">
              Navegación
            </h2>
            <ul className="mt-3 space-y-2 text-sm text-slate-300">
              <li>
                <Link className="hover:text-white" to="/">
                  Inicio
                </Link>
              </li>
              <li>
                <Link className="hover:text-white" to="/viajes">
                  Buscar viajes
                </Link>
              </li>
              <li>
                <Link className="hover:text-white" to="/mis-tiquetes">
                  Mis tiquetes
                </Link>
              </li>
            </ul>
          </div>

          <div>
            <h2 className="font-display text-sm font-semibold text-white">
              Cuenta
            </h2>
            <ul className="mt-3 space-y-2 text-sm text-slate-300">
              <li>
                <Link className="hover:text-white" to="/ingresar">
                  Iniciar sesión
                </Link>
              </li>
              <li>
                <Link className="hover:text-white" to="/registro">
                  Crear cuenta
                </Link>
              </li>
              <li>
                <Link className="hover:text-white" to="/recuperar">
                  Recuperar contraseña
                </Link>
              </li>
            </ul>
          </div>

          <div>
            <h2 className="font-display text-sm font-semibold text-white">
              Desarrollo
            </h2>
            <ul className="mt-3 space-y-2 text-sm text-slate-300">
              <li>
                <a
                  className="hover:text-white"
                  href={API_DOCS_URL}
                  target="_blank"
                  rel="noreferrer"
                >
                  Documentación de la API
                </a>
              </li>
              {isAdmin && (
                <li>
                  <Link className="hover:text-white" to="/admin/recursos">
                    Panel administrativo
                  </Link>
                </li>
              )}
              <li>
                <a
                  className="hover:text-white"
                  href="/images/ATTRIBUTION.md"
                  target="_blank"
                  rel="noreferrer"
                >
                  Créditos de imágenes
                </a>
              </li>
            </ul>
          </div>
        </div>

        <div className="border-t border-white/15">
          <div className="mx-auto flex max-w-7xl flex-col gap-2 px-4 py-5 text-xs text-slate-400 sm:flex-row sm:items-center sm:justify-between sm:px-6">
            <p>© 2026 TransPamplona. Todos los derechos reservados.</p>
            <p>
              Horarios en America/Bogota ·{" "}
              <span className="text-slate-300">
                Correo y pagos reales fuera del alcance de esta entrega
              </span>
            </p>
          </div>
        </div>
      </footer>
    </div>
  );
}
