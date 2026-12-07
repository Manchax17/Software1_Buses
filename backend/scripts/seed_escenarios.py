#!/usr/bin/env python3
"""Cargar escenarios académicos A–P en una base PostgreSQL exclusiva.

Ejecutar con migraciones al día, scheduler apagado y sin abrir tráfico. No se
lee ni se escribe la tabla de recuperación de contraseñas. El catálogo previo
admitido se limita a las ciudades/corredores académicos; la flota de bootstrap
activa debe tener sillas completas y no cruzar sus viajes operativos. Se
permiten administradores locales activos, no clientes ni ventas ajenas. La
procedencia histórica de la flota común no se puede inferir sin metadatos de
bootstrap: se verifica su compatibilidad estructural, no un prefijo de placa.

Cada lote tiene dos cuentas locales @example.com con la misma contraseña
inicial, elegida por el operador, y un sello propio de su grafo. F se sella por
separado y el registro del lote impide reactivarla. No se reescribe una venta,
viaje o contraseña al reutilizar; si el profesor modifica el lote, use otro.

El manifiesto es de solo lectura para el profesor. Por defecto se emite por
stdout después del commit. Con --manifiesto se crea un archivo nuevo dentro de
la operación (se retira si SQL falla); no lo lea hasta que el CLI termine con
éxito. PostgreSQL y el sistema de archivos no ofrecen un commit distribuido:
ante una interrupción abrupta puede quedar un archivo sin confirmar.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

from seed_guard import SeedError, read_password, run_cli, seed_context


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse puede incluir argumentos, rutas o valores arbitrarios (incluso secretos).
        super().error("Argumentos inválidos; consulte --help (se requiere --confirmar-demo-academica).")


def parser_cli() -> Parser:
    parser = Parser(prog="seed_escenarios.py", allow_abbrev=False,
                    description="Escenarios A–P sin tráfico ni scheduler; solo PostgreSQL transporte_demo.",
                    epilog="Requiere SEED_DB_MODE=academica, SEED_DB_HOST y SEED_DB_NAME explícitos y "
                           "coincidentes con el destino. Catálogo Pamplona → Cúcuta activo y ningún flujo ajeno. "
                           "I–K se preparan al coincidir sus ventanas; si hay deriva, use otro lote.")
    parser.add_argument("--confirmar-base", required=True, metavar="transporte_demo", help="Confirmar el nombre exacto de la base.")
    parser.add_argument("--confirmar-demo-academica", required=True, action="store_true", help="Confirmar uso académico explícitamente.")
    parser.add_argument("--lote", required=True, metavar="ID", help="1–24 caracteres ASCII: letras, dígitos, guion o guion bajo.")
    parser.add_argument("--fecha-demo", required=True, metavar="AAAA-MM-DD[THH:MM]",
                        help="Ancla America/Bogota (12:00 si omite hora); para crear, ejecute entre ancla −30 y +90 min, sin extremos.")
    parser.add_argument("--activar-f", action="store_true", help="Generar F justo antes de mostrarla; dura 10 minutos y no se renueva.")
    parser.add_argument("--dry-run", action="store_true", help="Validar y emitir plan JSON sin escrituras ni contraseñas.")
    parser.add_argument("--password-stdin", action="store_true",
                        help="Leer una línea secreta de stdin no interactivo solo al crear las dos cuentas del lote; si no, getpass confirmado.")
    parser.add_argument("--manifiesto", type=Path, metavar="RUTA",
                        help="Crear JSON local sin sobrescribir (no admite --dry-run); por defecto solo JSON en stdout.")
    return parser


def ahora_utc() -> datetime:
    return datetime.now(UTC)


async def ejecutar(args) -> None:
    from seed_escenario_datos import BASE_CASES, TABLES, crear_cuentas, crear_viajes, exige_ventana, programa
    from seed_escenario_control import inventario, leer

    identidad = args.identidad
    creado = None
    confirmado = False
    try:
        async with seed_context(args.confirmar_base, academic=True, dry_run=args.dry_run, tables=tuple(TABLES)) as session:
            from seed_escenario_manifiesto import manifiesto

            datos = inventario(await leer(session), identidad)
            existe = datos.verificar(identidad)
            generar_f = args.activar_f and identidad.lote not in datos.activaciones
            if not existe or generar_f:
                exige_ventana(identidad, ahora_utc())
            plan = programa(identidad, datos.ruta["duracion_estimada_min"])
            modo = "plan" if args.dry_run else "reutilizado" if existe else "creado"
            if args.manifiesto is not None and os.path.lexists(args.manifiesto):
                raise SeedError("No se pudo crear un archivo de manifiesto nuevo.")
            if not args.dry_run:
                if not existe:
                    from compartido.security import hash_password

                    secreto = read_password(from_stdin=args.password_stdin)
                    hashes = hash_password(secreto), hash_password(secreto)
                    del secreto
                    exige_ventana(identidad, ahora_utc())
                    cuenta = await crear_cuentas(session, identidad, *hashes)
                    await crear_viajes(session, identidad, datos.ruta, (plan[key] for key in BASE_CASES), cuenta)
                    datos = inventario(await leer(session), identidad)
                    await datos.sellar(session, identidad, "BASE")
                if generar_f:
                    cuenta = datos.lotes[identidad.lote].clave
                    await crear_viajes(session, identidad, datos.ruta, [plan["F"]], cuenta, ahora_f=ahora_utc)
                    datos = inventario(await leer(session), identidad)
                    await datos.sellar(session, identidad, "F")
                    await datos.registrar_f(session, identidad)
                    if existe:
                        modo = "activado-f"
                if not existe or generar_f:
                    datos = inventario(await leer(session), identidad)
                    datos.verificar(identidad)
                    exige_ventana(identidad, ahora_utc())
            documento = manifiesto(identidad, datos, plan, ahora_utc(), modo, plan_f=args.dry_run and generar_f)
            payload = json.dumps(documento, ensure_ascii=False, indent=2) + "\n"
            if args.manifiesto is not None:
                try:
                    with args.manifiesto.open("x", encoding="utf-8") as output:
                        stat = os.fstat(output.fileno())
                        creado = stat.st_dev, stat.st_ino
                        output.write(payload)
                except OSError:
                    raise SeedError("No se pudo crear un archivo de manifiesto nuevo.") from None
        confirmado = True
    finally:
        if not confirmado and creado is not None:
            try:
                stat = args.manifiesto.lstat()
                if creado == (stat.st_dev, stat.st_ino):
                    args.manifiesto.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                raise SeedError("La transacción falló; descarte el archivo de manifiesto no confirmado.") from None
    if args.manifiesto is None:
        print(payload, end="", flush=True)


def main(argv=None) -> int:
    parser = parser_cli()
    args = parser.parse_args(argv)
    from seed_escenario_datos import LOT_PATTERN, Identidad, fecha_local

    if (not re.fullmatch(LOT_PATTERN, args.lote) or (args.dry_run and args.manifiesto is not None)):
        parser.error("lote o destino de manifiesto inválido")
    try:
        args.identidad = Identidad(args.lote, fecha_local(args.fecha_demo))
    except ValueError:
        parser.error("fecha local inválida")
    return run_cli(ejecutar, args)


if __name__ == "__main__":
    raise SystemExit(main())
