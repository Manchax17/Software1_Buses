import { QueryClient, QueryClientProvider, focusManager } from "@tanstack/react-query";
import {
  act,
  cleanup,
  configure,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { App } from "../App";
import { PENDING_PURCHASE_KEY } from "../components/PendingPurchaseNotice";
import { AuthProvider } from "../lib/auth";
import { usePendingPurchase } from "../lib/usePendingPurchase";
import type {
  AbandonoCompra,
  Cancelacion,
  CompraPendiente,
  Cotizacion,
  Pago,
  Tiquete,
  ViajeDetalle,
} from "../lib/types";

const NOW = Date.UTC(2032, 3, 15, 13); // 08:00 en Bogotá
const HOUR = 3_600_000;
const at = (offset: number) => new Date(NOW + offset).toISOString();

const usuario = {
  id_usuario: 7,
  nombre: "Ana Prueba",
  correo: "ana@example.com",
  rol: "CLIENTE" as const,
  estado: "ACTIVO" as const,
};
const otroUsuario = { ...usuario, id_usuario: 8, nombre: "Beto Prueba", correo: "beto@example.com" };
const token = "sesion-de-prueba";
const otroToken = "sesion-de-otro-usuario";

const viaje: ViajeDetalle = {
  id_viaje: 1,
  id_ruta: 2,
  origen: "Pamplona",
  destino: "Cúcuta",
  fecha_hora_salida: at(HOUR),
  fecha_hora_llegada: at(4 * HOUR),
  estado: "PROGRAMADO",
  id_bus: 9,
  placa_bus: "XYZ-123",
  capacidad_bus: 6,
  tarifa_base: "32500.50",
  id_conductor: 1,
  nombre_conductor: "Conductor de prueba",
  sillas_disponibles: 6,
  sillas: Array.from({ length: 6 }, (_, index) => ({
    id_silla: index + 1,
    numero: `0${index + 1}`,
    estado: "LIBRE" as const,
  })),
};

const compraPendiente: CompraPendiente = {
  id_compra: 55,
  id_usuario: 7,
  fecha_hora: at(-60_000),
  total: "65001.00",
  estado: "PENDIENTE_PAGO",
  id_viaje: 1,
  origen: "Pamplona",
  destino: "Cúcuta",
  fecha_hora_salida: at(HOUR),
  fecha_hora_expiracion: at(600_000),
  estado_financiero: null,
  puede_continuar: true,
  puede_abandonar: true,
  motivo_no_abandonable: null,
  pasajeros: [
    { id_pasajero: 1, nombre: "Ana Prueba", documento: "12345678" },
    { id_pasajero: 2, nombre: "Luis Prueba", documento: "87654321" },
  ],
  reservas: [
    {
      id_reserva: 1,
      id_viaje: 1,
      id_silla: 1,
      numero_silla: "01",
      estado: "ACTIVA",
      fecha_hora_expiracion: at(600_000),
    },
    {
      id_reserva: 2,
      id_viaje: 1,
      id_silla: 2,
      numero_silla: "02",
      estado: "ACTIVA",
      fecha_hora_expiracion: at(600_000),
    },
  ],
};

const abandono: AbandonoCompra = {
  id_compra: 55,
  estado: "ABANDONADA",
  abandonada: true,
  sillas_liberadas: [1, 2],
  fecha_hora_abandono: at(0),
  mensaje: "La compra fue abandonada y las sillas quedaron disponibles.",
};

const tiquete: Tiquete = {
  id_tiquete: 1,
  codigo_tiquete: "codigo-1",
  id_compra: 40,
  id_viaje: 1,
  id_pasajero: 10,
  nombre_pasajero: "Ana Prueba",
  documento_pasajero: "12345678",
  id_silla: 1,
  numero_silla: "01",
  precio: "32500.50",
  estado: "VENDIDO",
  emitido_en: at(-24 * HOUR),
  origen: "Pamplona",
  destino: "Cúcuta",
  fecha_hora_salida: at(HOUR),
  fecha_hora_llegada: at(4 * HOUR),
};

const cotizacion: Cotizacion = {
  id_tiquete: 1,
  fecha_hora_salida: at(HOUR),
  fecha_hora_consulta: at(0),
  anticipacion_horas: "1.00",
  porcentaje_reembolso: "50.00",
  monto_reembolso: "16250.25",
};

const cancelacion: Cancelacion = {
  id_cancelacion: 3,
  id_tiquete: 1,
  fecha_hora: at(0),
  anticipacion_horas: "1.00",
  porcentaje_reembolso: "50.00",
  monto_reembolso: "16250.25",
  estado: "PROCESADA",
};

const pagoAprobado: Pago = {
  id_pago: 9,
  id_compra: 55,
  monto: "65001.00",
  metodo: "TARJETA",
  estado: "APROBADO",
  fecha_hora: at(0),
  referencia_pasarela: "REF-DEMO-1",
  mensaje: "Pago aprobado en el simulador.",
};

const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();

let pendiente: CompraPendiente | null;
let tiquetes: Tiquete[];
// Permite sustituir GET /compras/pendiente en una prueba concreta.
let respuestaPendiente: (() => Response) | null;

function calls(method: string, path: string) {
  return fetchMock.mock.calls.filter(
    ([url, init]) => url === path && (init?.method ?? "GET") === method,
  );
}

const pendientesRequests = () => calls("GET", "/api/compras/pendiente").length;

// Navegación de prueba: los flujos reales usan los enlaces de la cabecera, pero
// estas pruebas necesitan saltar entre rutas sin depender del menú.
function NavProbe() {
  const navigate = useNavigate();
  return (
    <div>
      <button type="button" onClick={() => navigate("/mis-tiquetes")}>
        Navegar a mis tiquetes
      </button>
      <button type="button" onClick={() => navigate("/viajes/1")}>
        Navegar al viaje 1
      </button>
    </div>
  );
}

beforeEach(() => {
  vi.setSystemTime(NOW);
  localStorage.setItem("transporte_token", token);
  localStorage.setItem("transporte_usuario", JSON.stringify(usuario));
  pendiente = compraPendiente;
  tiquetes = [tiquete];
  respuestaPendiente = null;
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url, init) => {
    const method = init?.method ?? "GET";
    if (url === "/api/usuarios/yo" && method === "GET") return response(usuario);
    if (url === "/api/compras/pendiente" && method === "GET") {
      return respuestaPendiente ? respuestaPendiente() : response(pendiente);
    }
    if (url === "/api/viajes/1" && method === "GET") return response(viaje);
    if (url === "/api/viajes" && method === "GET") return response([viaje]);
    if (url === "/api/rutas" && method === "GET") return response([]);
    if (url === "/api/mis-tiquetes" && method === "GET") return response(tiquetes);
    if (url === "/api/cancelaciones/cotizacion/1" && method === "GET") {
      return response(cotizacion);
    }
    if (url === "/api/cancelaciones/1" && method === "POST") return response(cancelacion);
    if (url === "/api/compras/55/abandonar" && method === "POST") {
      pendiente = null;
      return response(abandono);
    }
    if (url === "/api/compras" && method === "POST") {
      return response({ detail: "No esperado" }, 500);
    }
    if (url === "/api/pagos/simulado" && method === "POST") {
      // El backend emite los tiquetes y deja de tener compra pendiente.
      pendiente = null;
      return response(pagoAprobado);
    }
    return response({ detail: `Solicitud inesperada: ${method} ${url}` }, 500);
  });
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("VITE_API_URL", "/api");
  vi.stubEnv("VITE_WOMPI_ENABLED", "false");
});

