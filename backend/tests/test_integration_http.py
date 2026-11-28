"""Prueba de integración del flujo HTTP completo sobre PostgreSQL 18 real."""

import asyncio
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from compartido.database import get_session
from compartido.security import hash_password
from helpers import PostgresContainer, run_alembic
from main import app
from ventas.models import ReservaSilla


async def _flujo_http(async_url: str) -> None:
    engine = create_async_engine(async_url, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            admin_login = await client.post(
                "/api/usuarios/ingresar",
                json={
                    "correo": "admin.e2e@example.com",
                    "password": "Admin123*",
                },
            )
            assert admin_login.status_code == 200, admin_login.text
            admin_headers = {
                "Authorization": f"Bearer {admin_login.json()['access_token']}"
            }

            origen = await client.post(
                "/api/admin/ciudades",
                json={"nombre": "Origen E2E", "departamento": "Santander"},
                headers=admin_headers,
            )
            destino = await client.post(
                "/api/admin/ciudades",
                json={"nombre": "Destino E2E", "departamento": "Santander"},
                headers=admin_headers,
            )
            assert origen.status_code == 201, origen.text
            assert destino.status_code == 201, destino.text

            ruta = await client.post(
                "/api/admin/rutas",
                json={
                    "id_origen": origen.json()["id_ciudad"],
                    "id_destino": destino.json()["id_ciudad"],
                    "distancia_km": "120.00",
                    "duracion_estimada_min": 180,
                    "tarifa_base": "50000.00",
                },
                headers=admin_headers,
            )
            assert ruta.status_code == 201, ruta.text

            bus = await client.post(
                "/api/admin/buses",
                json={
                    "placa": "E2E-001",
                    "modelo": "Bus de prueba",
                    "capacidad": 5,
                    "crear_sillas": True,
                },
                headers=admin_headers,
            )
            assert bus.status_code == 201, bus.text

            conductor = await client.post(
                "/api/admin/conductores",
                json={
                    "documento": "E2E-102030",
                    "nombre": "Conductor E2E",
                    "licencia": "C2-E2E",
                },
                headers=admin_headers,
            )
            assert conductor.status_code == 201, conductor.text

            now = datetime.now(UTC).replace(microsecond=0)
            viaje_body = {
                "id_ruta": ruta.json()["id_ruta"],
                "id_bus": bus.json()["id_bus"],
                "id_conductor": conductor.json()["id_conductor"],
                "fecha_hora_salida": (now + timedelta(days=3)).isoformat(),
                "fecha_hora_llegada": (now + timedelta(days=3, hours=3)).isoformat(),
                "precio_pasaje": "50000.00",
            }
            viaje = await client.post(
                "/api/admin/viajes", json=viaje_body, headers=admin_headers
            )
            assert viaje.status_code == 201, viaje.text
            viaje_data = viaje.json()
            assert len(viaje_data["sillas"]) == 5

            cruce = dict(viaje_body)
            cruce["fecha_hora_salida"] = (
                now + timedelta(days=3, minutes=30)
            ).isoformat()
            cruce["fecha_hora_llegada"] = (
                now + timedelta(days=3, hours=3, minutes=30)
            ).isoformat()
            cruce_response = await client.post(
                "/api/admin/viajes", json=cruce, headers=admin_headers
            )
            assert cruce_response.status_code == 409, cruce_response.text

            registro = await client.post(
                "/api/usuarios/registro",
                json={
                    "nombre": "Cliente E2E",
                    "correo": "cliente.e2e@example.com",
                    "password": "Cliente123*",
                },
            )
            assert registro.status_code == 201, registro.text

            login = await client.post(
                "/api/usuarios/ingresar",
                json={
                    "correo": "cliente.e2e@example.com",
                    "password": "Cliente123*",
                },
            )
            assert login.status_code == 200, login.text
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

            detalle = await client.get(f"/api/viajes/{viaje_data['id_viaje']}")
            assert detalle.status_code == 200, detalle.text
            libres = [s for s in detalle.json()["sillas"] if s["estado"] == "LIBRE"]
            assert libres

            compra_body = {
                "id_viaje": viaje_data["id_viaje"],
                "pasajeros": [
                    {
                        "nombre": "Pasajero E2E",
                        "documento": "123456789",
                        "id_silla": libres[0]["id_silla"],
                    }
                ],
            }
            compra = await client.post(
                "/api/compras", json=compra_body, headers=headers
            )
            assert compra.status_code == 201, compra.text
            compra_data = compra.json()
            assert compra_data["estado"] == "PENDIENTE_PAGO"

            duplicada = await client.post(
                "/api/compras", json=compra_body, headers=headers
            )
            assert duplicada.status_code == 409, duplicada.text

            pago = await client.post(
                "/api/pagos/simulado",
                json={
                    "id_compra": compra_data["id_compra"],
                    "metodo": "TARJETA",
                    "tarjeta": {
                        "token_tarjeta": "tok_e2e_aprobado",
                        "ultimos4": "4242",
                        "franquicia": "VISA",
                    },
                },
                headers=headers,
            )
            assert pago.status_code == 201, pago.text
            assert pago.json()["estado"] == "APROBADO"

            pago_consulta = await client.get(
                f"/api/pagos/{compra_data['id_compra']}", headers=headers
            )
            assert pago_consulta.status_code == 200, pago_consulta.text
            assert pago_consulta.json()["estado"] == "APROBADO"

            tiquetes = await client.get("/api/mis-tiquetes", headers=headers)
            assert tiquetes.status_code == 200, tiquetes.text
            assert len(tiquetes.json()) == 1
            tiquete = tiquetes.json()[0]
            assert tiquete["estado"] == "VENDIDO"

            cotizacion = await client.get(
                f"/api/cancelaciones/cotizacion/{tiquete['id_tiquete']}",
                headers=headers,
            )
            assert cotizacion.status_code == 200, cotizacion.text
            assert cotizacion.json()["porcentaje_reembolso"] == "90.00"

            cancelacion = await client.post(
                f"/api/cancelaciones/{tiquete['id_tiquete']}", headers=headers
            )
            assert cancelacion.status_code == 201, cancelacion.text
            assert cancelacion.json()["porcentaje_reembolso"] == "90.00"

            tiquetes_final = await client.get("/api/mis-tiquetes", headers=headers)
            assert tiquetes_final.json()[0]["estado"] == "CANCELADO"
            assert tiquetes_final.json()[0]["porcentaje_reembolso"] == "90.00"
            assert tiquetes_final.json()[0]["monto_reembolso"] == "45000.00"
            assert tiquetes_final.json()[0]["fecha_cancelacion"] is not None

            # Una reserva vencida que el job aún no marcó como EXPIRADA no
            # debe bloquear una silla que la API muestra como libre.
            detalle_final = await client.get(
                f"/api/viajes/{viaje_data['id_viaje']}"
            )
            libres_final = [
                s for s in detalle_final.json()["sillas"] if s["estado"] == "LIBRE"
            ]
            assert libres_final
            silla_libre = libres_final[0]["id_silla"]

            compra_a = await client.post(
                "/api/compras",
                json={
                    "id_viaje": viaje_data["id_viaje"],
                    "pasajeros": [
                        {
                            "nombre": "Reserva Vencida",
                            "documento": "555555",
                            "id_silla": silla_libre,
                        }
                    ],
                },
                headers=headers,
            )
            assert compra_a.status_code == 201, compra_a.text

            async with session_factory() as session:
                ahora = datetime.now(UTC)
                await session.execute(
                    update(ReservaSilla)
                    .where(
                        ReservaSilla.id_compra
                        == compra_a.json()["id_compra"]
                    )
                    .values(
                        fecha_hora_reserva=ahora - timedelta(minutes=20),
                        fecha_hora_expiracion=ahora - timedelta(minutes=10),
                    )
                )
                await session.commit()

            compra_b = await client.post(
                "/api/compras",
                json={
                    "id_viaje": viaje_data["id_viaje"],
                    "pasajeros": [
                        {
                            "nombre": "Reserva Nueva",
                            "documento": "666666",
                            "id_silla": silla_libre,
                        }
                    ],
                },
                headers=headers,
            )
            assert compra_b.status_code == 201, compra_b.text

            async with session_factory() as session:
                estados = (
                    await session.execute(
                        select(ReservaSilla.estado).where(
                            ReservaSilla.id_compra
                            == compra_a.json()["id_compra"]
                        )
                    )
                ).scalars().all()
                assert [estado.value for estado in estados] == ["EXPIRADA"]
    finally:
        app.dependency_overrides.pop(get_session, None)
        await engine.dispose()


@pytest.mark.integration
def test_flujo_http_compra_pago_cancelacion() -> None:
    with PostgresContainer("postgres:18-alpine") as postgres:
        host = postgres.get_container_host_ip()
        port = postgres.get_exposed_port(5432)
        user = postgres.username
        password = postgres.password
        dbname = postgres.dbname
        async_url = (
            f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{dbname}"
        )
        dsn = (
            f"host={host} port={port} dbname={dbname} "
            f"user={user} password={password}"
        )

        run_alembic(async_url, "upgrade head")

        with psycopg.connect(dsn, autocommit=True) as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO usuario (nombre, correo, password_hash, rol) "
                "VALUES ('Admin E2E', 'admin.e2e@example.com', %s, "
                "'ADMINISTRADOR')",
                (hash_password("Admin123*"),),
            )

        asyncio.run(_flujo_http(async_url))
