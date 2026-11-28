import { z } from "zod";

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
  signal?: AbortSignal;
  redirect?: "error";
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
  if (options.auth) {
    const token = getStoredToken();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }

  const response = await fetch(`${API_URL}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    ...(options.signal && { signal: options.signal }),
    ...(options.redirect && { redirect: options.redirect }),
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

const municipioSchema = z.object({
  id_ciudad: z.number().int().positive(),
  nombre: z.string().min(1),
  departamento: z.string().min(1),
  codigo_dane: z.string().regex(/^\d{5}$/).nullish(),
  latitud: z.number().min(-90).max(90).nullish(),
  longitud: z.number().min(-180).max(180).nullish(),
});

export type Municipio = z.infer<typeof municipioSchema>;

// Lista cerrada del contrato: un valor inesperado no se muestra en el perfil.
const seguridadSchema = z.object({
  algoritmo_cifrado: z.literal("AES-256-GCM").nullable(),
  algoritmo_hash: z.enum(["argon2id", "bcrypt"]).nullable(),
  algoritmo_firma_jwt: z.enum([
    "HS256", "HS384", "HS512", "RS256", "RS384", "RS512",
    "PS256", "PS384", "PS512", "ES256", "ES256K", "ES384", "ES512", "EdDSA",
  ]),
  huella_parcial: z.string().regex(/^[a-f0-9]{12}$/).nullable(),
});

export const api = {
  // Salud y catálogo público
  health: () =>
    request<{ estado: string; base_datos: string; entorno: string }>("/salud"),

  getCiudades: () => request<Ciudad[]>("/ciudades"),
  buscarMunicipios: async (
    params: { q?: string; departamento?: string; lat?: number; lon?: number },
    signal: AbortSignal,
  ) => {
    const result = z.array(municipioSchema).safeParse(
      await request<unknown>(`/v1/despacho/ciudades${queryString(params)}`, { signal }),
    );
    if (!result.success) {
      throw new ApiError(502, "El catálogo devolvió una respuesta inesperada");
    }
    return result.data;
  },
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
  loginGoogle: async (id_token: string, signal: AbortSignal) => {
    const session = await request<TokenResponse>("/v1/usuarios/auth/google", {
      method: "POST",
      body: { id_token },
      signal,
      redirect: "error", // A 307/308 would otherwise resend the credential.
    });
    if (typeof session?.access_token !== "string" || !session.access_token || typeof session.usuario?.nombre !== "string") {
      throw new ApiError(502, "No se recibió una sesión válida");
    }
    return session;
  },
  getSeguridadPerfil: async (signal: AbortSignal) => {
    const result = seguridadSchema.safeParse(
      await request<unknown>("/v1/usuarios/me/seguridad", { auth: true, signal }),
    );
    if (!result.success) {
      throw new ApiError(502, "No se recibieron metadatos de seguridad válidos");
    }
    return result.data;
  },
  register: (data: {
    nombre: string;
    correo: string;
    password: string;
    telefono?: string;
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
  adminCreateCiudad: (data: { nombre: string; departamento: string }) =>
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
    modelo?: string;
    capacidad: number;
    crear_sillas: boolean;
  }) => request<Bus>("/admin/buses", { method: "POST", body: data, auth: true }),
  adminCreateConductor: (data: {
    documento: string;
    nombre: string;
    licencia: string;
    telefono?: string;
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
    precio_pasaje: string;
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