afterEach(() => {
  cleanup();
  focusManager.setFocused(undefined);
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  localStorage.clear();
});

function open(path: string) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <NavProbe />
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, queryClient };
}

function renderPendienteHook() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return renderHook(() => usePendingPurchase(), { wrapper });
}

async function flush(ms = 100) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function refreshOnFocus() {
  act(() => {
    focusManager.setFocused(false);
    focusManager.setFocused(true);
  });
}

const AVISO = "Tienes una compra pendiente";
const PANEL = "Compra pendiente";
const CONTINUAR = "Continuar con el pago";
const ABANDONAR = "Abandonar compra";
const CONFIRMAR_ABANDONO = "Sí, abandonar la compra";

const indicador = () => screen.queryByRole("button", { name: /^Compra pendiente/ });
const panelCabecera = () => screen.getByRole("region", { name: PANEL });

const cop = (amount: number) =>
  new Intl.NumberFormat("es-CO", {
    style: "currency",
    currency: "COP",
    maximumFractionDigits: 0,
  })
    .format(amount)
    .replace(/\s/g, " ");

// Los errores de búsqueda se reducen al mensaje: el árbol completo no aporta.
configure({ getElementError: (message) => new Error(message ?? "Elemento no encontrado") });

it("no muestra indicador cuando no hay compra pendiente", async () => {
  pendiente = null;
  const { queryClient } = open("/");

  await waitFor(() => expect(pendientesRequests()).toBe(1));
  expect(indicador()).not.toBeInTheDocument();
  expect(screen.queryByRole("region", { name: PANEL })).not.toBeInTheDocument();
  // Nada de la compra anterior queda en la caché compartida.
  expect(queryClient.getQueryData(PENDING_PURCHASE_KEY)).toBeNull();
});

