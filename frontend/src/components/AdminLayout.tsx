import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "../lib/auth";
import { BrandLogo } from "./BrandLogo";
import {
  AlertTriangleIcon,
  BellIcon,
  BusIcon,
  ClipboardListIcon,
  LayoutGridIcon,
  LogOutIcon,
  MenuIcon,
  UsersIcon,
  XIcon,
} from "./Icons";

function adminNavClass({ isActive }: { isActive: boolean }): string {
  return ["admin-nav-link", isActive ? "admin-nav-link-active" : ""].join(" ");
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const { logout, user } = useAuth();
  const navigate = useNavigate();

  return (
    <div className="flex h-full flex-col bg-navy-900 text-white">
      <nav className="flex-1 py-5" aria-label="Navegación administrativa">
        <span className="admin-nav-link cursor-default opacity-45" title="Próximamente">
          <LayoutGridIcon className="h-5 w-5" />
          <span className="flex-1">Dashboard</span>
          <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] uppercase tracking-wide">
            Pronto
          </span>
        </span>
        <NavLink
          to="/admin/recursos"
          className={adminNavClass}
          onClick={onNavigate}
        >
          <BusIcon className="h-5 w-5" />
          Recursos Operativos
        </NavLink>
        <NavLink
          to="/admin/viajes"
          className={adminNavClass}
          onClick={onNavigate}
        >
          <ClipboardListIcon className="h-5 w-5" />
          Programación de Viajes
        </NavLink>
        <NavLink
          to="/admin/incidencias-financieras"
          className={adminNavClass}
          onClick={onNavigate}
        >
          <AlertTriangleIcon className="h-5 w-5" />
          Incidencias Financieras
        </NavLink>
        <span className="admin-nav-link cursor-default opacity-45" title="Próximamente">
          <UsersIcon className="h-5 w-5" />
          <span className="flex-1">Usuarios</span>
          <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] uppercase tracking-wide">
            Pronto
          </span>
        </span>
      </nav>

      <div className="border-t border-white/10 p-3">
        <p className="px-3 pb-2 text-xs text-slate-400">
          {user?.nombre ?? "Administrador"}
        </p>
        <Link to="/" className="admin-nav-link" onClick={onNavigate}>
          <LayoutGridIcon className="h-5 w-5" />
          Sitio público
        </Link>
        <button
          type="button"
          className="admin-nav-link w-full text-left"
          onClick={() => {
            logout();
            onNavigate?.();
            navigate("/");
          }}
        >
          <LogOutIcon className="h-5 w-5" />
          Cerrar Sesión
        </button>
      </div>
    </div>
  );
}

export function AdminLayout() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { user } = useAuth();

  return (
    <div className="min-h-screen bg-surface">
      <header className="sticky top-0 z-30 flex h-[72px] items-center justify-between border-b border-line bg-white px-4 sm:px-6">
        <div className="flex items-center gap-3">
          <button
            type="button"
            className="rounded-md p-2 text-navy-900 hover:bg-surface lg:hidden"
            aria-label={mobileOpen ? "Cerrar menú" : "Abrir menú"}
            aria-expanded={mobileOpen}
            onClick={() => setMobileOpen((open) => !open)}
          >
            {mobileOpen ? <XIcon className="h-6 w-6" /> : <MenuIcon className="h-6 w-6" />}
          </button>
          <Link to="/admin/recursos" aria-label="TransPamplona Admin">
            <span className="font-display text-base font-bold text-navy-900 sm:hidden">TransPamplona</span>
            <span className="hidden sm:inline-flex"><BrandLogo showAdmin /></span>
          </Link>
          <span className="ml-2 hidden h-6 w-px bg-line lg:block" aria-hidden="true" />
          <span className="hidden text-sm font-semibold text-muted lg:block">
            Panel administrativo
          </span>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            disabled
            title="Notificaciones no disponibles en esta entrega"
            aria-label="Notificaciones no disponibles"
            className="rounded-full p-2 text-navy-900/70 disabled:cursor-not-allowed"
          >
            <BellIcon className="h-5 w-5" />
          </button>
          <span className="h-8 w-px bg-line" aria-hidden="true" />
          <div className="flex items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-full bg-surface text-sm font-bold text-navy-900">
              {(user?.nombre ?? "A").charAt(0).toUpperCase()}
            </span>
            <span className="hidden text-sm font-semibold text-navy-900 sm:block">
              {user?.rol === "ADMINISTRADOR" ? "Administrador" : user?.nombre}
            </span>
          </div>
        </div>
      </header>

      <div className="flex min-h-[calc(100vh-72px)]">
        <aside className="fixed bottom-0 left-0 top-[72px] z-20 hidden w-64 lg:block">
          <SidebarContent />
        </aside>

        <main className="min-w-0 w-full px-4 py-6 sm:px-6 lg:pl-[calc(16rem+2rem)] lg:pr-8 lg:py-8">
          <Outlet />
        </main>
      </div>

      {mobileOpen && (
        <div className="fixed inset-0 top-[72px] z-40 lg:hidden">
          <button
            type="button"
            className="absolute inset-0 bg-navy-950/60"
            aria-label="Cerrar menú"
            onClick={() => setMobileOpen(false)}
          />
          <div className="absolute inset-y-0 left-0 w-72 max-w-[85vw] shadow-2xl">
            <SidebarContent onNavigate={() => setMobileOpen(false)} />
          </div>
        </div>
      )}
    </div>
  );
}
