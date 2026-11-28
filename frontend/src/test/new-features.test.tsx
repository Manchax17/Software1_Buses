import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { App } from "../App";
import { AuthProvider } from "../lib/auth";

const usuario = {
  id_usuario: 7, nombre: "Ana Prueba", correo: "ana@example.com", telefono: null,
  rol: "CLIENTE", estado: "ACTIVO", creado_en: "2026-01-01T00:00:00Z",
};
const sesion = { access_token: "sesion-de-prueba", token_type: "bearer", usuario };
const municipio = { id_ciudad: 31, nombre: "San Gil", departamento: "Santander" };
const ruta = {
  id_ruta: 4, id_origen: 31, id_destino: 8, origen: "San Gil", destino: "Tunja",
  tarifa_base: "40000", estado: "ACTIVO",
};
const otraRuta = { ...ruta, id_ruta: 5, id_origen: 9, origen: "Pamplona" };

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

function stubGeolocation(getCurrentPosition: Geolocation["getCurrentPosition"]) {
  vi.stubGlobal("navigator", new Proxy(navigator, {
    get: (target, key) => key === "geolocation" ? { getCurrentPosition } : Reflect.get(target, key, target),
  }));
}

function enableGoogle() {
  vi.stubEnv("VITE_GOOGLE_CLIENT_ID", "prueba.apps.googleusercontent.com");
  let receive: (value: { credential: string }) => void;
  vi.stubGlobal("google", {
    accounts: { id: {
      initialize: vi.fn(({ callback }) => { receive = callback; }),
      renderButton: vi.fn((container: HTMLElement, options: { text: string }) => {
        const button = document.createElement("button");
        button.textContent = options.text === "signup_with" ? "Registrarse con Google" : "Iniciar sesión con Google";
        button.onclick = () => receive({ credential: "id-token-de-prueba" });
        container.append(button);
      }),
    } },
  });
}

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url) => {
    switch (new URL(url, "http://localhost").pathname) {
      case "/api/usuarios/yo": return response({ ...usuario, rol: JSON.parse(localStorage.getItem("transporte_usuario") ?? "{}").rol });
      case "/api/usuarios/registro": return response(usuario, 201);
      case "/api/usuarios/ingresar": return response(sesion);
      case "/api/rutas": return response([ruta, otraRuta]);
      case "/api/buses": return response([{ id_bus: 3, placa: "XYZ-123", capacidad: 30 }]);
      case "/api/conductores": return response([{ id_conductor: 2, nombre: "Conductor de prueba", licencia: "C2" }]);
      case "/api/v1/despacho/ciudades": return response([municipio]);
      case "/api/v1/usuarios/auth/google": return response(sesion);
      default: return response([]);
    }
  });
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("VITE_API_URL", "/api");
  vi.stubEnv("VITE_GOOGLE_CLIENT_ID", "");
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it.each([
  ["/ingresar", "Iniciar sesión con Google"],
  ["/registro", "Registrarse con Google"],
])("intercambia la credencial de Google y abre una sesión en %s", async (path, label) => {
  enableGoogle();
  renderRoute(path);
  fireEvent.click(await screen.findByRole("button", { name: label }));
  expect(await screen.findByRole("heading", { name: "Tu próximo destino empieza aquí" })).toBeVisible();
  expect(requests("/api/v1/usuarios/auth/google")).toEqual([
    ["/api/v1/usuarios/auth/google", expect.objectContaining({ method: "POST", body: '{"id_token":"id-token-de-prueba"}' })],
  ]);
  expect(localStorage.getItem("transporte_token")).toBe(sesion.access_token);
  expect(localStorage.getItem("transporte_usuario")).not.toContain("id-token-de-prueba");
});

it("conserva la sesión y la contraseña del formulario si Google devuelve 501", async () => {
  enableGoogle();
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url, init) => url.endsWith("/auth/google")
    ? Promise.resolve(response({ detail: "Not Implemented" }, 501)) : base(url, init));
  renderRoute("/ingresar", "CLIENTE");
  fireEvent.change(await screen.findByLabelText("Contraseña"), { target: { value: "Formulario123" } });
  fireEvent.click(await screen.findByRole("button", { name: "Iniciar sesión con Google" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Usa tu correo y contraseña mientras tanto.");
  expect(screen.getByLabelText("Contraseña")).toHaveValue("Formulario123");
  expect(screen.getByRole("button", { name: "Ingresar" })).toBeEnabled();
  expect(localStorage.getItem("transporte_token")).toBe("sesion-previa");
  expect(JSON.parse(localStorage.getItem("transporte_usuario")!).id_usuario).toBe(usuario.id_usuario);
});

it.each([307, 308])("bloquea la redirección %i del POST que contiene la credencial de Google", async (status) => {
  enableGoogle();
  const credentialPath = "/api/v1/usuarios/auth/google";
  const destination = "https://redirect.example.test/credential";
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (url, init) => {
    if (!url.endsWith(credentialPath)) return base(url, init);
    const redirect = new Response(null, { status, headers: { Location: destination } });
    // Simulate Fetch rejecting redirect:error or forwarding the POST with default redirect:follow.
    if (init?.redirect === "error") throw new TypeError("Redirect disallowed");
    if (init?.redirect === "manual") return redirect;
    await fetchMock(redirect.headers.get("Location")!, init);
    return response(sesion);
  });
  renderRoute("/ingresar", "CLIENTE");
  fireEvent.change(await screen.findByLabelText("Contraseña"), { target: { value: "Formulario123" } });
  fireEvent.click(await screen.findByRole("button", { name: "Iniciar sesión con Google" }));
  await waitFor(() => expect(requests(credentialPath)[0]?.[1]?.redirect).toBe("error"));
  expect(await screen.findByRole("alert")).toHaveTextContent("No fue posible continuar con Google. Usa tu correo y contraseña mientras tanto.");
  expect(requests(credentialPath)).toHaveLength(1);
  expect(requests("/credential")).toHaveLength(0);
  expect(screen.getByLabelText("Contraseña")).toHaveValue("Formulario123");
  expect(localStorage.getItem("transporte_token")).toBe("sesion-previa");
});

