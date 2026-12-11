# Despliegue en servidor (EC2 u Oracle Cloud, portable)

## Principio

El despliegue es **independiente del proveedor**. EC2 (AWS, x86_64) y Oracle
Cloud (VM Ampere ARM64) son alternativas entre sí: no existe un EC2 "bajo"
Oracle. El código y el `docker-compose.yml` no deben depender de SDK ni de
servicios exclusivos de un proveedor; lo exclusivo (p. ej. SES en AWS) entra
solo por variables de entorno estándar (SMTP), de modo que el mismo repo se
reproduce en cualquiera de los dos cambiando únicamente el `.env` del
servidor y la red (security group en EC2 / lista de seguridad VCN en Oracle).

Contexto ya existente: el backend se ejecutó en EC2 con SES
(`us-east-2`) como proveedor SMTP en sandbox, y el dominio web público
apunta a esa máquina. Nada de eso queda fijo en el código.

## Topología objetivo

```
Internet ──► proxy inverso TLS (nginx/Caddy, puertos 80/443)
               ├── /        frontend estático (build de Vite)
               └── /api ──► backend FastAPI en 127.0.0.1:8003
                              ├── PostgreSQL (red interna, puerto 5432 no público)
                              └── Ollama local (127.0.0.1:11434 o servicio
                                  de la misma red privada, nunca público)
```

- Solo se publican 22 (SSH), 80 y 443. `8003`, `5432` y `11434` quedan
  cerrados al exterior; el backend ya se publica solo en `127.0.0.1:8003`.
- El modelo neuronal corre **en el mismo servidor** (Ollama local, sin API
  externa ni coste por token). Modelos admitidos por lista cerrada:
  `qwen3:0.6b`, `qwen3:1.7b` (defecto) y `qwen3:4b`, vía
  `ASISTENTE_IA_MODELO_LOCAL`.
- El correo (recuperación de contraseña) es SMTP por entorno
  (`SMTP_HOST/PORT/USER/PASSWORD/FROM/STARTTLS/SSL`): con SES esas
  variables apuntan a SES; en Oracle apuntarían a cualquier otro SMTP.
  El código no menciona a SES.

## Estado actual vs. objetivo (trabajo pendiente definido)

Hoy el asistente está pensado y verificado como **laboratorio local**
(`start_ai_lab.sh`: PostgreSQL descartable, loopback, Ollama del host). Para
reproducirlo en un servidor hay que cerrar estos puntos, ya identificados:

1. **Puerta del asistente en backend**: `local_enabled()` exige
   `ASISTENTE_IA_LOCAL=1` **y** `ENVIRONMENT=local|test`. En servidor se
   sustituye el criterio de entorno por una habilitación explícita de
   despliegue (la variable ya existe), sin abrir los diagnósticos locales.
2. **Puerta del frontend estructurado**: `structuredAssistant()` exige
   modo DEV de Vite. En el build de producción debe bastar la variable
   `VITE_ASISTENTE_IA_HARNESS_LOCAL=1` (las `VITE_*` se incrustan al
   construir: cambiarlas exige reconstruir el frontend).
3. **URL de Ollama configurable**: hoy `127.0.0.1:11434` está fija en
   `backend/src/asistente/ollama.py` y `harness/providers.py`. Debe salir
   de una variable (p. ej. `ASISTENTE_IA_OLLAMA_URL`) para poder correr
   Ollama como servicio de Compose en la red privada.
4. **Compose de servidor**: añadir override (`docker-compose.server.yml`
   o servicios con profile) con Ollama y el frontend estático servido por
   el proxy; el `docker-compose.yml` actual solo levanta PostgreSQL y el
   backend con profile `api`.
5. **PostgreSQL no público**: el puerto del compose base escucha en todas
   las interfaces; en servidor debe ir ligado a loopback o solo a la red
   interna.
6. **Orígenes**: `CORS_ORIGINS` y `FRONTEND_URL` con el dominio HTTPS real.
7. **Voz (STT/TTS)**: fuera del alcance inicial de servidor. Vive en la
   rama `feat/ai-voice` (Faster-Whisper + Piper), desactivada por defecto
   y sin validar con voz humana; se integra solo tras su E2E en Chrome.

## Dimensionamiento orientativo (inferencia CPU, sin GPU)

| Modelo | Pesos aprox. | RAM cómoda | Nota |
|---|---|---|---|
| `qwen3:0.6b` | ~0,5 GB | 2 GB | Respuestas rápidas, menos preciso |
| `qwen3:1.7b` | ~1,4 GB | 4 GB | Defecto verificado en el laboratorio |
| `qwen3:4b` | ~2,5 GB | 8 GB | Mejor calidad, latencia CPU mayor |

En EC2 x86_64 basta una instancia pequeña con 4–8 GB para `1.7b`/`4b`
(throttling de CPU marcado en las familias T). En Oracle Always Free
(ARM64, 4 núcleos) la RAM sobra, pero todo el stack corre en ARM64: las
imágenes base son multi-arquitectura (`postgres:18-alpine`,
`python:3.12-slim`, `ollama/ollama`), aun así hay que probar el arranque
en ARM antes de decidir. A igual CPU, la latencia del modelo es la
restricción real en ambos proveedores.

## Reproducción paso a paso (cualquier proveedor)

1. VM Ubuntu reciente; firewall del proveedor: solo 22/80/443 abiertos.
2. Docker (Compose v2) instalado en la VM.
3. `git clone` del repo y checkout de `develop`.
4. `cp env.template .env` y rellenar secretos en el servidor (nunca en
   git): `POSTGRES_PASSWORD`, `JWT_SECRET`, `DATABASE_URL` coherente,
   `SMTP_*`, `CORS_ORIGINS`, `FRONTEND_URL`. El `.env` del servidor es
   solo del servidor.
5. `docker compose --profile api up -d --build` (PostgreSQL + backend).
6. Migraciones Alembic y comprobación `GET /api/salud`.
7. Modelo local: `ollama pull qwen3:1.7b` en el host o servicio Ollama
   de la red privada; verificar `http://127.0.0.1:11434/api/tags` **solo**
   desde dentro del servidor.
8. Proxy inverso con TLS para el dominio (p. ej. el DuckDNS ya en uso) y
   build del frontend con las `VITE_*` de ese despliegue.
9. Recordatorio: el correo con SES en sandbox solo entrega a direcciones
   verificadas; salir del sandbox y verificar dominio remitente es un
   trámite de consola AWS, no de código. En Oracle, usar el SMTP que se
   contrate fuera.

## Qué NO se define aquí

- Quién opera DNS/TLS (DuckDNS u otro) cambia por proveedor.
- Sin GPU ni APIs de pago en este diseño: el asistente es 100 % local.
- `start_ai_lab.sh` sigue siendo la vía de laboratorio local; no es el
  despliegue de servidor.
