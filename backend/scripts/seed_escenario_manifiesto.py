"""Representación pública deliberadamente separada del grafo de auditoría."""

from datetime import timedelta

from cancelaciones.service import calcular_reembolso
from seed_escenario_datos import ANULACION, BOGOTA, COBRO, HISTORIA, RESERVATION, SEATS

ACCIONES = {
    "A": "Consultar disponibilidad y mapa: todas las sillas libres.",
    "B": "Verificar las compras 5+3 y ocho sillas ocupadas.",
    "C": "Verificar las compras 5+5+5+3 y solo dos sillas libres.",
    "D": "No aparece en búsqueda pública; comprobar cero sillas libres en administración.",
    "E": "Consultar el mismo bus que D en otro viaje: no hereda su ocupación.",
    "F": "Consultar el mapa enseguida: una reserva activa, no una venta. No se renueva.",
    "G": "Consultar la compra o ejecutar el job: debe quedar EXPIRADA; volver a reservar la silla libre.",
    "H": "Consultar el pago rechazado: la silla está libre y no se emitió tiquete.",
    "I": "Cotizar y cancelar el tiquete en su ventana; se libera la silla y se registra reembolso.",
    "J": "Cotizar y cancelar el tiquete en su ventana; verificar el reembolso del 50 %.",
    "K": "Cotizar y cancelar el tiquete en su ventana; no debe haber reembolso positivo.",
    "L": "Consultar la cancelación anterior e intentar repetirla: no hay segundo reembolso.",
    "M": "Ausente en búsqueda pública; visible con estado CANCELADO en administración.",
    "N": "Ausente en búsqueda pública; visible con estado FINALIZADO en administración.",
}


def local(dt):
    return dt.astimezone(BOGOTA).isoformat()


def cotizacion(codigo, caso, tarifa, ancla, ahora):
    emision = ancla - HISTORIA + COBRO
    lower, upper = {
        "I": (emision, caso.salida - timedelta(hours=24)),
        "J": (max(emision, caso.salida - timedelta(hours=24)), caso.salida - timedelta(hours=2)),
        "K": (caso.salida - timedelta(hours=2), caso.salida),
    }[codigo]
    _, porcentaje, monto = calcular_reembolso(tarifa, caso.salida, ancla)
    _, vigente, _ = calcular_reembolso(tarifa, caso.salida, ahora)
    en_ventana = emision <= ahora < caso.salida and vigente == porcentaje
    return {
        "desde": local(lower),
        "desde_inclusive": codigo != "K",
        "hasta": local(upper),
        "hasta_inclusive": codigo == "J",
        "vigente": en_ventana,
        "porcentaje": int(porcentaje) if en_ventana else None,
        "importe": str(monto) if en_ventana else None,
    }


def manifiesto(identidad, inventario, programa, ahora, modo, *, plan_f=False):
    lote = identidad.lote
    tarifa = inventario.ruta["tarifa_base"]
    duracion = timedelta(minutes=inventario.ruta["duracion_estimada_min"])
    casos = {}
    f_presente = lote in inventario.activaciones
    for codigo, caso in programa.items():
        grupo = "F" if codigo == "F" else "BASE"
        if codigo == "F" and not (f_presente or plan_f):
            casos[codigo] = {"estado": "NO_GENERADA", "accion": "Ejecutar --activar-f justo antes de la demostración."}
            continue
        conductores = {row["documento"]: row["id_conductor"] for row in inventario.rows(lote, grupo, "conductor")}
        conductor = conductores.get(identidad.etiqueta(codigo))
        viaje = next((row for row in inventario.rows(lote, grupo, "viaje") if row["id_conductor"] == conductor), {})
        id_viaje = viaje.get("id_viaje")
        reservas = [row for row in inventario.rows(lote, grupo, "reserva_silla") if row["id_viaje"] == id_viaje]
        tiquetes = [row for row in inventario.rows(lote, grupo, "tiquete") if row["id_viaje"] == id_viaje]
        activos = sum(row["estado"] == "ACTIVA" and ahora < row["fecha_hora_expiracion"] for row in reservas)
        libres = SEATS - caso.ventas - activos
        if codigo == "F" and plan_f:
            activos, libres = 1, SEATS - 1
        entrada = casos[codigo] = {
            "id_viaje": id_viaje, "id_bus": viaje.get("id_bus"), "id_conductor": conductor,
            "salida": local(caso.salida), "llegada": local(caso.salida + duracion),
            "estado": caso.estado, "tarifa": str(tarifa),
            "ocupacion": {"libres": libres, "reservadas": activos, "vendidas": caso.ventas},
            "visible_en_publico": caso.estado == "PROGRAMADO" and caso.salida > ahora and libres > 0,
            "ids_tiquete": sorted(row["id_tiquete"] for row in tiquetes),
            "ids_compra": sorted({row["id_compra"] for row in reservas}),
            "accion": ACCIONES[codigo],
        }
        if codigo in "FG" and reservas:
            entrada["expira_en"] = local(reservas[0]["fecha_hora_expiracion"])
        if codigo == "F":
            entrada["estado"] = "ACTIVA" if activos else "VENCIDA_SIN_PROCESAR"
            if plan_f:
                entrada["estado"] = "POR_GENERAR"
                entrada["minutos_vigencia"] = RESERVATION // timedelta(minutes=1)
        if codigo in "IJK":
            entrada["cotizacion"] = cotizacion(codigo, caso, tarifa, identidad.ancla, ahora)
        if codigo == "L":
            _, porcentaje, importe = calcular_reembolso(tarifa, caso.salida, identidad.ancla - HISTORIA + ANULACION)
            entrada["reembolso_registrado"] = {"porcentaje": int(porcentaje), "importe": str(importe)}

    a, n = casos["A"], casos["N"]
    casos["O"] = {
        "estado": "SOLO_ACCION",
        "accion": "Intentar cada cruce por separado en administración (esperar HTTP 409 en ambos).",
        "id_viaje_referencia": a["id_viaje"], "id_ruta": inventario.ruta["id_ruta"],
        "salida": a["salida"], "llegada": a["llegada"],
        "cruce_bus": {"id_bus": a["id_bus"], "id_conductor": n["id_conductor"]},
        "cruce_conductor": {"id_bus": n["id_bus"], "id_conductor": a["id_conductor"]},
    }
    silla = next((row["id_silla"] for row in inventario.rows(lote, "BASE", "silla_bus")
                  if row["id_bus"] == a["id_bus"] and row["numero"] == "01"), None)
    casos["P"] = {
        "estado": "SOLO_ACCION", "id_viaje": a["id_viaje"], "id_silla": silla,
        "numero_silla": "01", "accion": "Con cuenta base y p, reservar la misma silla en paralelo, pagar, "
                                         "intentar recomprar, cancelar y volver a comprar. Máximo una venta vigente.",
    }
    return {
        "modo": modo, "lote": lote, "fecha_ancla": identidad.ancla.isoformat(timespec="minutes"),
        "ruta": {"id_ruta": inventario.ruta["id_ruta"], "origen": "Pamplona", "destino": "Cúcuta"},
        "cuentas": {actor: identidad.cuenta(actor) for actor in ("base", "p")},
        "escenarios": casos,
    }
