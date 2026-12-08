import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { App } from "../App";
import { AuthProvider } from "../lib/auth";
import { manifiestoFixture } from "./fixtures/manifiesto";

const usuario = {
  id_usuario: 7, nombre: "Ana Prueba", correo: "ana@example.com", telefono: null,
  rol: "CLIENTE", estado: "ACTIVO", creado_en: "2026-01-01T00:00:00Z",
};
const sesion = { access_token: "sesion-de-prueba", token_type: "bearer", usuario };
const ruta = {
  id_ruta: 4, id_origen: 31, id_destino: 8, origen: "San Gil", destino: "Tunja",
  distancia_km: "85.50", duracion_estimada_min: 120, tarifa_base: "40000", estado: "ACTIVO",
};
const otraRuta = { ...ruta, id_ruta: 5, id_origen: 9, origen: "Pamplona" };
const manifestTrip = {
  id_viaje: 284, id_ruta: 4, origen: "Pamplona", destino: "Cúcuta",
  fecha_hora_salida: "2026-12-15T13:00:00Z", fecha_hora_llegada: "2026-12-15T15:00:00Z",
  estado: "PROGRAMADO", id_bus: 3, placa_bus: "ABC-123", capacidad_bus: 40,
  id_conductor: 2, nombre_conductor: "Carlos Martínez", tarifa_base: "40000.00", sillas_disponibles: 40,
};
const ciudades = [
  { id_ciudad: 31, nombre: "San Gil" },
  { id_ciudad: 8, nombre: "Tunja" },
];
const bus = { id_bus: 3, placa: "XYZ-123", capacidad: 30, estado: "ACTIVO" };
const conductor = {
  id_conductor: 2, documento: "12345", nombre: "Conductor de prueba", licencia: "C2-123", estado: "ACTIVO",
};

function response(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();

function requests(path: string) {
  return fetchMock.mock.calls.filter(([url]) => new URL(url, "http://localhost").pathname === path);
}

function renderRoute(path: string, role?: string) {
  if (role) {
    localStorage.setItem("transporte_token", "sesion-previa");
    localStorage.setItem("transporte_usuario", JSON.stringify({ ...usuario, rol: role }));
  }
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider><App /></AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, queryClient };
}

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url) => {
    switch (new URL(url, "http://localhost").pathname) {
      case "/api/usuarios/yo": return response({ ...usuario, rol: JSON.parse(localStorage.getItem("transporte_usuario") ?? "{}").rol });
      case "/api/usuarios/registro": return response(usuario, 201);
      case "/api/usuarios/ingresar": return response(sesion);
      case "/api/ciudades": return response(ciudades);
      case "/api/rutas": return response([ruta, otraRuta]);
      case "/api/buses": return response([bus]);
      case "/api/conductores": return response([conductor]);
      default: return response([]);
    }
  });
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("VITE_API_URL", "/api");
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it("inicia sesión con correo y contraseña", async () => {
  renderRoute("/ingresar");
  fireEvent.change(await screen.findByLabelText("Correo electrónico"), { target: { value: usuario.correo } });
  fireEvent.change(screen.getByLabelText("Contraseña"), { target: { value: "Formulario123" } });
  fireEvent.click(screen.getByRole("button", { name: "Ingresar" }));
  expect(await screen.findByRole("heading", { name: "Tu próximo destino empieza aquí" })).toBeVisible();
  expect(requests("/api/usuarios/ingresar")).toEqual([
    ["/api/usuarios/ingresar", expect.objectContaining({
      method: "POST", body: JSON.stringify({ correo: usuario.correo, password: "Formulario123" }),
    })],
  ]);
  expect(requests("/api/usuarios/ingresar")[0][1]?.redirect).toBeUndefined();
  expect(localStorage.getItem("transporte_token")).toBe(sesion.access_token);
  expect(JSON.parse(localStorage.getItem("transporte_usuario")!)).toEqual(usuario);
});

