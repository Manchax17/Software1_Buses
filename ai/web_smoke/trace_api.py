"""Trace the model/validation boundary for the disposable, synthetic browser smoke."""

import importlib
import json
import os

import uvicorn


def main():
    if os.environ.get("ENVIRONMENT") != "local" or os.environ.get("ASISTENTE_IA_LOCAL") != "1":
        raise RuntimeError("The synthetic trace is restricted to the local smoke")
    router = importlib.import_module("asistente.router")
    original = router.interpret

    async def trace(consulta, historial, fecha_referencia):
        evidence = {"consulta": consulta, "historial": historial, "fecha_referencia": fecha_referencia}
        try:
            proposal = await original(consulta, historial, fecha_referencia)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(json.dumps(evidence | {"trace_error": type(error).__name__}, ensure_ascii=False), flush=True)
            raise
        try:
            router.validate_intent(proposal)
        except ValueError as error:
            evidence["contract_error"] = str(error)
        print(json.dumps(evidence | {"model_intent": proposal}, ensure_ascii=False), flush=True)
        return proposal

    router.interpret = trace
    uvicorn.run("main:app", host="127.0.0.1", port=int(os.environ["API_PORT"]), access_log=True)


if __name__ == "__main__":
    main()
