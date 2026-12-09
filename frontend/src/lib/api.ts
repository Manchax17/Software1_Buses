import type {
  AbandonoCompra,
  Bus,
  Cancelacion,
  Ciudad,
  Compra,
  CompraPendiente,
  Conductor,
  Cotizacion,
  EstadoViaje,
  GoogleChallenge,
  IncidenciaFinanciera,
  MetodoPago,
  Pago,
  Ruta,
  Sesion,
  SesionesCerradas,
  Tiquete,
  TokenResponse,
  Usuario,
  Viaje,
  ViajeDetalle,
  WompiConciliacion,
  WompiEstado,
  WompiInicio,
} from "./types";

const API_URL = (import.meta.env.VITE_API_URL ?? "/api").replace(/\/$/, "");
const TOKEN_KEY = "transporte_token";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null;

  constructor(status: number, detail: string, code: string | null = null) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export function isPendingFeature(error: unknown): boolean {
  return error instanceof ApiError && error.status === 501;
}

// Wompi se habilita por construcción: el contrato del backend todavía no expone
// un endpoint de configuración, así que la interfaz solo se muestra con el flag.
export function wompiConfiguracion(): { habilitado: boolean } {
  const env = import.meta.env as unknown as Record<string, string | undefined>;
  return { habilitado: env.VITE_WOMPI_ENABLED === "true" };
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

type RequestOptions = {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  auth?: boolean;
  // Token explícito cuando la sesión local ya se cerró y sólo queda avisar al
  // backend (salir): no se lee del almacenamiento porque ya está limpio.
  token?: string;
};

// Una sesión revocada o vencida llega como 401 con code "no_autenticado" en
// cualquier recurso protegido. `auth.tsx` registra aquí su manejo central para
// no repetirlo en cada pantalla.
let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

function formatDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === "object" && item !== null && "msg" in item) {
          return String((item as { msg: unknown }).msg);
        }
        return String(item);
      })
      .join(" ");
  }
  return "La solicitud no pudo completarse";
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const token = options.token ?? (options.auth ? getStoredToken() : null);
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${API_URL}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    const payload = data as { detail?: unknown; message?: unknown; code?: string } | null;
    // Sólo las peticiones autenticadas con token pueden perder su sesión, y el
    // contrato del backend marca la revocación con `no_autenticado`. El 401 de
    // un inicio de sesión fallido (auth: false) nunca entra aquí. Además, el
    // token que produjo el 401 debe seguir siendo el vigente: una respuesta
    // tardía de una sesión anterior no puede cerrar un ingreso recién hecho.
    if (
      response.status === 401
      && options.auth
      && token
      && payload?.code === "no_autenticado"
      && token === getStoredToken()
    ) {
      unauthorizedHandler?.();
    }
    throw new ApiError(
      response.status,
      response.status === 501
        ? "Esta función aún no está disponible. Puedes seguir usando las demás opciones e intentarlo más tarde."
        : payload ? formatDetail(payload.detail ?? payload.message) : "La solicitud no pudo completarse",
      payload?.code ?? null,
    );
  }

  return data as T;
}

// The challenge cookie and credential exchange must stay on the frontend's origin.
function requestGoogle(path: "desafio" | "ingresar", options: RequestInit) {
  return fetch(`/api/usuarios/google/${path}`, {
    ...options,
    cache: "no-store",
    credentials: "same-origin",
    mode: "same-origin",
    redirect: "error",
  });
}

function queryString(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") {
      search.set(key, String(value));
    }
  }
  const result = search.toString();
  return result ? `?${result}` : "";
}

