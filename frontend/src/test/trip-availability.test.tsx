import { QueryClient, QueryClientProvider, focusManager } from "@tanstack/react-query";
import { act, cleanup, configure, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { ViajeDetalle } from "../lib/types";
import { PurchasePage } from "../pages/PurchasePage";
import { TripDetailPage } from "../pages/TripDetailPage";
import { TripsPage } from "../pages/TripsPage";

const NOW = Date.UTC(2032, 3, 15, 13); // 08:00 in Bogotá
const HOUR = 3_600_000;
const at = (offset: number) => new Date(NOW + offset).toISOString();
const trip: ViajeDetalle & { tarifa_base: string } = {
  id_viaje: 1, id_ruta: 2, origen: "Pamplona", destino: "Cúcuta",
  fecha_hora_salida: at(HOUR), fecha_hora_llegada: at(4 * HOUR),
  estado: "PROGRAMADO", id_bus: 9, placa_bus: "XYZ-123", capacidad_bus: 6,
  tarifa_base: "32500.50", id_conductor: 1, nombre_conductor: "Conductor de prueba",
  sillas_disponibles: 6,
  sillas: Array.from({ length: 6 }, (_, index) => ({
    id_silla: index + 1, numero: `0${index + 1}`, estado: "LIBRE",
  })),
};
const cop = (amount: number) => new Intl.NumberFormat("es-CO", {
  style: "currency", currency: "COP", minimumFractionDigits: 0, maximumFractionDigits: 2,
}).format(amount).replace(/\s/g, " ");
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const fetchMock = vi.fn<(url: string, options?: RequestInit) => Promise<Response>>();
const requestPaths = () => fetchMock.mock.calls.map(([url]) => url);
let detail: typeof trip | null;

// Keep failures readable: do not dump the entire seat map or checkout.
configure({ getElementError: (message) => new Error(message ?? "Element not found") });

beforeEach(() => {
  vi.setSystemTime(NOW);
  detail = trip;
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url) => {
    if (url === "/api/viajes/1") {
      return detail ? response(detail) : response({ detail: "No se pudo actualizar el viaje" }, 503);
    }
    if (url.startsWith("/api/viajes")) return response([trip]);
    return response({ detail: `Solicitud inesperada: ${url}` }, 500);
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
});

function open(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/viajes" element={<TripsPage />} />
          <Route path="/viajes/:id" element={<TripDetailPage />} />
          <Route path="/compra" element={<PurchasePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function refreshOnFocus() {
  act(() => { focusManager.setFocused(false); focusManager.setFocused(true); });
}

const selectedPageLinks = () => screen.queryAllByRole("link", { name: "Ver sillas" })
  .map((link) => link.getAttribute("href"));
const continueButton = () => screen.queryByRole("button", { name: "Continuar al pago" });
const reserveButton = () => screen.queryByRole("button", { name: "Reservar sillas y continuar" });
const seat = (id: number, status = "Disponible") => screen.queryByRole("button", { name: `Silla 0${id}, ${status}` });
const summary = () => within(screen.getByRole("complementary"));

it("filtra viajes no comercializables antes del horario Bogotá y de paginar, y muestra la tarifa", async () => {
  const invalid = [
    { sillas_disponibles: 0 }, { sillas_disponibles: -1 },
    { estado: "CANCELADO" }, { estado: "EN_CURSO" }, { estado: "FINALIZADO" },
    { fecha_hora_salida: at(-1) }, { fecha_hora_salida: at(0) },
  ].map((override, index) => ({ ...trip, id_viaje: index + 10, ...override }));
  const valid = Array.from({ length: 6 }, (_, index) => ({
    ...trip, id_viaje: index + 1, sillas_disponibles: index === 0 ? 2 : 6,
    fecha_hora_salida: at(index === 5 ? 5 * HOUR : HOUR),
  }));
  fetchMock.mockResolvedValueOnce(response([...invalid, ...valid]));
  open("/viajes?origen=Pamplona&destino=C%C3%BAcuta&fecha=2032-04-15");
  expect(await screen.findByText("Mostrando 5 de 6 viajes")).toBeVisible();
  expect(selectedPageLinks()).toEqual([1, 2, 3, 4, 5].map((id) => `/viajes/${id}`));
  const first = within(screen.getAllByRole("article")[0]);
  expect(first.queryByText("2 sillas")).toBeVisible();
  expect(first.queryByText(cop(32500.50))).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
  expect(selectedPageLinks()).toEqual(["/viajes/6"]);
  expect(screen.queryByText("Mostrando 1 de 6 viajes")).toBeVisible();
  fireEvent.click(screen.getByRole("checkbox", { name: "Mañana" }));
  expect(selectedPageLinks()).toEqual([1, 2, 3, 4, 5].map((id) => `/viajes/${id}`));
  expect(screen.queryByText("Mostrando 5 de 5 viajes")).toBeVisible();
  expect(screen.queryByRole("navigation", { name: "Paginación de viajes" })).not.toBeInTheDocument();
  expect(requestPaths()).toEqual(["/api/viajes?origen=Pamplona&destino=C%C3%BAcuta&fecha=2032-04-15"]);
});

it("conserva carga y error en búsqueda", async () => {
  fetchMock.mockResolvedValueOnce(response({ detail: "Búsqueda no disponible" }, 503));
  open("/viajes");
  expect(screen.queryByRole("status")).toHaveTextContent("Consultando viajes…");
  expect(await screen.findByRole("alert")).toHaveTextContent("Búsqueda no disponible");
  expect(selectedPageLinks()).toEqual([]);
  expect(screen.queryByText("Mostrando 0 de 0 viajes")).toBeVisible();
});

it("muestra el vacío habitual si el único viaje recibido está agotado", async () => {
  fetchMock.mockResolvedValueOnce(response([{ ...trip, sillas_disponibles: 0 }]));
  open("/viajes");
  await screen.findByText(/No hay viajes que coincidan con los filtros/);
  expect(selectedPageLinks()).toEqual([]);
  expect(screen.queryByText("Mostrando 0 de 0 viajes")).toBeVisible();
  expect(screen.queryByRole("link", { name: "Cambiar búsqueda" })).toHaveAttribute("href", "/");
});

it.each([
  ["pasado", { fecha_hora_salida: at(-1) }, "Este viaje ya salió."],
  ["igual al reloj", { fecha_hora_salida: at(0) }, "Este viaje ya salió."],
  ["cancelado", { estado: "CANCELADO" as const }, "Este viaje está en estado CANCELADO y no admite compras nuevas."],
  ["agotado", { sillas_disponibles: 0 }, "Este viaje no tiene sillas disponibles."],
  ["mapa sin libres", { sillas: [] }, "Este viaje no tiene sillas disponibles."],
])("mantiene detalle directo para viaje %s sin permitir compra", async (_case, override, message) => {
  detail = { ...trip, ...override };
  open("/viajes/1");
  expect(await screen.findByRole("heading", { name: "Selecciona tus sillas" })).toBeVisible();
  expect(screen.queryByRole("group", { name: "Mapa de sillas del bus" })).toBeVisible();
  expect(screen.queryByText(message)).toBeVisible();
  if (detail.sillas.length) expect(seat(1)).toBeDisabled();
  expect(continueButton()).toBeDisabled();
  expect(requestPaths()).toEqual(["/api/viajes/1"]);
});

it("cotiza una y cinco sillas, conserva el tope y permite deseleccionar", async () => {
  open("/viajes/1");
  await screen.findByRole("button", { name: "Silla 01, Disponible" });
  expect(continueButton()).toBeDisabled();
  fireEvent.click(seat(1)!);
  expect(summary().queryByText(cop(32500.50))).toBeVisible();
  for (const id of [2, 3, 4, 5]) fireEvent.click(seat(id)!);
  expect(summary().queryByText(cop(162502.50))).toBeVisible();
  expect(seat(6)).toBeDisabled();
  expect(continueButton()).toBeEnabled();
  fireEvent.click(seat(1, "Disponible, seleccionada")!);
  expect(seat(6)).toBeEnabled();
  expect(summary().queryByText("Sillas seleccionadas: 4 de 5 permitidas")).toBeVisible();
});

it("bloquea el detalle cuando vence entre selección y clic", async () => {
  open("/viajes/1");
  fireEvent.click(await screen.findByRole("button", { name: "Silla 01, Disponible" }));
  vi.setSystemTime(NOW + HOUR);
  fireEvent.click(continueButton()!);
  expect(screen.queryByText("Este viaje ya salió.")).toBeVisible();
  expect(continueButton()).toBeDisabled();
  expect(screen.queryByRole("heading", { name: "Finaliza tu compra" })).not.toBeInTheDocument();
});

it("señala las sillas perdidas al actualizar el mapa y solo continúa tras corregir la selección", async () => {
  open("/viajes/1");
  fireEvent.click(await screen.findByRole("button", { name: "Silla 01, Disponible" }));
  fireEvent.click(seat(2)!);
  detail = { ...trip, sillas_disponibles: 5, sillas: trip.sillas.map((silla) =>
    silla.id_silla === 1 ? { ...silla, estado: "OCUPADA" } : silla,
  ) };
  refreshOnFocus();
  await screen.findByRole("button", { name: "Silla 01, Ocupada" });
  expect(seat(1, "Ocupada")).toBeDisabled();
  expect(screen.queryByRole("alert")).toHaveTextContent("La disponibilidad cambió.");
  expect(continueButton()).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Quitar sillas no disponibles" }));
  expect(continueButton()).toBeEnabled();
  fireEvent.click(continueButton()!);
  await screen.findByText("Pasajero 1");
  expect(screen.queryByText("Pasajero 2")).not.toBeInTheDocument();
  expect(summary().queryByText("Silla 02")).toBeVisible();
});

it.each([1, 5])("cotiza %i en checkout y cambia al total persistido sin enviar precio", async (count) => {
  const ids = Array.from({ length: count }, (_, index) => index + 1);
  const pasajeros = ids.map((id) => ({ nombre: `Pasajero ${id} Prueba`, documento: `17000${id}`, id_silla: id }));
  const total = count * 34000;
  const get = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (url, options) => {
    if (url !== "/api/compras") return get(url, options);
    detail = { ...trip, tarifa_base: "35000.00", sillas_disponibles: 6 - count, sillas: trip.sillas.map((silla) =>
      ids.includes(silla.id_silla) ? { ...silla, estado: "RESERVADA" } : silla,
    ) };
    return response({ id_compra: 24, id_viaje: 1, total: `${total}.00`, estado: "PENDIENTE_PAGO",
      pasajeros: pasajeros.map((p) => ({ ...p, id_pasajero: p.id_silla })), reservas: ids.map((id) => ({
        id_reserva: id, id_silla: id, numero_silla: `0${id}`, fecha_hora_expiracion: at(600_000),
      })),
    }, 201);
  });
  open(`/compra?id_viaje=1&sillas=${ids.join(",")}`);
  await screen.findByText(`Pasajero ${count}`);
  expect(summary().queryByText("Total estimado")).toBeVisible();
  expect(summary().queryAllByText(cop(count * 32500.50))).toHaveLength(count === 1 ? 2 : 1);
  expect(summary().queryAllByText(cop(32500.50))).toHaveLength(count === 1 ? 2 : count);
  pasajeros.forEach((p, index) => fillPassenger(index, p.nombre, p.documento));
  fireEvent.click(reserveButton()!);
  expect(await screen.findByRole("button", { name: "Confirmar pago simulado" })).toBeEnabled();
  expect(summary().queryByText("Total")).toBeVisible();
  expect(summary().queryByText(cop(total))).toBeVisible();
  expect(summary().queryByText(cop(35000))).not.toBeInTheDocument();
  const post = fetchMock.mock.calls.find(([url]) => url === "/api/compras")?.[1];
  expect(post?.method).toBe("POST");
  expect(JSON.parse(String(post?.body))).toEqual({ id_viaje: 1, pasajeros });
});

function fillPassenger(index: number, name: string, id: string) {
  fireEvent.change(screen.getAllByLabelText("Nombre completo")[index], { target: { value: name } });
  fireEvent.change(screen.getAllByLabelText("Documento de identidad")[index], { target: { value: id } });
}

it("detecta sillas obsoletas en el enlace de checkout en lugar de reservar un subconjunto", async () => {
  detail = { ...trip, sillas_disponibles: 5, sillas: trip.sillas.slice(1) };
  open("/compra?id_viaje=1&sillas=1,2");
  await screen.findByText("Pasajero 1");
  expect(screen.queryByRole("alert")).toHaveTextContent("La disponibilidad cambió.");
  expect(screen.queryByRole("link", { name: "Volver al mapa de sillas" })).toHaveAttribute("href", "/viajes/1");
  expect(reserveButton()).toBeDisabled();
  expect(requestPaths()).toEqual(["/api/viajes/1"]);
});

it("conserva pasajeros cuando se actualiza el viaje y al quitar una silla sin reservar", async () => {
  open("/compra?id_viaje=1&sillas=1,2");
  await screen.findByText("Pasajero 2");
  fillPassenger(1, "Ana Prueba", "12345");
  detail = { ...trip, tarifa_base: "41000.00" };
  refreshOnFocus();
  await summary().findByText(cop(82000));
  expect(screen.queryByDisplayValue("Ana Prueba")).toBeVisible();
  fireEvent.click(screen.getAllByRole("button", { name: "Quitar silla" })[0]);
  expect(screen.getByLabelText("Nombre completo")).toHaveValue("Ana Prueba");
  expect(screen.getByLabelText("Documento de identidad")).toHaveValue("12345");
  expect(summary().queryAllByText(cop(41000))).toHaveLength(2);
  expect(summary().queryByText("Silla 01")).not.toBeInTheDocument();
  expect(reserveButton()).toBeEnabled();
  expect(requestPaths()).toEqual(["/api/viajes/1", "/api/viajes/1"]);
});

it.each(["mapa actualizado", "recarga fallida", "mapa todavía libre"])("maneja el 409 con %s sin perder los datos ni reenviar automáticamente", async (mode) => {
  const get = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (url, options) => {
    if (url !== "/api/compras") return get(url, options);
    if (mode === "recarga fallida") detail = null;
    if (mode === "mapa actualizado") detail = {
      ...trip, sillas_disponibles: 5, sillas: trip.sillas.map((silla) =>
        silla.id_silla === 1 ? { ...silla, estado: "RESERVADA" } : silla),
    };
    return response({ detail: "Una o más sillas ya están reservadas u ocupadas" }, 409);
  });
  open("/compra?id_viaje=1&sillas=1,2");
  await screen.findByText("Pasajero 2");
  fillPassenger(0, "Luis Prueba", "12345");
  fillPassenger(1, "Ana Prueba", "67890");
  fireEvent.click(reserveButton()!);
  expect(await screen.findByRole("alert")).toHaveTextContent(mode === "recarga fallida"
    ? "No se pudo actualizar la disponibilidad."
    : "La disponibilidad cambió.");
  expect(requestPaths()).toEqual(["/api/viajes/1", "/api/compras", "/api/viajes/1"]);
  expect(reserveButton()).toBeDisabled();
  expect(screen.queryByDisplayValue("Luis Prueba")).toBeVisible();
  expect(screen.queryByDisplayValue("Ana Prueba")).toBeVisible();
  const back = screen.getByRole("link", { name: "Volver al mapa de sillas" });
  expect(back).toHaveAttribute("href", "/viajes/1");
  if (mode === "mapa actualizado") {
    fireEvent.click(screen.getAllByRole("button", { name: "Quitar silla" })[0]);
    expect(screen.getByLabelText("Nombre completo")).toHaveValue("Ana Prueba");
    expect(screen.getByLabelText("Documento de identidad")).toHaveValue("67890");
    expect(reserveButton()).toBeEnabled();
  }
});

it("no muestra un total ficticio cuando falta la tarifa o no se eligieron sillas", async () => {
  detail = { ...trip, tarifa_base: "" };
  open("/compra?id_viaje=1&sillas=1");
  await screen.findByText("Pasajero 1");
  expect(summary().queryAllByText("Tarifa no disponible")).toHaveLength(2);
  expect(summary().queryByText(cop(0))).not.toBeInTheDocument();
});

it("conserva el checkout sin sillas como estado vacío no reservable", async () => {
  open("/compra?id_viaje=1");
  await screen.findByText(/No has seleccionado sillas/);
  expect(reserveButton()).toBeDisabled();
  expect(summary().queryByText(cop(0))).not.toBeInTheDocument();
  expect(requestPaths()).toEqual(["/api/viajes/1"]);
});
