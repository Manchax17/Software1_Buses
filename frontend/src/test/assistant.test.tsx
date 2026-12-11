import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import { AssistantPage } from "../pages/AssistantPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it("sends a labeled consultation and links to a returned trip", async () => {
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({
    mensaje: "Salidas consultadas.", viajes: [{ id_viaje: 19, origen: "Pamplona", destino: "Cúcuta",
      fecha_hora_salida: "2027-01-12T14:00:00Z", tarifa_base: "20000.00", sillas_disponibles: 3 }],
  })));
  vi.stubGlobal("fetch", fetch);
  render(<MemoryRouter><AssistantPage /></MemoryRouter>);
  fireEvent.change(screen.getByRole("textbox", { name: "Tu consulta" }), { target: { value: "Busco viajes de Pamplona a Cúcuta" } });
  fireEvent.submit(screen.getByRole("form", { name: "Consultar al asistente" }));
  expect(await within(screen.getByRole("log")).findByRole("link", { name: /ver viaje/i })).toHaveAttribute("href", "/viajes/19");
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ consulta: "Busco viajes de Pamplona a Cúcuta", historial: [] });
});

it("preserves input and the manual route when inference fails", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 503 })));
  render(<MemoryRouter><AssistantPage /></MemoryRouter>);
  const input = screen.getByRole("textbox", { name: "Tu consulta" });
  fireEvent.change(input, { target: { value: "Horarios para mañana" } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar consulta" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("El asistente no está disponible");
  expect(input).toHaveValue("Horarios para mañana");
  expect(screen.getByRole("link", { name: "Buscar viajes sin el asistente" })).toHaveAttribute("href", "/viajes");
  expect(screen.queryByRole("checkbox", { name: "Mostrar diagnóstico local" })).not.toBeInTheDocument();
});

function send(text: string) {
  fireEvent.change(screen.getByRole("textbox", { name: "Tu consulta" }), { target: { value: text } });
  fireEvent.submit(screen.getByRole("form", { name: "Consultar al asistente" }));
}

it("resets the conversation and discards a response from the previous turn", async () => {
  let finish!: (response: Response) => void;
  const fetch = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ tipo: "viajes", mensaje: "Primera respuesta", viajes: [] })))
    .mockImplementationOnce(() => new Promise<Response>(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(new Response(JSON.stringify({ tipo: "viajes", mensaje: "Respuesta nueva", viajes: [] })));
  vi.stubGlobal("fetch", fetch);
  render(<MemoryRouter><AssistantPage /></MemoryRouter>);
  send("Pamplona a Cúcuta");
  await screen.findByText(/Primera respuesta/);
  send("¿Para mañana?");
  expect(JSON.parse(fetch.mock.calls[1][1].body).historial).toEqual(["Pamplona a Cúcuta"]);
  fireEvent.click(screen.getByRole("button", { name: "Nueva conversación" }));
  expect(fetch.mock.calls[1][1].signal.aborted).toBe(true);
  expect(screen.getByRole("textbox", { name: "Tu consulta" })).toHaveValue("");
  expect(screen.queryByText(/Primera respuesta/)).not.toBeInTheDocument();
  await act(async () => finish(new Response(JSON.stringify({ mensaje: "Respuesta vieja", viajes: [] }))));
  expect(screen.queryByText(/Respuesta vieja/)).not.toBeInTheDocument();
  send("Bucaramanga a Pamplona");
  await screen.findByText(/Respuesta nueva/);
  expect(JSON.parse(fetch.mock.calls[2][1].body).historial).toEqual([]);
});

