# Manifiesto de pasajeros: entrega A4–A6 de Raúl Duván

## Alcance y estado de integración

Esta rama implementa la consulta PostgreSQL (A4), el consumo HTTP y la interfaz React (A5), y sus pruebas (A6). No implementa A1–A3 de Juan: schemas Pydantic, endpoint, autorización, servicio, enmascarado en servidor y OpenAPI. La pantalla deja de generar ventas ficticias; requiere que Juan publique el contrato descrito abajo. Un 404 de una API que todavía no tiene la ruta no demuestra que el viaje no exista: primero hay que integrar A1–A3.

No hay nuevas tablas, migraciones, cambios de autenticación, pagos, reservas ni refactorización global. La ruta React y el botón Ver pasajeros ya existían en develop y se reutilizan. Los fixtures solo se importan desde tests; no se usan como fallback en producción.

## Contrato que debe implementar Juan

`GET /api/admin/viajes/{viaje_id}/pasajeros`, autenticado con `AdminUser` y la sesión existente. El cliente usa el prefijo configurable VITE_API_URL (por defecto `/api`) y envía Bearer mediante el cliente HTTP compartido.

```json
{
  "id_viaje": 284,
  "origen": "Pamplona",
  "destino": "Cúcuta",
  "fecha_hora_salida": "2026-12-15T08:00:00-05:00",
  "fecha_hora_llegada": "2026-12-15T10:00:00-05:00",
  "estado": "PROGRAMADO",
  "id_bus": 3,
  "placa_bus": "ABC-123",
  "capacidad": 40,
  "id_conductor": 2,
  "nombre_conductor": "Carlos Martínez",
  "vendidos": 1,
  "ocupacion": 2.5,
  "inconsistencia": null,
  "pasajeros": [{
    "silla": "01",
    "nombre": "Pasajero ficticio",
    "documento": "****4821",
    "codigo_tiquete": "TEST-284-0001",
    "estado": "VENDIDO"
  }]
}
```

- `estado` del viaje utiliza `EstadoViaje` existente. El estado de cada pasajero es siempre `VENDIDO`.
- `vendidos = len(pasajeros)` antes de filtros de pantalla. `ocupacion = round(vendidos * 100 / capacidad, 2)`; 28/40 debe dar 70.0. Se devuelve como número JSON, no como texto.
- Si capacidad <= 0: `ocupacion: null` e `inconsistencia` con un mensaje apto para el administrador. No dividir ni devolver NaN/Infinity. En el esquema vigente la BD exige capacidad positiva; el servicio debe seguir gestionando la inconsistencia defensivamente.
- `documento` se enmascara en el service ANTES de serializar: prefijo `****` y hasta los últimos cuatro caracteres. Documentos de cuatro o menos caracteres deben ocultarse por completo. Nunca enviar el original al navegador.
- Sin ventas: 200 con `pasajeros: []`, vendidos 0 y ocupación 0 si la capacidad es válida. Viaje inexistente: 404. Sin sesión: 401. Cliente: 403.
- Fechas ISO 8601 con zona; la pantalla presenta hora Colombia.

## Firma de la consulta A4

```python
from despacho.repository import get_manifiesto_viaje

datos = await get_manifiesto_viaje(session, viaje_id)
# ManifiestoDatos | None
```

`ManifiestoDatos` es un dataclass inmutable con los campos del viaje del ejemplo (sin vendidos, ocupacion ni inconsistencia) y `pasajeros: tuple[PasajeroManifiestoDatos, ...]`. Cada pasajero contiene silla, nombre, documento ORIGINAL, codigo_tiquete y estado. Es un DTO interno, NO un response model público.

Juan debe verificar autorización, convertir None en 404, enmascarar los documentos y construir indicadores a partir de esta misma lista. Debe evitar cargar otra lista para el conteo. Una consulta obtiene viaje, ruta, ciudades, bus y conductor actuales y tiquetes por su `id_viaje`; une pasajeros mediante `Tiquete.id_pasajero`, no todos los pasajeros de la compra. Usa LEFT JOIN para conservar viajes sin ventas. No incluye reservas ni tiquetes cancelados. Orden numérico de sillas (1, 02, 10), seguido de alfanuméricas. No hay N+1, flush, commit, bloqueos ni expiraciones.

## Interfaz A5

`/admin/viajes/:viajeId/pasajeros`, dentro de AdminLayout y ProtectedRoute existentes. Consulta específica por viaje; no descarga todo el catálogo de viajes. Los indicadores vienen del servidor y no cambian al buscar/paginar. Busca nombres sin distinguir mayúsculas o tildes; búsquedas numéricas corresponden a silla exacta, admitiendo ceros iniciales. Admite sillas alfanuméricas. Paginación local de seis filas, reinicio de página al buscar, estado vacío distinto de búsqueda sin coincidencias, carga, 401/403/404/501 y fallo general con reintento. Actualizar vuelve a consultar datos vigentes.

La caché del manifiesto incluye el usuario y se descarta al desmontar; no se persiste en localStorage. No se modifica la autenticación compartida.

## Pruebas y ejecución

Requiere las dependencias de desarrollo de backend y `npm ci` en frontend.