it("conserva el registro local seguido del inicio de sesión", async () => {
  renderRoute("/registro");
  fireEvent.change(await screen.findByLabelText("Nombre completo"), { target: { value: usuario.nombre } });
  fireEvent.change(screen.getByLabelText("Correo electrónico"), { target: { value: usuario.correo } });
  fireEvent.change(screen.getByLabelText("Contraseña"), { target: { value: "Formulario123" } });
  fireEvent.change(screen.getByLabelText("Confirmar contraseña"), { target: { value: "Formulario123" } });
  fireEvent.click(screen.getByRole("button", { name: "Crear cuenta" }));
  expect(await screen.findByRole("heading", { name: "Tu próximo destino empieza aquí" })).toBeVisible();
  expect(requests("/api/usuarios/registro")).toHaveLength(1);
  expect(requests("/api/usuarios/ingresar")).toHaveLength(1);
});

const adminResources = [
  {
    tab: "Ciudades", open: "Nueva Ciudad", submit: "Crear ciudad",
    unsupportedControl: "Departamento", columns: ["Ciudad"],
    path: "/api/admin/ciudades", fields: { "Nombre de la ciudad": "San Gil" },
    payload: { nombre: "San Gil" }, result: { id_ciudad: 31, nombre: "San Gil" },
    success: "Ciudad creada correctamente.",
  },
  {
    tab: "Buses", open: "Nuevo Bus", submit: "Crear bus",
    unsupportedControl: "Modelo (opcional)", columns: ["Placa", "Capacidad", "Estado"],
    path: "/api/admin/buses", fields: { Placa: bus.placa, Capacidad: "30" },
    payload: { placa: bus.placa, capacidad: 30 }, result: bus,
    success: "Bus creado correctamente.",
  },
  {
    tab: "Conductores", open: "Nuevo Conductor", submit: "Crear conductor",
    unsupportedControl: "Teléfono (opcional)", columns: ["Nombre", "Documento", "Licencia", "Estado"],
    path: "/api/admin/conductores",
    fields: { Documento: conductor.documento, Nombre: conductor.nombre, Licencia: conductor.licencia },
    payload: { documento: conductor.documento, nombre: conductor.nombre, licencia: conductor.licencia },
    result: conductor, success: "Conductor creado correctamente.",
  },
];

it.each(adminResources)("crea $tab sin el campo $unsupportedControl", async ({
  tab, open, submit, unsupportedControl, columns, path, fields, payload, result, success,
}) => {
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url, init) => url === path && init?.method === "POST"
    ? Promise.resolve(response(result, 201)) : base(url, init));
  renderRoute("/admin/recursos", "ADMINISTRADOR");
  fireEvent.click(await screen.findByRole("button", { name: tab }));
  fireEvent.click(screen.getByRole("button", { name: open }));
  expect(screen.queryByLabelText(unsupportedControl)).not.toBeInTheDocument();
  const table = await screen.findByRole("table");
  expect(within(table).getAllByRole("columnheader").map((header) => header.textContent)).toEqual(columns);
  for (const [field, value] of Object.entries(fields)) {
    fireEvent.change(screen.getByLabelText(field), { target: { value } });
  }
  fireEvent.click(screen.getByRole("button", { name: submit }));
  expect(await screen.findByText(success)).toBeVisible();
  expect(screen.queryByRole("button", { name: submit })).not.toBeInTheDocument();
  expect(requests(path)).toEqual([[path, expect.objectContaining({
    method: "POST", body: JSON.stringify(payload),
  })]]);
});

it("no ofrece controles para crear sillas automáticamente", async () => {
  renderRoute("/admin/recursos", "ADMINISTRADOR");
  fireEvent.click(await screen.findByRole("button", { name: "Buses" }));
  fireEvent.click(screen.getByRole("button", { name: "Nuevo Bus" }));
  expect(screen.queryByRole("checkbox", { name: "Crear sillas automáticamente" })).not.toBeInTheDocument();
  expect(screen.queryByText(/Edición, eliminación y detalle de sillas/)).not.toBeInTheDocument();
});

