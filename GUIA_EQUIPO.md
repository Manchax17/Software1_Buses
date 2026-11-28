# Guía de trabajo del equipo — S.I.T.E.C.

## Objetivo y punto de partida

Implementar y verificar únicamente las funciones de la página 2 del **Diagrama de clases de análisis consolidado**: usuarios y acceso, despacho, ventas, reservas, tiquetes, pagos y cancelaciones con reembolso. El Portal Viajero y el Panel Administrador son las interfaces para esos recorridos.

Esta rama aporta modelos, migraciones, contratos HTTP y pantallas en desarrollo. Los servicios de negocio pendientes devuelven HTTP 501 al alcanzar la operación; las validaciones de entrada y acceso pueden rechazar la petición antes. La lógica de negocio queda para que la implemente y verifique cada integrante según su rol. Los criterios de esta guía indican cómo comprobarla una vez implementada.

## Cinco roles y entregables

### Diego Contreras — liderazgo, frontend, integración y pasarela

Coordina la integración del Portal Viajero y el Panel Administrador. Es responsable del `AdaptadorPasarela` en `backend/src/pagos/`: construir solicitudes, iniciar pagos con tarjeta tokenizada o PSE, consultar estado por referencia, manejar el límite de espera y enviar la solicitud de reembolso que coordine Jefferson. La ruta de pago simulado es un contrato pendiente; el diagrama no elige proveedor ni exige desplegar una pasarela productiva.

### Juan Sebastián Ayala — seguridad y usuarios

Se encarga de `backend/src/usuarios/` y del ciclo de sesión y control de acceso: registro, unicidad de correo, autenticación local con hash de contraseña, recuperación y restablecimiento por código. Debe crear, validar, cerrar y purgar sesiones y comprobar el estado del usuario y los permisos de `CLIENTE` y `ADMINISTRADOR`. Las dependencias de acceso existentes no sustituyen ese ciclo.

### Erwin — despacho y operaciones

Se encarga de `backend/src/despacho/`: administrar ciudades y recursos según las entidades del diagrama, crear rutas entre ciudades con duración y tarifa base, consultar y programar viajes, asignar bus y conductor y detectar cruces de horario. Debe implementar las transiciones para iniciar, finalizar y cancelar viajes.

### Raúl Duván — ventas, reservas y tiquetes

Se encarga de `backend/src/ventas/`: validar pasajeros, calcular el total, consultar ocupación, reservar sillas, coordinar la confirmación con el resultado del pago y liberar o expirar reservas. Debe emitir tiquetes relacionados con compra, pasajero, viaje y silla. El trabajo incluye habilitar y verificar la expiración de reservas, que aún no está operativa.

### Jefferson Pinzón — cancelaciones y reembolsos

Se encarga de `backend/src/cancelaciones/`: cancelar el tiquete, calcular la anticipación, el porcentaje y el monto del reembolso, y mantener sus estados. Coordina con Diego el envío mediante el adaptador y el registro de la transacción `REEMBOLSO`. Jefferson es responsable del flujo y la política de reembolso; Diego es responsable de la integración con la pasarela.

## Reglas de negocio pendientes

- **Usuarios:** máximo de cinco intentos de acceso; recuperación por código; sesiones de 30 minutos, con cierre y purga de expiradas. Los permisos deben aplicarse en la API, no solo en la interfaz.
- **Despacho:** no permitir cruces de horario para el mismo bus o conductor; comprobar las transiciones de viaje y los estados de los recursos.
- **Ventas:** de uno a cinco pasajeros por compra; reserva de sillas durante diez minutos. Confirmar al aprobarse el pago, liberar o expirar las no confirmadas y evitar que dos compras obtengan la misma silla.
- **Pagos:** límite de espera de 30 segundos. Usar tarjeta tokenizada o PSE, distinguir estados pendiente, aprobado y rechazado, y registrar referencia, fecha, estado y respuesta de la transacción.
- **Reembolsos:** 90 % con más de 24 h de anticipación, 50 % en la franja de 2 a 24 h y 0 % con menos de 2 h. Probar las fronteras de 2 h y 24 h según la regla acordada por el equipo. Registrar el reembolso como transacción `REEMBOLSO`.

## Criterios de aceptación por verificar

- **Usuarios:** correo duplicado rechazado; límite de intentos; recuperación por código; sesión vigente, vencida y cerrada; un cliente no accede a administración.
- **Despacho:** consulta, programación y asignación; rechazo de cruces de bus y conductor; transiciones válidas.
- **Ventas:** 1 y 5 pasajeros aceptados, 0 y 6 rechazados; reserva expirada a los diez minutos; sin doble asignación en concurrencia; tiquetes emitidos solo tras confirmar el pago.
- **Pagos y reembolsos:** tarjeta y PSE; consulta por referencia; aprobación, rechazo y límite de espera; franjas y fronteras de reembolso; una sola solicitud por cancelación y persistencia del estado, monto y transacción.
- **Portal y panel:** completar búsqueda, compra y cancelación como viajero, y creación de ruta, programación y asignación como administrador, con respuestas reales de la API. Completar también las pruebas de los componentes pendientes.

## Colaboración y verificación

- Acordar los contratos y errores entre módulos antes de integrar. Cada cambio documenta la regla que implementa y las pruebas que la comprueban.
- Probar las migraciones en bases aisladas y no ejecutar reversiones en bases compartidas. Mantener archivos de entorno y credenciales fuera de Git.
- Ejecutar `pytest -q` en `backend/`, y `npm test` y `npm run build` en `frontend/` al verificar la integración. Informar explícitamente los fallos y lo que no se probó. La verificación final de frontend y backend queda pendiente.
