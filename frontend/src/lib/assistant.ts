export const assistantEnabled = import.meta.env.VITE_ASISTENTE_IA_LOCAL === "1";

interface AssistantTrip {
  id_viaje: number;
  origen: string;
  destino: string;
  fecha_hora_salida: string;
  tarifa_base: string;
  sillas_disponibles: number;
}

export interface AssistantResponse {
  mensaje: string;
  viajes: AssistantTrip[];
}

export async function consultAssistant(consulta: string, historial: string[]): Promise<AssistantResponse> {
  const api = (import.meta.env.VITE_API_URL ?? "/api").replace(/\/$/, "");
  const response = await fetch(`${api}/asistente/consulta`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ consulta, historial }),
    signal: AbortSignal.timeout(16000),
  });
  if (!response.ok) throw new Error("No se pudo consultar el asistente");
  return response.json();
}