it("conserva la creación de rutas y muestra su estado", async () => {
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url, init) => url === "/api/admin/rutas" && init?.method === "POST"
    ? Promise.resolve(response(ruta, 201)) : base(url, init));
  renderRoute("/admin/recursos", "ADMINISTRADOR");
  fireEvent.click(await screen.findByRole("button", { name: "Rutas" }));
  fireEvent.click(screen.getByRole("button", { name: "Nueva Ruta" }));
  const origen = screen.getByLabelText("Origen");
  const destino = screen.getByLabelText("Destino");
  await within(origen).findByRole("option", { name: "San Gil" });
  fireEvent.change(origen, { target: { value: "31" } });
  fireEvent.change(destino, { target: { value: "8" } });
  fireEvent.change(screen.getByLabelText("Distancia (km)"), { target: { value: "85.5" } });
  fireEvent.change(screen.getByLabelText("Duración (min)"), { target: { value: "120" } });
  fireEvent.change(screen.getByLabelText("Tarifa base (COP)"), { target: { value: "40000" } });
  fireEvent.click(screen.getByRole("button", { name: "Crear ruta" }));
  expect(await screen.findByText("Ruta creada correctamente.")).toBeVisible();
  expect(requests("/api/admin/rutas")).toEqual([["/api/admin/rutas", expect.objectContaining({
    method: "POST", body: JSON.stringify({
      id_origen: 31, id_destino: 8, distancia_km: "85.50", duracion_estimada_min: 120, tarifa_base: "40000.00",
    }),
  })]]);
  const row = await screen.findByRole("row", { name: /San Gil → Tunja/ });
  expect(within(row).getByText("ACTIVO")).toBeVisible();
});

it("conserva la ruta elegida y los datos del viaje si programar devuelve 501", async () => {
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url, init) => url.endsWith("/admin/viajes") && init?.method === "POST"
    ? Promise.resolve(response({ detail: "Not Implemented" }, 501)) : base(url, init));
  renderRoute("/admin/viajes", "ADMINISTRADOR");
  const route = await screen.findByLabelText("Ruta");
  await within(route).findByRole("option", { name: /Pamplona → Tunja/ });
  fireEvent.change(route, { target: { value: "5" } });
  fireEvent.change(screen.getByRole("textbox", { name: "Origen" }), { target: { value: "San Gil" } });
  expect(route).toHaveValue("5");
  await within(screen.getByLabelText("Bus")).findByRole("option", { name: /XYZ-123/ });
  await within(screen.getByLabelText("Conductor")).findByRole("option", { name: /Conductor de prueba/ });
  fireEvent.change(screen.getByLabelText("Bus"), { target: { value: "3" } });
  fireEvent.change(screen.getByLabelText("Conductor"), { target: { value: "2" } });
  fireEvent.change(screen.getByLabelText("Fecha"), { target: { value: "2026-12-01" } });
  fireEvent.change(screen.getByLabelText("Hora de salida"), { target: { value: "08:00" } });
  fireEvent.change(screen.getByLabelText("Hora de llegada"), { target: { value: "10:00" } });
  fireEvent.change(screen.getByLabelText("Precio del pasaje (COP)"), { target: { value: "25000" } });
  fireEvent.click(screen.getByRole("button", { name: "Programar viaje" }));
  expect(await screen.findByText(/Esta función aún no está disponible/)).toBeVisible();
  const [, post] = requests("/api/admin/viajes").find(([, init]) => init?.method === "POST")!;
  expect(JSON.parse(String(post?.body))).toEqual({
    id_ruta: 5, id_bus: 3, id_conductor: 2, fecha_hora_salida: "2026-12-01T13:00:00.000Z",
    fecha_hora_llegada: "2026-12-01T15:00:00.000Z",
  });
  expect(route).toHaveValue("5");
  expect(screen.getByLabelText("Bus")).toHaveValue("3");
  expect(screen.getByLabelText("Conductor")).toHaveValue("2");
  expect(screen.getByLabelText("Fecha")).toHaveValue("2026-12-01");
  expect(screen.getByLabelText("Hora de salida")).toHaveValue("08:00");
  expect(screen.getByLabelText("Hora de llegada")).toHaveValue("10:00");
  expect(screen.getByLabelText("Precio del pasaje (COP)")).toHaveValue(25000);
  expect(screen.getByRole("button", { name: "Programar viaje" })).toBeEnabled();
  expect(screen.queryByText("Viaje programado correctamente.")).not.toBeInTheDocument();
  expect(localStorage.getItem("transporte_token")).toBe("sesion-previa");
});

