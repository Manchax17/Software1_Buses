# Backend para equipo
Objetivo: adaptar `RepositorioGitHub/` sin modificar `RepositorioGithub_Completo/`; rama `feat/base-equipo-backend`.
Entrega: ask-on-risk; pruebas: pytest, npm test y npm run build.

## Specs
- S1: «Yo he hecho todo el frontend en un dia, por asi decirlo (no quiero que lo nerfees, con esto es que mis compañeros de backend van a probar todas las cosas)»
- S2: «quiero que nerfees lo que hay en RepositorioGithub_Completo pasandolo a RepositorioGithub (este es el que tiene que estar cambiado, el otro no) teniendo en cuenta sobre todo el archivo @plan_de_nerfeo_y_distribuci_n_de_backend_5_integrantes.md»
- S3: «debes de diseñar un plan de 5 roles para mi compañeros para intentar construir algo parecido a lo que se construyo hace rato de "RepositorioGithub_Completo"»
- S4: «Agregar solo las interfaces del plan»; «Conservar lo existente y añadir esas vistas y manejo de respuestas 501; no implica que el backend ya funcione.»

## Tasks
- T1 [S1,S2] Preparar infraestructura y backend de referencia en destino sin tocar frontend ni origen; ruta: parent; estado: blocked (plantilla `.env.example` no copiada; seguridad bloqueó el acceso); commit: pendiente.
- T2 [S2] Contratos incrementales para municipios, Google y metadatos de seguridad; ruta: gentle-ai-worker; estado: in_progress (corrección de carrera validada independientemente; revisión RDD pendiente); commit: cb46690.
- T3 [S2,S3] Servicios y repositorios pendientes con responsables y manejo de 501; ruta: gentle-ai-worker; estado: in_progress (17 pruebas enfocadas aprobadas; verificador independiente en curso); commit: cbac828.
- T4 [S1,S4] Interfaces nuevas de Google, municipios/geolocalización y metadatos de seguridad con manejo de 501; ruta: gentle-ai-worker; estado: in_progress (35 pruebas y build del worker; verificación independiente de correcciones aprobada; revisión RDD pendiente; OAuth real y móvil no verificados); commit: 5e08c43.
- T5 [S3] Guía de cinco roles y verificación integral; ruta: parent; estado: partial (`GUIA_EQUIPO.md` creada; resta verificación final); commit: pendiente.

## Log
- L1: «OK, entonces debido a que se ejecuto como todo el plan casi en su totalidad entonces pues no le ha quedado nada a mis compañeros, entonces mira, ahora hagamos lo siguiente:

Yo he hecho todo el frontend en un dia, por asi decirlo (no quiero que lo nerfees, con esto es que mis compañeros de backend van a probar todas las cosas)

