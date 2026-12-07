import pytest
from pydantic import ValidationError
from compartido.config import Settings


def test_defaults_are_disabled():
    s = Settings(_env_file=None)
    assert not s.wompi_enabled
    assert s.wompi_environment == 'sandbox'


def test_enabled_sandbox_settings():
    s = Settings(_env_file=None, wompi_enabled=True, wompi_public_key='pub_test_fixture',
                 wompi_private_key='prv_test_fixture', wompi_integrity_secret='test_integrity_fixture',
                 wompi_events_secret='test_events_fixture', frontend_url='http://localhost:5173')
    assert s.wompi_enabled and s.wompi_timeout_seconds > 0


@pytest.mark.parametrize('field,value', [('wompi_environment', 'production'), ('wompi_private_key', 'prv_prod_fixture'),
                                        ('wompi_public_key', 'pub_test_'), ('wompi_timeout_seconds', 0),
                                        ('frontend_url', None)])
def test_invalid_enabled_settings(field, value):
    values = dict(wompi_enabled=True, wompi_public_key='pub_test_fixture', wompi_private_key='prv_test_fixture',
                  wompi_integrity_secret='test_integrity_fixture', wompi_events_secret='test_events_fixture',
                  frontend_url='http://localhost:5173')
    values[field] = value
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)
