# Estado del sistema según el diagrama conciliado

## Alcance y estado actual

La referencia de alcance es la página 2 del **Diagrama de clases de análisis consolidado**. Frontend y backend siguen en desarrollo. A continuación se distingue la base disponible de la lógica de negocio que queda por implementar a cargo de cada integrante. Que exista una pantalla, un modelo, una restricción de base de datos o un contrato HTTP no demuestra que el recorrido completo funcione.

## Disponible en el código

- **Infraestructura:** configuración de PostgreSQL 18, esquema Alembic, modelos y restricciones de integridad para reservas, tiquetes y horarios. La migración `0003_limpieza_diagrama` se detiene antes de retirar columnas si detecta datos heredados incompatibles.
- **API:** rutas, esquemas de entrada y salida y dependencias de acceso. `/api/salud` comprueba la conexión a PostgreSQL. `/api/usuarios/yo` usa la dependencia de autenticación; no acredita que existan login funcional ni gestión completa de sesiones.
- **Portal Viajero y Panel Administrador:** pantallas para autenticación local, catálogos y viajes, sillas, compra y tiquetes con cancelación. Una pantalla que consume un contrato pendiente no puede completar la operación contra ese servicio.
- **Servicios pendientes:** registro, login, recuperación y restablecimiento; consultas y gestión de despacho; compras y tiquetes; pago simulado y consulta de pago; cotización y cancelación. La lógica sin implementar responde HTTP 501 si se llega a ella; las comprobaciones de entrada y acceso pueden responder antes.

## Pendiente de implementar y verificar

### Usuarios — Juan Sebastián Ayala

Registro y login, unicidad de correo, hash de contraseña, máximo de cinco intentos, recuperación y restablecimiento por código, y sesiones de 30 minutos con validación, cierre y purga. Verificar permisos de cliente y administrador en los recorridos protegidos.

### Despacho — Erwin

Consulta y gestión de ciudades y recursos, creación de rutas, programación de viajes, asignación de bus y conductor, detección de cruces y transiciones de inicio, fin y cancelación. Verificar que la API maneje los conflictos de horario y los estados operativos.

### Ventas, reservas y tiquetes — Raúl Duván

Compras de uno a cinco pasajeros, cálculo de total, consulta de ocupación, reserva por diez minutos, confirmación, liberación, expiración y emisión de tiquetes. La tarea programada de expiración no está habilitada. Verificar que una silla no se asigne dos veces bajo concurrencia y que solo se emitan tiquetes tras confirmar el pago.

### Pasarela e integración — Diego Contreras

Adaptador para tarjeta tokenizada y PSE: iniciar pagos, consultar por referencia, manejar estados y un límite de espera de 30 segundos, y enviar solicitudes de reembolso coordinadas con Jefferson. El contrato de simulación no procesa pagos ni prueba el adaptador. No hay proveedor productivo definido por el diagrama. Diego coordina además la integración del portal y del panel.

### Cancelaciones y reembolsos — Jefferson Pinzón

Cotizar y cancelar tiquetes, calcular y registrar monto y estado del reembolso: 90 % con más de 24 h de anticipación, 50 % en la franja de 2 a 24 h y 0 % con menos de 2 h. Verificar los límites de cada franja y coordinar con Diego la solicitud a la pasarela y el registro de la transacción `REEMBOLSO`.

## Pendiente de verificación integral

- Probar el esquema y las guardas de la migración en bases aisladas, con y sin datos incompatibles. Una restricción de base de datos no prueba por sí sola cómo responde la API.
- Completar las pruebas de los componentes del portal y del panel que aún no tienen cobertura. Las respuestas simuladas no verifican la integración con el backend.
- Verificar con la API integrada los recorridos de acceso y recuperación, búsqueda y programación, reserva y pago, emisión de tiquetes, cancelación y reembolso. Incluir errores de permisos, concurrencia, expiración y fallos de pasarela.
- Ejecutar y registrar `pytest -q` en `backend/`, y `npm test` y `npm run build` en `frontend/`, para la versión que se vaya a entregar. La aceptación funcional sigue pendiente.
