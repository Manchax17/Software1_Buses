import { afterEach, expect, it, vi } from "vitest";

import { api } from "../lib/api";

afterEach(() => vi.unstubAllGlobals());

it("rechaza respuestas de rutas que no son una lista", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
    ok: true,
    text: async () => JSON.stringify({ mensaje: "Otra aplicación" }),
  }));

  await expect(api.getRutas()).rejects.toThrow("respuesta inesperada");
});
