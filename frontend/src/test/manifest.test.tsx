import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { App } from "../App";
import { AuthProvider } from "../lib/auth";
import { manifiestoFixture } from "./fixtures/manifiesto";

const user = { id_usuario: 77, nombre: "Admin Prueba", correo: "admin@example.com", rol: "ADMINISTRADOR", estado: "ACTIVO" };
const fetchMock = vi.fn();
let result: unknown;
let status: number;
const response = (body: unknown, code = 200) => new Response(JSON.stringify(body), { status: code });
const clients: QueryClient[] = [];
function mount(id = "284") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  clients.push(client);
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/admin/viajes/${id}/pasajeros`]}>
    <AuthProvider><App /></AuthProvider>
  </MemoryRouter></QueryClientProvider>);
}
beforeEach(() => {
  status = 200;
  result = structuredClone(manifiestoFixture);
  localStorage.setItem("transporte_token", "token-test");
  localStorage.setItem("transporte_usuario", JSON.stringify(user));
  fetchMock.mockReset().mockImplementation(async (url: string) =>
    url === "/api/usuarios/yo" ? response(user) : response(result, status));
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  cleanup();
  clients.splice(0).forEach((client) => client.clear());
  localStorage.clear();
  vi.unstubAllGlobals();
});

it.each([
  [401, "Tu sesión venció"], [403, "No tienes permisos"],
  [404, "No se encontró el viaje"], [501, "aún no está disponible"],
])("muestra el error %s sin pasajeros ficticios", async (code, message) => {
  status = code;
  result = { detail: "Error de prueba" };
  mount();
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
  if (code === 401) expect(screen.getByRole("link", { name: "Iniciar sesión" })).toBeVisible();
});

it("muestra carga mientras espera la API", async () => {
  let resolve!: (value: Response) => void;
  fetchMock.mockImplementation((url: string) => url === "/api/usuarios/yo"
    ? Promise.resolve(response(user)) : new Promise<Response>((r) => { resolve = r; }));
  mount();
  expect(await screen.findByText("Cargando pasajeros…")).toBeVisible();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
  await act(async () => resolve(response(manifiestoFixture)));
  expect(await screen.findByRole("table", { name: "Pasajeros confirmados" })).toBeVisible();
});

it("distingue viaje sin ventas de una búsqueda sin coincidencias", async () => {
  result = { ...manifiestoFixture, pasajeros: [], vendidos: 0, ocupacion: 0 };
  mount();
  expect(await screen.findByText("Este viaje aún no tiene pasajeros con tiquetes vendidos.")).toBeVisible();
  expect(screen.getByRole("progressbar")).toHaveValue(0);
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
});

it("informa capacidad cero sin presentar un porcentaje inventado", async () => {
  result = { ...manifiestoFixture, capacidad: 0, ocupacion: null, inconsistencia: "Capacidad inválida" };
  mount();
  expect(await screen.findByRole("alert")).toHaveTextContent("Capacidad inválida");
  expect(screen.getByText("No disponible")).toBeVisible();
  expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
});

it("acepta sillas alfanuméricas y cinco pasajeros de una compra", async () => {
  result = { ...manifiestoFixture, vendidos: 5, ocupacion: 12.5,
    pasajeros: manifiestoFixture.pasajeros.slice(0, 5).map((p, i) => ({ ...p, silla: `A${i + 1}` })) };
  mount();
  const search = await screen.findByRole("searchbox");
  expect(screen.getAllByRole("row")).toHaveLength(6);
  fireEvent.change(search, { target: { value: "a2" } });
  expect(screen.getByText("Luis Pérez Gómez")).toBeVisible();
  expect(screen.getAllByRole("row")).toHaveLength(2);
  expect(screen.getByRole("progressbar")).toHaveValue(12.5);
});

it("actualiza el bus vigente y elimina pasajeros cancelados al recargar", async () => {
  mount();
  expect(await screen.findByText("ABC-123")).toBeVisible();
  result = { ...manifiestoFixture, id_bus: 9, placa_bus: "NUE-456", capacidad: 30,
    nombre_conductor: "Conductora nueva", vendidos: 1, ocupacion: 3.33,
    pasajeros: manifiestoFixture.pasajeros.slice(1, 2) };
  fireEvent.click(screen.getByRole("button", { name: "Actualizar" }));
  expect(await screen.findByText("NUE-456")).toBeVisible();
  expect(screen.getByText("Conductora nueva")).toBeVisible();
  expect(screen.queryByText("Ana Torres Ramírez")).not.toBeInTheDocument();
  expect(screen.getByRole("progressbar")).toHaveValue(3.33);
});

it("reintenta un fallo de consulta y recupera la pantalla", async () => {
  status = 403;
  mount();
  await screen.findByRole("alert");
  status = 200;
  fireEvent.click(screen.getByRole("button", { name: "Reintentar consulta" }));
  expect(await screen.findByRole("table")).toBeVisible();
});

it("rechaza un ID inválido sin pedir datos de pasajeros", async () => {
  mount("abc");
  expect(await screen.findByRole("alert")).toHaveTextContent("identificador del viaje no es válido");
  expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith("/pasajeros"))).toBe(false);
});
