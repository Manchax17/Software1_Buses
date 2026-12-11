import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { AssistantPage } from "../pages/AssistantPage";

class Recorder extends EventTarget {
  static isTypeSupported() { return true; }
  state = "inactive";
  start() { this.state = "recording"; }
  stop() {
    this.state = "inactive";
    this.dispatchEvent(Object.assign(new Event("dataavailable"), { data: new Blob(["audio"]) }));
    queueMicrotask(() => this.dispatchEvent(new Event("stop")));
  }
}

afterEach(() => { cleanup(); vi.unstubAllEnvs(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it("keeps voice opt-in, populates an editable draft, and searches only on explicit submit", async () => {
  vi.stubEnv("DEV", true);
  vi.stubEnv("VITE_ASISTENTE_IA_HARNESS_LOCAL", "1");
  vi.stubEnv("VITE_ASISTENTE_IA_VOZ_LOCAL", "1");
  const stop = vi.fn();
  const original = new URL("http://127.0.0.1").constructor;
  vi.stubGlobal("URL", Object.assign(original, { createObjectURL: vi.fn(() => "blob:ephemeral"), revokeObjectURL: vi.fn() }));
  vi.stubGlobal("MediaRecorder", Recorder);
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: vi.fn().mockResolvedValue({getTracks:()=>[{stop}]}) } });
  vi.spyOn(HTMLMediaElement.prototype,"pause").mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype,"load").mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype,"play").mockResolvedValue(undefined);
  const requests = vi.fn(async (url: string) => {
    if (url.endsWith("/estado")) return Response.json({ disponible: true, stt: "small", tts: "es_MX-ald-medium" });
    if (url.endsWith("/transcribir")) return Response.json({ texto: "Viajes mañana", modelo: "small", ms: 11, carga_ms: 0, duracion_s: 1 });
    if (url.endsWith("/sintetizar")) return new Response("audio",{headers:{"Content-Type":"audio/wav","X-Voice-Model":"es_MX-ald-medium","X-Voice-Ms":"33"}});
    return Response.json({ mensaje: "Busqué salidas", tipo: "viajes", viajes: [], voz_token: "opaque" });
  });
  vi.stubGlobal("fetch", requests);
  render(<MemoryRouter><AssistantPage /></MemoryRouter>);
  expect(await screen.findByRole("button", { name: "Grabar consulta" })).toBeEnabled();
  expect(screen.getByRole("checkbox",{name:"Leer automáticamente las respuestas"})).not.toBeChecked();
  fireEvent.click(screen.getByRole("button",{name:"Grabar consulta"}));
  fireEvent.click(await screen.findByRole("button",{name:"Detener grabación"}));
  fireEvent.click(await screen.findByRole("button",{name:"Transcribir grabación"}));
  const input=screen.getByRole("textbox",{name:"Tu consulta"});
  await waitFor(() => expect(input).toHaveValue("Viajes mañana"));
  expect(stop).toHaveBeenCalled();
  expect(requests.mock.calls.map(([url])=>url)).toEqual(["/api/asistente/voz/estado","/api/asistente/voz/transcribir"]);
  fireEvent.change(input,{target:{value:"Busco viajes para el jueves"}});
  fireEvent.click(screen.getByRole("button",{name:"Enviar consulta"}));
  expect(await screen.findByText(/Busqué salidas/)).toBeInTheDocument();
  const search=requests.mock.calls.find(([url])=>url.endsWith("/harness/consulta")) as unknown as [string,RequestInit];
  expect(JSON.parse(search[1].body as string).consulta).toBe("Busco viajes para el jueves");
  expect(requests.mock.calls.some(([url])=>url.endsWith("/sintetizar"))).toBe(false);
  fireEvent.click(screen.getByRole("button",{name:"Escuchar respuesta"}));
  await waitFor(() => expect(requests.mock.calls.some(([url])=>url.endsWith("/sintetizar"))).toBe(true));
  fireEvent.click(screen.getByRole("button",{name:"Nueva conversación"}));
  expect(input).toHaveValue("");
});
