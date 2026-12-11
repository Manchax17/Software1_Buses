"""Aplicación ASGI y registro de routers del sistema de transporte."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from asistente import local_enabled
from cancelaciones.router import router as cancelaciones_router
from compartido.config import settings
from compartido.database import dispose_engine
from compartido.exceptions import register_exception_handlers
from compartido.router import router as compartido_router
from compartido.scheduler import start_scheduler, stop_scheduler
from despacho.router import admin_router as despacho_admin_router
from despacho.router import router as despacho_router
from pagos.router import router as pagos_router
from pagos.wompi_api import admin_router as wompi_admin_router
from pagos.wompi_api import router as wompi_router
from usuarios.router import router as usuarios_router
from ventas.router import router as ventas_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()
        await dispose_engine()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description=(
        "API del sistema web de transporte intermunicipal de pasajeros. "
        "Entrega de scaffolding: los contratos y la persistencia están "
        "conectados; las integraciones pendientes se documentan en el README."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)

app.include_router(compartido_router, prefix=settings.api_prefix)
app.include_router(usuarios_router, prefix=settings.api_prefix)
app.include_router(despacho_router, prefix=settings.api_prefix)
app.include_router(despacho_admin_router, prefix=settings.api_prefix)
app.include_router(ventas_router, prefix=settings.api_prefix)
app.include_router(pagos_router, prefix=settings.api_prefix)
app.include_router(wompi_router, prefix=settings.api_prefix)
app.include_router(wompi_admin_router, prefix=settings.api_prefix)
app.include_router(cancelaciones_router, prefix=settings.api_prefix)

if local_enabled(settings.environment):
    from asistente.router import router as asistente_router

    from asistente.harness.router import router as harness_router
    from asistente.voz.router import router as voice_router

    app.include_router(asistente_router, prefix=settings.api_prefix)
    app.include_router(harness_router, prefix=settings.api_prefix)
    app.include_router(voice_router, prefix=settings.api_prefix)


@app.get("/", tags=["raíz"], summary="Metadatos de la API")
async def root() -> dict[str, str]:
    return {
        "aplicacion": settings.app_name,
        "version": "0.1.0",
        "documentacion": "/docs",
        "openapi": "/openapi.json",
        "api": settings.api_prefix,
        "salud": f"{settings.api_prefix}/salud",
    }
