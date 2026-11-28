# Backend para equipo
Objetivo: adaptar `RepositorioGitHub/` sin modificar `RepositorioGithub_Completo/`; destino sin repositorio Git detectado.
Entrega: ask-on-risk; pruebas: pytest, npm test y npm run build.

## Specs
- S1: «Yo he hecho todo el frontend en un dia, por asi decirlo (no quiero que lo nerfees, con esto es que mis compañeros de backend van a probar todas las cosas)»
- S2: «quiero que nerfees lo que hay en RepositorioGithub_Completo pasandolo a RepositorioGithub (este es el que tiene que estar cambiado, el otro no) teniendo en cuenta sobre todo el archivo @plan_de_nerfeo_y_distribuci_n_de_backend_5_integrantes.md»
- S3: «debes de diseñar un plan de 5 roles para mi compañeros para intentar construir algo parecido a lo que se construyo hace rato de "RepositorioGithub_Completo"»
- S4: «Agregar solo las interfaces del plan»; «Conservar lo existente y añadir esas vistas y manejo de respuestas 501; no implica que el backend ya funcione.»

## Tasks
- T1 [S1,S2] Preparar infraestructura y backend de referencia en destino sin tocar frontend ni origen; ruta: parent; estado: parcial (plantilla de entorno protegida); commit: no disponible sin Git.
- T2 [S2] Contratos adicionales y migración compatibles con el esquema real; ruta: worker por context backstop; estado: pending; commit: no disponible sin Git.
- T3 [S2,S3] Servicios y repositorios pendientes con responsables y manejo de 501; ruta: worker por context backstop; estado: blocked (espera preparación Git por el usuario); commit: pendiente.
- T4 [S1,S4] Interfaces adicionales sin eliminar funcionalidades existentes; ruta: worker por context backstop; estado: pending; commit: pendiente.
- T5 [S3] Guía de cinco roles y verificación integral; ruta: parent; estado: pending; commit: pendiente.

## Log
- L1: «OK, entonces debido a que se ejecuto como todo el plan casi en su totalidad entonces pues no le ha quedado nada a mis compañeros, entonces mira, ahora hagamos lo siguiente:

Yo he hecho todo el frontend en un dia, por asi decirlo (no quiero que lo nerfees, con esto es que mis compañeros de backend van a probar todas las cosas)

El punto es que quiero que nerfees lo que hay en RepositorioGithub_Completo pasandolo a RepositorioGithub (este es el que tiene que estar cambiado, el otro no) teniendo en cuenta sobre todo el archivo @plan_de_nerfeo_y_distribuci_n_de_backend_5_integrantes.md  ademas de esto pues debes de diseñar un plan de 5 roles para mi compañeros para intentar construir algo parecido a lo que se construyo hace rato de "RepositorioGithub_Completo"»
- L2: Usuario eligió «Agregar solo las interfaces del plan»: «Conservar lo existente y añadir esas vistas y manejo de respuestas 501; no implica que el backend ya funcione.»
- L3: El destino existente se llama `RepositorioGitHub/`; no contiene `.git`. La fuente completa se preserva. El documento citado usa nombres que no coinciden con tablas y archivos reales; no se deben inventar capacidades existentes.
- L4: Backend y archivos de soporte no sensibles copiados, sin entornos ni artefactos. La política de seguridad bloqueó acceso a la plantilla de entorno; no se eludió. Los commits no están disponibles sin repositorio Git.
- L5: Trabajador rechazado porque no pudo preparar el repositorio. El usuario eligió «Voy a preparar el repositorio»: esperar a que prepare `RepositorioGitHub` como repositorio Git y avise. Ningún servicio fue modificado.
