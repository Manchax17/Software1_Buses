export const assistantEnabled = import.meta.env.VITE_ASISTENTE_IA_LOCAL === "1";
export const structuredAssistant = () => import.meta.env.DEV && import.meta.env.VITE_ASISTENTE_IA_HARNESS_LOCAL === "1";
export type AssistantState = Record<string, unknown>; // Opaque to the page; validated by the API.

interface AssistantTrip {
  id_viaje: number;
  origen: string;
  destino: string;
  fecha_hora_salida: string;
  tarifa_base: string;
  sillas_disponibles: number;
}

export interface AssistantDiagnostic {
  turnos_historial: number;
  salida: "no_aplica" | "no_disponible" | "recibida" | "json_invalido";
  clasificacion?: string;
  campos_presentes: string[];
  validacion: "no_aplica" | "rechazada" | "aceptada";
  motivo?: "conexion_ollama" | "parseo" | "contrato" | "ruta_invalida" | "base_datos";
  normalizacion?: "aclaracion_de_ruta";
  consulta_bd?: { origen_presente: boolean; destino_presente: boolean; fecha: string | null };
  filtros_memoria?: { desde: string | null; hasta: string | null; pasajeros_minimos: number | null; tarifa_maxima_cop: number | null };
  candidatos?: number;
  resultados?: number;
}

export interface StructuredDiagnostic {
  modelo?: string;
  intencion_propuesta?: string;
  inferencias?: number;
  componentes_ms: Record<string, number>;
  herramientas?: string[];
  restricciones?: Record<string, string>;
  filtros?: string[];
  transicion?: string;
  validacion?: string;
  motivo?: string;
  candidatos?: number;
  resultados?: number;
}
export type AssistantTrace = AssistantDiagnostic | StructuredDiagnostic;

export interface AssistantResponse {
  tipo?: "viajes" | "politica" | "aclaracion" | "fuera_de_dominio" | "no_autorizada";
  mensaje: string;
  viajes: AssistantTrip[];
  diagnostico?: AssistantTrace;
  estado?: AssistantState | null;
  voz_token?: string;
}

export class AssistantTechnicalError extends Error {
  constructor(readonly diagnostico?: AssistantTrace, readonly vozToken?: string) {
    super("No se pudo consultar el asistente");
  }
}

export async function consultAssistant(consulta: string, historial: string[], options: {
  signal?: AbortSignal; diagnostico?: boolean; estado?: AssistantState | null;
} = {}): Promise<AssistantResponse> {
  const api = (import.meta.env.VITE_API_URL ?? "/api").replace(/\/$/, "");
  const timeout = AbortSignal.timeout(16000);
  const structured = structuredAssistant();
  const context = structured ? (options.estado ? { estado: options.estado } : {}) : { historial };
  const response = await fetch(`${api}/asistente${structured ? "/harness" : ""}/consulta`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ consulta, ...context, ...(options.diagnostico ? { diagnostico: true } : {}) }),
    signal: options.signal ? AbortSignal.any([options.signal, timeout]) : timeout,
  });
  if (!response.ok) {
    let diagnostico: AssistantTrace | undefined;
    let vozToken: string | undefined;
    if ((options.diagnostico || structured) && response.status === 503) {
      const body = await response.json().catch(() => null);
      if (options.diagnostico) diagnostico = body?.detail?.diagnostico;
      if (structured && typeof body?.detail?.voz_token === "string") vozToken = body.detail.voz_token;
    }
    throw new AssistantTechnicalError(diagnostico, vozToken);
  }
  return response.json();
}
