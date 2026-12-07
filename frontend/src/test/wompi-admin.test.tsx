import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../App";
import { AuthProvider } from "../lib/auth";

const admin = {
  id_usuario: 1,
  nombre: "Admin de Prueba",
  correo: "admin@example.com",
  rol: "ADMINISTRADOR",
  estado: "ACTIVO",
};
const cliente = { ...admin, id_usuario: 7, nombre: "Ana Prueba", correo: "ana@example.com", rol: "CLIENTE" };

const incidencias = [
  {
    id_incidencia: 1,
    id_compra: 55,
    referencia: "REF-55",
    id_externo: "wompi-tx-99",
    monto_centavos: 4_000_000,
    motivo: "Pago aprobado sin emisión de tiquetes",
    estado: "PENDIENTE",
    creado_en: "2026-03-01T15:00:00Z",
  },
  {
    id_incidencia: 2,
    id_compra: 56,
    referencia: "REF-56",
    id_externo: null,
    monto_centavos: 1_550_500,
    motivo: "Intento sin identificador externo",
    estado: "RESUELTA",
    creado_en: "2026-03-02T15:00:00Z",
  },
];

const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

function pathOf(url: string) {
  return new URL(url, "http://localhost").pathname;
}

function callsTo(path: string) {
  return fetchMock.mock.calls.filter(([url]) => pathOf(url) === path);
}

function renderRoute(path: string, role?: "ADMINISTRADOR" | "CLIENTE") {
  if (role) {
    localStorage.setItem("transporte_token", "sesion-de-prueba");
    localStorage.setItem(
      "transporte_usuario",
      JSON.stringify(role === "ADMINISTRADOR" ? admin : cliente),
    );
  }
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.stubEnv("VITE_API_URL", "/api");
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url) => {
    switch (pathOf(url)) {
      case "/api/usuarios/yo":
        return json(JSON.parse(localStorage.getItem("transporte_usuario") ?? "null") ?? admin);
      case "/api/admin/incidencias-financieras":
        return json(incidencias);
      default:
        return json([]);
    }
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("incidencias financieras", () => {
  it("lista las incidencias con importe en COP y sin botones de acción", async () => {
    renderRoute("/admin/incidencias-financieras", "ADMINISTRADOR");

    expect(
      await screen.findByRole("heading", { name: "Incidencias Financieras" }),
    ).toBeInTheDocument();

    expect(await screen.findByText("wompi-tx-99")).toBeInTheDocument();
    expect(screen.getByText("REF-55")).toBeInTheDocument();
    expect(screen.getByText("REF-56")).toBeInTheDocument();
    expect(screen.getByText(/40\.000/)).toBeInTheDocument();
    expect(screen.getByText(/15\.505/)).toBeInTheDocument();
    expect(screen.getByText("Pago aprobado sin emisión de tiquetes")).toBeInTheDocument();
    expect(screen.getByText("Intento sin identificador externo")).toBeInTheDocument();
    expect(screen.getByText("PENDIENTE")).toBeInTheDocument();
    expect(screen.getByText("RESUELTA")).toBeInTheDocument();
    expect(screen.getAllByText("—").length).toBeGreaterThan(0);

    for (const column of ["Compra", "Referencia", "ID externo", "Importe", "Fecha", "Motivo", "Estado"]) {
      expect(screen.getAllByRole("columnheader").map((cell) => cell.textContent)).toContain(column);
    }

    expect(screen.queryByRole("button", { name: /reembolsar|reintegrar|confirmar|resolver|editar|eliminar/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /acción/i })).toBeNull();
    expect(callsTo("/api/admin/incidencias-financieras")).toHaveLength(1);
  });

  it("muestra el enlace de navegación administrativo", async () => {
    renderRoute("/admin/incidencias-financieras", "ADMINISTRADOR");

    expect(
      await screen.findByRole("link", { name: "Incidencias Financieras" }),
    ).toHaveAttribute("href", "/admin/incidencias-financieras");
  });

  it("bloquea la consulta a un usuario sin rol administrativo", async () => {
    renderRoute("/admin/incidencias-financieras", "CLIENTE");

    expect(
      await screen.findByRole("heading", { name: "Acceso restringido" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/wompi-tx-99/)).toBeNull();
    expect(callsTo("/api/admin/incidencias-financieras")).toHaveLength(0);
  });

  it("exige sesión para consultar las incidencias", async () => {
    renderRoute("/admin/incidencias-financieras");

    expect(
      await screen.findByRole("heading", { name: "Bienvenido de nuevo" }),
    ).toBeInTheDocument();
    expect(callsTo("/api/admin/incidencias-financieras")).toHaveLength(0);
  });

  it("muestra el estado vacío cuando no hay incidencias", async () => {
    fetchMock.mockImplementation(async (url) => {
      switch (pathOf(url)) {
        case "/api/usuarios/yo":
          return json(admin);
        case "/api/admin/incidencias-financieras":
          return json([]);
        default:
          return json([]);
      }
    });
    renderRoute("/admin/incidencias-financieras", "ADMINISTRADOR");

    expect(
      await screen.findByText(/No hay incidencias financieras registradas/i),
    ).toBeInTheDocument();
  });
});