const adminCatalogues = [
  { key: "rutas", field: "Ruta", option: /Pamplona → Tunja/, id: "5" },
  { key: "buses", field: "Bus", option: /XYZ-123/, id: "3" },
  { key: "conductores", field: "Conductor", option: /Conductor de prueba/, id: "2" },
] as const;

it("informa por separado los catálogos pendientes y permite volver a consultarlos", async () => {
  const base = fetchMock.getMockImplementation()!;
  const pending = new Set<string>(adminCatalogues.map(({ key }) => `/api/${key}`));
  fetchMock.mockImplementation((url, init) => pending.has(url)
    ? Promise.resolve(response({ detail: "Not Implemented" }, 501)) : base(url, init));
  renderRoute("/admin/viajes", "ADMINISTRADOR");
  const precio = await screen.findByLabelText("Precio del pasaje (COP)");
  fireEvent.change(precio, { target: { value: "25000" } });

  for (const { key, field, option } of adminCatalogues) {
    const select = screen.getByLabelText(field);
    const message = `El catálogo de ${key} aún no está disponible. Puedes conservar los datos del viaje y volver a consultarlo.`;
    expect(await screen.findByText(message)).toBeVisible();
    expect(select).toHaveAccessibleDescription(message);
    expect(within(select).getAllByRole("option")).toHaveLength(1);
    pending.delete(`/api/${key}`);
    fireEvent.click(screen.getByRole("button", { name: `Reintentar consulta de ${key}` }));
    expect(await within(select).findByRole("option", { name: option })).toBeInTheDocument();
    expect(screen.queryByText(message)).not.toBeInTheDocument();
  }
  expect(precio).toHaveValue(25000);
  expect(localStorage.getItem("transporte_token")).toBe("sesion-previa");
});

it("conserva las tres selecciones y los datos del viaje si una recarga de catálogos devuelve 501", async () => {
  const base = fetchMock.getMockImplementation()!;
  const { queryClient } = renderRoute("/admin/viajes", "ADMINISTRADOR");
  for (const { field, option, id } of adminCatalogues) {
    const select = await screen.findByLabelText(field);
    await within(select).findByRole("option", { name: option });
    fireEvent.change(select, { target: { value: id } });
  }
  const precio = screen.getByLabelText("Precio del pasaje (COP)");
  fireEvent.change(precio, { target: { value: "25000" } });
  fetchMock.mockImplementation((url, init) => adminCatalogues.some(({ key }) => url === `/api/${key}`)
    ? Promise.resolve(response({ detail: "Not Implemented" }, 501)) : base(url, init));
  await act(async () => {
    await Promise.all(adminCatalogues.map(({ key }) => queryClient.invalidateQueries({ queryKey: [key] })));
  });

  for (const { key, field, option, id } of adminCatalogues) {
    expect(await screen.findByText(`El catálogo de ${key} aún no está disponible. Puedes conservar los datos del viaje y volver a consultarlo.`)).toBeVisible();
    const select = screen.getByLabelText(field);
    expect(within(select).getByRole("option", { name: option })).toBeInTheDocument();
    expect(select).toHaveValue(id);
  }
  expect(precio).toHaveValue(25000);
  expect(localStorage.getItem("transporte_token")).toBe("sesion-previa");
});

it("conserva la sesión y accede a mis tiquetes si la verificación devuelve 501", async () => {
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url, init) => url.endsWith("/usuarios/yo")
    ? Promise.resolve(response({ detail: "Not Implemented" }, 501)) : base(url, init));
  renderRoute("/mis-tiquetes", "CLIENTE");
  expect(await screen.findByText("La verificación de sesión aún no está disponible. Tu sesión se conserva. Intenta recargar más tarde.")).toBeVisible();
  expect(await screen.findByRole("heading", { name: "Mis Tiquetes" })).toBeVisible();
  expect(requests("/api/mis-tiquetes")).toEqual([
    ["/api/mis-tiquetes", expect.objectContaining({ headers: { Authorization: "Bearer sesion-previa" } })],
  ]);
  expect(localStorage.getItem("transporte_token")).toBe("sesion-previa");
  expect(JSON.parse(localStorage.getItem("transporte_usuario")!)).toEqual(usuario);
});

