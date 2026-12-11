import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { HomePage } from "../pages/HomePage";

const settings = vi.hoisted(() => ({ assistant: false }));
vi.mock("../lib/assistant", () => ({ get assistantEnabled() { return settings.assistant; } }));
vi.mock("../lib/api", () => ({ api: { getRutas: async () => [] }, isPendingFeature: () => false }));

it.each([true, false])("Inicio respeta la disponibilidad local del asistente (%s)", enabled => {
  settings.assistant = enabled;
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><HomePage /></MemoryRouter></QueryClientProvider>);
  const entry = screen.queryByRole("link", { name: "Usar el asistente de viajes" });
  if (enabled) expect(entry).toHaveAttribute("href", "/asistente");
  else expect(entry).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Buscar viajes" })).toBeEnabled();
});
