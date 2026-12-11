import { structuredAssistant } from "./assistant";

export const voiceEnabled = () => structuredAssistant() && import.meta.env.VITE_ASISTENTE_IA_VOZ_LOCAL === "1";
export const AUDIO_MIME = "audio/webm;codecs=opus";
export const AUDIO_BYTES = 4 * 1024 * 1024;
const api = () => (import.meta.env.VITE_API_URL ?? "/api").replace(/\/$/, "") + "/asistente/voz";

export async function voiceReady(signal: AbortSignal): Promise<boolean> {
  const reply = await fetch(`${api()}/estado`, { signal, cache: "no-store" });
  return reply.ok && (await reply.json()).disponible === true;
}

async function post(path: string, body: BodyInit, mime: string, signal: AbortSignal) {
  const reply = await fetch(`${api()}/${path}`, { method:"POST", headers:{"Content-Type":mime}, body,
    cache:"no-store", signal:AbortSignal.any([signal, AbortSignal.timeout(32000)]) });
  if (!reply.ok) {
    const data = await reply.json().catch(() => null);
    throw new Error(typeof data?.detail === "string" ? data.detail : "No se pudo procesar la voz local.");
  }
  return reply;
}

export async function transcribeAudio(audio: Blob, signal: AbortSignal) {
  const r = await post("transcribir", audio, AUDIO_MIME, signal);
  const d = await r.json();
  if (typeof d.texto !== "string" || d.texto.length > 500 || !["base","small"].includes(d.modelo)
      || !Number.isInteger(d.ms) || d.ms < 0 || d.ms > 60000) throw new Error("No llegó una transcripción utilizable.");
  return { text: d.texto as string, model: d.modelo as string, ms: d.ms as number };
}

export async function spokenAudio(token: string, signal: AbortSignal) {
  const r = await post("sintetizar", JSON.stringify({ token }), "application/json", signal);
  const model = r.headers.get("X-Voice-Model") ?? "";
  const ms = Number(r.headers.get("X-Voice-Ms"));
  if (r.headers.get("Content-Type") !== "audio/wav" || !["es_MX-ald-medium","es_ES-davefx-medium"].includes(model)
      || !Number.isInteger(ms) || ms < 0 || ms > 60000) throw new Error("No llegó una respuesta de audio utilizable.");
  return { blob: await r.blob(), model, ms };
}
