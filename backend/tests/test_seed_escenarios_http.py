"""Proceso ASGI hijo de test_seed_escenarios.py (sin lifespan ni red HTTP)."""

import asyncio
import json
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal


async def comprobar(data):
    from uuid import uuid4

    from httpx import ASGITransport, AsyncClient

    from compartido.database import SessionFactory, dispose_engine
    from compartido.security import create_access_token
    from main import app
    from usuarios.models import Sesion

    manifest = data["manifiesto"]
    cases = manifest["escenarios"]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://seed.invalid/api/") as client:
        async def request(method, path, expected, **kwargs):
            result = await client.request(method, path, **kwargs)
            assert result.status_code == expected, (method, path, result.status_code)
            return result.json()

        async def mapa(letter):
            trip = await request("GET", f"viajes/{cases[letter]['id_viaje']}", 200)
            return Counter(seat["estado"] for seat in trip["sillas"])

        logins = {}
        for actor, correo in manifest["cuentas"].items():
            body = await request("POST", "usuarios/ingresar", 200,
                                 json={"correo": correo, "password": data["password"]})
            assert body["usuario"]["correo"] == correo
            logins[actor] = {"Authorization": "Bearer " + body["access_token"]}
        # El administrador no se crea por la API: se siembra su sesión para poder
        # firmar un token con ``sid`` real, igual que haría un inicio de sesión.
        sesion_admin = Sesion(
            id_sesion=str(uuid4()),
            id_usuario=data["id_admin"],
            fecha_expiracion=datetime.now(UTC) + timedelta(hours=1),
        )
        async with SessionFactory() as seeding:
            seeding.add(sesion_admin)
            await seeding.commit()
        admin = {"Authorization": "Bearer " + create_access_token(
            str(data["id_admin"]), session_id=sesion_admin.id_sesion)}
        publico = {trip["id_viaje"]: trip["sillas_disponibles"] for trip in await request("GET", "viajes", 200)}
        administracion = {trip["id_viaje"]: trip for trip in await request("GET", "admin/viajes", 200, headers=admin)}
        for key in "ABCDEFGHIJKLMN":
            ref = cases[key]
            expected = ref["ocupacion"]
            observed = await mapa(key)
            assert (observed["LIBRE"], observed["RESERVADA"], observed["OCUPADA"]) == (
                expected["libres"], expected["reservadas"], expected["vendidas"])
            assert administracion[ref["id_viaje"]]["sillas_disponibles"] == expected["libres"]
            assert publico.get(ref["id_viaje"]) == (expected["libres"] if ref["visible_en_publico"] else None)
        for key in "MN":
            assert administracion[cases[key]["id_viaje"]]["estado"] == cases[key]["estado"]

        async def comprar(viaje, silla, actor, expected):
            return await request("POST", "compras", expected, headers=logins[actor], json={
                "id_viaje": viaje, "pasajeros": [{"id_silla": silla, "nombre": "Pasajero DEMO-ESC",
                                                   "documento": "DEMO-ESC-COMPRA"}],
            })

        g = cases["G"]
        vencida = await request("GET", f"compras/{g['ids_compra'][0]}", 200, headers=logins["base"])
        assert vencida["estado"] == "EXPIRADA" and vencida["reservas"][0]["estado"] == "EXPIRADA"
        assert (await comprar(g["id_viaje"], vencida["reservas"][0]["id_silla"], "p", 201))["estado"] == "PENDIENTE_PAGO"
        rechazado = await request("GET", f"pagos/{cases['H']['ids_compra'][0]}", 200, headers=logins["base"])
        assert rechazado["estado"] == "RECHAZADO"
        for key in "IJK":
            ticket = cases[key]["ids_tiquete"][0]
            expected = cases[key]["cotizacion"]
            quote = await request("GET", f"cancelaciones/cotizacion/{ticket}", 200, headers=logins["base"])
            assert Decimal(quote["porcentaje_reembolso"]) == expected["porcentaje"]
            assert Decimal(quote["monto_reembolso"]) == Decimal(expected["importe"])
            if key in "IK":
                cancellation = await request("POST", f"cancelaciones/{ticket}", 201, headers=logins["base"])
                assert Decimal(cancellation["monto_reembolso"]) == Decimal(expected["importe"])
                assert (await mapa(key))["LIBRE"] == 20
        await request("POST", f"cancelaciones/{cases['L']['ids_tiquete'][0]}", 409, headers=logins["base"])

        o = cases["O"]
        for cross in ("cruce_bus", "cruce_conductor"):
            await request("POST", "admin/viajes", 409, headers=admin, json={
                **o[cross], "id_ruta": o["id_ruta"], "fecha_hora_salida": o["salida"], "fecha_hora_llegada": o["llegada"],
            })

        p = cases["P"]
        pasajeros = [{"id_silla": p["id_silla"], "nombre": "Pasajero DEMO-ESC", "documento": "DEMO-ESC-CARRERA"}]
        # C3: un usuario con compra activa no puede iniciar otra. El escenario F
        # deja una reserva vigente del actor "base" y el actor "p" acaba de crear
        # una para probar que una compra vencida no bloquea; ambos liberan su
        # compra con el abandono explícito (S6) antes de competir por una silla.
        for actor in ("base", "p"):
            propia = await request("GET", "compras/pendiente", 200, headers=logins[actor])
            assert propia["puede_abandonar"] and propia["estado"] == "PENDIENTE_PAGO"
            liberada = await request("POST", f"compras/{propia['id_compra']}/abandonar", 200,
                                     headers=logins[actor])
            assert liberada["estado"] == "ABANDONADA" and liberada["sillas_liberadas"]
            assert await request("GET", "compras/pendiente", 200, headers=logins[actor]) is None
        buyers = ("base", "p")
        competing = await asyncio.gather(*(client.post("compras", headers=logins[actor], json={
            "id_viaje": p["id_viaje"], "pasajeros": pasajeros,
        }) for actor in buyers))
        assert sorted(result.status_code for result in competing) == [201, 409]
        # El perdedor pierde por la silla, no por el límite de una compra activa.
        assert {result.json().get("code") for result in competing if result.status_code == 409} == {"conflicto"}
        winner, loser = buyers if competing[0].status_code == 201 else tuple(reversed(buyers))
        compra = next(result.json()["id_compra"] for result in competing if result.status_code == 201)

        async def cobrar(id_compra, actor):
            pago = await request("POST", "pagos/simulado", 201, headers=logins[actor], json={
                "id_compra": id_compra, "metodo": "PSE", "pse": {"banco": "DEMO-ESC", "referencia_pse": "DEMO-ESC-P"},
            })
            assert pago["estado"] == "APROBADO"

        await cobrar(compra, winner)
        assert (await mapa("A"))["OCUPADA"] == 1
        await comprar(p["id_viaje"], p["id_silla"], loser, 409)
        tiquetes = await request("GET", "mis-tiquetes", 200, headers=logins[winner])
        ticket = next(row["id_tiquete"] for row in tiquetes if row["id_compra"] == compra)
        await request("POST", f"cancelaciones/{ticket}", 201, headers=logins[winner])
        assert (await mapa("A"))["LIBRE"] == 20
        recompra = await comprar(p["id_viaje"], p["id_silla"], loser, 201)
        await cobrar(recompra["id_compra"], loser)
        assert (await mapa("A"))["OCUPADA"] == 1
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(comprobar(json.load(sys.stdin)))