El punto es que quiero que nerfees lo que hay en RepositorioGithub_Completo pasandolo a RepositorioGithub (este es el que tiene que estar cambiado, el otro no) teniendo en cuenta sobre todo el archivo @plan_de_nerfeo_y_distribuci_n_de_backend_5_integrantes.md  ademas de esto pues debes de diseñar un plan de 5 roles para mi compañeros para intentar construir algo parecido a lo que se construyo hace rato de "RepositorioGithub_Completo"»
- L2: Usuario eligió «Agregar solo las interfaces del plan»: «Conservar lo existente y añadir esas vistas y manejo de respuestas 501; no implica que el backend ya funcione.»
- L3: El destino existente se llama `RepositorioGitHub/`; no contiene `.git`. La fuente completa se preserva. El documento citado usa nombres que no coinciden con tablas y archivos reales; no se deben inventar capacidades existentes.
- L4: Backend y archivos de soporte no sensibles copiados, sin entornos ni artefactos. La política de seguridad bloqueó acceso a la plantilla de entorno; no se eludió. Los commits no están disponibles sin repositorio Git.
- L5: Trabajador rechazado porque no pudo preparar el repositorio. El usuario eligió «Voy a preparar el repositorio»: esperar a que prepare `RepositorioGitHub` como repositorio Git y avise. Ningún servicio fue modificado.
- L6: El usuario informó «OK, listo, lo he creado»; se confirmó Git en el destino y se creó la rama local `feat/base-equipo-backend`.
- L7: Contratos técnicos propuestos por el coordinador (no literales de la solicitud) para reducir ambigüedad, conservando API previa: Google `POST /api/v1/usuarios/auth/google` recibe `{id_token}` y usa el mismo esquema de sesión del login local; ciudades `GET /api/v1/despacho/ciudades?q=&departamento=&lat=&lon=` devuelve lista con id/nombre/departamento/código DANE y coordenadas opcionales; perfil `GET /api/v1/usuarios/me/seguridad` expone etiquetas de algoritmos y huella parcial no secreta, nunca llaves, tokens ni hash de contraseña. No sustituir rutas legadas. El perfil UI puede agregarse como ruta nueva. Importador no inventará catálogo: exigir fuente oficial verificable.
- L8: T3 implementado por worker; se ejecutaron pruebas focalizadas con Python 3.12 del entorno del compañero: `17 passed` para pending features e imports. Pruebas integrales del backend aún pendientes; son esperables fallos de pruebas legacy que validan negocio retirado.
- L9: T2 implementado; worker informó 43 pruebas de contratos y 2 pruebas PostgreSQL aprobadas. Assessment RDD no pudo evaluar por archivos no rastreados y solicitó declaración explícita; verificación independiente de seguridad en curso. Catálogo DANE oficial no disponible; validador no carga datos.
- L10: T4 implementado; worker informó 31 pruebas frontend aprobadas y build exitoso. Verificador independiente halló omisión de mensajes 501 en catálogos admin y propuso rechazar redirecciones del envío Google; corrección en curso. Interfaz se prueba con respuestas simuladas; integración real y Google no confirmados.
- L11: Suite backend completa: 48 passed, 9 failed; ocho fallos corresponden al cálculo de reembolso retirado deliberadamente y uno al login 501 en flujo de integración. Son pruebas de aceptación pendientes del equipo; no se debilitaron.
- L12: Verificador independiente T2 aprobó probes de contratos accesibles y PostgreSQL; señaló posible pérdida de códigos/coordenadas en downgrade y validación insuficiente de campos cifrados. Worker corrigió y reportó 35 pruebas focalizadas aprobadas; verificación independiente de corrección en curso.
- L13: T4 corregido: avisos por catálogo admin 501 y rechazo de redirecciones en envío del id_token. Worker reportó 35 pruebas frontend y build aprobados; verificación independiente aprobó 7 pruebas focalizadas y build. OAuth real y prueba en navegador móvil no verificados.
- L14: Verificador reprodujo pérdida concurrente en downgrade con REPEATABLE READ; worker reprodujo RED y corrigió fallando cerrado para aislamientos distintos de READ COMMITTED. Reportó GREEN 4 pruebas concurrentes y 39 pruebas enfocadas; verificación independiente en curso.
- L15: Commit local cbac828 contiene T3; 1557 líneas cambiadas, límite de revisión registrado como corte de entrega. RDD assess high, reviewDue high_risk. Revisión bloqueada en `review-0193a834c716e2d8`: falta modelo `review-risk` en configuración de enrutamiento; pronóstico pi_host_relay 3 ejecuciones, lentes review-risk/review-resilience/review-reliability; ninguna ejecutada. No se concedió entrega.
- L16: Verificación independiente de carrera corregida: 5 pruebas aprobadas en PostgreSQL 18.7; REPEATABLE READ se rechaza antes de bloquear, READ COMMITTED conserva guardas y locks. Commit local cb46690 contiene T2, 759 líneas cambiadas; assess RDD high, reviewDue high_risk, revisión pendiente.
- L17: Commit local 5e08c43 contiene T4, 1106 líneas cambiadas; assess RDD high, reviewDue high_risk, revisión pendiente. Tres cortes grandes; elección de publicación queda para el usuario.
- L18: Verificador independiente probó cbac828 en copia limpia: 17 pruebas pasaron; comprobó autorización 401/403/501 y las 62 firmas. Sin bloqueadores en T3. Revisión RDD sigue bloqueada por configuración.
