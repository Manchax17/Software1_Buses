import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import { AssistantPage } from "../pages/AssistantPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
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
});
