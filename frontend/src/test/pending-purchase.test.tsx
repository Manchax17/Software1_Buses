import { QueryClient, QueryClientProvider, focusManager } from "@tanstack/react-query";
import { act, cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { PurchasePage } from "../pages/PurchasePage";
import { TripDetailPage } from "../pages/TripDetailPage";
import type { AbandonoCompra, CompraPendiente, ViajeDetalle } from "../lib/types";

const NOW = Date.UTC(2032, 3, 15, 13); // 08:00 en Bogotá
const HOUR = 3_600_000;
const at = (offset: number) => new Date(NOW + offset).toISOString();
const token = "sesion-de-prueba";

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

const cop = (amount: number) =>
  new Intl.NumberFormat("es-CO", {
    style: "currency",
    currency: "COP",
    maximumFractionDigits: 0,
  })
    .format(amount)
    .replace(/\s/g, " ");

const fechaHora = (value: string) =>
  new Intl.DateTimeFormat("es-CO", {
    timeZone: "America/Bogota",
    dateStyle: "medium",
    timeStyle: "short",
  })
    .format(new Date(value))
    .replace(/\s/g, " ");

const AVISO = "Tienes una compra pendiente";
const CONTINUAR = "Continuar con el pago";
const ABANDONAR = "Abandonar compra";
const CONFIRMAR_ABANDONO = "Sí, abandonar la compra";

// El aviso se localiza por su nombre accesible; sin esto, los textos de la
// página de compra harían ambiguas las búsquedas.
configure({ getElementError: (message) => new Error(message ?? "Elemento no encontrado") });

const pendienteResponse = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();

let pendiente: CompraPendiente | null;
let viajeDetalle: ViajeDetalle;
let crearCompra: () => Response;
// Permite sustituir la respuesta de GET /compras/pendiente en una prueba
// concreta (fallo de red, 5xx o sesión expirada).
let respuestaPendiente: (() => Response) | null;

function calls(method: string, path: string) {
  return fetchMock.mock.calls.filter(
    ([url, init]) =>
      url === path && (init?.method ?? "GET") === method,
  );
}

beforeEach(() => {
  vi.setSystemTime(NOW);
  localStorage.setItem("transporte_token", token);
  pendiente = compraPendiente;
  viajeDetalle = viaje;
  crearCompra = () => response({ detail: "No esperado" }, 500);
  respuestaPendiente = null;
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url, init) => {
    const method = init?.method ?? "GET";
    if (url === "/api/viajes/1" && method === "GET") return response(viajeDetalle);
    if (url === "/api/compras/pendiente" && method === "GET") {
      return respuestaPendiente ? respuestaPendiente() : pendienteResponse(pendiente);
    }
    if (url === "/api/compras/55/abandonar" && method === "POST") {
      pendiente = null;
      return response(abandono);
    }
    if (url === "/api/compras" && method === "POST") return crearCompra();
    return response({ detail: `Solicitud inesperada: ${method} ${url}` }, 500);
  });
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("VITE_API_URL", "/api");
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
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/viajes/:id" element={<TripDetailPage />} />
          <Route path="/compra" element={<PurchasePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function refreshOnFocus() {
  act(() => {
    focusManager.setFocused(false);
    focusManager.setFocused(true);
  });
}

const aviso = () => screen.getByRole("region", { name: AVISO });
const seat = (numero: string, estado = "Disponible") =>
  screen.queryByRole("button", { name: `Silla ${numero}, ${estado}` });

async function abrirAviso() {
  open("/viajes/1");
  await screen.findByRole("heading", { name: AVISO });
  return aviso();
}

it("muestra ruta, salida, sillas, pasajeros, total y tiempo restante del backend", async () => {
  const section = await abrirAviso();

  expect(within(section).getByText(AVISO)).toBeVisible();
  expect(
    within(section).getByText(
      "Se han reservado temporalmente algunas sillas para tu viaje. Puedes continuar con el pago o abandonar la compra para seleccionar otras sillas.",
    ),
  ).toBeVisible();
  expect(within(section).getByText("Pamplona → Cúcuta")).toBeVisible();
  expect(within(section).getByText(fechaHora(compraPendiente.fecha_hora_salida))).toBeVisible();
  expect(within(section).getByText("01, 02")).toBeVisible();
  expect(within(section).getByText(cop(65001))).toBeVisible();
  expect(within(section).getByText("2")).toBeVisible();
  // 10 minutos desde fecha_hora_expiracion, nunca desde el reloj local.
  expect(within(section).getByText("10:00")).toBeVisible();
  expect(within(section).getByRole("button", { name: CONTINUAR })).toBeEnabled();
});

it("mantiene el tiempo restante sobre la expiración del backend y no lo reinicia al re-renderizar", async () => {
  const section = await abrirAviso();
  expect(within(section).getByText("10:00")).toBeVisible();

  vi.setSystemTime(NOW + 60_000);
  refreshOnFocus();
  expect(await within(section).findByText("09:00")).toBeVisible();

  // Un segundo re-render (recarga de datos del viaje) no reinicia el contador.
  act(() => {
    focusManager.setFocused(false);
    focusManager.setFocused(true);
  });
  expect(within(aviso()).getByText("09:00")).toBeVisible();
  expect(within(aviso()).queryByText("10:00")).not.toBeInTheDocument();
});

it("habilita el abandono sólo cuando el backend lo considera seguro", async () => {
  pendiente = {
    ...compraPendiente,
    puede_abandonar: false,
    motivo_no_abandonable:
      "La referencia externa todavía puede cobrarse. Las sillas se conservan hasta la expiración.",
  };
  const section = await abrirAviso();

  expect(within(section).getByRole("button", { name: ABANDONAR })).toBeDisabled();
  expect(
    within(section).getByText(/todavía puede cobrarse/i),
  ).toBeVisible();
  expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(0);
});

it("confirma el abandono, lo envía una sola vez y devuelve la selección", async () => {
  const section = await abrirAviso();
  expect(seat("01", "Reservada por ti")).toBeDisabled();

  fireEvent.click(within(section).getByRole("button", { name: ABANDONAR }));
  const dialog = await screen.findByRole("dialog", { name: "¿Deseas abandonar esta compra?" });
  expect(
    within(dialog).getByText(
      "Si continúas, perderás las sillas reservadas y estas volverán a estar disponibles para otros pasajeros.",
    ),
  ).toBeVisible();

  fireEvent.click(within(dialog).getByRole("button", { name: CONFIRMAR_ABANDONO }));

  await waitFor(() => expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(1));
  await waitFor(() => expect(screen.queryByRole("region", { name: AVISO })).not.toBeInTheDocument());

  // El mapa vuelve al estado del backend y se permite empezar otra compra.
  expect(await screen.findByRole("button", { name: "Silla 01, Disponible" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Silla 01, Disponible" }));
  expect(screen.getByText("Sillas seleccionadas: 1 de 5 permitidas")).toBeVisible();
  expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(1);
});

it("marca las sillas de la compra pendiente como propias y no deja seleccionar otras", async () => {
  await abrirAviso();

  expect(seat("01", "Reservada por ti")).toBeDisabled();
  expect(seat("02", "Reservada por ti")).toBeDisabled();
  expect(seat("03")).toBeDisabled();
  expect(screen.getByRole("button", { name: "Continuar al pago" })).toBeDisabled();
  // Sin datos personales de otros compradores en el mapa.
  expect(screen.queryByText("12345678")).not.toBeInTheDocument();
});

it("continúa la compra pendiente desde el aviso en lugar de crear otra", async () => {
  await abrirAviso();
  fireEvent.click(within(aviso()).getByRole("button", { name: CONTINUAR }));

  expect(await screen.findByRole("heading", { name: "Finaliza tu compra" })).toBeVisible();
  expect(await screen.findByText("Ana Prueba")).toBeVisible();
  expect(screen.getByText(cop(65001))).toBeVisible();
  expect(screen.getByText("10:00")).toBeVisible();
  expect(calls("POST", "/api/compras")).toHaveLength(0);
});

it("muestra el aviso al entrar directo al checkout y sólo adopta la compra al continuar", async () => {
  crearCompra = () => response({ id_compra: 99, estado: "PENDIENTE_PAGO" }, 201);
  open("/compra?id_viaje=1&sillas=1");

  // S9: entrar directo al checkout con una compra activa muestra el aviso, no
  // un formulario que duplicaría la compra.
  const section = await screen.findByRole("region", { name: AVISO });
  expect(within(section).getByText("Pamplona → Cúcuta")).toBeVisible();
  fireEvent.click(within(section).getByRole("button", { name: CONTINUAR }));

  expect(await screen.findByText("Ana Prueba")).toBeVisible();
  expect(screen.getByText(cop(65001))).toBeVisible();
  // El estado local del mapa no se usa para decidir: la compra es la del backend.
  expect(calls("POST", "/api/compras")).toHaveLength(0);
});

it("cambia al aviso cuando el backend responde compra_activa_existente", async () => {
  crearCompra = () =>
    response(
      {
        detail: "Ya tienes una compra pendiente (55). Continúa o abandónala antes de crear otra.",
        code: "compra_activa_existente",
      },
      409,
    );
  // Al entrar todavía no hay compra activa conocida.
  pendiente = null;
  open("/compra?id_viaje=1&sillas=1");
  await screen.findByText("Pasajero 1");
  fireEvent.change(screen.getByLabelText("Nombre completo"), { target: { value: "Ana Prueba" } });
  fireEvent.change(screen.getByLabelText("Documento de identidad"), { target: { value: "12345678" } });
  pendiente = compraPendiente;

  fireEvent.click(screen.getByRole("button", { name: "Reservar sillas y continuar" }));

  const section = await screen.findByRole("region", { name: AVISO });
  expect(within(section).getByText("Pamplona → Cúcuta")).toBeVisible();
  // Nunca se muestra el error crudo del backend.
  expect(screen.queryByText(/Continúa o abandónala/)).not.toBeInTheDocument();
  expect(screen.queryByText(/No fue posible crear la reserva/)).not.toBeInTheDocument();
  expect(calls("POST", "/api/compras")).toHaveLength(1);
});

// R4-003: el 409 de compra activa ya no se resuelve con un refetch silencioso.
const conflictoCompraActiva = () =>
  response(
    {
      detail: "Ya tienes una compra pendiente (55). Continúa o abandónala antes de crear otra.",
      code: "compra_activa_existente",
    },
    409,
  );

const RECUPERACION_FALLIDA =
  "No pudimos recuperar tu compra pendiente. Inténtalo de nuevo.";

async function prepararCompra() {
  open("/compra?id_viaje=1&sillas=1");
  await screen.findByText("Pasajero 1");
  fireEvent.change(screen.getByLabelText("Nombre completo"), {
    target: { value: "Ana Prueba" },
  });
  fireEvent.change(screen.getByLabelText("Documento de identidad"), {
    target: { value: "12345678" },
  });
}

function reservar() {
  fireEvent.click(screen.getByRole("button", { name: "Reservar sillas y continuar" }));
}

it("recupera la compra pendiente tras el 409 y nunca crea una segunda compra", async () => {
  pendiente = null;
  crearCompra = conflictoCompraActiva;
  await prepararCompra();
  // El backend sí tiene la compra; la recuperación la obtiene recién ahora.
  pendiente = compraPendiente;
  reservar();

  const section = await screen.findByRole("region", { name: AVISO });
  expect(within(section).getByText("Pamplona → Cúcuta")).toBeVisible();
  expect(within(section).getByText("01, 02")).toBeVisible();
  // Sin mensaje de error: la recuperación fue explícita y exitosa.
  expect(screen.queryByText(RECUPERACION_FALLIDA)).not.toBeInTheDocument();
  expect(screen.queryByText(/Continúa o abandónala/)).not.toBeInTheDocument();
  expect(screen.queryByText(/No fue posible crear la reserva/)).not.toBeInTheDocument();
  expect(calls("GET", "/api/compras/pendiente")).toHaveLength(2);
  expect(calls("POST", "/api/compras")).toHaveLength(1);
  expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(0);
});

it("muestra el fallo de red al recuperar y reintenta sólo la consulta de la compra", async () => {
  pendiente = null;
  crearCompra = conflictoCompraActiva;
  await prepararCompra();
  respuestaPendiente = () => {
    throw new TypeError("Failed to fetch");
  };
  reservar();

  expect(await screen.findByText(RECUPERACION_FALLIDA)).toBeVisible();
  expect(calls("GET", "/api/compras/pendiente")).toHaveLength(2);
  expect(calls("POST", "/api/compras")).toHaveLength(1);
  expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(0);

  // «Reintentar» repite únicamente la recuperación: nunca la creación.
  respuestaPendiente = null;
  pendiente = compraPendiente;
  fireEvent.click(screen.getByRole("button", { name: "Reintentar" }));

  const section = await screen.findByRole("region", { name: AVISO });
  expect(within(section).getByText("Pamplona → Cúcuta")).toBeVisible();
  expect(screen.queryByText(RECUPERACION_FALLIDA)).not.toBeInTheDocument();
  expect(calls("GET", "/api/compras/pendiente")).toHaveLength(3);
  expect(calls("POST", "/api/compras")).toHaveLength(1);
  expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(0);
});

it("informa el error del servidor al recuperar la compra pendiente", async () => {
  pendiente = null;
  crearCompra = conflictoCompraActiva;
  await prepararCompra();
  respuestaPendiente = () => response({ detail: "Fallo interno" }, 500);
  reservar();

  expect(await screen.findByText(RECUPERACION_FALLIDA)).toBeVisible();
  expect(screen.getByRole("button", { name: "Reintentar" })).toBeVisible();
  expect(screen.queryByRole("region", { name: AVISO })).not.toBeInTheDocument();
  expect(calls("POST", "/api/compras")).toHaveLength(1);
  expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(0);
});

it("pide volver a ingresar cuando la recuperación devuelve sesión expirada", async () => {
  pendiente = null;
  crearCompra = conflictoCompraActiva;
  await prepararCompra();
  respuestaPendiente = () => response({ detail: "Sesión expirada" }, 401);
  reservar();

  expect(
    await screen.findByText(
      "Tu sesión expiró. Vuelve a ingresar para recuperar tu compra pendiente.",
    ),
  ).toBeVisible();
  expect(screen.getByRole("link", { name: "Volver a ingresar" })).toHaveAttribute(
    "href",
    "/ingresar",
  );
  expect(calls("POST", "/api/compras")).toHaveLength(1);
  expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(0);
});

it("avisa cuando la compra pendiente ya no existe y deja volver a elegir sillas", async () => {
  pendiente = null;
  crearCompra = conflictoCompraActiva;
  await prepararCompra();
  reservar();

  expect(
    await screen.findByText(/Tu compra pendiente ya no está disponible/),
  ).toBeVisible();
  expect(screen.getByRole("link", { name: "Volver al mapa de sillas" })).toHaveAttribute(
    "href",
    "/viajes/1",
  );
  expect(calls("POST", "/api/compras")).toHaveLength(1);
  expect(calls("POST", "/api/compras/55/abandonar")).toHaveLength(0);
});

// Comportamiento previo del checkout que comparte el contador con el aviso.
it("conserva el contador de la compra creada en esta sesión desde su reserva", async () => {
  pendiente = null;
  crearCompra = () =>
    response(
      {
        id_compra: 99,
        id_usuario: 7,
        fecha_hora: at(0),
        total: "32500.50",
        estado: "PENDIENTE_PAGO",
        id_viaje: 1,
        pasajeros: [{ id_pasajero: 1, nombre: "Ana Prueba", documento: "12345678" }],
        reservas: [
          {
            id_reserva: 1,
            id_viaje: 1,
            id_silla: 1,
            numero_silla: "01",
            estado: "ACTIVA",
            fecha_hora_expiracion: at(600_000),
          },
        ],
      },
      201,
    );
  open("/compra?id_viaje=1&sillas=1");
  fireEvent.change(await screen.findByLabelText("Nombre completo"), {
    target: { value: "Ana Prueba" },
  });
  fireEvent.change(screen.getByLabelText("Documento de identidad"), {
    target: { value: "12345678" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Reservar sillas y continuar" }));

  expect(await screen.findByText("Tiempo restante para completar el pago:")).toBeVisible();
  expect(screen.getByText("10:00")).toBeVisible();

  vi.setSystemTime(NOW + 60_000);
  refreshOnFocus();
  expect(await screen.findByText("09:00")).toBeVisible();
});

it("bloquea el pago e informa la expiración cuando el contador llega a cero", async () => {
  open("/compra?id_viaje=1&sillas=1&continuar=1");
  await screen.findByText("Ana Prueba");
  expect(screen.getByRole("button", { name: "Confirmar pago simulado" })).toBeEnabled();

  // El backend ya no tiene compra activa: la reserva venció.
  pendiente = null;
  vi.setSystemTime(NOW + 601_000);
  refreshOnFocus();

  expect(
    await screen.findByText(
      "La reserva venció. Vuelve a seleccionar las sillas para intentarlo de nuevo.",
    ),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "Confirmar pago simulado" })).toBeDisabled();
  // Se consultó de nuevo el estado real y se refrescó la disponibilidad.
  await waitFor(() => expect(calls("GET", "/api/compras/pendiente").length).toBeGreaterThan(1));
  await waitFor(() => expect(calls("GET", "/api/viajes/1").length).toBeGreaterThan(1));
});
