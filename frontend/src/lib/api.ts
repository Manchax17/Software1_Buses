import type {
  Bus,
  Cancelacion,
  Ciudad,
  Compra,
  Conductor,
  Cotizacion,
  EstadoViaje,
  MetodoPago,
  Pago,
  Ruta,
  Tiquete,
  TokenResponse,
  Usuario,
  Viaje,
  ViajeDetalle,
  SesionActiva,
  ManifiestoViaje,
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
};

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
  const token = options.auth ? getStoredToken() : null;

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
    if (response.status === 401 && options.auth && token) {
      setStoredToken(null);
      sessionStorage.setItem("transporte_sesion_expirada", "1");
      window.location.replace("/ingresar");
    }
    const payload = data as { detail?: unknown; message?: unknown; code?: string } | null;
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
  register: (data: {
    nombre: string;
    correo: string;
    password: string;
  }) =>
    request<Usuario>("/usuarios/registro", { method: "POST", body: data }),
  me: () => request<Usuario>("/usuarios/yo", { auth: true }),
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

    loginGoogle: (idToken: string) =>
    request<TokenResponse>("/usuarios/google", {
      method: "POST",
      body: { id_token: idToken },
    }),
  logout: () =>
    request<{ detail: string }>("/usuarios/salir", { method: "POST", auth: true }),
  updateMe: (data: { nombre: string }) =>
    request<Usuario>("/usuarios/yo", { method: "PATCH", body: data, auth: true }),

  changePassword: (passwordActual: string, passwordNueva: string) =>
    request<{ detail: string }>("/usuarios/cambiar-contrasena", {
      method: "POST",
      auth: true,
      body: { password_actual: passwordActual, password_nueva: passwordNueva },
    }),
  getSesiones: () => request<SesionActiva[]>("/usuarios/sesiones", { auth: true }),
  cerrarOtrasSesiones: () =>
    request<{ detail: string }>("/usuarios/sesiones/cerrar-otras", {
      method: "POST",
      auth: true,
    }),

  // Ventas
  createCompra: (data: {
    id_viaje: number;
    pasajeros: { nombre: string; documento: string; id_silla: number }[];
  }) => request<Compra>("/compras", { method: "POST", body: data, auth: true }),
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

  adminGetManifiesto: (viajeId: number) =>
  request<ManifiestoViaje>(
    `/admin/viajes/${viajeId}/pasajeros`,
    { auth: true }
  ),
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
