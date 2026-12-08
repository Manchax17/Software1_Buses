"""Bootstrap explícito de una base migrada y calendario de la demo aislada o desplegada."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from seed_guard import SeedError, read_password, run_cli, seed_context  # noqa: E402


FLOTA = "La flota académica existente no acredita un calendario completo."
ADMIN_INCOMPATIBLE = "El correo indicado no pertenece a un administrador local activo compatible."
# Formato que puede verificar el hasher bcrypt de la aplicación, sin pedir la clave.
BCRYPT = re.compile(r"\$2[aby]\$(?:0[4-9]|[12][0-9]|3[01])\$[./A-Za-z0-9]{21}[.Oeu][./A-Za-z0-9]{31}")


@dataclass
class Plan:
    resumen: Counter = field(default_factory=Counter)
    avisos: list[str] = field(default_factory=list)
    admin: object = None
    crear_admin: bool = False
    ciudades: dict = field(default_factory=dict)
    nuevas_ciudades: list = field(default_factory=list)
    rutas: dict = field(default_factory=dict)
    nuevas_rutas: list = field(default_factory=list)
    recursos_nuevos: list = field(default_factory=list)
    viajes_nuevos: list = field(default_factory=list)
    viajes_previos: list = field(default_factory=list)

    def contar(self, entidad, evento):
        self.resumen[entidad, evento] += 1

    async def aplicar(self, session, *, password_stdin):
        if self.crear_admin:
            from compartido.security import hash_password

            self.admin.password_hash = hash_password(read_password(from_stdin=password_stdin))
            session.add(self.admin)
        session.add_all([*self.nuevas_ciudades, *self.recursos_nuevos])
        await session.flush()
        for origen, destino in self.nuevas_rutas:
            ruta = self.rutas[origen, destino]
            ruta.id_origen = self.ciudades[origen].id_ciudad
            ruta.id_destino = self.ciudades[destino].id_ciudad
            session.add(ruta)
        await session.flush()
        for ruta, bus, conductor, viaje in self.viajes_nuevos:
            viaje.id_ruta, viaje.id_bus, viaje.id_conductor = ruta.id_ruta, bus.id_bus, conductor.id_conductor
            session.add(viaje)
        await session.flush()

    def mostrar(self, args, ventana):
        if args.dry_run:
            print("Simulación de solo lectura.")
        if ventana:
            inicio, fin = ventana
            print(f"Ventana académica: {inicio} a {fin} (America/Bogota).")
            print("El calendario no garantiza disponibilidad comercial.")
        for aviso in self.avisos:
            print(aviso)
        if self.admin is not None and self.admin.id_usuario is not None:
            print(f"Administrador (ID {self.admin.id_usuario}).")
        if self.rutas:
            print("IDs de rutas: " + (", ".join(str(r.id_ruta) for r in self.rutas.values()
                                                if r.id_ruta is not None) or "ninguno aún"))
        if ventana:
            ids = [v.id_viaje for v in self.viajes_previos]
            ids.extend(v.id_viaje for *_, v in self.viajes_nuevos if v.id_viaje is not None)
            if ids:
                print(f"IDs de viajes de la ventana: mínimo={min(ids)} máximo={max(ids)}.")
        primero = "previstos" if args.dry_run else "creados"
        entidades = ("administradores", "ciudades", "rutas")
        if ventana:
            entidades += ("buses", "sillas", "conductores", "viajes")
        for entidad in entidades:
            print(f"{entidad}: {primero}={self.resumen[entidad, 'nuevos']} "
                  f"reutilizados={self.resumen[entidad, 'reutilizados']} "
                  f"omitidos={self.resumen[entidad, 'omitidos']}")
        print("Errores: 0")


def _catalogo(archivo):
    from despacho.schemas import CiudadCreate, RutaCreate
    from seed_operativa import DatosRuta

    def objeto_unico(pares):
        objeto = dict(pares)
        if len(objeto) != len(pares):
            raise ValueError
        return objeto

    try:
        with open(archivo, encoding="utf-8") as entrada:
            contenido = json.load(entrada, parse_float=Decimal, object_pairs_hook=objeto_unico)
    except OSError:
        raise SeedError("No se pudo leer el catálogo JSON.") from None
    except (ValueError, RecursionError):
        raise SeedError("El catálogo JSON no contiene rutas válidas y únicas.") from None

    try:
        if not isinstance(contenido, dict) or contenido.keys() != {"rutas"} or not isinstance(contenido["rutas"], list):
            raise ValueError
        rutas = {}
        for fila in contenido["rutas"]:
            if not isinstance(fila, dict) or fila.keys() != {
                "origen", "destino", "distancia_km", "duracion_estimada_min", "tarifa_base",
            }:
                raise ValueError
            origen, destino = (CiudadCreate(nombre=fila[c].strip()).nombre for c in ("origen", "destino"))
            if (origen == destino or (origen, destino) in rutas or not origen.isprintable()
                    or not destino.isprintable() or type(fila["duracion_estimada_min"]) is not int):
                raise ValueError
            # Los IDs definitivos son asignados por PostgreSQL, no por el catálogo.
            datos = RutaCreate(id_origen=1, id_destino=2, distancia_km=fila["distancia_km"],
                               duracion_estimada_min=fila["duracion_estimada_min"], tarifa_base=fila["tarifa_base"])
            if datos.duracion_estimada_min > 2**31 - 1:
                raise ValueError
            rutas[origen, destino] = DatosRuta(origen, destino, datos.distancia_km,
                                              datos.duracion_estimada_min, datos.tarifa_base)
        return list(rutas.values())
    except (AttributeError, ValueError):
        raise SeedError("El catálogo JSON no contiene rutas válidas y únicas.") from None


async def _plan_admin(session, plan, nombre, correo):
    from pydantic import EmailStr, TypeAdapter, ValidationError
    from sqlalchemy import func, select

    from compartido.enums import EstadoGeneral, RolUsuario
    from usuarios.models import Usuario

    if nombre is None:
        plan.contar("administradores", "omitidos")
        return
    try:
        nombre = nombre.strip()
        correo = TypeAdapter(EmailStr).validate_python(correo).lower()
        if not 2 <= len(nombre) <= 120 or not nombre.isprintable() or len(correo) > 180:
            raise ValueError
    except (ValidationError, ValueError):
        raise SeedError("Indique nombre y correo válidos para el administrador.") from None

    coincidencias = (await session.scalars(select(Usuario).where(func.lower(func.btrim(Usuario.correo)) == correo))).all()
    if coincidencias:
        admin = coincidencias[0]
        if (len(coincidencias) != 1 or admin.correo != correo or admin.rol != RolUsuario.ADMINISTRADOR
                or admin.estado != EstadoGeneral.ACTIVO or admin.google_sub is not None
                or not BCRYPT.fullmatch(admin.password_hash or "")):
            raise SeedError(ADMIN_INCOMPATIBLE)
        plan.admin = admin
        if admin.nombre != nombre:
            plan.avisos.append(f"Administrador (ID {admin.id_usuario}): se conserva el nombre registrado.")
        plan.contar("administradores", "reutilizados")
        return

    plan.admin = Usuario(nombre=nombre, correo=correo, rol=RolUsuario.ADMINISTRADOR, estado=EstadoGeneral.ACTIVO)
    plan.crear_admin = True
    plan.contar("administradores", "nuevos")


async def _plan_rutas(session, plan, datos_rutas):
    from sqlalchemy import select, tuple_

    from compartido.enums import EstadoGeneral
    from despacho.models import Ciudad, Ruta
    from seed_operativa import nueva_ruta

    nombres = dict.fromkeys(nombre for datos in datos_rutas for nombre in (datos.origen, datos.destino))
    if not nombres:
        return
    registradas = {c.nombre: c for c in await session.scalars(select(Ciudad).where(Ciudad.nombre.in_(nombres)))}
    for nombre in nombres:
        ciudad = registradas.get(nombre)
        if ciudad is None:
            ciudad = Ciudad(nombre=nombre)
            plan.nuevas_ciudades.append(ciudad)
        plan.ciudades[nombre] = ciudad
        plan.contar("ciudades", "reutilizados" if nombre in registradas else "nuevos")
    pares = [(registradas[d.origen].id_ciudad, registradas[d.destino].id_ciudad) for d in datos_rutas
             if d.origen in registradas and d.destino in registradas]
    existentes = {(r.id_origen, r.id_destino): r for r in await session.scalars(
        select(Ruta).where(tuple_(Ruta.id_origen, Ruta.id_destino).in_(pares))
    )} if pares else {}
    for datos in datos_rutas:
        origen, destino = datos.origen, datos.destino
        ruta = existentes.get((plan.ciudades[origen].id_ciudad, plan.ciudades[destino].id_ciudad))
        if ruta is None:
            ruta = nueva_ruta(None, None, datos.distancia, datos.minutos, datos.tarifa)
            plan.nuevas_rutas.append((origen, destino))
            plan.contar("rutas", "nuevos")
        else:
            if ruta.estado != EstadoGeneral.ACTIVO:
                raise SeedError(f"La ruta {origen} → {destino} (ID {ruta.id_ruta}) está inactiva.")
            if (ruta.distancia_km, ruta.duracion_estimada_min, ruta.tarifa_base) != (datos.distancia, datos.minutos, datos.tarifa):
                plan.avisos.append(f"Ruta {origen} → {destino} (ID {ruta.id_ruta}): se conservan "
                                   f"{ruta.distancia_km} km, {ruta.duracion_estimada_min} min y {ruta.tarifa_base} COP.")
            plan.contar("rutas", "reutilizados")
        plan.rutas[origen, destino] = ruta


async def _plan_flota(session, plan):
    from sqlalchemy import select

    from compartido.enums import EstadoBus, EstadoGeneral, EstadoSilla
    from despacho.models import Bus, Conductor, SillaBus
    from seed_operativa import ficha_bus, ficha_conductor, nuevo_bus, numeros_sillas

    fichas_bus = [ficha_bus(i) for i in range(20)]
    fichas_conductor = [ficha_conductor(i) for i in range(1, 31)]
    buses_db = {b.placa: b for b in await session.scalars(select(Bus).where(Bus.placa.in_([p for p, _ in fichas_bus])))}
    conductores_db = {c.documento: c for c in await session.scalars(
        select(Conductor).where(Conductor.documento.in_([d for d, *_ in fichas_conductor]))
    )}
    sillas = defaultdict(set)
    if buses_db:
        for silla in await session.scalars(select(SillaBus).where(SillaBus.id_bus.in_([b.id_bus for b in buses_db.values()]))):
            sillas[silla.id_bus].add((silla.numero, silla.estado))
    buses, conductores = [], []
    for placa, capacidad in fichas_bus:
        bus = buses_db.get(placa)
        evento = "reutilizados" if bus else "nuevos"
        if bus is None:
            bus = nuevo_bus(placa, capacidad)
            plan.recursos_nuevos.append(bus)
        elif (bus.capacidad != capacidad or bus.estado != EstadoBus.ACTIVO or
              sillas[bus.id_bus] != {(n, EstadoSilla.HABILITADA) for n in numeros_sillas(capacidad)}):
            raise SeedError(f"El bus {placa} no coincide con la flota académica.")
        buses.append(bus)
        plan.contar("buses", evento)
        plan.resumen["sillas", evento] += capacidad
    for documento, nombre, licencia in fichas_conductor:
        conductor = conductores_db.get(documento)
        if conductor is None:
            conductor = Conductor(documento=documento, nombre=nombre, licencia=licencia, estado=EstadoGeneral.ACTIVO)
            plan.recursos_nuevos.append(conductor)
        elif (conductor.nombre, conductor.licencia, conductor.estado) != (nombre, licencia, EstadoGeneral.ACTIVO):
            raise SeedError(f"El conductor {documento} no coincide con la flota académica.")
        conductores.append(conductor)
        plan.contar("conductores", "reutilizados" if documento in conductores_db else "nuevos")
    # Los identificadores por sí solos no prueban propiedad. La única huella
    # admitida sin modificar el esquema es la flota íntegra Y su calendario.
    registrados = len(buses_db) + len(conductores_db)
    if registrados not in (0, len(buses) + len(conductores)):
        raise SeedError(FLOTA)
    return buses, conductores, bool(registrados)


def _validar_turno(agenda, turno, salida, llegada):
    from seed_operativa import PREPARACION, SEDE

    for recurso in (("bus", turno.bus), ("conductor", turno.conductor)):
        ciudad, disponible = agenda.get(recurso, (SEDE, None))
        if ciudad != turno.origen or (disponible is not None and salida < disponible):
            raise SeedError(f"No hay descanso o ubicación válidos para {recurso[0]} en "
                            f"{turno.origen} → {turno.destino}, {turno.hora.isoformat(timespec='minutes')}.")
        agenda[recurso] = turno.destino, llegada + PREPARACION


async def _plan_calendario(session, plan, ventana, ahora):
    from sqlalchemy import or_, select

    from compartido.enums import EstadoViaje
    from despacho.models import Viaje
    from seed_operativa import COLOMBIA, programacion_dia

    buses, conductores, registrados = await _plan_flota(session, plan)
    agenda = {("conductor", 28): ("Bogotá", None)}
    previos = defaultdict(dict)
    if registrados:
        viajes = await session.scalars(select(Viaje).where(or_(
            Viaje.id_bus.in_([bus.id_bus for bus in buses]),
            Viaje.id_conductor.in_([conductor.id_conductor for conductor in conductores]),
        )))
        for viaje in viajes:
            hora = viaje.fecha_hora_salida
            dia = hora.astimezone(COLOMBIA).date()
            clave = viaje.id_ruta, viaje.id_bus, viaje.id_conductor, hora
            if clave in previos[dia]:
                raise SeedError(f"Viaje duplicado (ID {viaje.id_viaje}) en la flota académica.")
            previos[dia][clave] = viaje
        if not previos:
            raise SeedError(FLOTA)

    inicio, fin = ventana
    dias_previos = sorted(previos)
    for fase, dia in enumerate(dias_previos):
        esperados = {}
        for turno in programacion_dia(dia, fase):
            ruta = plan.rutas[turno.origen, turno.destino]
            bus, conductor = buses[turno.bus], conductores[turno.conductor]
            salida = turno.hora.astimezone(UTC)
            esperados[ruta.id_ruta, bus.id_bus, conductor.id_conductor, salida] = turno
        if previos[dia].keys() != esperados.keys():
            ajenos = sorted(previos[dia][clave].id_viaje for clave in previos[dia].keys() - esperados.keys())
            detalle = f" IDs ajenos: {', '.join(map(str, ajenos))}." if ajenos else ""
            raise SeedError(f"{FLOTA} Fecha: {dia}.{detalle}")
        for clave, turno in esperados.items():
            viaje = previos[dia][clave]
            # La ruta puede haber cambiado. Los intervalos registrados siguen
            # siendo la fuente de verdad, inclusive los de viajes cancelados.
            _validar_turno(agenda, turno, viaje.fecha_hora_salida, viaje.fecha_hora_llegada)
            if inicio <= dia <= fin:
                plan.viajes_previos.append(viaje)
                plan.contar("viajes", "omitidos" if viaje.estado == EstadoViaje.CANCELADO else "reutilizados")
    if plan.resumen["viajes", "omitidos"]:
        plan.avisos.append("Los viajes cancelados se conservan sin cambios.")

    fase = len(dias_previos)
    for indice in range((fin - inicio).days + 1):
        dia = inicio + timedelta(days=indice)
        if dia in previos:
            continue
        if dias_previos and dia <= dias_previos[-1]:
            raise SeedError("La ventana deja huecos antes del último día registrado; indique una ventana posterior.")
        for turno in programacion_dia(dia, fase):
            ruta = plan.rutas[turno.origen, turno.destino]
            salida = turno.hora.astimezone(UTC)
            llegada = salida + timedelta(minutes=ruta.duracion_estimada_min)
            _validar_turno(agenda, turno, salida, llegada)
            estado = (EstadoViaje.FINALIZADO if llegada <= ahora else
                      EstadoViaje.EN_CURSO if salida <= ahora else EstadoViaje.PROGRAMADO)
            viaje = Viaje(fecha_hora_salida=salida, fecha_hora_llegada=llegada, estado=estado)
            plan.viajes_nuevos.append((ruta, buses[turno.bus], conductores[turno.conductor], viaje))
            plan.contar("viajes", "nuevos")
        fase += 1


async def _ejecutar(args):
    academico = args.modo == "academico"
    desplegada = args.modo == "demo-desplegada"
    calendario = academico or desplegada
    # El modo desplegado nunca recibe --nombre-admin: sus autorizaciones no
    # crean ni modifican cuentas, así que la tabla usuario jamás se bloquea.
    tablas = ("usuario",) if args.nombre_admin is not None else ()
    if calendario or args.catalogo is not None:
        tablas += ("ciudad", "ruta")
    if calendario:
        tablas += ("bus", "silla_bus", "conductor", "viaje")

    plan = Plan()
    ventana = None
    async with seed_context(args.confirmar_base, academic=academico, dry_run=args.dry_run,
                            tables=tablas, deployed_demo=desplegada) as session:
        # Cargar configuración/modelos solo después de la verificación del destino.
        from compartido.utils import utc_now
        from seed_operativa import COLOMBIA, rutas_academicas

        if calendario:
            ahora = utc_now()
            ventana = args.fecha_inicio, args.fecha_inicio + timedelta(days=args.dias - 1)
            if ventana[1] < ahora.astimezone(COLOMBIA).date():
                raise SeedError("La ventana académica ya pasó; indique una nueva ventana.")
            datos_rutas = list(rutas_academicas())
        else:
            datos_rutas = _catalogo(args.catalogo) if args.catalogo is not None else []

        await _plan_admin(session, plan, args.nombre_admin, args.correo_admin)
        await _plan_rutas(session, plan, datos_rutas)
        if ventana:
            try:
                await _plan_calendario(session, plan, ventana, ahora)
            except OverflowError:
                raise SeedError("Una fecha u hora del calendario está fuera del rango permitido.") from None
        if not args.dry_run:
            await plan.aplicar(session, password_stdin=args.password_stdin)
    plan.mostrar(args, ventana)


def _argumentos(argv):
    parser = argparse.ArgumentParser(
        description="Bootstrap explícito de un catálogo y/o administrador, o calendario académico aislado.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
        epilog="""Requiere migraciones al día, DATABASE_URL y ENVIRONMENT explícitos,