```powershell
# Desde backend, con Docker disponible:
python -m pytest tests/test_manifiesto_repository.py -v
# Alternativa SIN Docker, solo con una base PostgreSQL DESCARTABLE:
$env:MANIFIESTO_TEST_DATABASE_URL = 'postgresql+asyncpg://usuario@127.0.0.1:55439/base_descartable'
python -m pytest tests/test_manifiesto_repository.py -v
# Regresión de backend (en Windows, las pruebas de semillas necesitan scripts):
$env:PYTHONPATH = "$PWD/src;$PWD/scripts"
python -m pytest -m 'not integration' -q
# Desde frontend:
npm test
npm run build
```

Las pruebas PostgreSQL aplican `alembic upgrade head` en la base indicada y revierten los datos ficticios de cada caso. No apuntar a una base de producción. Cubren compra con cinco pasajeros, orden de sillas, viajes del mismo bus, cancelados, reservas sin pagar/vencidas, viaje vacío/inexistente, una sola consulta sin escrituras ni autoflush, y datos vigentes tras una sustitución ya consistente.

Las pruebas React cubren el contrato HTTP, Bearer, navegación protegida, búsqueda/paginación, ocupación estable, cinco filas, errores, carga, vacío, capacidad cero y recarga con bus/conductor nuevos. No sustituyen las pruebas HTTP de permisos reales ni del enmascarado que debe entregar Juan.

## Coordinación y aprobación pendiente

- Juan: integrar A1–A3, revisar contrato/privacidad, OpenAPI y probar 401/403/200/404 con sesión real; verificar documento enmascarado y ocupación 28/40.
- Equipo B: coordinar cambios de despacho y rutas React. La prueba de sustitución verifica lectura de datos vigentes, NO implementa ni certifica la operación transaccional de cambio de bus.
- Revisar conjuntamente sin regresiones, abrir PR hacia develop y esperar autorización del líder. No merge directo.
- Capturas con fixture demuestran la interfaz, no conexión al endpoint pendiente ni ventas reales.


## Resultados verificados el 7 de diciembre de 2026

Entorno local: Python 3.13.18, PostgreSQL 18, Node 24.21.0, Chrome headless.

| Comando ejecutado | Resultado |
| --- | --- |
| Backend: `.venv/runtime/Scripts/python.exe -m pytest tests/test_manifiesto_repository.py -v --tb=short`, con MANIFIESTO_TEST_DATABASE_URL a PostgreSQL descartable local | 6 aprobadas |
| Frontend: `npm test -- --reporter=dot` | 132 aprobadas en 9 archivos |
| Frontend: `npm run build` | TypeScript y Vite correctos |
| Frontend: `node scripts/capture-manifiesto.mjs` con PLAYWRIGHT_MODULE del runtime local y CHROME_PATH | 5 capturas; sin errores JS ni desbordamiento horizontal de página a 390 px |
| Backend: `.venv/runtime/Scripts/python.exe -m pytest -m 'not integration' -q --tb=short`, con PYTHONPATH incluyendo src y scripts | 317 aprobadas, 16 fallidas, 3 errores, 139 descartadas por marcador |
| Misma regresión en una copia aislada de `origin/develop` (bc272f5) | 317 aprobadas, las mismas 16 fallidas y los mismos 3 errores; 133 descartadas |

Los fallos comparados pertenecen a test_compose_backend (HOME/entorno), test_demo_seed (scripts de Docker y simulaciones no portables a este entorno), test_seed_escenarios (CLI/codificación) y test_seed_guard (limpieza de directorios temporales en uso en Windows). El primer intento de colección sin PYTHONPATH también falló porque no encontraba seed_guard. No se modificaron esos módulos ni se ocultaron sus fallos. La diferencia de seis descartadas es el nuevo archivo de integración del manifiesto, ejecutado aparte con PostgreSQL real.

No se certifica la suite completa de integración del resto del proyecto ni el endpoint de Juan, que todavía no está en esta rama.

## Evidencias visuales y reproducción

Todas las capturas usan datos FICTICIOS interceptados por Playwright; no acreditan ventas reales ni backend HTTP conectado.

- [Escritorio: 28/40 = 70 %](evidencias/manifiesto/01-escritorio-fixture.png)
- [Búsqueda sin coincidencias](evidencias/manifiesto/02-busqueda-vacia-fixture.png)
- [Móvil: tabla con desplazamiento horizontal interno](evidencias/manifiesto/03-movil-fixture.png)
- [Viaje sin ventas](evidencias/manifiesto/04-sin-ventas-fixture.png)
- [Error 403 sin datos de pasajeros](evidencias/manifiesto/05-error-403-fixture.png)

El script `frontend/scripts/capture-manifiesto.mjs` inicia un preview local, carga el fixture de tests, captura y cierra navegador/servidor. Requiere Node >=22.18 para importar el fixture TypeScript y Chrome instalado. Usa un Playwright ya instalado o configura PLAYWRIGHT_MODULE con la URL file:// de su index.mjs; CHROME_PATH es opcional si Chrome está en su ubicación habitual. Si no se dispone de Playwright, se puede instalar temporalmente con `npm install --no-save --package-lock=false playwright` sin incorporarlo al contrato de producción. Después de `npm run build`, ejecutar `node scripts/capture-manifiesto.mjs` desde frontend.

Se ajustó únicamente el tamaño de la marca en el encabezado administrativo móvil y el min-width del contenido para corregir el desbordamiento detectado en las capturas. No se cambió la navegación ni la autenticación.
