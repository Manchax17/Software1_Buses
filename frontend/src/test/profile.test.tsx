import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { App } from "../App";
import { api } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import type { Sesion, Tiquete, Usuario } from "../lib/types";

const usuario: Usuario = {
  id_usuario: 7,
  nombre: "Ana Prueba",
  correo: "ana@example.com",
  rol: "CLIENTE",
  estado: "ACTIVO",
};

const sesionActual: Sesion = {
  creada_en: "2026-12-01T10:00:00Z",
  fecha_expiracion: "2026-12-01T10:30:00Z",
  actual: true,
};

const otraSesion: Sesion = {
  creada_en: "2026-11-30T08:00:00Z",
  fecha_expiracion: "2026-11-30T08:30:00Z",
  actual: false,
};

const AHORA = Date.now();
const enDias = (dias: number) => new Date(AHORA + dias * 86_400_000).toISOString();

function tiquete(overrides: Partial<Tiquete> & { id_tiquete: number }): Tiquete {
  return {
    codigo_tiquete: `codigo-${overrides.id_tiquete}`,
    id_compra: 10,
    id_viaje: 1,
    id_pasajero: 1,
    nombre_pasajero: "Ana Prueba",
    documento_pasajero: "12345678",
    id_silla: 1,
    numero_silla: "01",
    precio: "45000.00",
    estado: "VENDIDO",
    emitido_en: enDias(-1),
    origen: "Bucaramanga",
    destino: "Pamplona",
    fecha_hora_salida: enDias(5),
    fecha_hora_llegada: enDias(5),
    ...overrides,
  };
}

// Dos sillas del mismo viaje (un solo viaje próximo), un viaje anterior y un
// viaje cancelado: el perfil debe derivar las estadísticas de los tiquetes.
const tiquetes: Tiquete[] = [
  tiquete({ id_tiquete: 1, numero_silla: "01", id_silla: 1 }),
  tiquete({ id_tiquete: 2, numero_silla: "02", id_silla: 2, id_pasajero: 2 }),
  tiquete({
    id_tiquete: 3,
    id_compra: 11,
    id_viaje: 2,
    numero_silla: "01",
    id_silla: 1,
    precio: "60000.00",
    fecha_hora_salida: enDias(-3),
    fecha_hora_llegada: enDias(-3),
  }),
  tiquete({
    id_tiquete: 4,
    id_compra: 12,
    id_viaje: 3,
    numero_silla: "05",
    id_silla: 5,
    precio: "30000.00",
    destino: "Cúcuta",
    estado: "CANCELADO",
    fecha_hora_salida: enDias(10),
    fecha_hora_llegada: enDias(10),
  }),
];

