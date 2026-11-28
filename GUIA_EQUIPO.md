# Guía de trabajo del equipo — S.I.T.E.C.

## Propósito y estado de partida

Esta guía organiza el backend pendiente en cinco frentes con propiedad clara. El frontend existente se conserva; las nuevas vistas del plan se incorporan sin borrar las que ya están. Las operaciones de negocio del backend en la rama de preparación deben responder `501 Not Implemented` hasta que el responsable las implemente. No tomar una respuesta `501` como prueba de que un flujo funciona.

Rama de preparación: `feat/base-equipo-backend`. Cada integrante trabaja en una rama `feat/...` desde la rama base que acuerde el equipo y entrega un Pull Request revisable. Diego coordina la integración. No hacer push, merge a `main` ni cambios de ramas remotas sin acuerdo del equipo.

## Roles y entregables

| Rol | Responsable indicado en el plan | Rutas principales | Entregable y límites |
|---|---|---|---|
| 1. Coordinación, frontend e integración | Diego Contreras | `frontend/src/**`, `docker-compose.yml`, `backend/alembic/versions/0002_*.py`, `GUIA_EQUIPO.md` | Mantener el frontend base y sus pruebas; integrar las interfaces nuevas y las PR de backend; coordinar migraciones y contratos comunes. La interfaz no simula una integración real cuando el backend devuelve 501. |
| 2. Identidad, Google, seguridad y catálogo geográfico | Juan Sebastián Ayala | `backend/src/usuarios/**`, `backend/src/compartido/security.py`, `backend/scripts/cargar_colombia.py` | Implementar autenticación local y Google con configuración explícita; protección criptográfica y endpoint de metadatos; carga reproducible del catálogo oficial colombiano y búsqueda geográfica. No inventar datos DANE ni exponer claves. |
| 3. Flota, rutas y despacho | Erwin | `backend/src/despacho/**`, `backend/scripts/seed_flota.py` | Gestión de ciudades, rutas, buses, conductores y sillas; generación determinista de viajes por ruta y fecha, respetando exclusiones de bus/conductor y evitando duplicación concurrente. |
| 4. Ventas, reservas y tiquetes | Raúl Duván | `backend/src/ventas/**` | Reserva temporal consistente bajo concurrencia, validación de disponibilidad/expiración, totales y emisión única de tiquetes. Coordinar con despacho los contratos de consulta de viaje y sillas. |
| 5. Pagos, cancelaciones y auditoría | Jefferson Pinzón | `backend/src/pagos/**`, `backend/src/cancelaciones/**`, `backend/src/compartido/audit.py` | Pagos con idempotencia y resultados explícitos, reglas acordadas de reembolso y registro de auditoría. No integrar una pasarela real sin decisión y credenciales autorizadas. |

Los nombres de responsables son los propuestos en el documento de reparto y se pueden reemplazar por la asignación real del equipo. La propiedad de `backend/src/despacho/` también incluye el endpoint de búsqueda de municipios; Juan y Erwin deben acordar el contrato y evitar editar el mismo archivo simultáneamente. Las funciones compartidas de pagos/tiquetes y el registro de auditoría deben acordar una única fuente de emisión y una única transacción de base de datos.

## Contratos y decisiones técnicas compartidas