// Sin compra activa, la consulta compartida no abre ningún sondeo (D2).
it("la consulta compartida no sondea cuando no hay compra pendiente", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(NOW);
  pendiente = null;
  renderPendienteHook();

  await flush();
  expect(pendientesRequests()).toBe(1);

  await flush(95_000);
  expect(pendientesRequests()).toBe(1);
});

it("la consulta compartida sondea cada 30 segundos mientras hay compra", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(NOW);
  renderPendienteHook();

  await flush();
  expect(pendientesRequests()).toBe(1);

  await flush(31_000);
  expect(pendientesRequests()).toBeGreaterThanOrEqual(2);
});

it("muestra el indicador global con el tiempo restante del backend", async () => {
  open("/");

  const boton = await screen.findByRole("button", { name: /^Compra pendiente/ });
  expect(boton).toBeVisible();
  expect(boton).toHaveAttribute("aria-expanded", "false");
  expect(boton).toHaveTextContent("10:00");
});

it("mantiene el indicador dentro del menú móvil sin romperlo", async () => {
  open("/");
  expect(await screen.findByRole("button", { name: /^Compra pendiente/ })).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: "Abrir menú" }));
  const menu = screen.getByRole("navigation", { name: "Navegación móvil" });
  const panelMovil = menu.parentElement as HTMLElement;

  expect(
    within(panelMovil).getByRole("button", { name: /^Compra pendiente/ }),
  ).toBeVisible();
  expect(within(panelMovil).getByRole("button", { name: "Cerrar sesión" })).toBeVisible();
  expect(screen.getAllByRole("button", { name: /^Compra pendiente/ })).toHaveLength(2);
  expect(within(panelMovil).getByRole("link", { name: "Mis tiquetes" })).toBeVisible();
});

it("recupera la compra desde el panel de la cabecera", async () => {
  open("/");

  const boton = await screen.findByRole("button", { name: /^Compra pendiente/ });
  fireEvent.click(boton);
  expect(boton).toHaveAttribute("aria-expanded", "true");

  const panel = panelCabecera();
  expect(boton).toHaveAttribute("aria-controls", panel.id);
  const resumen = within(panel).getByRole("region", { name: AVISO });
  expect(within(resumen).getByText("Pamplona → Cúcuta")).toBeVisible();
  expect(within(resumen).getByText("01, 02")).toBeVisible();
  expect(within(resumen).getByText("2")).toBeVisible();
  expect(within(resumen).getByText(cop(65001))).toBeVisible();
  expect(within(resumen).getByText("10:00")).toBeVisible();

  fireEvent.click(within(resumen).getByRole("button", { name: CONTINUAR }));

  expect(await screen.findByRole("heading", { name: "Finaliza tu compra" })).toBeVisible();
  expect(await screen.findByText("Documento 12345678")).toBeVisible();
  expect(calls("POST", "/api/compras")).toHaveLength(0);
});

it("recupera la compra desde Mis tiquetes sin duplicarla", async () => {
  open("/mis-tiquetes");

  const pestana = await screen.findByRole("tab", { name: /Compras pendientes/ });
  expect(pestana).toHaveAttribute("aria-selected", "true");
  const panel = await screen.findByRole("tabpanel", { name: /Compras pendientes/ });
  expect(within(panel).getByRole("region", { name: AVISO })).toBeVisible();

  fireEvent.click(within(panel).getByRole("button", { name: CONTINUAR }));

  expect(await screen.findByRole("heading", { name: "Finaliza tu compra" })).toBeVisible();
  expect(await screen.findByText("Documento 12345678")).toBeVisible();
  expect(calls("POST", "/api/compras")).toHaveLength(0);
});