it("sin configuración de Google, indica cómo continuar y conserva el ingreso local", async () => {
  renderRoute("/ingresar");
  fireEvent.click(await screen.findByRole("button", { name: "Iniciar sesión con Google" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Google todavía no está configurado");
  expect(requests("/api/v1/usuarios/auth/google")).toHaveLength(0);
  fireEvent.change(screen.getByLabelText("Correo electrónico"), { target: { value: usuario.correo } });
  fireEvent.change(screen.getByLabelText("Contraseña"), { target: { value: "Formulario123" } });
  fireEvent.click(screen.getByRole("button", { name: "Ingresar" }));
  expect(await screen.findByRole("heading", { name: "Tu próximo destino empieza aquí" })).toBeVisible();
  expect(requests("/api/usuarios/ingresar")).toHaveLength(1);
  expect(requests("/api/usuarios/ingresar")[0][1]?.redirect).toBeUndefined();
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

it("busca municipios agrupados y permite seleccionar con el teclado sin enviar el formulario", async () => {
  renderRoute("/");
  const origen = await screen.findByRole("combobox", { name: "Origen" });
  fireEvent.change(origen, { target: { value: "San" } });
  const grupo = await screen.findByRole("group", { name: "Santander" });
  expect(within(grupo).getByRole("option", { name: "San Gil" })).toBeVisible();
  const [[url]] = requests("/api/v1/despacho/ciudades");
  expect(new URL(url, "http://localhost").searchParams.get("q")).toBe("San");
  fireEvent.keyDown(origen, { key: "ArrowDown" });
  expect(origen.getAttribute("aria-activedescendant")).toBeTruthy();
  fireEvent.keyDown(origen, { key: "Enter" });
  expect(origen).toHaveValue("San Gil");
  expect(screen.getByRole("combobox", { name: "Destino" })).toHaveValue("Pamplona");
  expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Buscar viajes" }));
  expect(await screen.findByRole("heading", { name: "Viajes disponibles" })).toBeVisible();
  await waitFor(() => expect(requests("/api/viajes")[0][0]).toContain("origen=San+Gil&destino=Pamplona"));
});

it("mantiene la búsqueda manual si el catálogo responde 501", async () => {
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url, init) => url.includes("/despacho/ciudades")
    ? Promise.resolve(response({ detail: "Not Implemented" }, 501)) : base(url, init));
  renderRoute("/");
  const origen = await screen.findByRole("combobox", { name: "Origen" });
  fireEvent.change(origen, { target: { value: "Bogotá" } });
  expect(await screen.findByText(/El catálogo de municipios aún no está disponible/)).toBeVisible();
  expect(screen.queryByRole("option")).not.toBeInTheDocument();
  expect(origen).toHaveValue("Bogotá");
  fireEvent.click(screen.getByRole("button", { name: "Buscar viajes" }));
  expect(await screen.findByRole("heading", { name: "Viajes disponibles" })).toBeVisible();
  await waitFor(() => expect(requests("/api/viajes")[0][0]).toContain("origen=Bogot%C3%A1"));
});

it("solo solicita ubicación al pulsar y el origen sugerido filtra rutas del admin", async () => {
  const getCurrentPosition = vi.fn((resolve: PositionCallback) => resolve({
    coords: { latitude: 6.55, longitude: -73.13 },
  } as GeolocationPosition));
  stubGeolocation(getCurrentPosition);
  renderRoute("/admin/viajes", "ADMINISTRADOR");
  const route = await screen.findByLabelText("Ruta");
  expect(await within(route).findByRole("option", { name: /Pamplona → Tunja/ })).toBeVisible();
  expect(getCurrentPosition).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Usar mi ubicación para el origen" }));
  const origen = screen.getByRole("combobox", { name: "Origen" });
  await waitFor(() => expect(origen).toHaveValue("San Gil"));
  const [[url]] = requests("/api/v1/despacho/ciudades");
  expect(new URL(url, "http://localhost").searchParams.get("lat")).toBe("6.55");
  expect(new URL(url, "http://localhost").searchParams.get("lon")).toBe("-73.13");
  expect(within(route).getByRole("option", { name: /San Gil → Tunja/ })).toBeVisible();
  expect(within(route).queryByRole("option", { name: /Pamplona → Tunja/ })).not.toBeInTheDocument();
  fireEvent.change(origen, { target: { value: "" } });
  expect(within(route).getByRole("option", { name: /Pamplona → Tunja/ })).toBeVisible();
});

it("conserva la ruta elegida y los datos del viaje si programar devuelve 501", async () => {
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url, init) => url.endsWith("/admin/viajes") && init?.method === "POST"
    ? Promise.resolve(response({ detail: "Not Implemented" }, 501)) : base(url, init));
  renderRoute("/admin/viajes", "ADMINISTRADOR");
  const route = await screen.findByLabelText("Ruta");
  await within(route).findByRole("option", { name: /Pamplona → Tunja/ });
  fireEvent.change(route, { target: { value: "5" } });
  fireEvent.change(screen.getByRole("combobox", { name: "Origen" }), { target: { value: "San Gil" } });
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
    fecha_hora_llegada: "2026-12-01T15:00:00.000Z", precio_pasaje: "25000.00",
  });
  expect(route).toHaveValue("5");
  expect(screen.getByLabelText("Precio del pasaje (COP)")).toHaveValue(25000);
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

it("conserva el origen manual cuando se deniega la ubicación", async () => {
  const getCurrentPosition = vi.fn((_resolve: PositionCallback, reject?: PositionErrorCallback | null) => reject?.({ code: 1 } as GeolocationPositionError));
  stubGeolocation(getCurrentPosition);
  renderRoute("/");
  fireEvent.click(await screen.findByRole("button", { name: "Usar mi ubicación para el origen" }));
  expect(await screen.findByText(/No diste permiso para acceder a tu ubicación/)).toBeVisible();
  expect(screen.getByRole("combobox", { name: "Origen" })).toHaveValue("Bucaramanga");
  expect(requests("/api/v1/despacho/ciudades")).toHaveLength(0);
});

it("protege el perfil de visitantes sin hacer peticiones de seguridad", async () => {
  renderRoute("/perfil");
  expect(await screen.findByRole("heading", { name: "Bienvenido de nuevo" })).toBeVisible();
  expect(requests("/api/v1/usuarios/me/seguridad")).toHaveLength(0);
});

it("muestra solo metadatos permitidos en el perfil", async () => {
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url, init) => url.endsWith("/me/seguridad")
    ? Promise.resolve(response({ algoritmo_cifrado: "AES-256-GCM", algoritmo_hash: "argon2id", algoritmo_firma_jwt: "HS256", huella_parcial: "ab12cd3489ef", password_hash: "no-mostrar", token: "no-mostrar-tampoco" })) : base(url, init));
  renderRoute("/", "CLIENTE");
  fireEvent.click(await screen.findByRole("link", { name: "Mi perfil" }));
  expect(await screen.findByRole("heading", { name: "Seguridad y cifrado" })).toBeVisible();
  expect(await screen.findByText("AES-256-GCM")).toBeVisible();
  expect(screen.getByText("argon2id")).toBeVisible();
  expect(screen.getByText("HS256")).toBeVisible();
  expect(screen.getByText("ab12cd3489ef")).toBeVisible();
  expect(screen.queryByText(/no-mostrar/)).not.toBeInTheDocument();
  expect(requests("/api/v1/usuarios/me/seguridad")[0][1]?.headers).toMatchObject({ Authorization: "Bearer sesion-previa" });
});

it("no destruye la sesión si la validación o los metadatos del perfil devuelven 501", async () => {
  fetchMock.mockImplementation(async () => response({ detail: "Not Implemented" }, 501));
  renderRoute("/perfil", "CLIENTE");
  expect(await screen.findByText(/La verificación de sesión aún no está disponible/)).toBeVisible();
  expect(await screen.findByText(/Los metadatos de seguridad aún no están disponibles/)).toBeVisible();
  expect(screen.getByRole("heading", { name: "Mi perfil" })).toBeVisible();
  expect(localStorage.getItem("transporte_token")).toBe("sesion-previa");
  expect(JSON.parse(localStorage.getItem("transporte_usuario")!).id_usuario).toBe(usuario.id_usuario);
});

it("conserva la redirección si la sesión no es válida (401)", async () => {
  fetchMock.mockResolvedValue(response({ detail: "Sesión expirada" }, 401));
  renderRoute("/mis-tiquetes", "CLIENTE");
  expect(await screen.findByRole("heading", { name: "Bienvenido de nuevo" })).toBeVisible();
  expect(localStorage.getItem("transporte_token")).toBeNull();
  expect(localStorage.getItem("transporte_usuario")).toBeNull();
});