it("enables the diagnostic per request and shows only known safe metadata", async () => {
  vi.stubEnv("DEV", true);
  vi.stubEnv("VITE_ASISTENTE_IA_DIAGNOSTICO_LOCAL", "1");
  const fetch = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ tipo: "fuera_de_dominio", mensaje: "Consultá viajes.", viajes: [] })))
    .mockResolvedValueOnce(new Response(JSON.stringify({ detail: { mensaje: "No disponible.", diagnostico: {
      turnos_historial: 1, salida: "recibida", clasificacion: "MODEL_SECRET", campos_presentes: ["origen", "PRIVATE_FIELD"],
      validacion: "rechazada", motivo: "contrato", raw: "PRIVATE_TEXT",
    } } }), { status: 503 }));
  vi.stubGlobal("fetch", fetch);
  render(<MemoryRouter><AssistantPage /></MemoryRouter>);
  const toggle = screen.getByRole("checkbox", { name: "Mostrar diagnóstico local" });
  expect(toggle).not.toBeChecked();
  send("¿Cómo preparo un ajiaco?");
  expect(await screen.findByText("Fuera del dominio")).toBeInTheDocument();
  expect(JSON.parse(fetch.mock.calls[0][1].body)).not.toHaveProperty("diagnostico");
  fireEvent.click(toggle);
  send("¿Y mañana?");
  expect(await screen.findByText("Rechazada por contrato · Contrato de intención")).toBeInTheDocument();
  expect(JSON.parse(fetch.mock.calls[1][1].body).diagnostico).toBe(true);
  expect(screen.getByRole("alert")).toHaveTextContent("El asistente no está disponible");
  expect(screen.queryByText(/MODEL_SECRET|PRIVATE_FIELD|PRIVATE_TEXT/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Nueva conversación" }));
  expect(screen.queryByText("Rechazada por contrato · Contrato de intención")).not.toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("round-trips only structured state, projects safe stages, and resets stale state", async () => {
  vi.stubEnv("DEV", true);
  vi.stubEnv("VITE_ASISTENTE_IA_HARNESS_LOCAL", "1");
  vi.stubEnv("VITE_ASISTENTE_IA_DIAGNOSTICO_LOCAL", "1");
  const state = { intencion: "buscar_viajes", plan: { fecha: "2026-12-15" }, pendientes: {} };
  let finish!: (response: Response) => void;
  const fetch = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ tipo: "viajes", mensaje: "Primer turno", viajes: [], estado: state,
      diagnostico: { modelo: "qwen3:1.7b", transicion: "nueva", intencion_propuesta: "buscar_viajes", inferencias: 1,
        componentes_ms: { interpretacion: 32, RAW_STAGE: 5 }, herramientas: ["buscar_viajes", "SECRET_TOOL"],
        restricciones: { fecha: "reconocida", presupuesto: "sin_resolver", tarifa: "SECRET_VALUE" }, filtros: ["fecha"],
        validacion: "aceptada", resultados: 0 } })))
    .mockImplementationOnce(() => new Promise<Response>(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(new Response(JSON.stringify({ tipo: "aclaracion", mensaje: "Nuevo turno", viajes: [] })));
  vi.stubGlobal("fetch", fetch);
  render(<MemoryRouter><AssistantPage /></MemoryRouter>);
  fireEvent.click(screen.getByRole("checkbox", { name: "Mostrar diagnóstico local" }));
  send("Viajo el 15");
  expect(await screen.findByText("qwen3:1.7b · 1 inferencia(s)")).toBeInTheDocument();
  expect(screen.getByText("Interpretación: 32 ms")).toBeInTheDocument();
  expect(screen.queryByText(/SECRET_|RAW_STAGE/)).not.toBeInTheDocument();
  expect(fetch.mock.calls[0][0]).toBe("/api/asistente/harness/consulta");
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ consulta: "Viajo el 15", diagnostico: true });
  send("¿Y antes de las 10:00?");
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ consulta: "¿Y antes de las 10:00?", estado: state, diagnostico: true });
  fireEvent.click(screen.getByRole("button", { name: "Nueva conversación" }));
  await act(async () => finish(new Response(JSON.stringify({ mensaje: "Viejo", viajes: [], estado: state }))));
  expect(screen.queryByText(/Viejo/)).not.toBeInTheDocument();
  send("Viajes a Cúcuta");
  expect(await screen.findByText(/Nuevo turno/)).toBeInTheDocument();
  expect(JSON.parse(fetch.mock.calls[2][1].body)).toEqual({ consulta: "Viajes a Cúcuta", diagnostico: true });
});
