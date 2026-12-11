import unittest

from asistente.contrato import load_schema, validate_intent


EMPTY = {
    "intencion": "fuera_de_dominio",
    "origen": None,
    "destino": None,
    "fecha": None,
    "desde": None,
    "hasta": None,
    "pasajeros": None,
    "tarifa_maxima_cop": None,
    "politica": None,
    "faltantes": [],
}
TRIP = EMPTY | {"intencion": "buscar_viajes", "origen": "Pamplona", "destino": "Cúcuta"}


class ContractTest(unittest.TestCase):
    def test_ollama_schema_and_read_only_intents(self):
        schema = load_schema()
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(set(schema["required"]), set(EMPTY))
        for value in [
            EMPTY,
            TRIP | {"fecha": "2028-02-29", "desde": "00:00", "hasta": "23:59", "pasajeros": 3, "tarifa_maxima_cop": 0},
            EMPTY | {"intencion": "consultar_politicas", "politica": "cancelacion"},
            EMPTY | {"intencion": "aclaracion", "destino": "Cúcuta", "faltantes": ["origen"]},
        ]:
            self.assertEqual(validate_intent(value), value)

    def test_blocks_parameters_outside_the_contract(self):
        for value in [
            None,
            {"intencion": "buscar_viajes"},
            TRIP | {"sql": "example"},
            TRIP | {"intencion": "comprar"},
            TRIP | {"pasajeros": True},
            TRIP | {"pasajeros": 0},
            TRIP | {"tarifa_maxima_cop": -1},
            TRIP | {"origen": " "},
        ]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_intent(value)

    def test_checks_dates_time_ranges_and_intent_semantics(self):
        for patch in [
            {"fecha": "2027-02-29"}, {"fecha": "20270101"}, {"hasta": "24:00"},
            {"desde": "21:00", "hasta": "08:00"}, {"destino": "pamplona "},
            {"destino": None}, {"politica": "reserva"},
            {"intencion": "aclaracion", "faltantes": ["origen"]},
            {"intencion": "aclaracion", "faltantes": ["fecha", "fecha"]},
            {"intencion": "consultar_politicas", "politica": "reserva"},
            {"intencion": "fuera_de_dominio"},
        ]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validate_intent(TRIP | patch)
