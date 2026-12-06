"""El host de la base se reemplaza sin alterar el resto de la URL."""

from sqlalchemy.engine import make_url

from compartido.config import Settings


def test_database_host_reemplaza_solo_el_host():
    base = Settings(_env_file=None)
    con_contenedor = Settings(_env_file=None, database_host="postgres")

    esperado = make_url(base.async_database_url)
    obtenido = make_url(con_contenedor.async_database_url)

    assert obtenido.host == "postgres"
    assert esperado.host != "postgres"
    assert (obtenido.username, obtenido.password, obtenido.database, obtenido.port) == (
        esperado.username, esperado.password, esperado.database, esperado.port,
    )


def test_sin_database_host_la_url_no_cambia():
    assert Settings(_env_file=None, database_host="").async_database_url == (
        Settings(_env_file=None).async_database_url
    )
