"""Validador previo a la carga; el catálogo oficial DANE no se incluye.

Obtenga la edición completa de DIVIPOLA desde DANE y compruebe su procedencia
antes de normalizar a CSV UTF-8: codigo_dane,nombre,departamento,latitud,longitud.
No convierta el código a número. Deje ambas coordenadas vacías si no dispone
de una fuente oficial para ellas. Use el conteo de municipios de la edición y
el SHA-256 del CSV normalizado. La URL registra la fuente declarada, no prueba
su procedencia. No descarga datos, no inventa municipios y no escribe en BD.
"""

import argparse
import csv
import re
import sys
from hashlib import sha256
from io import StringIO
from pathlib import Path
from urllib.parse import urlsplit

COLUMNAS = ["codigo_dane", "nombre", "departamento", "latitud", "longitud"]


def validar(datos: bytes, fuente: str, checksum: str, esperadas: int) -> int:
    url = urlsplit(fuente)
    host = url.hostname or ""
    if (
        url.scheme != "https" or (host != "dane.gov.co" and not host.endswith(".dane.gov.co"))
        or url.username is not None or url.password is not None or url.path in ("", "/")
        or url.port not in (None, 443)
    ):
        raise ValueError("fuente DANE HTTPS requerida")
    if sha256(datos).hexdigest() != checksum.lower():
        raise ValueError("SHA-256 no coincide")
    if esperadas < 1:
        raise ValueError("filas esperadas debe ser mayor que cero")

    filas = csv.reader(StringIO(datos.decode("utf-8-sig"), newline=""), strict=True)
    if next(filas, None) != COLUMNAS:
        raise ValueError("encabezado CSV inválido")
    codigos: set[str] = set()
    municipios: set[tuple[str, str]] = set()
    for numero, fila in enumerate(filas, start=2):
        if len(fila) != len(COLUMNAS):
            raise ValueError(f"fila {numero}: se esperaban cinco columnas")
        codigo, nombre, departamento, latitud, longitud = (valor.strip() for valor in fila)
        if not re.fullmatch(r"[0-9]{5}", codigo):
            raise ValueError(f"fila {numero}: código DANE inválido")
        if not all(1 <= len(valor) <= 100 and "\x00" not in valor for valor in (nombre, departamento)):
            raise ValueError(f"fila {numero}: nombre o departamento inválido")
        if latitud or longitud:
            try:
                validas = -90 <= float(latitud) <= 90 and -180 <= float(longitud) <= 180
            except ValueError:
                validas = False
            if not validas:
                raise ValueError(f"fila {numero}: coordenadas inválidas")
        identidad = (nombre.casefold(), departamento.casefold())
        if codigo in codigos or identidad in municipios:
            raise ValueError(f"fila {numero}: municipio duplicado")
        codigos.add(codigo)
        municipios.add(identidad)

    total = len(codigos)
    if total != esperadas:
        raise ValueError(f"se esperaban {esperadas} filas; hay {total}")
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="CSV UTF-8 normalizado de la edición oficial completa")
    parser.add_argument("--fuente", required=True, help="URL HTTPS de la edición oficial publicada por DANE")
    parser.add_argument("--sha256", required=True, help="SHA-256 del CSV normalizado")
    parser.add_argument("--filas-esperadas", required=True, type=int, help="Conteo de municipios de la edición")
    args = parser.parse_args()
    try:
        total = validar(args.csv.read_bytes(), args.fuente, args.sha256, args.filas_esperadas)
    except (OSError, ValueError, csv.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(f"{total} municipios validados; no se modificó la base de datos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