it("nunca presenta una compra pendiente como tiquete emitido", async () => {
  open("/mis-tiquetes");

  const pendientes = await screen.findByRole("tabpanel", { name: /Compras pendientes/ });
  expect(within(pendientes).getByRole("region", { name: AVISO })).toBeVisible();
  expect(within(pendientes).queryByText("VENDIDO")).not.toBeInTheDocument();
  expect(within(pendientes).queryByText(/pagado/i)).not.toBeInTheDocument();
  expect(within(pendientes).queryByText(/QR/i)).not.toBeInTheDocument();
  expect(within(pendientes).queryByText(/c[óo]digo de tiquete/i)).not.toBeInTheDocument();
  expect(within(pendientes).queryByText(/voucher|comprobante|documento de viaje/i)).not.toBeInTheDocument();
  expect(within(pendientes).queryByText(cop(16250))).not.toBeInTheDocument();

  // La pestaña de tiquetes conserva su tarjeta y su estado.
  fireEvent.click(screen.getByRole("tab", { name: /Tiquetes adquiridos/ }));
  const tiquetesPanel = screen.getByRole("tabpanel", { name: /Tiquetes adquiridos/ });
  expect(within(tiquetesPanel).getByText("VENDIDO")).toBeVisible();
  expect(within(tiquetesPanel).getByText(/Total pagado/)).toBeVisible();
});

it("el abandono confirmado actualiza cabecera, Mis tiquetes y la disponibilidad", async () => {
  open("/viajes/1");
  // Las sillas de la compra pendiente están reservadas por el usuario.
  expect(await screen.findByRole("button", { name: "Silla 01, Reservada por ti" })).toBeDisabled();

  fireEvent.click(await screen.findByRole("button", { name: /^Compra pendiente/ }));
  const resumen = within(panelCabecera()).getByRole("region", { name: AVISO });
  fireEvent.click(within(resumen).getByRole("button", { name: ABANDONAR }));
  const dialogo = await screen.findByRole("dialog", { name: "¿Deseas abandonar esta compra?" });
  fireEvent.click(within(dialogo).getByRole("button", { name: CONFIRMAR_ABANDONO }));

  await waitFor(() => expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(1));
  await waitFor(() => expect(indicador()).not.toBeInTheDocument());
  // El mapa del viaje vuelve al estado real del backend.
  expect(await screen.findByRole("button", { name: "Silla 01, Disponible" })).toBeEnabled();

  fireEvent.click(screen.getByRole("button", { name: "Navegar a mis tiquetes" }));
  const pendientes = await screen.findByRole("tabpanel", { name: /Tiquetes adquiridos/ });
  expect(pendientes).toBeVisible();
  fireEvent.click(screen.getByRole("tab", { name: /Compras pendientes/ }));
  expect(
    await screen.findByText(/No tienes compras pendientes/i),
  ).toBeVisible();
  expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(1);
});