it.each([
  ["/ingresar", "Bienvenido de nuevo"],
  ["/registro", "Crea tu cuenta"],
])("mantiene disponible la autenticación local en %s", async (path, heading) => {
  renderRoute(path);
  expect(await screen.findByRole("heading", { name: heading })).toBeVisible();
  expect(screen.getByLabelText("Correo electrónico")).toBeVisible();
  expect(screen.getByLabelText("Contraseña")).toBeVisible();
  if (path === "/ingresar") {
    expect(screen.getByRole("button", { name: "Iniciar sesión con Google" })).toBeDisabled();
  } else {
    expect(screen.queryByRole("button", { name: "Iniciar sesión con Google" })).not.toBeInTheDocument();
  }
});

it("busca por origen y destino escritos manualmente y por fecha", async () => {
  renderRoute("/");
  const origen = await screen.findByLabelText("Origen");
  const destino = screen.getByLabelText("Destino");
  fireEvent.change(origen, { target: { value: "  Bogotá  " } });
  fireEvent.change(destino, { target: { value: "Villa del Rosario" } });
  fireEvent.change(screen.getByLabelText("Fecha"), { target: { value: "2026-12-01" } });
  const locationButton = screen.queryByRole("button", { name: /Usar mi ubicación/i });
  fireEvent.click(screen.getByRole("button", { name: "Buscar viajes" }));
  expect(await screen.findByRole("heading", { name: "Viajes disponibles" })).toBeVisible();
  expect(await screen.findByText(/No hay viajes que coincidan/)).toBeVisible();
  expect(requests("/api/viajes").map(([url]) => url)).toEqual([
    "/api/viajes?origen=Bogot%C3%A1&destino=Villa+del+Rosario&fecha=2026-12-01",
  ]);
  expect(requests("/api/v1/despacho/ciudades")).toHaveLength(0);
  expect(locationButton).toBeNull();
  expect(origen).not.toHaveAttribute("role", "combobox");
  expect(destino).not.toHaveAttribute("role", "combobox");
});

it("filtra rutas del admin manualmente sin sustituir la selección ni ofrecer un calendario", async () => {
  renderRoute("/admin/viajes", "ADMINISTRADOR");
  const route = await screen.findByLabelText("Ruta");
  await within(route).findByRole("option", { name: /Pamplona → Tunja/ });
  fireEvent.change(route, { target: { value: "5" } });
  const origen = screen.getByLabelText("Origen");
  const destino = screen.getByLabelText("Destino");
  fireEvent.change(origen, { target: { value: "  sáN  " } });
  expect(within(route).getByRole("option", { name: /San Gil → Tunja/ })).toBeVisible();
  fireEvent.change(destino, { target: { value: "Otro destino" } });
  expect(within(route).queryByRole("option", { name: /San Gil → Tunja/ })).not.toBeInTheDocument();
  expect(route).toHaveValue("5");
  expect(screen.queryByRole("button", { name: /Calendario/i })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Usar mi ubicación/i })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Mi perfil" })).not.toBeInTheDocument();
  expect(origen).not.toHaveAttribute("role", "combobox");
  expect(destino).not.toHaveAttribute("role", "combobox");
  expect(requests("/api/v1/despacho/ciudades")).toHaveLength(0);
});

function mockManifestTrip() {
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url, init) => {
    if (url === "/api/admin/viajes") return Promise.resolve(response([manifestTrip]));
    if (url === "/api/admin/viajes/284/pasajeros") return Promise.resolve(response(manifiestoFixture));
    if (url === "/api/admin/viajes/999/pasajeros") return Promise.resolve(response({ detail: "No encontrado" }, 404));
    return base(url, init);
  });
}