SEED_DB_HOST y SEED_DB_NAME coincidentes, SEED_DB_MODE=operativa|academica
según el modo, y SCHEDULER_ENABLED=false. Ejecutar antes de abrir tráfico.

El administrador local activo compatible se reutiliza sin cambiar su contraseña.
--catalogo acepta JSON UTF-8 con este formato, sin modificar las rutas existentes:
  {"rutas":[{"origen":"Pamplona","destino":"Cúcuta","distancia_km":"75.00",
             "duracion_estimada_min":110,"tarifa_base":"25000.00"}]}

Para el calendario original: --modo academico --confirmar-base transporte_demo
  --fecha-inicio 2026-12-01 --dias 31
No se cargan ventanas ya pasadas. Los horarios registrados no se recalculan;
las ampliaciones sin huecos retroactivos continúan la rotación registrada.

Demostración desplegada (datos ficticios en una instalación académica pública):
  --modo demo-desplegada --confirmar-base transporte_prod --confirmar-demo-desplegada
  --fecha-inicio 2026-12-01 --dias 31
Requiere además SEED_DB_MODE=demo-desplegada y SEED_DEPLOYED_DEMO_AUTORIZADA=true.
No crea usuarios, no toca tablas financieras y exige Wompi en Sandbox si está habilitado.
""",
    )
    parser.add_argument("--modo", required=True, metavar="{minimo,academico,demo-desplegada}",
                        help="Mínimo: administrador y/o catálogo. Académico: solo transporte_demo. "
                             "Demo desplegada: calendario ficticio en la base desplegada, sin usuarios.")
    parser.add_argument("--confirmar-base", required=True, metavar="NOMBRE", help="Nombre exacto de la base PostgreSQL.")
    parser.add_argument("--confirmar-demo-desplegada", action="store_true",
                        help="Autorizar explícitamente datos operativos ficticios en la instalación "
                             "desplegada; obligatorio con --modo demo-desplegada.")
    parser.add_argument("--nombre-admin", metavar="NOMBRE", help="Nombre explícito; requiere --correo-admin.")
    parser.add_argument("--correo-admin", metavar="CORREO", help="Correo explícito; requiere --nombre-admin.")
    parser.add_argument("--password-stdin", action="store_true",
                        help="Solo al crear el administrador: leer el secreto de stdin no interactivo. "
                             "Sin esta opción, getpass con confirmación; mínimo 16 caracteres, máximo 72 bytes UTF-8.")
    parser.add_argument("--dry-run", action="store_true", help="Valida y muestra el plan sin escrituras ni contraseña.")
    parser.add_argument("--catalogo", metavar="ARCHIVO", help="Catálogo explícito JSON; solo en modo mínimo.")
    parser.add_argument("--fecha-inicio", metavar="AAAA-MM-DD", help="Fecha local de inicio; obligatoria en modo académico.")
    parser.add_argument("--dias", metavar="N", help="Duración positiva en días (31 por defecto); solo en modo académico.")
    args, extras = parser.parse_known_args(argv)
    if extras:
        parser.error("hay argumentos no reconocidos; consulte --help")
    if args.modo not in {"minimo", "academico", "demo-desplegada"}:
        parser.error("--modo debe ser minimo, academico o demo-desplegada")
    if args.confirmar_demo_desplegada and args.modo != "demo-desplegada":
        parser.error("--confirmar-demo-desplegada solo se acepta con --modo demo-desplegada")
    if (args.nombre_admin is None) != (args.correo_admin is None):
        parser.error("--nombre-admin y --correo-admin se indican juntos")
    if args.password_stdin and args.nombre_admin is None:
        parser.error("--password-stdin requiere --nombre-admin y --correo-admin")
    if args.modo == "minimo":
        if args.fecha_inicio is not None or args.dias is not None:
            parser.error("--fecha-inicio y --dias solo se usan en modo académico")
        if args.nombre_admin is None and args.catalogo is None:
            parser.error("el modo mínimo requiere un administrador explícito y/o --catalogo")
    else:
        if args.catalogo is not None:
            parser.error("--catalogo solo se usa en modo mínimo")
        if args.modo == "demo-desplegada":
            # Las autorizaciones del modo desplegado no crean cuentas: los
            # usuarios existentes se conservan íntegros.
            if args.nombre_admin is not None:
                parser.error("el modo demo-desplegada no crea ni modifica usuarios")
            if not args.confirmar_demo_desplegada:
                parser.error("el modo demo-desplegada requiere --confirmar-demo-desplegada")
        if args.fecha_inicio is None:
            if args.modo == "academico":
                parser.error("el modo académico requiere --fecha-inicio")
            parser.error("el modo demo-desplegada requiere --fecha-inicio")
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", args.fecha_inicio):
            parser.error("--fecha-inicio debe tener formato AAAA-MM-DD")
        try:
            args.fecha_inicio = date.fromisoformat(args.fecha_inicio)
        except ValueError:
            parser.error("--fecha-inicio no es una fecha válida")
        try:
            args.dias = 31 if args.dias is None else int(args.dias)
            if args.dias <= 0:
                raise ValueError
            args.fecha_inicio + timedelta(days=args.dias)
        except (ValueError, OverflowError):
            parser.error("--dias debe ser un entero positivo y la ventana debe ser válida")
    return args


def main(argv=None):
    return run_cli(_ejecutar, _argumentos(argv))


if __name__ == "__main__":
    sys.exit(main())