export const api = {
  // Salud y catálogo público
  health: () =>
    request<{ estado: string; base_datos: string; entorno: string }>("/salud"),

  getCiudades: () => request<Ciudad[]>("/ciudades"),
  getRutas: async () => {
    const rutas = await request<unknown>("/rutas");
    if (!Array.isArray(rutas)) {
      throw new ApiError(502, "La API devolvió una respuesta inesperada para las rutas");
    }
    return rutas as Ruta[];
  },
  getBuses: () => request<Bus[]>("/buses"),
  getConductores: () => request<Conductor[]>("/conductores"),

  getViajes: (params: { origen?: string; destino?: string; fecha?: string }) =>
    request<Viaje[]>(`/viajes${queryString(params)}`),
  getViaje: (id: number) => request<ViajeDetalle>(`/viajes/${id}`),

  // Autenticación
  login: (correo: string, password: string) =>
    request<TokenResponse>("/usuarios/ingresar", {
      method: "POST",
      body: { correo, password },
    }),
  googleChallenge: async (signal: AbortSignal): Promise<GoogleChallenge | null> => {
    const response = await requestGoogle("desafio", { method: "GET", signal });
    if (response.status === 503) return null;
    if (!response.ok) throw new ApiError(response.status, "No se pudo obtener el desafío de Google");
    const challenge: GoogleChallenge = await response.json();
    if (typeof challenge?.client_id !== "string" || !challenge.client_id.trim() ||
        typeof challenge.nonce !== "string" || !challenge.nonce.trim()) {
      throw new ApiError(502, "Desafío de Google no válido");
    }
    return challenge;
  },
  googleLogin: async (credential: string, signal: AbortSignal): Promise<TokenResponse> => {
    const response = await requestGoogle("ingresar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ credential }),
      signal,
    });
    if (!response.ok) throw new ApiError(response.status, "No fue posible iniciar sesión con Google");
    const session: TokenResponse = await response.json();
    if (typeof session?.access_token !== "string" || !session.access_token || !session.usuario) {
      throw new ApiError(502, "Sesión de Google no válida");
    }
    return session;
  },
  register: (data: {
    nombre: string;
    correo: string;
    password: string;
  }) =>
    request<Usuario>("/usuarios/registro", { method: "POST", body: data }),
  me: () => request<Usuario>("/usuarios/yo", { auth: true }),
  updateMe: (data: { nombre: string }) =>
    request<Usuario>("/usuarios/yo", { method: "PATCH", body: data, auth: true }),
  changePassword: (actual: string, nueva: string) =>
    request<{ detail: string }>("/usuarios/cambiar-contrasena", {
      method: "POST",
      body: { password_actual: actual, password_nueva: nueva },
      auth: true,
    }),
  getSesiones: () => request<Sesion[]>("/usuarios/sesiones", { auth: true }),
  cerrarOtrasSesiones: () =>
    request<SesionesCerradas>("/usuarios/sesiones/cerrar-otras", {
      method: "POST",
      auth: true,
    }),
  logout: (token?: string) =>
    request<{ detail: string }>("/usuarios/salir", {
      method: "POST",
      auth: true,
      token,
    }),
  recover: (correo: string) =>
    request<{ detail: string }>("/usuarios/recuperar", {
      method: "POST",
      body: { correo },
    }),
  resetPassword: (token: string, password: string) =>
    request<{ detail: string }>("/usuarios/restablecer", {
      method: "POST",
      body: { token, password },
    }),

  // Ventas
  createCompra: (data: {
    id_viaje: number;
    pasajeros: { nombre: string; documento: string; id_silla: number }[];
  }) => request<Compra>("/compras", { method: "POST", body: data, auth: true }),
  // El backend responde 200 con la compra activa o con JSON null cuando no hay
  // ninguna; nunca 404. Cualquier otra forma es una respuesta no válida.
  getCompraPendiente: async (): Promise<CompraPendiente | null> => {
    const compra = await request<unknown>("/compras/pendiente", { auth: true });
    if (compra === null || compra === undefined) return null;
    if (typeof compra !== "object" || Array.isArray(compra)) {
      throw new ApiError(502, "La API devolvió una compra pendiente no válida");
    }
    return compra as CompraPendiente;
  },
  abandonarCompra: (idCompra: number) =>
    request<AbandonoCompra>(`/compras/${idCompra}/abandonar`, {
      method: "POST",
      auth: true,
    }),
  getMisTiquetes: () => request<Tiquete[]>("/mis-tiquetes", { auth: true }),

  // Pagos simulados
  payTarjeta: (data: {
    id_compra: number;
    token_tarjeta: string;
    ultimos4: string;
    franquicia: string;
  }) =>
    request<Pago>("/pagos/simulado", {
      method: "POST",
      auth: true,
      body: {
        id_compra: data.id_compra,
        metodo: "TARJETA" satisfies MetodoPago,
        tarjeta: {
          token_tarjeta: data.token_tarjeta,
          ultimos4: data.ultimos4,
          franquicia: data.franquicia,
        },
      },
    }),
  payPse: (data: {
    id_compra: number;
    banco: string;
    referencia_pse: string;
  }) =>
    request<Pago>("/pagos/simulado", {
      method: "POST",
      auth: true,
      body: {
        id_compra: data.id_compra,
        metodo: "PSE" satisfies MetodoPago,
        pse: {
          banco: data.banco,
          referencia_pse: data.referencia_pse,
        },
      },
    }),

  // Pagos con Wompi (Sandbox)
  iniciarPagoWompi: (idCompra: number) =>
    request<WompiInicio>("/pagos/wompi/iniciar", {
      method: "POST",
      auth: true,
      body: { id_compra: idCompra },
    }),
  getEstadoPagoWompi: (idCompra: number) =>
    request<WompiEstado>(`/pagos/wompi/estado/${idCompra}`, { auth: true }),

  // Cancelaciones
  getCotizacion: (tiqueteId: number) =>
    request<Cotizacion>(`/cancelaciones/cotizacion/${tiqueteId}`, {
      auth: true,
    }),
  cancelarTiquete: (tiqueteId: number) =>
    request<Cancelacion>(`/cancelaciones/${tiqueteId}`, {
      method: "POST",
      auth: true,
    }),

  // Administración
  adminGetViajes: () => request<Viaje[]>("/admin/viajes", { auth: true }),
  adminGetIncidenciasFinancieras: () =>
    request<IncidenciaFinanciera[]>("/admin/incidencias-financieras", { auth: true }),
  conciliarWompi: (idExterno: string) =>
    request<WompiConciliacion>("/admin/wompi/conciliar", {
      method: "POST",
      auth: true,
      body: { id_externo: idExterno },
    }),
  adminCreateCiudad: (data: { nombre: string }) =>
    request<Ciudad>("/admin/ciudades", {
      method: "POST",
      body: data,
      auth: true,
    }),
  adminCreateRuta: (data: {
    id_origen: number;
    id_destino: number;
    distancia_km: string;
    duracion_estimada_min: number;
    tarifa_base: string;
  }) => request<Ruta>("/admin/rutas", { method: "POST", body: data, auth: true }),
  adminCreateBus: (data: {
    placa: string;
    capacidad: number;
  }) => request<Bus>("/admin/buses", { method: "POST", body: data, auth: true }),
  adminCreateConductor: (data: {
    documento: string;
    nombre: string;
    licencia: string;
  }) =>
    request<Conductor>("/admin/conductores", {
      method: "POST",
      body: data,
      auth: true,
    }),
  adminCreateViaje: (data: {
    id_ruta: number;
    id_bus: number;
    id_conductor: number;
    fecha_hora_salida: string;
    fecha_hora_llegada: string;
  }) =>
    request<ViajeDetalle>("/admin/viajes", {
      method: "POST",
      body: data,
      auth: true,
    }),
  adminUpdateViajeEstado: (viajeId: number, estado: EstadoViaje) =>
    request<Viaje>(`/admin/viajes/${viajeId}/estado`, {
      method: "PATCH",
      body: { estado },
      auth: true,
    }),
};
