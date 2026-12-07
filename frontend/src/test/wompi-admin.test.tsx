import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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

const CONCILIAR = "/api/admin/wompi/conciliar";
const INCIDENCIAS = "/api/admin/incidencias-financieras";

function stubBackend(conciliar: () => Promise<Response> | Response = () =>
  json({ resultado: "EMITIDO", id_compra: 55, referencia: "REF-55" })) {
  fetchMock.mockImplementation(async (url) => {
    switch (pathOf(url)) {
      case "/api/usuarios/yo":
        return json(admin);
      case INCIDENCIAS:
        return json(incidencias);
      case CONCILIAR:
        return conciliar();
      default:
        return json([]);
    }
  });
}

async function enviarConciliacion(idExterno = "wompi-tx-100") {
  const input = await screen.findByLabelText("ID externo de Wompi");
  fireEvent.change(input, { target: { value: idExterno } });
  fireEvent.click(screen.getByRole("button", { name: "Conciliar pago" }));
}

const RESULTADOS: [string, RegExp][] = [
  ["EMITIDO", /emitió los tiquetes/i],
  ["REVISION_MANUAL", /revisión manual/i],
  ["COBRO_ADICIONAL", /cobro adicional/i],
  ["REPETIDA", /ya había sido conciliada/i],
  ["PENDIENTE", /aún reporta la transacción como pendiente/i],
  ["RECHAZADO", /transacción como rechazada/i],
  ["ERROR", /no pudo verificar la transacción/i],
  ["ANULADO", /transacción fue anulada/i],
];

describe("conciliación de pagos Wompi", () => {
  it("muestra el formulario solo para el administrador", async () => {
    renderRoute("/admin/incidencias-financieras", "CLIENTE");

    expect(
      await screen.findByRole("heading", { name: "Acceso restringido" }),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("ID externo de Wompi")).toBeNull();
    expect(screen.queryByRole("button", { name: /conciliar/i })).toBeNull();
    cleanup();

    stubBackend();
    renderRoute("/admin/incidencias-financieras", "ADMINISTRADOR");

    expect(await screen.findByLabelText("ID externo de Wompi")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Conciliar pago" })).toBeInTheDocument();
    expect(
      screen.getByText(/solo pide al servidor verificar la transacción con Wompi Sandbox/i),
    ).toBeInTheDocument();
  });

  it("envía el cuerpo exacto al endpoint con el token del administrador", async () => {
    stubBackend();
    renderRoute("/admin/incidencias-financieras", "ADMINISTRADOR");

    await enviarConciliacion("wompi-tx-100");
    await screen.findByText(/emitió los tiquetes/i);

    const calls = callsTo(CONCILIAR);
    expect(calls).toHaveLength(1);
    const [url, init] = calls[0];
    expect(url).toBe(CONCILIAR);
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe(JSON.stringify({ id_externo: "wompi-tx-100" }));
    const headers = init?.headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer sesion-de-prueba");
    expect(headers["Content-Type"]).toBe("application/json");
  });

  it("deshabilita el envío mientras la conciliación está en curso", async () => {
    let responder: (response: Response) => void = () => {};
    const pendiente = new Promise<Response>((resolve) => {
      responder = resolve;
    });
    stubBackend(() => pendiente);
    renderRoute("/admin/incidencias-financieras", "ADMINISTRADOR");

    await enviarConciliacion();

    const boton = await screen.findByRole("button", { name: /conciliando/i });
    await waitFor(() => expect(boton).toBeDisabled());
    expect(screen.getByLabelText("ID externo de Wompi")).toBeDisabled();
    fireEvent.click(boton);
    expect(callsTo(CONCILIAR)).toHaveLength(1);

    responder(json({ resultado: "PENDIENTE", id_compra: 55, referencia: "REF-55" }));
    expect(
      await screen.findByText(/aún reporta la transacción como pendiente/i),
    ).toBeInTheDocument();
  });

  it.each(RESULTADOS)("muestra el mensaje del resultado %s", async (resultado, mensaje) => {
    stubBackend(() => json({ resultado, id_compra: 55, referencia: "REF-55" }));
    renderRoute("/admin/incidencias-financieras", "ADMINISTRADOR");

    await enviarConciliacion();

    expect(await screen.findByText(mensaje)).toBeInTheDocument();
    expect(
      screen.queryByText(/reembolsado|reembolso confirmado|dinero devuelto|aprobado por el administrador/i),
    ).toBeNull();
  });

  it.each([
    [404, "INTENTO_NO_ENCONTRADO", "No existe un intento de pago con ese identificador."],
    [422, "ID_EXTERNO_INVALIDO", "El identificador externo no es válido."],
    [503, "PROVEEDOR_NO_DISPONIBLE", "Wompi Sandbox no respondió. Intenta de nuevo más tarde."],
  ])("muestra el detalle del error %s sin filtrar internos", async (status, code, detail) => {
    stubBackend(() => json({ code, detail }, status));
    renderRoute("/admin/incidencias-financieras", "ADMINISTRADOR");

    await enviarConciliacion();

    expect(await screen.findByText(detail)).toBeInTheDocument();
    expect(screen.queryByText(code)).toBeNull();
    expect(screen.queryByText(/Bearer|Traceback|sqlalchemy|localhost/i)).toBeNull();
    expect(screen.getByRole("button", { name: "Conciliar pago" })).toBeEnabled();
  });

  it("refresca la lista de incidencias tras una conciliación exitosa", async () => {
    stubBackend();
    renderRoute("/admin/incidencias-financieras", "ADMINISTRADOR");

    expect(await screen.findByText("wompi-tx-99")).toBeInTheDocument();
    expect(callsTo(INCIDENCIAS)).toHaveLength(1);

    await enviarConciliacion();
    await screen.findByText(/emitió los tiquetes/i);

    await waitFor(() => expect(callsTo(INCIDENCIAS)).toHaveLength(2));
    expect(screen.getByText("wompi-tx-99")).toBeInTheDocument();
  });

  it("no ofrece ningún botón para marcar reembolsos como realizados", async () => {
    stubBackend();
    renderRoute("/admin/incidencias-financieras", "ADMINISTRADOR");

    await enviarConciliacion();
    await screen.findByText(/emitió los tiquetes/i);

    expect(
      screen.queryByRole("button", { name: /reembols|devoluci|devolver|reintegrar|confirmar pago/i }),
    ).toBeNull();
  });
});