it("abre el manifiesto de la API del viaje seleccionado y vuelve a programación", async () => {
  mockManifestTrip();
  renderRoute("/admin/viajes", "ADMINISTRADOR");
  const link = await screen.findByRole("link", { name: "Ver pasajeros" });
  expect(link).toHaveAttribute("href", "/admin/viajes/284/pasajeros");
  fireEvent.click(link);
  expect(await screen.findByRole("heading", { name: "Manifiesto de pasajeros" })).toBeVisible();
  expect(await screen.findByText("Viaje #284")).toBeVisible();
  expect(screen.getByText("Pamplona → Cúcuta")).toBeVisible();
  expect(screen.getByText(/15 de diciembre de 2026/)).toBeVisible();
  expect(screen.getByText(/ABC-123/)).toBeVisible();
  expect(screen.getByText(/Carlos Martínez/)).toBeVisible();
  expect(screen.queryByText(/datos ficticios/i)).not.toBeInTheDocument();
  const table = screen.getByRole("table", { name: "Pasajeros confirmados" });
  expect(within(table).getByRole("row", { name: /01 Ana Torres Ramírez \*\*\*\*4821 TEST-284-0001 VENDIDO/ })).toBeVisible();
  expect(within(table).getAllByRole("row")).toHaveLength(7);
  expect(screen.getByRole("progressbar", { name: "Ocupación comercial" })).toHaveValue(70);
  expect(fetchMock.mock.calls.some(([, init]) => init?.method && init.method !== "GET")).toBe(false);
  expect(requests("/api/admin/viajes/284/pasajeros")).toHaveLength(1);
  expect(requests("/api/admin/viajes/284/pasajeros")[0][1]?.headers).toMatchObject({ Authorization: "Bearer sesion-previa" });

  fireEvent.click(screen.getByRole("link", { name: "Volver a viajes" }));
  expect(await screen.findByRole("link", { name: "Ver pasajeros" })).toBeVisible();
});

it.each([
  ["CLIENTE", "Acceso restringido"],
  [undefined, "Bienvenido de nuevo"],
])("restringe el manifiesto de acceso directo para %s", async (role, heading) => {
  renderRoute("/admin/viajes/284/pasajeros", role);
  expect(await screen.findByRole("heading", { name: heading })).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Manifiesto de pasajeros" })).not.toBeInTheDocument();
  expect(requests("/api/admin/viajes")).toHaveLength(0);
});

