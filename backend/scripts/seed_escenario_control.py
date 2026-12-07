"""Propiedad exacta y auditoría de la base dedicada (sin tabla ni migración nueva).

El usuario BASE enlaza lote y ancla; el conductor F sella una activación aparte.
Los sellos detectan cambios de datos, no son autenticación contra un DBA. Otros
lotes se reconocen por esas identidades y pueden estar usados: nunca se reescriben.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select, update

from seed_escenario_datos import (
    ANCHOR_PATTERN, BASE_CASES, EMPTY_DIGEST, LOT_PATTERN, MARKER, TABLES, Identidad, fecha_local,
)
from seed_guard import SeedError

FOREIGN = "La base contiene datos ajenos a la preparación académica."
DRIFT = "Se detectó deriva en el lote; no se modificó. Use un lote nuevo."
COLLISION = "La identidad de flota coincide con otro lote; elija un --lote diferente."
ANCHOR_MISMATCH = "La fecha ancla no coincide con la registrada para este lote."
ACADEMIC_DESTINATIONS = {"Cúcuta", "Bucaramanga", "Málaga", "Chinácota", "Bogotá"}
ACADEMIC_CITIES = {"Pamplona", "San Gil", *ACADEMIC_DESTINATIONS}
ACADEMIC_ROUTES = {frozenset(("Pamplona", name)) for name in ACADEMIC_DESTINATIONS} | {
    frozenset(("Bucaramanga", "Cúcuta")),
}
MARK = re.compile(rf"{re.escape(MARKER)} (BASE|BASE-F|F) ({LOT_PATTERN}) ({ANCHOR_PATTERN}) ([A-Za-z0-9_-]{{43}})")


@dataclass(frozen=True)
class Sello:
    identidad: Identidad
    clave: int
    digest: str
    f_activada: bool


def identifica(row: dict, grupo: str, pk: str) -> Sello | None:
    match = MARK.fullmatch(row["nombre"])
    if match is None or match[1].split("-")[0] != grupo:
        return None
    try:
        identidad = Identidad(match[2], fecha_local(match[3]))
    except ValueError:
        return None
    return Sello(identidad, row[pk], match[4], match[1] == "BASE-F")


def require(condition: bool, message: str = FOREIGN) -> None:
    if not condition:
        raise SeedError(message)


async def leer(session) -> dict[str, dict[int, dict]]:
    """Leer solo el grafo protegido por seed_guard, sin tokens ni hashes crudos."""
    loaded = {}
    for name, tabla in TABLES.items():
        fields = list(tabla.c)
        if name == "usuario":
            fields = [field for field in fields if field.name not in {"password_hash", "google_sub"}]
            fields.extend((tabla.c.google_sub.is_(None).label("sin_google"),
                           func.encode(func.sha256(func.convert_to(tabla.c.password_hash, "UTF8")),
                                       "hex").label("password_hash")))
        elif name == "datos_tarjeta":
            # Solo se necesita saber si existe el detalle de un pago de tarjeta.
            fields = [tabla.c.id_datos_tarjeta, tabla.c.id_pago]
        pk = next(iter(tabla.primary_key)).name
        loaded[name] = {row[pk]: dict(row) for row in (await session.execute(select(*fields))).mappings()}
    return loaded


def _add_unique(index: dict, key, value, error=FOREIGN) -> None:
    require(key not in index, error)
    index[key] = value


def _rutas(rows, selected_lot):
    ciudades = {key: row["nombre"] for key, row in rows["ciudad"].items()}
    route = None
    for row in rows["ruta"].values():
        pair = ciudades[row["id_origen"]], ciudades[row["id_destino"]]
        if pair == ("Pamplona", "Cúcuta") and row["estado"] == "ACTIVO":
            route = row
    require(route is not None, DRIFT if selected_lot else "Se requiere la ruta activa Pamplona → Cúcuta.")
    require(set(ciudades.values()) <= ACADEMIC_CITIES)
    for row in rows["ruta"].values():
        pair = frozenset((ciudades[row["id_origen"]], ciudades[row["id_destino"]]))
        require(pair in ACADEMIC_ROUTES)
    # Numeric(12, 2) debe representar hasta cinco tarifas en cada compra.
    require(0 < route["tarifa_base"] * 5 <= Decimal("9999999999.99") and 0 < route["duracion_estimada_min"] <= 1440,
            DRIFT if selected_lot else "La tarifa o duración de Pamplona → Cúcuta no es compatible.")
    return route


@dataclass
class Inventario:
    ruta: dict
    registros: dict
    grupos: dict
    lotes: dict[str, Sello]
    activaciones: dict[str, Sello]

    def rows(self, lote: str, grupo: str, table: str):
        return self.grupos.get((lote, grupo), {}).get(table, ())

    def huella(self, lote: str, grupo: str) -> str:
        """Incluye PK, columnas, tarifa/duración y todos los vínculos en ambos sentidos."""
        entries = self.grupos[(lote, grupo)]
        evidence = {"ruta": self.ruta}
        marker = "usuario" if grupo == "BASE" else "conductor"
        sello = (self.lotes if grupo == "BASE" else self.activaciones)[lote]
        pk = next(iter(TABLES[marker].primary_key)).name
        for table, data in entries.items():
            pk_table = next(iter(TABLES[table].primary_key)).name
            evidence[table] = [
                {**row, "nombre": sello.identidad.marcador(grupo, EMPTY_DIGEST)}
                if table == marker and row[pk] == sello.clave else row
                for row in sorted(data, key=lambda row: row[pk_table])
            ]
        raw = json.dumps(evidence, sort_keys=True, ensure_ascii=True,
                         default=lambda value: value.astimezone(UTC).isoformat() if isinstance(value, datetime) else str(value))
        return base64.urlsafe_b64encode(hashlib.sha256(raw.encode("ascii")).digest()).decode("ascii").rstrip("=")

    def verificar(self, identidad: Identidad) -> bool:
        anclado = self.lotes.get(identidad.lote)
        if anclado is None:
            require(all(other.identidad.clave[:5] != identidad.clave[:5] for other in self.lotes.values()), COLLISION)
            return False
        require(anclado.identidad.ancla == identidad.ancla, ANCHOR_MISMATCH)
        require(anclado.f_activada == (identidad.lote in self.activaciones), DRIFT)
        for grupo, sello in (("BASE", anclado), ("F", self.activaciones.get(identidad.lote))):
            if sello is not None:
                require(self.huella(identidad.lote, grupo) == sello.digest, DRIFT)
        return True

    async def sellar(self, session, identidad: Identidad, grupo: str) -> None:
        table, sello = (("usuario", self.lotes[identidad.lote]) if grupo == "BASE"
                        else ("conductor", self.activaciones[identidad.lote]))
        require(sello.digest == EMPTY_DIGEST, DRIFT)
        tabla = TABLES[table]
        marca = identidad.marcador(grupo, self.huella(identidad.lote, grupo))
        await session.execute(update(tabla).where(next(iter(tabla.primary_key)) == sello.clave).values(nombre=marca))

    async def registrar_f(self, session, identidad: Identidad) -> None:
        base = self.lotes[identidad.lote]
        require(not base.f_activada and base.digest != EMPTY_DIGEST, DRIFT)
        tabla = TABLES["usuario"]
        await session.execute(update(tabla).where(tabla.c.id_usuario == base.clave)
                              .values(nombre=identidad.marcador("BASE-F", base.digest)))


def inventario(rows, identidad: Identidad) -> Inventario:
    """Particionar cada fila transaccional; un borde compartido no se adopta.

    Bootstrap compatible: ciudades y corredores académicos conocidos, ruta demo
    activa, administradores locales activos y flota no reservada activa con
    mapa numérico completo. Sus viajes han de usar solo esa flota, sin cruces
    operativos. No se permiten compras de administradores ni de cuentas ajenas.
    """
    lotes: dict[str, Sello] = {}
    activaciones: dict[str, Sello] = {}
    grupos = defaultdict(lambda: defaultdict(list))
    usuarios = {}
    placas = {}
    documentos = {}
    for row in rows["usuario"].values():
        sello = identifica(row, "BASE", "id_usuario")
        if sello is None:
            require(row["correo"].lower() != identidad.cuenta("base"), DRIFT)
            continue
        require(row["correo"] == sello.identidad.cuenta("base"))
        _add_unique(lotes, sello.identidad.lote, sello)

    ruta = _rutas(rows, identidad.lote in lotes)
    for sello in lotes.values():
        lote = sello.identidad.lote
        for actor in ("base", "p"):
            _add_unique(usuarios, sello.identidad.cuenta(actor), (lote, "BASE"), COLLISION)
        for caso in BASE_CASES:
            if caso != "E":
                _add_unique(placas, sello.identidad.placa(caso), (lote, "BASE"), COLLISION)
            _add_unique(documentos, sello.identidad.etiqueta(caso), (lote, "BASE"), COLLISION)

    for row in rows["conductor"].values():
        sello = identifica(row, "F", "id_conductor")
        if sello is None:
            require(row["documento"] != identidad.etiqueta("F"), DRIFT)
            continue
        lote = sello.identidad.lote
        require(lote in lotes and sello.identidad == lotes[lote].identidad
                and row["documento"] == sello.identidad.etiqueta("F"))
        _add_unique(activaciones, lote, sello)
        _add_unique(placas, sello.identidad.placa("F"), (lote, "F"), COLLISION)
        _add_unique(documentos, sello.identidad.etiqueta("F"), (lote, "F"), COLLISION)

    def atribuir(table, row, owner):
        if owner is not None:
            grupos[owner][table].append(row)
        return owner

    cuentas = {}
    for key, row in rows["usuario"].items():
        owner = usuarios.get(row["correo"])
        local = row["sin_google"] and row["password_hash"] is not None
        propio = DRIFT if owner and owner[0] == identidad.lote else FOREIGN
        if owner is None:
            require(not row["correo"].lower().startswith("demo-esc.") and row["rol"] == "ADMINISTRADOR"
                    and local and row["estado"] == "ACTIVO", propio)
        else:
            require(local and row["rol"] == "CLIENTE" and row["estado"] == "ACTIVO", propio)
            if row["correo"] == lotes[owner[0]].identidad.cuenta("p"):
                require(row["nombre"] == lotes[owner[0]].identidad.marcador("P"), propio)
            cuentas[key] = atribuir("usuario", row, owner)

    flota = {}
    for table, field, known in (("bus", "placa", placas), ("conductor", "documento", documentos)):
        flota[table] = owners = {}
        for key, row in rows[table].items():
            owner = known.get(row[field])
            if owner is None:
                require(not row[field].upper().startswith("DEMO-ESC") and row["estado"] == "ACTIVO")
            owners[key] = atribuir(table, row, owner)

    mapa = defaultdict(set)
    for row in rows["silla_bus"].values():
        bus = row["id_bus"]
        if atribuir("silla_bus", row, flota["bus"][bus]) is None:
            numero = row["numero"]
            require(re.fullmatch(r"[0-9]{1,2}", numero) is not None and row["estado"] == "HABILITADA")
            require(int(numero) not in mapa[bus])
            mapa[bus].add(int(numero))
    for key, row in rows["bus"].items():
        if flota["bus"][key] is None:
            require(mapa[key] == set(range(1, row["capacidad"] + 1)))

    def cambio(*owners):
        return DRIFT if any(owner is not None and owner[0] == identidad.lote for owner in owners) else FOREIGN

    viajes = {}
    agenda = defaultdict(list)
    for key, row in rows["viaje"].items():
        bus, driver = row["id_bus"], row["id_conductor"]
        owner, conductor = flota["bus"][bus], flota["conductor"][driver]
        require(owner == conductor, cambio(owner, conductor))
        if owner is None and row["estado"] in {"PROGRAMADO", "EN_CURSO"}:
            for resource in (("bus", bus), ("conductor", driver)):
                agenda[resource].append((row["fecha_hora_salida"], row["fecha_hora_llegada"]))
        viajes[key] = atribuir("viaje", row, owner)
    for times in agenda.values():
        ordered = sorted(times)
        require(all(end <= start for (_, end), (start, _) in zip(ordered, ordered[1:])))

    refs = defaultdict(set)
    for table in ("reserva_silla", "tiquete"):
        for row in rows[table].values():
            trip = row["id_viaje"]
            owner = viajes[trip]
            require(owner is not None and rows["silla_bus"][row["id_silla"]]["id_bus"]
                    == rows["viaje"][trip]["id_bus"], cambio(owner))
            refs[row["id_compra"]].add(owner)
            if table == "tiquete":
                require(rows["pasajero"][row["id_pasajero"]]["id_compra"] == row["id_compra"], cambio(owner))

    compras = {}
    for key, row in rows["compra"].items():
        buyer = cuentas.get(row["id_usuario"])
        require(buyer is not None)
        require(len(refs[key]) <= 1, cambio(buyer, *refs[key]))
        owner = next(iter(refs[key]), buyer)
        require(owner[0] == buyer[0], cambio(owner, buyer))
        compras[key] = atribuir("compra", row, owner)
    owners = {"compra": compras}
    for table, parent in (("reserva_silla", "compra"), ("pasajero", "compra"), ("tiquete", "compra"),
                          ("cancelacion", "tiquete"), ("pago", "compra"), ("datos_pse", "pago"),
                          ("datos_tarjeta", "pago"), ("transaccion_pago", "pago")):
        owners[table] = {key: atribuir(table, row, owners[parent][row[f"id_{parent}"]])
                         for key, row in rows[table].items()}
    return Inventario(ruta, rows, grupos, lotes, activaciones)
