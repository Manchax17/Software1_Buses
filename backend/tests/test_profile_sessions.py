"""Perfil, contraseñas, sesiones y bloqueo sobre PostgreSQL 18 real.

Cubre los criterios de la etapa 3: el claim ``sid`` se valida en cada petición, la
revocación de una sesión invalida el JWT aunque su firma siga vigente, el bloqueo vive
en la base, y el cambio de contraseña se serializa con el inicio de sesión.

Las pruebas de concurrencia no usan ``asyncio.gather`` dentro del mismo bucle: el
verificador de bcrypt bloquea el hilo, así que dos peticiones del mismo proceso nunca
llegan a competir por la fila. Cada intento corre en su propio hilo con su propio motor,
que es lo que hace un despliegue con varios workers, y es lo que ejercita de verdad el
``SELECT ... FOR UPDATE``.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from compartido import database, security
from compartido.config import settings
from compartido.database import get_session
from compartido.exceptions import AuthenticationError, DomainError
from helpers import PostgresContainer, run_alembic
from main import app
from usuarios import service
from usuarios.models import Usuario
from usuarios.schemas import CambiarContrasenaRequest

pytestmark = pytest.mark.integration

YO = "/api/usuarios/yo"
LOGIN = "/api/usuarios/ingresar"
SALIR = "/api/usuarios/salir"
SESIONES = "/api/usuarios/sesiones"
CERRAR_OTRAS = "/api/usuarios/sesiones/cerrar-otras"
CAMBIAR = "/api/usuarios/cambiar-contrasena"
RESTABLECER = "/api/usuarios/restablecer"

CLAVE = "clave-de-prueba-1"
CLAVE_NUEVA = "clave-de-prueba-2"
NO_AUTENTICADO = {"code": "no_autenticado", "detail": "Credenciales inválidas."}
SESION_INVALIDA = {"code": "no_autenticado", "detail": "Sesión inválida o vencida"}
BLOQUEADA = {
    "code": "cuenta_bloqueada",
    "detail": "Cuenta bloqueada temporalmente por intentos fallidos.",
}


@pytest.fixture(scope="module")
def pg_url():
    with PostgresContainer("postgres:18-alpine") as postgres:
        url = postgres.get_connection_url(driver=None)
        async_url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        run_alembic(async_url, "upgrade head")
        yield async_url


class Entorno:
    """Acceso directo a la base para preparar y comprobar el estado persistido."""

    def __init__(self, engine, factory):
        self.engine = engine
        self.factory = factory

    async def crear(
        self,
        *,
        correo: str | None = None,
        nombre: str = "Cuenta Sintética",
        password: str = CLAVE,
        google_sub: str | None = None,
        estado: str = "ACTIVO",
    ) -> tuple[int, str]:
        correo = correo or f"cuenta-{uuid4().hex[:12]}@example.test"
        async with self.engine.begin() as conn:
            fila = await conn.execute(
                text(
                    "INSERT INTO usuario (nombre, correo, estado, password_hash, google_sub) "
                    "VALUES (:nombre, :correo, :estado, :hash, :sub) RETURNING id_usuario"
                ),
                {
                    "nombre": nombre,
                    "correo": correo,
                    "estado": estado,
                    "hash": None if google_sub else security.hash_password(password),
                    "sub": google_sub,
                },
            )
            return fila.scalar_one(), correo

    async def filas(self, sql: str, params: dict | None = None) -> list:
        async with self.engine.begin() as conn:
            resultado = await conn.execute(text(sql), params or {})
            return list(resultado.fetchall()) if resultado.returns_rows else []

    async def ejecutar(self, sql: str, params: dict | None = None) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(text(sql), params or {})

    async def sesiones_activas(self, user_id: int) -> list[str]:
        filas = await self.filas(
            "SELECT id_sesion FROM sesion WHERE id_usuario = :id AND activa IS TRUE",
            {"id": user_id},
        )
        return [fila[0] for fila in filas]

    async def usuario(self, user_id: int) -> tuple:
        filas = await self.filas(
            "SELECT nombre, correo, intentos_fallidos, bloqueado_hasta FROM usuario "
            "WHERE id_usuario = :id",
            {"id": user_id},
        )
        return filas[0]


@pytest.fixture(autouse=True)
def bloqueo_en_memoria_limpio(monkeypatch):
    """El mapa anti-enumeración es estado del proceso: cada prueba parte de cero."""
    monkeypatch.setattr(service, "_failed_attempts", {})


@pytest.fixture
async def entorno(pg_url, monkeypatch):
    engine = create_async_engine(pg_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(database, "SessionFactory", factory)

    async def sesion_por_peticion():
        async with factory() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, sesion_por_peticion)
    await _limpiar(engine)
    try:
        yield Entorno(engine, factory)
    finally:
        app.dependency_overrides.pop(get_session, None)
        await _limpiar(engine)
        await engine.dispose()


async def _limpiar(engine) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE usuario CASCADE"))


@pytest.fixture
async def api(entorno):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://perfil.example"
    ) as client:
        yield client


def cabecera(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def ingresar(api, correo: str, password: str):
    return await api.post(LOGIN, json={"correo": correo, "password": password})


async def token_valido(api, correo: str, password: str = CLAVE) -> str:
    respuesta = await ingresar(api, correo, password)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["access_token"]


def token_heredado(user_id: int) -> str:
    """JWT con la forma anterior a las sesiones persistentes: sin claim ``sid``."""
    ahora = int(datetime.now(UTC).timestamp())
    return jwt.encode(
        {"sub": str(user_id), "iat": ahora, "exp": ahora + 600},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def sid_de(token: str) -> str:
    return security.decode_access_token(token)["sid"]


# --------------------------------------------------------------------- sesión
async def test_login_abre_sesion_persistente_y_el_token_lleva_sid(api, entorno):
    user_id, correo = await entorno.crear(nombre="Ana María")
    token = await token_valido(api, correo)

    claims = security.decode_access_token(token)
    assert claims["sub"] == str(user_id)
    assert sid_de(token) in await entorno.sesiones_activas(user_id)

    respuesta = await api.get(YO, headers=cabecera(token))
    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "id_usuario": user_id,
        "nombre": "Ana María",
        "correo": correo,
        "rol": "CLIENTE",
        "estado": "ACTIVO",
    }


async def test_token_sin_sid_se_rechaza(api, entorno):
    user_id, _ = await entorno.crear()
    respuesta = await api.get(YO, headers=cabecera(token_heredado(user_id)))
    assert respuesta.status_code == 401
    assert respuesta.json() == SESION_INVALIDA


async def test_sid_inexistente_o_de_otro_usuario_se_rechaza(api, entorno):
    propio, correo_propio = await entorno.crear()
    ajeno, correo_ajeno = await entorno.crear()

    token_ajeno = await token_valido(api, correo_ajeno)
    sid_ajeno = sid_de(token_ajeno)

    cruzado = security.create_access_token(str(propio), session_id=sid_ajeno)
    respuesta = await api.get(YO, headers=cabecera(cruzado))
    assert respuesta.status_code == 401
    assert respuesta.json() == SESION_INVALIDA

    inventado = security.create_access_token(str(propio), session_id=str(uuid4()))
    assert (await api.get(YO, headers=cabecera(inventado))).status_code == 401

    # Control: el dueño de la sesión sí entra con el mismo ``sid``.
    assert (await api.get(YO, headers=cabecera(token_ajeno))).status_code == 200
    assert ajeno != propio


async def test_sesion_vencida_o_revocada_invalida_el_jwt(api, entorno):
    user_id, correo = await entorno.crear()

    vencida = await token_valido(api, correo)
    await entorno.ejecutar(
        "UPDATE sesion SET fecha_expiracion = :pasado WHERE id_sesion = :sid",
        {"pasado": datetime.now(UTC) - timedelta(minutes=1), "sid": sid_de(vencida)},
    )
    respuesta = await api.get(YO, headers=cabecera(vencida))
    assert respuesta.status_code == 401
    assert respuesta.json() == SESION_INVALIDA

    revocada = await token_valido(api, correo)
    await entorno.ejecutar(
        "UPDATE sesion SET activa = FALSE WHERE id_sesion = :sid",
        {"sid": sid_de(revocada)},
    )
    assert (await api.get(YO, headers=cabecera(revocada))).status_code == 401


async def test_salir_revoca_el_token_actual(api, entorno):
    user_id, correo = await entorno.crear()
    token = await token_valido(api, correo)

    respuesta = await api.post(SALIR, headers=cabecera(token))
    assert respuesta.status_code == 200
    assert respuesta.json() == {"detail": "Sesión cerrada"}

    assert (await api.get(YO, headers=cabecera(token))).status_code == 401
    assert await entorno.sesiones_activas(user_id) == []
    # Ya sin sesión: la misma petición deja de estar autenticada.
    assert (await api.post(SALIR, headers=cabecera(token))).status_code == 401


async def test_sesiones_lista_solo_las_propias_y_sin_identificadores(api, entorno):
    propio, correo = await entorno.crear()
    _, correo_ajeno = await entorno.crear()

    primera = await token_valido(api, correo)
    segunda = await token_valido(api, correo)
    await token_valido(api, correo_ajeno)

    respuesta = await api.get(SESIONES, headers=cabecera(segunda))
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert len(cuerpo) == 2
    assert all(set(fila) == {"creada_en", "fecha_expiracion", "actual"} for fila in cuerpo)
    assert [fila["actual"] for fila in cuerpo].count(True) == 1
    # El identificador que viaja en el JWT no se expone ni se filtra en el cuerpo.
    assert sid_de(primera) not in respuesta.text
    assert sid_de(segunda) not in respuesta.text
    assert len(await entorno.sesiones_activas(propio)) == 2


async def test_cerrar_otras_conserva_la_actual_y_no_toca_a_otros(api, entorno):
    propio, correo = await entorno.crear()
    _, correo_ajeno = await entorno.crear()

    primera = await token_valido(api, correo)
    segunda = await token_valido(api, correo)
    ajena = await token_valido(api, correo_ajeno)

    respuesta = await api.post(CERRAR_OTRAS, headers=cabecera(segunda))
    assert respuesta.status_code == 200
    assert respuesta.json() == {"cerradas": 1}

    assert (await api.get(YO, headers=cabecera(primera))).status_code == 401
    assert (await api.get(YO, headers=cabecera(segunda))).status_code == 200
    # La sesión de otra cuenta no se cierra desde aquí.
    assert (await api.get(YO, headers=cabecera(ajena))).status_code == 200
    assert await entorno.sesiones_activas(propio) == [sid_de(segunda)]


async def test_purga_no_elimina_sesiones_vigentes(api, entorno):
    user_id, correo = await entorno.crear()
    vigente = await token_valido(api, correo)
    await entorno.ejecutar(
        "INSERT INTO sesion (id_sesion, id_usuario, fecha_expiracion, activa) "
        "VALUES (:sid, :id, :pasado, TRUE)",
        {
            "sid": str(uuid4()),
            "id": user_id,
            "pasado": datetime.now(UTC) - timedelta(hours=1),
        },
    )

    respuesta = await api.get(SESIONES, headers=cabecera(vigente))
    assert respuesta.status_code == 200
    assert len(respuesta.json()) == 1
    filas = await entorno.filas("SELECT count(*) FROM sesion WHERE id_usuario = :id", {"id": user_id})
    assert filas == [(1,)]


# ------------------------------------------------------------------ contraseña
async def test_cambiar_contrasena_conserva_la_actual_y_revoca_las_demas(api, entorno):
    user_id, correo = await entorno.crear()
    primera = await token_valido(api, correo)
    segunda = await token_valido(api, correo)

    respuesta = await api.post(
        CAMBIAR,
        headers=cabecera(segunda),
        json={"password_actual": CLAVE, "password_nueva": CLAVE_NUEVA},
    )
    assert respuesta.status_code == 200
    assert respuesta.json() == {"detail": "Contraseña actualizada"}

    assert (await api.get(YO, headers=cabecera(segunda))).status_code == 200
    assert (await api.get(YO, headers=cabecera(primera))).status_code == 401
    assert await entorno.sesiones_activas(user_id) == [sid_de(segunda)]

    vieja = await ingresar(api, correo, CLAVE)
    assert vieja.status_code == 401
    assert vieja.json() == NO_AUTENTICADO
    assert (await ingresar(api, correo, CLAVE_NUEVA)).status_code == 200


async def test_cambiar_contrasena_rechaza_la_actual_y_la_reutilizacion(api, entorno):
    user_id, correo = await entorno.crear()
    token = await token_valido(api, correo)

    incorrecta = await api.post(
        CAMBIAR,
        headers=cabecera(token),
        json={"password_actual": "no-es-la-clave", "password_nueva": CLAVE_NUEVA},
    )
    assert incorrecta.status_code == 400
    assert incorrecta.json() == {
        "code": "error_dominio",
        "detail": "La contraseña actual no es correcta.",
    }

    igual = await api.post(
        CAMBIAR,
        headers=cabecera(token),
        json={"password_actual": CLAVE, "password_nueva": CLAVE},
    )
    assert igual.status_code == 400
    assert igual.json()["detail"] == "La nueva contraseña debe ser distinta de la actual."

    corta = await api.post(
        CAMBIAR,
        headers=cabecera(token),
        json={"password_actual": CLAVE, "password_nueva": "corta"},
    )
    assert corta.status_code == 422

    # Ninguno de los tres intentos cambió nada: la contraseña original sigue vigente.
    assert (await ingresar(api, correo, CLAVE)).status_code == 200
    assert len(await entorno.sesiones_activas(user_id)) >= 1


async def test_cambiar_contrasena_invalida_los_tokens_de_recuperacion(api, entorno):
    user_id, correo = await entorno.crear()
    token = await token_valido(api, correo)
    valor = "token-de-recuperacion-pendiente"
    await entorno.ejecutar(
        "INSERT INTO token_recuperacion (id_usuario, token_hash, fecha_expiracion) "
        "VALUES (:id, :hash, :expira)",
        {
            "id": user_id,
            "hash": sha256(valor.encode()).hexdigest(),
            "expira": datetime.now(UTC) + timedelta(minutes=10),
        },
    )

    respuesta = await api.post(
        CAMBIAR,
        headers=cabecera(token),
        json={"password_actual": CLAVE, "password_nueva": CLAVE_NUEVA},
    )
    assert respuesta.status_code == 200
    filas = await entorno.filas(
        "SELECT usado FROM token_recuperacion WHERE id_usuario = :id", {"id": user_id}
    )
    assert filas == [(True,)]


async def test_cuenta_google_no_recibe_contrasena_local(api, entorno):
    user_id, correo = await entorno.crear(google_sub=f"sub-{uuid4().hex[:8]}")
    # Una cuenta de Google entra con su sesión, pero sin contraseña local no hay nada
    # que verificar: el cambio se rechaza en lugar de inventar una.
    async with entorno.factory() as session:
        token, _ = await service._open_session(session, await session.get(Usuario, user_id), datetime.now(UTC))
        await session.commit()

    respuesta = await api.post(
        CAMBIAR,
        headers=cabecera(token),
        json={"password_actual": CLAVE, "password_nueva": CLAVE_NUEVA},
    )
    assert respuesta.status_code == 409
    assert respuesta.json() == {
        "code": "conflicto",
        "detail": "Esta cuenta inicia sesión con Google. Usa la recuperación de contraseña "
        "si necesitas acceso con contraseña.",
    }
    # Sin clave local no se le asigna una: la cuenta sigue entrando sólo con Google.
    assert (await entorno.filas(
        "SELECT password_hash, intentos_fallidos FROM usuario WHERE id_usuario = :id",
        {"id": user_id},
    )) == [(None, 0)]


async def test_cuenta_inactivada_no_usa_su_sesion_vigente(api, entorno):
    """Desactivar la cuenta revoca de hecho el JWT aunque la fila ``sesion`` siga activa."""
    user_id, correo = await entorno.crear()
    token = await token_valido(api, correo)
    await entorno.ejecutar(
        "UPDATE usuario SET estado = 'INACTIVO' WHERE id_usuario = :id", {"id": user_id}
    )

    respuesta = await api.get(YO, headers=cabecera(token))
    assert respuesta.status_code == 401
    assert respuesta.json() == {
        "code": "no_autenticado",
        "detail": "Usuario no encontrado o inactivo",
    }


async def test_restablecer_contrasena_cierra_todas_las_sesiones(api, entorno):
    user_id, correo = await entorno.crear()
    token = await token_valido(api, correo)
    valor = "token-sintetico-de-restablecimiento"
    await entorno.ejecutar(
        "INSERT INTO token_recuperacion (id_usuario, token_hash, fecha_expiracion) "
        "VALUES (:id, :hash, :expira)",
        {
            "id": user_id,
            "hash": sha256(valor.encode()).hexdigest(),
            "expira": datetime.now(UTC) + timedelta(minutes=10),
        },
    )

    respuesta = await api.post(RESTABLECER, json={"token": valor, "password": CLAVE_NUEVA})
    assert respuesta.status_code == 200

    assert (await api.get(YO, headers=cabecera(token))).status_code == 401
    assert await entorno.sesiones_activas(user_id) == []
    assert (await ingresar(api, correo, CLAVE)).status_code == 401
    assert (await ingresar(api, correo, CLAVE_NUEVA)).status_code == 200


# --------------------------------------------------------------------- perfil
async def test_perfil_actualiza_solo_el_nombre(api, entorno):
    user_id, correo = await entorno.crear(nombre="Nombre Inicial")
    token = await token_valido(api, correo)

    respuesta = await api.patch(YO, headers=cabecera(token), json={"nombre": "  Ana María  "})
    assert respuesta.status_code == 200
    assert respuesta.json()["nombre"] == "Ana María"
    # El encabezado se alimenta de esta misma lectura: no hace falta otro inicio de sesión.
    assert (await api.get(YO, headers=cabecera(token))).json()["nombre"] == "Ana María"
    assert (await entorno.usuario(user_id))[:2] == ("Ana María", correo)
    # El token sigue siendo el mismo: cambiar el nombre no revoca la sesión.
    assert (await api.get(SESIONES, headers=cabecera(token))).status_code == 200


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"nombre": " A "},
        {"nombre": ""},
        {"nombre": "Ok", "correo": "otro@example.test"},
        {"nombre": "Ok", "rol": "ADMINISTRADOR"},
        {"nombre": "Ok", "estado": "INACTIVO"},
    ],
    ids=["muy-corto", "vacio", "correo", "rol", "estado"],
)
async def test_perfil_rechaza_campos_no_editables(api, entorno, cuerpo):
    user_id, correo = await entorno.crear(nombre="Nombre Inicial")
    token = await token_valido(api, correo)

    respuesta = await api.patch(YO, headers=cabecera(token), json=cuerpo)
    assert respuesta.status_code == 422
    # Nada cambió: ni el nombre, ni el correo, ni los privilegios.
    assert (await entorno.usuario(user_id))[:2] == ("Nombre Inicial", correo)


async def test_perfil_y_sesiones_exigen_autenticacion(api):
    llamadas = (
        ("get", YO, {}),
        ("patch", YO, {"json": {"nombre": "Ana"}}),
        ("get", SESIONES, {}),
        ("post", SALIR, {}),
        ("post", CERRAR_OTRAS, {}),
        ("post", CAMBIAR, {"json": {"password_actual": CLAVE, "password_nueva": CLAVE_NUEVA}}),
    )
    for metodo, ruta, kwargs in llamadas:
        respuesta = await getattr(api, metodo)(ruta, **kwargs)
        assert respuesta.status_code == 401, (metodo, ruta)


# ------------------------------------------------------------------- bloqueo
async def test_bloqueo_persistente_sobrevive_al_proceso(api, entorno):
    user_id, correo = await entorno.crear()
    for _ in range(service.MAX_FAILED_ATTEMPTS):
        assert (await ingresar(api, correo, "clave-incorrecta")).status_code == 401

    nombre, _, intentos, bloqueado_hasta = await entorno.usuario(user_id)
    assert intentos == 0
    assert bloqueado_hasta > datetime.now(UTC)

    bloqueada = await ingresar(api, correo, CLAVE)
    assert bloqueada.status_code == 423
    assert bloqueada.json() == BLOQUEADA

    # Reinicio simulado: se borra el único estado en memoria y el bloqueo continúa.
    service._failed_attempts.clear()
    assert (await ingresar(api, correo, CLAVE)).status_code == 423


async def test_bloqueo_se_levanta_al_expirar(api, entorno):
    user_id, correo = await entorno.crear()
    for _ in range(service.MAX_FAILED_ATTEMPTS):
        await ingresar(api, correo, "clave-incorrecta")

    await entorno.ejecutar(
        "UPDATE usuario SET bloqueado_hasta = :pasado WHERE id_usuario = :id",
        {"pasado": datetime.now(UTC) - timedelta(minutes=1), "id": user_id},
    )

    respuesta = await ingresar(api, correo, CLAVE)
    assert respuesta.status_code == 200
    assert (await entorno.usuario(user_id))[2:] == (0, None)


async def test_login_valido_reinicia_el_contador(api, entorno):
    user_id, correo = await entorno.crear()
    for _ in range(service.MAX_FAILED_ATTEMPTS - 2):
        assert (await ingresar(api, correo, "clave-incorrecta")).status_code == 401
    assert (await entorno.usuario(user_id))[2] == service.MAX_FAILED_ATTEMPTS - 2

    assert (await ingresar(api, correo, CLAVE)).status_code == 200
    assert (await entorno.usuario(user_id))[2] == 0


async def test_cuenta_inexistente_no_escribe_y_se_bloquea_en_memoria(api, entorno):
    correo = f"fantasma-{uuid4().hex[:8]}@example.test"
    for _ in range(service.MAX_FAILED_ATTEMPTS):
        respuesta = await ingresar(api, correo, CLAVE)
        assert respuesta.status_code == 401
        # Misma respuesta que una cuenta real con contraseña incorrecta.
        assert respuesta.json() == NO_AUTENTICADO

    assert await entorno.filas("SELECT count(*) FROM usuario") == [(0,)]
    assert (await ingresar(api, correo, CLAVE)).status_code == 423

    # Un correo real no hereda ese bloqueo: el mapa solo cubre cuentas inexistentes.
    _, real = await entorno.crear()
    assert (await ingresar(api, real, CLAVE)).status_code == 200


async def test_cuenta_inactiva_no_abre_sesion(api, entorno):
    user_id, correo = await entorno.crear(estado="INACTIVO")
    respuesta = await ingresar(api, correo, CLAVE)
    assert respuesta.status_code == 403
    assert await entorno.sesiones_activas(user_id) == []


# --------------------------------------------------------------- concurrencia
def _en_hilo(corrutina, *args):
    """Ejecutar la corrutina en un bucle propio, como un worker independiente."""

    async def envoltorio():
        return await corrutina(*args)

    return asyncio.run(envoltorio())


def _motor(url: str):
    return create_async_engine(url, poolclass=NullPool)


async def _intento_fallido(url: str, correo: str) -> None:
    engine = _motor(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as session:
            with pytest.raises(AuthenticationError):
                await service.authenticate(session, correo, "clave-incorrecta")
    finally:
        await engine.dispose()


async def _intento_valido(url: str, correo: str, clave: str) -> str | None:
    engine = _motor(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as session:
            try:
                token, _ = await service.authenticate(session, correo, clave)
                return token
            except DomainError:
                return None
    finally:
        await engine.dispose()


async def _cambio_concurrente(url: str, user_id: int, sid: str, nueva: str) -> None:
    engine = _motor(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as session:
            # El servicio solo necesita la identidad para tomar el bloqueo de la fila.
            titular = Usuario(nombre="Clave", correo=f"shell-{uuid4().hex[:8]}@example.test")
            titular.id_usuario = user_id
            try:
                await service.change_password(
                    session,
                    titular,
                    CambiarContrasenaRequest(password_actual=CLAVE, password_nueva=nueva),
                    current_session_id=sid,
                )
            except DomainError:
                pass
    finally:
        await engine.dispose()


async def _sesion_valida(url: str, sid: str, user_id: int) -> bool:
    from usuarios import repository

    engine = _motor(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as session:
            return await repository.get_valid_session(
                session, sid, user_id, datetime.now(UTC)
            ) is not None
    finally:
        await engine.dispose()


async def test_dos_fallos_concurrentes_no_pierden_incrementos(pg_url, entorno):
    user_id, correo = await entorno.crear()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futuros = [pool.submit(_en_hilo, _intento_fallido, pg_url, correo) for _ in range(2)]
        for futuro in futuros:
            futuro.result(timeout=60)

    assert (await entorno.usuario(user_id))[2] == 2


async def test_cuatro_fallos_concurrentes_no_pierden_incrementos(pg_url, entorno):
    user_id, correo = await entorno.crear()
    with ThreadPoolExecutor(max_workers=4) as pool:
        futuros = [pool.submit(_en_hilo, _intento_fallido, pg_url, correo) for _ in range(4)]
        for futuro in futuros:
            futuro.result(timeout=60)

    assert (await entorno.usuario(user_id))[2] == 4
    assert (await entorno.usuario(user_id))[3] is None


async def test_login_concurrente_con_cambio_no_emite_sesion_valida(pg_url, entorno):
    """Ningún inicio de sesión puede sobrevivir con la contraseña que se acaba de cambiar.

    Dos desenlaces son posibles y ninguno deja acceso: el inicio de sesión lee el hash
    nuevo y falla, o gana el bloqueo de la fila y su sesión queda cerrada por el cambio,
    que revoca todas las demás en la misma transacción.
    """
    sobrevivientes = 0
    for indice in range(6):
        user_id, correo = await entorno.crear()
        token_cambio = await _intento_valido(pg_url, correo, CLAVE)
        assert token_cambio is not None
        sid_cambio = security.decode_access_token(token_cambio)["sid"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            cambio = pool.submit(
                _en_hilo, _cambio_concurrente, pg_url, user_id, sid_cambio,
                f"nueva-{indice}-clave",
            )
            login = pool.submit(_en_hilo, _intento_valido, pg_url, correo, CLAVE)
            cambio.result(timeout=60)
            token_login = login.result(timeout=60)

        if token_login is not None:
            sid_login = security.decode_access_token(token_login)["sid"]
            assert sid_login != sid_cambio
            assert not await _sesion_valida(pg_url, sid_login, user_id), (
                "un inicio de sesión concurrente emitió una sesión con la contraseña invalidada"
            )
            sobrevivientes += 1

        # La sesión de quien cambió la contraseña sobrevive; la antigua ya no sirve.
        assert await _sesion_valida(pg_url, sid_cambio, user_id)
        assert await _intento_valido(pg_url, correo, CLAVE) is None

    assert sobrevivientes <= 6


# --------------------------------- límite de intentos al cambiar contraseña
async def _contador_cambio(entorno, user_id: int) -> tuple:
    filas = await entorno.filas(
        "SELECT intentos_contrasena_fallidos, bloqueado_contrasena_hasta "
        "FROM usuario WHERE id_usuario = :id",
        {"id": user_id},
    )
    return filas[0]


MENSAJE_BLOQUEO_CAMBIO = (
    "Demasiados intentos con la contraseña actual. Espera "
    f"{service.PASSWORD_CHECK_LOCK_MINUTES} minutos o restablece el acceso desde "
    "«Olvidé mi contraseña»."
)


async def test_cambiar_contrasena_limita_los_intentos_fallidos(api, entorno, caplog):
    """El endpoint deja de ser un oráculo de contraseñas tras cinco fallos."""
    user_id, correo = await entorno.crear()
    token = await token_valido(api, correo)
    equivocada = "clave-equivocada-privada"

    for _ in range(service.MAX_PASSWORD_CHECKS):
        respuesta = await api.post(
            CAMBIAR,
            headers=cabecera(token),
            json={"password_actual": equivocada, "password_nueva": CLAVE_NUEVA},
        )
        assert respuesta.status_code == 400
        assert respuesta.json()["detail"] == "La contraseña actual no es correcta."

    intentos, bloqueado = await _contador_cambio(entorno, user_id)
    assert intentos == 0
    assert bloqueado > datetime.now(UTC)

    # Con el límite alcanzado ni siquiera se evalúa la contraseña correcta.
    respuesta = await api.post(
        CAMBIAR,
        headers=cabecera(token),
        json={"password_actual": CLAVE, "password_nueva": CLAVE_NUEVA},
    )
    assert respuesta.status_code == 423
    assert respuesta.json() == {
        "code": "cambio_contrasena_bloqueado",
        "detail": MENSAJE_BLOQUEO_CAMBIO,
    }

    # El bloqueo no toca la sesión, ni la contraseña, ni el ingreso.
    assert (await api.get(YO, headers=cabecera(token))).status_code == 200
    assert (await api.get(SESIONES, headers=cabecera(token))).status_code == 200
    assert (await ingresar(api, correo, CLAVE)).status_code == 200
    assert (await ingresar(api, correo, CLAVE_NUEVA)).status_code == 401

    # Ninguna contraseña, ni la correcta ni la intentada, queda en los registros.
    assert equivocada not in caplog.text
    assert CLAVE not in caplog.text
    assert CLAVE_NUEVA not in caplog.text


async def test_el_limite_del_cambio_no_interfiere_con_el_del_ingreso(api, entorno):
    """Los dos contadores son independientes en ambos sentidos."""
    user_id, correo = await entorno.crear()
    token = await token_valido(api, correo)

    # Cuatro ingresos fallidos no consumen intentos del perfil.
    for _ in range(service.MAX_FAILED_ATTEMPTS - 1):
        assert (await ingresar(api, correo, "clave-equivocada")).status_code == 401
    respuesta = await api.post(
        CAMBIAR,
        headers=cabecera(token),
        json={"password_actual": "clave-equivocada", "password_nueva": CLAVE_NUEVA},
    )
    assert respuesta.status_code == 400
    assert (await _contador_cambio(entorno, user_id))[0] == 1

    # Cinco fallos del perfil tampoco bloquean el ingreso.
    for _ in range(service.MAX_PASSWORD_CHECKS - 1):
        await api.post(
            CAMBIAR,
            headers=cabecera(token),
            json={"password_actual": "clave-equivocada", "password_nueva": CLAVE_NUEVA},
        )
    assert (await _contador_cambio(entorno, user_id))[1] > datetime.now(UTC)
    assert (await ingresar(api, correo, CLAVE)).status_code == 200
    assert (await entorno.usuario(user_id))[2:] == (0, None)


async def test_el_bloqueo_del_cambio_se_levanta_al_expirar(api, entorno):
    user_id, correo = await entorno.crear()
    token = await token_valido(api, correo)
    for _ in range(service.MAX_PASSWORD_CHECKS):
        await api.post(
            CAMBIAR,
            headers=cabecera(token),
            json={"password_actual": "clave-equivocada", "password_nueva": CLAVE_NUEVA},
        )

    await entorno.ejecutar(
        "UPDATE usuario SET bloqueado_contrasena_hasta = :pasado WHERE id_usuario = :id",
        {"pasado": datetime.now(UTC) - timedelta(minutes=1), "id": user_id},
    )

    respuesta = await api.post(
        CAMBIAR,
        headers=cabecera(token),
        json={"password_actual": CLAVE, "password_nueva": CLAVE_NUEVA},
    )
    assert respuesta.status_code == 200
    assert await _contador_cambio(entorno, user_id) == (0, None)
    assert (await ingresar(api, correo, CLAVE_NUEVA)).status_code == 200


async def test_un_cambio_exitoso_reinicia_el_contador(api, entorno):
    user_id, correo = await entorno.crear()
    token = await token_valido(api, correo)
    for _ in range(3):
        await api.post(
            CAMBIAR,
            headers=cabecera(token),
            json={"password_actual": "clave-equivocada", "password_nueva": CLAVE_NUEVA},
        )
    assert (await _contador_cambio(entorno, user_id))[0] == 3

    assert (await api.post(
        CAMBIAR,
        headers=cabecera(token),
        json={"password_actual": CLAVE, "password_nueva": CLAVE_NUEVA},
    )).status_code == 200
    assert await _contador_cambio(entorno, user_id) == (0, None)


async def test_restablecer_contrasena_limpia_el_limite_del_cambio(api, entorno):
    user_id, correo = await entorno.crear()
    token = await token_valido(api, correo)
    for _ in range(service.MAX_PASSWORD_CHECKS):
        await api.post(
            CAMBIAR,
            headers=cabecera(token),
            json={"password_actual": "clave-equivocada", "password_nueva": CLAVE_NUEVA},
        )
    valor = "token-de-recuperacion-que-desbloquea"
    await entorno.ejecutar(
        "INSERT INTO token_recuperacion (id_usuario, token_hash, fecha_expiracion) "
        "VALUES (:id, :hash, :expira)",
        {
            "id": user_id,
            "hash": sha256(valor.encode()).hexdigest(),
            "expira": datetime.now(UTC) + timedelta(minutes=10),
        },
    )

    assert (await api.post(RESTABLECER, json={"token": valor, "password": CLAVE_NUEVA})).status_code == 200
    assert await _contador_cambio(entorno, user_id) == (0, None)


async def _cambio_fallido(url: str, user_id: int, sid: str, actual: str) -> str:
    engine = _motor(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as session:
            titular = Usuario(nombre="Clave", correo=f"shell-{uuid4().hex[:8]}@example.test")
            titular.id_usuario = user_id
            try:
                await service.change_password(
                    session,
                    titular,
                    CambiarContrasenaRequest(password_actual=actual, password_nueva="otra-clave-9"),
                    current_session_id=sid,
                )
            except service.PasswordAttemptsExceeded:
                return "423"
            except DomainError:
                return "400"
            return "200"
    finally:
        await engine.dispose()


async def test_ocho_intentos_concurrentes_de_cambio_respetan_el_limite(pg_url, entorno):
    """Con intentos simultáneos, exactamente cinco se verifican y el resto se bloquea."""
    user_id, correo = await entorno.crear()
    token = await _intento_valido(pg_url, correo, CLAVE)
    assert token is not None
    sid = security.decode_access_token(token)["sid"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        futuros = [
            pool.submit(_en_hilo, _cambio_fallido, pg_url, user_id, sid, f"mala-{indice}")
            for indice in range(8)
        ]
        resultados = [futuro.result(timeout=90) for futuro in futuros]

    assert resultados.count("400") == service.MAX_PASSWORD_CHECKS
    assert resultados.count("423") == 8 - service.MAX_PASSWORD_CHECKS
    intentos, bloqueado = await _contador_cambio(entorno, user_id)
    assert intentos == 0
    assert bloqueado is not None and bloqueado > datetime.now(UTC)