it("busca por nombre o silla y pagina sin cambiar la ocupación", async () => {
  mockManifestTrip();
  renderRoute("/admin/viajes/284/pasajeros", "ADMINISTRADOR");
  const search = await screen.findByRole("searchbox", { name: "Buscar pasajero o silla" });
  expect(screen.getByRole("button", { name: "Página anterior" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Página siguiente" }));
  expect(screen.getByText("Mostrando 7–12 de 28 pasajeros")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Página 5" }));
  expect(screen.getByText("Mostrando 25–28 de 28 pasajeros")).toBeVisible();
  expect(screen.getByRole("button", { name: "Página siguiente" })).toBeDisabled();

  fireEvent.change(search, { target: { value: "maria gomez" } });
  expect(screen.getByText("María Gómez Pineda")).toBeVisible();
  expect(screen.queryByText("Ana Torres Ramírez")).not.toBeInTheDocument();
  expect(screen.getByRole("progressbar", { name: "Ocupación comercial" })).toHaveValue(70);
  fireEvent.change(search, { target: { value: "1" } });
  expect(screen.getByText("Ana Torres Ramírez")).toBeVisible();
  expect(screen.queryByText("Pasajero de prueba 10")).not.toBeInTheDocument();
  fireEvent.change(search, { target: { value: "inexistente" } });
  expect(screen.getByText("No hay pasajeros que coincidan con la búsqueda.")).toBeVisible();
  expect(screen.queryByRole("navigation", { name: "Paginación del manifiesto" })).not.toBeInTheDocument();
});

it("no muestra pasajeros si el viaje no existe", async () => {
  mockManifestTrip();
  renderRoute("/admin/viajes/999/pasajeros", "ADMINISTRADOR");
  const error = await screen.findByRole("alert");
  expect(error).toHaveTextContent("No se encontró el viaje solicitado.");
  expect(screen.queryByRole("table", { name: "Pasajeros confirmados" })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Volver a viajes" })).toBeVisible();
});

it("conserva el cambio de estado del viaje desde programación", async () => {
  const base = fetchMock.getMockImplementation()!;
  let trip = manifestTrip;
  fetchMock.mockImplementation((url, init) => {
    if (url === "/api/admin/viajes/284/estado") {
      trip = { ...trip, estado: "CANCELADO" };
      return Promise.resolve(response(trip));
    }
    return url === "/api/admin/viajes" ? Promise.resolve(response([trip])) : base(url, init);
  });
  renderRoute("/admin/viajes", "ADMINISTRADOR");
  const status = await screen.findByRole("combobox", { name: "Cambiar estado del viaje 284" });
  fireEvent.change(status, { target: { value: "CANCELADO" } });
  expect(await screen.findByText("CANCELADO", { selector: "span" })).toBeVisible();
  expect(status).toHaveValue("CANCELADO");
  expect(requests("/api/admin/viajes/284/estado")).toEqual([
    ["/api/admin/viajes/284/estado", expect.objectContaining({ method: "PATCH", body: '{"estado":"CANCELADO"}' })],
  ]);
});

it("no anuncia tipos de servicio en los resultados y conserva el filtro de horario", async () => {
  renderRoute("/viajes");
  expect(await screen.findByRole("heading", { name: "Viajes disponibles" })).toBeVisible();
  expect(screen.getByRole("checkbox", { name: "Mañana" })).toBeEnabled();
  expect(screen.queryByRole("group", { name: "Tipo de servicio" })).not.toBeInTheDocument();
  expect(screen.queryByText(/Ejecutivo|bus cama/i)).not.toBeInTheDocument();
});

it("no ofrece un perfil de seguridad a una sesión activa", async () => {
  const home = renderRoute("/", "CLIENTE");
  expect(await screen.findByRole("heading", { name: "Tu próximo destino empieza aquí" })).toBeVisible();
  const profileLink = screen.queryByRole("link", { name: "Mi perfil" });
  home.unmount();
  renderRoute("/perfil", "CLIENTE");
  expect(await screen.findByRole("heading", { name: "Página no encontrada" })).toBeVisible();
  expect(profileLink).toBeNull();
  expect(requests("/api/v1/usuarios/me/seguridad")).toHaveLength(0);
  expect(localStorage.getItem("transporte_token")).toBe("sesion-previa");
});

it("conserva la sesión y el formulario si el ingreso local devuelve 501", async () => {
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url, init) => url.endsWith("/usuarios/ingresar")
    ? Promise.resolve(response({ detail: "Not Implemented" }, 501)) : base(url, init));
  renderRoute("/ingresar", "CLIENTE");
  const correo = await screen.findByLabelText("Correo electrónico");
  const password = screen.getByLabelText("Contraseña");
  fireEvent.change(correo, { target: { value: "otra@example.com" } });
  fireEvent.change(password, { target: { value: "Formulario123" } });
  fireEvent.click(screen.getByRole("button", { name: "Ingresar" }));
  expect(await screen.findByText("Esta función aún no está disponible. Puedes seguir usando las demás opciones e intentarlo más tarde.")).toBeVisible();
  expect(requests("/api/usuarios/ingresar")).toEqual([
    ["/api/usuarios/ingresar", expect.objectContaining({ method: "POST", body: '{"correo":"otra@example.com","password":"Formulario123"}' })],
  ]);
  expect(correo).toHaveValue("otra@example.com");
  expect(password).toHaveValue("Formulario123");
  expect(screen.getByRole("button", { name: "Ingresar" })).toBeEnabled();
  expect(localStorage.getItem("transporte_token")).toBe("sesion-previa");
  expect(JSON.parse(localStorage.getItem("transporte_usuario")!)).toEqual(usuario);
});

it("conserva la redirección si la sesión no es válida (401)", async () => {
  fetchMock.mockResolvedValue(response({ detail: "Sesión expirada" }, 401));
  renderRoute("/mis-tiquetes", "CLIENTE");
  expect(await screen.findByRole("heading", { name: "Bienvenido de nuevo" })).toBeVisible();
  expect(localStorage.getItem("transporte_token")).toBeNull();
  expect(localStorage.getItem("transporte_usuario")).toBeNull();
});
