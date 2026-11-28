# Cómo contribuir con una pull request

Este repositorio es de acceso directo: **no necesitás hacer fork**. Con acceso de escritura podés crear tu rama directamente y abrir la PR contra este mismo repositorio.

---

## Requisitos previos

- Acceso de escritura al repositorio `Manchax17/Software1_Buses` (solicitalo al coordinador si aún no lo tenés).
- Git instalado y configurado con tu nombre y correo:

  ```bash
  git config --global user.name  "Tu Nombre"
  git config --global user.email "tu@correo.com"
  ```

- Clonar el repositorio una sola vez:

  ```bash
  git clone https://github.com/Manchax17/Software1_Buses.git
  cd Software1_Buses
  ```

---

## Flujo de trabajo

### 1. Partí siempre desde `main` actualizado

```bash
git switch main
git pull origin main
```

### 2. Creá una rama con tu nombre de tarea

Usá el formato `tipo/descripcion-breve` en minúsculas:

```bash
git switch -c feat/usuarios-login
# o fix/reserva-expiracion, docs/guia-cancelaciones, etc.
```

### 3. Trabajá en tu rama

Hacé tus cambios, ejecutá las pruebas locales antes de hacer commit:

```bash
# Backend
cd backend
pytest -q -m "not integration"

# Frontend
cd ../frontend
npm test
npm run build
```

Verificá que no haya archivos de entorno en tus cambios antes de agregar archivos:

```bash
git status            # revisá que no aparezca .env ni variantes
git add <archivos>    # nunca `git add .` sin revisar primero
```

### 4. Hacé commit con mensaje convencional

```bash
git commit -m "feat(usuarios): agregar validación de cinco intentos"
```

Tipos válidos: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`.

### 5. Publicá tu rama en el repositorio

```bash
git push -u origin feat/usuarios-login
```

### 6. Abrí la pull request en GitHub

1. Andá a <https://github.com/Manchax17/Software1_Buses>.
2. GitHub mostrará un botón **"Compare & pull request"** para tu rama recién subida; hacé clic.
3. Elegí como base la rama `main` del mismo repositorio (no hace falta fork).
4. Completá el título y la descripción: qué cambiaste, qué pruebas corriste y cuál es el resultado esperado.
5. Enviá la PR. **@manchax17 recibirá una solicitud de revisión automáticamente** (configurado en `CODEOWNERS`).

---

## Reglas del repositorio

| Regla | Detalle |
|---|---|
| Sin archivos `.env` | Nunca subas credenciales; el `.gitignore` los excluye. Usá `env.template` como referencia. |
| Sin lógica de negocio inventada | Implementá exactamente lo que describe `GUIA_EQUIPO.md` para tu rol. |
| Pruebas antes del commit | `pytest -q` y `npm test` deben pasar en tu rama. |
| Un dominio por PR | Cada PR debe tocar solo el área asignada a tu rol para facilitar la revisión. |
| Revisión obligatoria | `@manchax17` debe aprobar antes del merge. |

---

## CODEOWNERS

El archivo `CODEOWNERS` en la raíz del repositorio asigna a `@manchax17` como revisor de todos los cambios:

```
* @manchax17
```

Esto significa que GitHub solicitará automáticamente su revisión en cada pull request. No podés hacer merge sin esa aprobación.

---

## ¿Dudas?

Consultá `GUIA_EQUIPO.md` para ver las responsabilidades de cada rol y los criterios de aceptación de tu dominio, o escribile directamente a @manchax17.