function response(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();

function requests(path: string) {
  return fetchMock.mock.calls.filter(([url]) => new URL(url, "http://localhost").pathname === path);
}

let perfil: Usuario;
let sesiones: Sesion[];
let sesionRevocada: boolean;
let respuestaSalir: () => Response | Promise<Response>;
let respuestaCambio: () => Response;

function renderRoute(path: string, autenticado = false) {
  return renderRouteCon(
    new QueryClient({ defaultOptions: { queries: { retry: false } } }),
    path,
    autenticado,
  );
}

function renderRouteCon(
  queryClient: QueryClient,
  path: string,
  autenticado = false,
) {
  if (autenticado) {
    localStorage.setItem("transporte_token", "token-de-prueba");
    localStorage.setItem("transporte_usuario", JSON.stringify(usuario));
  }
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
  perfil = usuario;
  sesiones = [sesionActual, otraSesion];
  sesionRevocada = false;
  respuestaSalir = () => response({ detail: "Sesión cerrada" });
  respuestaCambio = () => response({ detail: "Contraseña actualizada" });
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url, init) => {
    const path = new URL(url, "http://localhost").pathname;
    const method = init?.method ?? "GET";
    switch (path) {
      case "/api/usuarios/yo":
        if (method === "PATCH") {
          perfil = { ...perfil, ...(JSON.parse(String(init?.body)) as Partial<Usuario>) };
        }
        return response(perfil);
      case "/api/usuarios/sesiones":
        return sesionRevocada
          ? response({ detail: "Sesión inválida o vencida", code: "no_autenticado" }, 401)
          : response(sesiones);
      case "/api/usuarios/sesiones/cerrar-otras":
        sesiones = sesiones.filter((sesion) => sesion.actual);
        return response({ cerradas: 1 });
      case "/api/usuarios/salir":
        return respuestaSalir();
      case "/api/usuarios/cambiar-contrasena":
        return respuestaCambio();
      case "/api/usuarios/ingresar":
        return response({ detail: "Credenciales inválidas", code: "no_autenticado" }, 401);
      case "/api/mis-tiquetes":
        return response(tiquetes);
      case "/api/compras/pendiente":
        return response(null);
      default:
        return response([]);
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

it("rechaza a un visitante anónimo en /perfil", async () => {
  renderRoute("/perfil");

  expect(await screen.findByRole("heading", { name: "Bienvenido de nuevo" })).toBeVisible();
  expect(requests("/api/usuarios/sesiones")).toHaveLength(0);
  expect(localStorage.getItem("transporte_token")).toBeNull();
});

it("actualiza el nombre en el perfil y en el encabezado sin volver a ingresar", async () => {
  renderRoute("/perfil", true);

  const cuenta = await screen.findByRole("region", { name: "Cuenta" });
  expect(within(cuenta).getByText("Correo electrónico")).toBeVisible();
  expect(within(cuenta).getByText("Solo lectura")).toBeVisible();

  fireEvent.click(within(cuenta).getByRole("button", { name: "Editar" }));
  fireEvent.change(within(cuenta).getByLabelText("Nombre"), {
    target: { value: "Ana María Prueba" },
  });
  fireEvent.click(within(cuenta).getByRole("button", { name: "Guardar" }));

  expect(await screen.findByText("Nombre actualizado.")).toBeVisible();
  expect(requests("/api/usuarios/yo")).toContainEqual([
    "/api/usuarios/yo",
    expect.objectContaining({ method: "PATCH", body: '{"nombre":"Ana María Prueba"}' }),
  ]);
  expect(within(cuenta).getAllByText("Ana María Prueba").length).toBeGreaterThan(0);
  // El encabezado comparte el usuario autenticado: cambia sin re-login.
  expect(
    screen.getByRole("link", { name: "Mi perfil: Ana María Prueba" }),
  ).toBeInTheDocument();
  expect(requests("/api/usuarios/ingresar")).toHaveLength(0);
});

it("expulsa a /ingresar con un mensaje claro cuando el servidor revoca la sesión", async () => {
  sesionRevocada = true;
  renderRoute("/perfil", true);

  expect(await screen.findByRole("heading", { name: "Bienvenido de nuevo" })).toBeVisible();
  expect(await screen.findByText(/Tu sesión ya no está activa/i)).toBeVisible();
  expect(localStorage.getItem("transporte_token")).toBeNull();
  expect(localStorage.getItem("transporte_usuario")).toBeNull();
});

it("no confunde un ingreso fallido con una sesión revocada", async () => {
  renderRoute("/ingresar");

  fireEvent.change(await screen.findByLabelText("Correo electrónico"), {
    target: { value: "ana@example.com" },
  });
  fireEvent.change(screen.getByLabelText("Contraseña"), {
    target: { value: "Formulario123" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Ingresar" }));

  expect(await screen.findByText("Credenciales inválidas")).toBeVisible();
  expect(screen.queryByText(/Tu sesión ya no está activa/i)).not.toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Bienvenido de nuevo" })).toBeVisible();
  expect(requests("/api/usuarios/ingresar")).toHaveLength(1);
});

it("cierra la sesión actual contra el backend y vuelve a ingresar", async () => {
  renderRoute("/perfil", true);

  const sesionesRegion = await screen.findByRole("region", { name: "Sesiones activas" });
  fireEvent.click(within(sesionesRegion).getByRole("button", { name: "Cerrar sesión" }));

  expect(await screen.findByRole("heading", { name: "Bienvenido de nuevo" })).toBeVisible();
  expect(requests("/api/usuarios/salir")).toEqual([
    ["/api/usuarios/salir", expect.objectContaining({ method: "POST" })],
  ]);
  expect(localStorage.getItem("transporte_token")).toBeNull();
  expect(localStorage.getItem("transporte_usuario")).toBeNull();
});

it("limpia la sesión local aunque el backend falle al salir", async () => {
  respuestaSalir = () => response({ detail: "Fallo interno" }, 500);
  renderRoute("/perfil", true);

  const sesionesRegion = await screen.findByRole("region", { name: "Sesiones activas" });
  fireEvent.click(within(sesionesRegion).getByRole("button", { name: "Cerrar sesión" }));

  expect(await screen.findByRole("heading", { name: "Bienvenido de nuevo" })).toBeVisible();
  expect(requests("/api/usuarios/salir")).toHaveLength(1);
  expect(localStorage.getItem("transporte_token")).toBeNull();
});

it("lista las sesiones activas y cierra las demás", async () => {
  renderRoute("/perfil", true);

  const sesionesRegion = await screen.findByRole("region", { name: "Sesiones activas" });
  expect(await within(sesionesRegion).findByText("Esta sesión")).toBeVisible();
  expect(within(sesionesRegion).getAllByRole("listitem")).toHaveLength(2);
  expect(within(sesionesRegion).getAllByText(/Iniciada el/)).toHaveLength(2);

  fireEvent.click(
    within(sesionesRegion).getByRole("button", { name: "Cerrar las demás sesiones" }),
  );

  expect(await screen.findByText(/Se cerraron 1 sesión en otros dispositivos/i)).toBeVisible();
  expect(requests("/api/usuarios/sesiones/cerrar-otras")).toHaveLength(1);
  await waitFor(() =>
    expect(within(sesionesRegion).getAllByRole("listitem")).toHaveLength(1),
  );
});

it("deriva las estadísticas y el historial de los tiquetes", async () => {
  renderRoute("/perfil", true);

  const actividad = await screen.findByRole("region", { name: "Mi actividad" });
  expect(await within(actividad).findByText("Importe de tiquetes vigentes")).toBeVisible();
  expect(within(actividad).queryByText(/gasto neto/i)).not.toBeInTheDocument();
  expect(within(actividad).queryByText(/total invertido/i)).not.toBeInTheDocument();

  const stat = (label: string) => within(actividad).getByText(label).closest("div");
  // Viajes registrados: un viaje próximo (dos sillas) y uno anterior.
  expect(stat("Viajes registrados")).toHaveTextContent("2");
  // Importe de tiquetes vigentes: 45.000 + 45.000 + 60.000, nunca el cancelado.
  expect(stat("Importe de tiquetes vigentes")).toHaveTextContent(/150\.000/);
  expect(stat("Destino más frecuente")).toHaveTextContent("Pamplona");

  const proximos = within(actividad).getByText("Próximos viajes").closest("div")!;
  expect(within(proximos).getAllByRole("listitem")).toHaveLength(1);
  expect(within(proximos).getByText(/Sillas 01, 02/)).toBeVisible();

  const anteriores = within(actividad).getByText("Viajes anteriores").closest("div")!;
  expect(within(anteriores).getAllByRole("listitem")).toHaveLength(1);

  const cancelados = within(actividad).getByText("Viajes cancelados").closest("div")!;
  expect(within(cancelados).getAllByRole("listitem")).toHaveLength(1);
  expect(within(cancelados).getByText(/Cúcuta/)).toBeVisible();
});

it("cambia la contraseña desde el modal y avisa del cierre de las demás sesiones", async () => {
  renderRoute("/perfil", true);

  const seguridad = await screen.findByRole("region", { name: "Seguridad" });
  fireEvent.click(within(seguridad).getByRole("button", { name: "Cambiar contraseña" }));

  const dialogo = await screen.findByRole("dialog", { name: "Cambiar contraseña" });
  expect(within(dialogo).getByText(/las demás sesiones se cerrarán/i)).toBeVisible();
  fireEvent.change(within(dialogo).getByLabelText("Contraseña actual"), {
    target: { value: "Formulario123" },
  });
  fireEvent.change(within(dialogo).getByLabelText("Nueva contraseña"), {
    target: { value: "NuevaClave123" },
  });
  fireEvent.change(within(dialogo).getByLabelText("Confirmar nueva contraseña"), {
    target: { value: "NuevaClave123" },
  });
  fireEvent.click(within(dialogo).getByRole("button", { name: "Guardar contraseña" }));

  expect(await screen.findByText("Contraseña actualizada")).toBeVisible();
  expect(requests("/api/usuarios/cambiar-contrasena")).toEqual([
    [
      "/api/usuarios/cambiar-contrasena",
      expect.objectContaining({
        method: "POST",
        body: '{"password_actual":"Formulario123","password_nueva":"NuevaClave123"}',
      }),
    ],
  ]);
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

// --- Regresiones de la revisión independiente (caché compartida y 401 tardío)

it("guarda el perfil y las sesiones bajo la cuenta y vacía la caché al salir", async () => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  renderRouteCon(queryClient, "/perfil", true);

  const sesionesRegion = await screen.findByRole("region", { name: "Sesiones activas" });
  const claves = queryClient.getQueryCache().getAll().map((entrada) => entrada.queryKey);
  // La caché de una cuenta no puede quedar bajo una clave compartida entre cuentas.
  expect(claves).toContainEqual(["perfil", usuario.id_usuario]);
  expect(claves).toContainEqual(["sesiones", usuario.id_usuario]);
  expect(claves).not.toContainEqual(["perfil"]);
  expect(claves).not.toContainEqual(["sesiones"]);

  fireEvent.click(within(sesionesRegion).getByRole("button", { name: "Cerrar sesión" }));
  await screen.findByRole("heading", { name: "Bienvenido de nuevo" });

  // Ni la clave del perfil ni los datos de la cuenta anterior sobreviven a la salida.
  const restos = queryClient
    .getQueryCache()
    .getAll()
    .filter((entrada) => JSON.stringify(entrada.state.data ?? "").includes(usuario.correo));
  expect(restos).toEqual([]);
  expect(queryClient.getQueryCache().getAll().map((entrada) => entrada.queryKey))
    .not.toContainEqual(["perfil", usuario.id_usuario]);
});

it("un 401 que llega tarde no cierra la sesión que se abrió después", async () => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });

  function SinContenido() {
    return null;
  }

  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <AuthProvider>
          <SinContenido />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  // La petición viaja con la sesión anterior...
  localStorage.setItem("transporte_token", "token-anterior");
  localStorage.setItem("transporte_usuario", JSON.stringify(usuario));
  let responder!: (respuesta: Response) => void;
  fetchMock.mockImplementationOnce(
    () => new Promise<Response>((listo) => {
      responder = listo;
    }),
  );
  const enVuelo = api.me();

  // ...y la persona vuelve a ingresar antes de que llegue su respuesta.
  localStorage.setItem("transporte_token", "token-nuevo");
  responder(response({ detail: "Sesión inválida o vencida", code: "no_autenticado" }, 401));
  await expect(enVuelo).rejects.toThrow();

  expect(localStorage.getItem("transporte_token")).toBe("token-nuevo");
  expect(localStorage.getItem("transporte_usuario")).not.toBeNull();
});

it("cierra la sesión local sin esperar la respuesta del backend", async () => {
  // El backend nunca responde: aun así la sesión local debe quedar cerrada.
  respuestaSalir = () => new Promise<Response>(() => {});
  renderRoute("/perfil", true);

  const sesionesRegion = await screen.findByRole("region", { name: "Sesiones activas" });
  fireEvent.click(within(sesionesRegion).getByRole("button", { name: "Cerrar sesión" }));

  await waitFor(() => expect(localStorage.getItem("transporte_token")).toBeNull());
  expect(localStorage.getItem("transporte_usuario")).toBeNull();
  // El aviso al backend sí se envió, con el token capturado antes de limpiar.
  expect(requests("/api/usuarios/salir")).toHaveLength(1);
});

it("no revive la identidad anterior si la edición termina después de cambiar de cuenta", async () => {
  renderRoute("/perfil", true);

  const cuenta = await screen.findByRole("region", { name: "Cuenta" });
  fireEvent.click(within(cuenta).getByRole("button", { name: "Editar" }));
  fireEvent.change(within(cuenta).getByLabelText("Nombre"), {
    target: { value: "Ana María Prueba" },
  });

  // El PATCH queda en vuelo: la respuesta llega tarde, con otra cuenta abierta.
  let responder!: (respuesta: Response) => void;
  fetchMock.mockImplementationOnce(
    () => new Promise<Response>((listo) => {
      responder = listo;
    }),
  );
  fireEvent.click(within(cuenta).getByRole("button", { name: "Guardar" }));

  const otra = { ...usuario, id_usuario: 99, nombre: "Otra Persona", correo: "otra@example.com" };
  localStorage.setItem("transporte_token", "token-de-otra-cuenta");
  localStorage.setItem("transporte_usuario", JSON.stringify(otra));

  // La mutación dispara el fetch en el siguiente tick.
  await waitFor(() => expect(responder).toBeDefined());
  responder(response({ ...usuario, nombre: "Ana María Prueba" }));

  expect(await screen.findByText("Nombre actualizado.")).toBeVisible();
  // La respuesta de la cuenta anterior no puede sobrescribir la sesión vigente.
  expect(JSON.parse(localStorage.getItem("transporte_usuario") ?? "null")).toEqual(otra);
  expect(localStorage.getItem("transporte_token")).toBe("token-de-otra-cuenta");
});

it("muestra el bloqueo por intentos cuando el servidor lo impone", async () => {
  const detalle =
    "Demasiados intentos con la contraseña actual. Espera 15 minutos o restablece " +
    "el acceso desde «Olvidé mi contraseña».";
  respuestaCambio = () => response({ detail: detalle, code: "cambio_contrasena_bloqueado" }, 423);
  renderRoute("/perfil", true);

  const seguridad = await screen.findByRole("region", { name: "Seguridad" });
  fireEvent.click(within(seguridad).getByRole("button", { name: "Cambiar contraseña" }));
  const dialogo = await screen.findByRole("dialog", { name: "Cambiar contraseña" });
  fireEvent.change(within(dialogo).getByLabelText("Contraseña actual"), {
    target: { value: "Formulario123" },
  });
  fireEvent.change(within(dialogo).getByLabelText("Nueva contraseña"), {
    target: { value: "NuevaClave123" },
  });
  fireEvent.change(within(dialogo).getByLabelText("Confirmar nueva contraseña"), {
    target: { value: "NuevaClave123" },
  });
  fireEvent.click(within(dialogo).getByRole("button", { name: "Guardar contraseña" }));

  // El 423 no expulsa la sesión: sólo explica el límite dentro del diálogo.
  expect(await within(dialogo).findByRole("alert")).toHaveTextContent(detalle);
  expect(screen.queryByRole("heading", { name: "Bienvenido de nuevo" })).not.toBeInTheDocument();
  expect(localStorage.getItem("transporte_token")).toBe("token-de-prueba");
});