it("un intento Wompi vigente impide abandonar y no libera las sillas", async () => {
  pendiente = {
    ...compraPendiente,
    puede_abandonar: false,
    motivo_no_abandonable:
      "La referencia externa todavía puede cobrarse. Las sillas se conservan hasta la expiración.",
  };
  open("/viajes/1");

  fireEvent.click(await screen.findByRole("button", { name: /^Compra pendiente/ }));
  const resumen = within(panelCabecera()).getByRole("region", { name: AVISO });
  expect(within(resumen).getByRole("button", { name: ABANDONAR })).toBeDisabled();
  expect(within(resumen).getByText(/todavía puede cobrarse/i)).toBeVisible();

  fireEvent.click(within(resumen).getByRole("button", { name: ABANDONAR }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(0);

  // Las sillas siguen reservadas en la interfaz.
  expect(screen.getByRole("button", { name: "Silla 01, Reservada por ti" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Silla 02, Reservada por ti" })).toBeDisabled();
});

it("advierte antes de solicitar pasajeros y antes de crear otra compra", async () => {
  open("/compra?id_viaje=1&sillas=1");

  const resumen = await screen.findByRole("region", { name: AVISO });
  expect(within(resumen).getByText("Pamplona → Cúcuta")).toBeVisible();
  // Todavía no se pidieron datos de pasajeros ni se creó nada.
  expect(screen.queryByText("Pasajero 1")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Reservar sillas y continuar" })).not.toBeInTheDocument();
  expect(calls("POST", "/api/compras")).toHaveLength(0);
});

it("cerrar la advertencia permite seguir consultando sin crear ni abandonar", async () => {
  open("/compra?id_viaje=1&sillas=1");
  await screen.findByRole("region", { name: AVISO });

  fireEvent.click(screen.getByRole("button", { name: "Seguir consultando viajes" }));

  expect(await screen.findByRole("heading", { name: "Selecciona tus sillas" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Silla 03, Disponible" })).toBeInTheDocument();
  expect(calls("POST", "/api/compras")).toHaveLength(0);
  expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(0);
});

it("navegar entre páginas no reinicia la expiración de la compra", async () => {
  open("/viajes/1");
  expect(await screen.findByText("10:00")).toBeVisible();

  vi.setSystemTime(NOW + 60_000);
  fireEvent.click(screen.getByRole("button", { name: "Navegar a mis tiquetes" }));

  const pendientes = await screen.findByRole("tabpanel", { name: /Compras pendientes/ });
  expect(within(pendientes).getByText("09:00")).toBeVisible();
  expect(within(pendientes).queryByText("10:00")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Navegar al viaje 1" }));
  const resumen = await screen.findByRole("region", { name: AVISO });
  expect(within(resumen).getByText("09:00")).toBeVisible();
});

it("al vencer la reserva consulta el estado real y retira el indicador", async () => {
  // Reloj real: el contador local debe llegar a cero por sí solo.
  vi.useRealTimers();
  pendiente = {
    ...compraPendiente,
    fecha_hora_expiracion: new Date(Date.now() + 2_000).toISOString(),
  };
  open("/");

  await screen.findByRole("button", { name: /^Compra pendiente/ });
  expect(pendientesRequests()).toBe(1);

  // El backend ya liberó la reserva: el frontend no lo asume, lo consulta.
  pendiente = null;
  await waitFor(() => expect(indicador()).not.toBeInTheDocument(), {
    timeout: 5_000,
  });
  expect(pendientesRequests()).toBeGreaterThan(1);
});

it("un pago confirmado limpia el indicador de compra pendiente", async () => {
  open("/compra?id_viaje=1&continuar=1");

  expect(await screen.findByRole("button", { name: /^Compra pendiente/ })).toBeInTheDocument();
  fireEvent.click(await screen.findByRole("button", { name: "Confirmar pago simulado" }));

  expect(await screen.findByRole("heading", { name: /Pago aprobado/i })).toBeVisible();
  await waitFor(() => expect(indicador()).not.toBeInTheDocument());
  await waitFor(() => expect(pendientesRequests()).toBeGreaterThan(1));
});

it("informa el error de red con reintento y nunca lo trata como ausencia de compra", async () => {
  respuestaPendiente = () => {
    throw new TypeError("Failed to fetch");
  };
  open("/mis-tiquetes");

  const alerta = await screen.findByRole("alert");
  expect(alerta).toHaveTextContent(/No pudimos consultar tu compra pendiente/i);
  expect(indicador()).not.toBeInTheDocument();
  // La pestaña de tiquetes sigue visible y nada afirma que no haya compras.
  expect(await screen.findByText(/Total pagado/)).toBeVisible();
  expect(screen.queryByText(/No tienes compras pendientes/i)).not.toBeInTheDocument();

  respuestaPendiente = null;
  fireEvent.click(within(alerta).getByRole("button", { name: "Reintentar consulta" }));

  expect(await screen.findByRole("button", { name: /^Compra pendiente/ })).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("informa la sesión expirada con salida a ingresar", async () => {
  respuestaPendiente = () => response({ detail: "Sesión expirada" }, 401);
  open("/mis-tiquetes");

  const alerta = await screen.findByRole("alert");
  expect(alerta).toHaveTextContent(/Tu sesión expiró/i);
  expect(within(alerta).getByRole("link", { name: "Volver a ingresar" })).toHaveAttribute(
    "href",
    "/ingresar",
  );
  expect(indicador()).not.toBeInTheDocument();
});

it("descarta la compra del usuario anterior al cambiar de sesión", async () => {
  const { queryClient } = open("/");
  expect(await screen.findByRole("button", { name: /^Compra pendiente/ })).toBeInTheDocument();

  // Cambio de sesión en otra pestaña: sólo se usan las claves existentes.
  pendiente = null;
  localStorage.setItem("transporte_token", otroToken);
  localStorage.setItem("transporte_usuario", JSON.stringify(otroUsuario));
  act(() => {
    window.dispatchEvent(new StorageEvent("storage", { key: "transporte_token" }));
  });

  await waitFor(() => expect(indicador()).not.toBeInTheDocument());
  await waitFor(() =>
    expect(
      queryClient.getQueryData<CompraPendiente | null>(PENDING_PURCHASE_KEY)?.id_compra,
    ).toBeUndefined(),
  );
  // No se añadió ninguna clave de almacenamiento (D3).
  expect(Object.keys(localStorage).sort()).toEqual([
    "transporte_token",
    "transporte_usuario",
  ]);
});

it("vacía la compra cacheada al cerrar sesión", async () => {
  const { queryClient } = open("/");
  expect(await screen.findByRole("button", { name: /^Compra pendiente/ })).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Salir" }));

  await waitFor(() =>
    expect(queryClient.getQueryData(PENDING_PURCHASE_KEY)).toBeUndefined(),
  );
  expect(indicador()).not.toBeInTheDocument();
});

it("avisa cuando la compra se paga o se abandona en otra pestaña", async () => {
  open("/");
  await screen.findByRole("button", { name: /^Compra pendiente/ });

  pendiente = null;
  // Pasado el staleTime, recuperar el foco vuelve a consultar el backend.
  vi.setSystemTime(NOW + 20_000);
  refreshOnFocus();

  expect(
    await screen.findByText(/Tu compra pendiente ya no está activa/i),
  ).toBeVisible();
  expect(indicador()).not.toBeInTheDocument();
});

it("conserva la recuperación del 409 compra_activa_existente", async () => {
  pendiente = null;
  fetchMock.mockImplementation(async (url, init) => {
    const method = init?.method ?? "GET";
    if (url === "/api/usuarios/yo") return response(usuario);
    if (url === "/api/compras/pendiente") return response(pendiente);
    if (url === "/api/viajes/1") return response(viaje);
    if (url === "/api/compras" && method === "POST") {
      return response(
        {
          detail: "Ya tienes una compra pendiente (55). Continúa o abandónala antes de crear otra.",
          code: "compra_activa_existente",
        },
        409,
      );
    }
    return response({ detail: `Solicitud inesperada: ${method} ${url}` }, 500);
  });

  open("/compra?id_viaje=1&sillas=1");
  await screen.findByText("Pasajero 1");
  fireEvent.change(screen.getByLabelText("Nombre completo"), {
    target: { value: "Ana Prueba" },
  });
  fireEvent.change(screen.getByLabelText("Documento de identidad"), {
    target: { value: "12345678" },
  });
  pendiente = compraPendiente;

  fireEvent.click(screen.getByRole("button", { name: "Reservar sillas y continuar" }));

  const resumen = await screen.findByRole("region", { name: AVISO });
  expect(within(resumen).getByText("Pamplona → Cúcuta")).toBeVisible();
  expect(screen.queryByText(/Continúa o abandónala/)).not.toBeInTheDocument();
  expect(calls("POST", "/api/compras")).toHaveLength(1);
});

it("conserva la cancelación de tiquetes adquiridos", async () => {
  pendiente = null;
  open("/mis-tiquetes");

  const tiquetesPanel = await screen.findByRole("tabpanel", { name: /Tiquetes adquiridos/ });
  expect(await within(tiquetesPanel).findByText("VENDIDO")).toBeVisible();

  fireEvent.click(
    await within(tiquetesPanel).findByRole("button", {
      name: "Solicitar cancelación · Silla 01",
    }),
  );
  const dialogo = await screen.findByRole("dialog", { name: "Previsualización de Reembolso" });
  expect(await within(dialogo).findByText(/Monto a devolver/)).toBeVisible();
  fireEvent.click(within(dialogo).getByRole("button", { name: "Confirmar Reembolso" }));

  expect(await screen.findByText(/Tiquete cancelado\./)).toBeVisible();
  expect(calls("POST", "/api/cancelaciones/1")).toHaveLength(1);
});