1. Conservar las rutas actuales consumidas por la aplicación. Añadir los contratos nuevos `/api/v1/...` sin cambiar globalmente el prefijo ni romper los clientes existentes.
2. Acordar antes de escribir una ruta los esquemas request/response, errores, propietarios y dependencias cruzadas. La tarea de un módulo no debe modificar servicios de otro responsable.
3. Mantener `0001_esquema_inicial.py`; las nuevas columnas/tablas se incorporan mediante una revisión Alembic incremental y reversible. Probar `upgrade`, `downgrade` y reaplicación en PostgreSQL temporal, no sobre datos compartidos.
4. La base actual usa tablas singulares (`usuario`, `ciudad`, `viaje`); la tabla `ciudad` ya tiene un campo `departamento`. Revisar los modelos reales antes de crear columnas o cambiar contratos.
5. No incluir secretos ni archivos `.env` en commits. Configurar Google OAuth, JWT y claves criptográficas solo mediante secretos locales/deployment. No reutilizar claves de ejemplo.
6. El catálogo nacional requiere un archivo fuente oficial DANE con licencia/origen identificable. Si no está disponible, dejar el importador preparado y documentar el prerrequisito; no crear ubicaciones ficticias.
7. La semilla procedural debe ser estable entre procesos y versiones; no usar `hash()` de Python sobre cadenas como semilla persistente. La idempotencia debe cubrir consultas concurrentes, no solo consultas repetidas secuenciales.
8. `501` indica funcionalidad intencionalmente pendiente. La interfaz debe conservar la sesión y mostrar el detalle recuperable; no tratar 501 como sesión expirada ni como éxito.

## Flujo de ramas y Pull Requests

- Crear una rama por frente: `feat/auth-google-colombia`, `feat/despacho-procedural`, `feat/ventas-reservas`, `feat/pagos-cancelaciones` y `feat/frontend-ui`.
- Mantener los cambios aislados en los directorios asignados. Si una tarea necesita un archivo de otro dueño, coordinar primero su contrato y entregar una solicitud concreta al propietario.
- Incluir pruebas y documentación en la misma PR que el comportamiento. No debilitar pruebas existentes para conseguir un pase; si un caso ya no aplica, explicar el cambio de requisito y acordarlo.
- La PR describe: alcance, rutas/API tocadas, migraciones, configuración requerida, pruebas ejecutadas con resultados y trabajo pendiente.
- Integrar en orden de dependencias: contratos/migración y catálogo → despacho → ventas → pagos/cancelaciones → verificación e integración del frontend. Las PR pueden desarrollarse en paralelo cuando los contratos compartidos estén acordados.
- No publicar ni fusionar por este documento. La integración a la rama principal requiere revisión/aprobación del equipo.

## Cómo ejecutar y verificar

Comandos desde la raíz de `RepositorioGitHub/`:

```bash
# Primero obtén del equipo un .env.example aprobado y sin secretos.
# Luego crea .env localmente y completa valores de desarrollo; nunca lo subas.
docker compose up -d
docker compose ps
```

El `.env.example` de la copia fuente no se trasladó porque el acceso a ese archivo fue bloqueado por la política de seguridad. No reutilices un `.env` real. Hasta que el equipo provea una plantilla segura, la configuración de Compose debe completarse con variables locales no compartidas.

Backend, dentro de `backend/` y con el entorno virtual instalado:

```bash
pip install -e '.[dev]'
alembic upgrade head
pytest -q
```

Frontend, dentro de `frontend/`:

```bash
npm ci
npm test
npm run build
```

Las pruebas de integración usan contenedores PostgreSQL desechables y requieren Docker. No apuntar `DATABASE_URL` o `ALEMBIC_DATABASE_URL` a una base compartida para pruebas destructivas. Confirmar antes de ejecutar migraciones de downgrade o scripts que borren datos.

### Criterios mínimos de aceptación por entrega

- El backend importa y arranca; rutas nuevas y antiguas conservan su contrato acordado.
- Los módulos todavía pendientes responden claramente con 501; los implementados tienen tests de éxito, validación y error.
- La migración incremental crea los campos/índices/constraints esperados y revierte en una base temporal.
- Reservas simultáneas para la misma silla no producen doble venta; viajes solapados respetan restricciones de bus y conductor.
- Pagos/cancelaciones son idempotentes donde corresponda y mantienen registro coherente de ticket, reserva y transacción.
- `pytest -q`, `npm test` y `npm run build` pasan en el estado integrado; cualquier verificación no ejecutada se marca como pendiente, no como aprobada.
- Las interfaces no afirman que OAuth, cifrado, geolocalización, pagos o disponibilidad funcionen hasta que el backend correspondiente esté conectado y probado.
